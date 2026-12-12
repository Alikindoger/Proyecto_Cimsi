import asyncio
import json
import os
import socket
import time
from typing import Any, Optional

import redis.asyncio as redis

KEY_WORLDS_SET = "gameserver:worlds" # Nombre de la tabla de redis para mundos
KEY_WORLD_MEMBERS_PREFIX = "gameserver:by_world:" # Tabla que asocia cada sala con un tipo de mundo
KEY_INSTANCE_PREFIX = "gameserver:instance:" # Tabla de estados de cada sala

# Coge del docker la variable de game_internal_host (que no existe asi que coge su ip local)
def resolve_internal_host() -> str:
    env_host = os.getenv("GAME_INTERNAL_HOST", "").strip()
    if env_host:
        return env_host
    try:
        return socket.gethostbyname(socket.gethostname())
    except OSError:
        return "127.0.0.1"

# Lee la contraseña de redis del fichero 
def read_redis_password() -> Optional[str]:
    password = os.getenv("REDIS_PASSWORD")
    if password:
        return password
    password_file = os.getenv("REDIS_PASSWORD_FILE")
    if password_file and os.path.isfile(password_file):
        try:
            with open(password_file, "r", encoding="utf-8") as fh:
                content = fh.read().strip()
                if content:
                    return content
        except OSError as exc:
            print(f"[RedisRegistry] No se pudo leer REDIS_PASSWORD_FILE: {exc}")
    return None


class RedisRegistry:
    """Registra cada instancia de gameServer en Redis y elige el mejor servidor por mapa."""

    def __init__( # Parseo de todas las variables necesarias
        self,
        server_id: str,
        world_id: str,
        max_players: int,
        internal_host: str,
        internal_port: int,
        public_url: str = "",
        public_path: str = "",
        redis_host: str = "cimsi-redis_redis",
        redis_port: int = 6379,
        redis_password: Optional[str] = None,
        heartbeat_interval: int = 5,
        heartbeat_ttl: int = 15,
        redis_client: Any = None,
    ) -> None:
        self.server_id = server_id
        self.world_id = world_id
        self.max_players = max_players
        self.internal_host = internal_host
        self.internal_port = internal_port
        self.public_url = public_url.strip()
        self.public_path = public_path.strip() or f"/room/{internal_host}"
        self.heartbeat_interval = max(1, heartbeat_interval)
        self.heartbeat_ttl = max(self.heartbeat_interval + 2, heartbeat_ttl)

        if redis_client is not None: # Crea la tabla de redis y le mete la información del servidor
            self.client = redis_client
        else:
            self.client = redis.Redis(
                host=redis_host,
                port=redis_port,
                password=redis_password or None,
                decode_responses=True,
                socket_connect_timeout=3,
                socket_timeout=3,
            )

        self._heartbeat_task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()

    @property # Te dice donde esta la tabla en el redis
    def instance_key(self) -> str:
        return f"{KEY_INSTANCE_PREFIX}{self.server_id}"

    @property # Te dice el mapa que tienes
    def world_set_key(self) -> str:
        return f"{KEY_WORLD_MEMBERS_PREFIX}{self.world_id}"

    async def publish_state(self, player_count: int) -> bool: # Cuando se actualiza el mapa, que información se actualiza en el redis
        payload = {
            "server_id": self.server_id,
            "world": self.world_id,
            "players": int(player_count),
            "max_players": int(self.max_players),
            "public_url": self.public_url,
            "public_path": self.public_path,
            "internal_host": self.internal_host,
            "internal_port": int(self.internal_port),
            "updated_at": time.time(),
        }
        try: # Si el mundo no se actualiza en 15 segundos, se borra la tabla del mundo (reinicio)
            await self.client.set(self.instance_key, json.dumps(payload), ex=self.heartbeat_ttl)
            await self.client.sadd(KEY_WORLDS_SET, self.world_id)
            await self.client.sadd(self.world_set_key, self.server_id)
            return True
        except Exception as exc:
            print(f"[RedisRegistry] No se pudo publicar estado en Redis: {exc}")
            return False

    async def start_heartbeat(self, get_player_count) -> None: # Mientras no se pare el servicio, actualiza el mundo constantemente
        self._stop_event.clear()
        await self.publish_state(get_player_count())

        async def _loop() -> None:
            while not self._stop_event.is_set():
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=self.heartbeat_interval)
                except asyncio.TimeoutError:
                    await self.publish_state(get_player_count())

        self._heartbeat_task = asyncio.create_task(_loop())

    async def unregister(self) -> None: # Cuando se cierra el servidor se borra de las tablas del redis
        self._stop_event.set()
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
            self._heartbeat_task = None

        try:
            await self.client.delete(self.instance_key)
            await self.client.srem(self.world_set_key, self.server_id)
        except Exception as exc:
            print(f"[RedisRegistry] Error al desregistrar servidor: {exc}")

        close_fn = getattr(self.client, "aclose", None) or getattr(self.client, "close", None)
        if close_fn is not None:
            result = close_fn()
            if asyncio.iscoroutine(result):
                await result

    async def select_best_server( # Escoge el contenedor más lleno que aún tenga hueco para conectar alli los clientes
        self,
        target_world: str, # Nombre del mapa
        exclude_server_id: Optional[str] = None, # Excluir algún contenedor en concreto
    ) -> tuple[Optional[dict[str, Any]], Optional[str]]:
        """
        Elige la instancia activa del mapa destino con MAS jugadores que aun tenga hueco libre
        (players < max_players). En empate elige de forma determinista por server_id para
        agrupar a los jugadores en la misma sala hasta llenarla.
        """
        world_key = f"{KEY_WORLD_MEMBERS_PREFIX}{target_world}"
        try:
            server_ids = list(await self.client.smembers(world_key)) # Lista de todos los servidores con el mundo que solicitamos
            if not server_ids:
                return None, "WORLD_NOT_FOUND" # Si no encuentra servidores con el mundo, error

            keys = [f"{KEY_INSTANCE_PREFIX}{sid}" for sid in server_ids] # Asocia las llaves de redis del diccionario con el id
            raw_entries = await self.client.mget(keys) # Información del servidor
        except Exception as exc:
            print(f"[RedisRegistry] Error consultando Redis para mapa '{target_world}': {exc}")
            return None, "REDIS_UNAVAILABLE"

        live_servers: list[dict[str, Any]] = []
        stale_ids: list[str] = []

        for sid, raw in zip(server_ids, raw_entries): # Asocia cada id del servidor con su información
            if not raw:
                stale_ids.append(sid)
                continue
            try:
                entry = json.loads(raw)
                if entry.get("world") == target_world: # Si el mundo es el que se está buscando lo añade a servidor conectable
                    live_servers.append(entry)
                else:
                    stale_ids.append(sid)
            except (json.JSONDecodeError, TypeError):
                stale_ids.append(sid)

        if stale_ids: # Si el bloque de datos no tiene el formato correcto, lo borra de las tablas del redis
            try:
                await self.client.srem(world_key, *stale_ids)
                if not live_servers:
                    await self.client.srem(KEY_WORLDS_SET, target_world)
            except Exception:
                pass

        if exclude_server_id: # Saca los servidores excluidos de la lista
            live_servers = [s for s in live_servers if s.get("server_id") != exclude_server_id]

        if not live_servers:
            return None, "WORLD_NOT_FOUND"

        candidates = [ # Se queda solo con las salas que aún tienen hueco
            s for s in live_servers if int(s.get("players", 0)) < int(s.get("max_players", 1))
        ]
        if not candidates:
            return None, "WORLD_FULL"

        candidates.sort( # Ordena las salas y la primera de la lista es la elegida
            key=lambda s: (
                -int(s.get("players", 0)), # En negativo para que la sala con más jugadores quede primera
                str(s.get("server_id", "")), # Si hay empate, por orden de server_id (todos los contenedores eligen la misma sala)
            )
        )
        return candidates[0], None
