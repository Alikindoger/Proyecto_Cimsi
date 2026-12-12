import argparse
import asyncio
import json
import os
import signal
import socket
import sys

import websockets
from websockets.exceptions import ConnectionClosed

from redis_registry import RedisRegistry, read_redis_password, resolve_internal_host

# Lista que guarda todas las conexiones (websockets) de los usuarios conectados
connected_players = []
player_position = {}
registry = None

ip = "0.0.0.0"
port = 8081
WORLD_ID = "mapa1"
SERVER_ID = "mapa1-local"
MAX_PLAYERS = 20
PUBLIC_URL = ""
PUBLIC_PATH = ""
INTERNAL_HOST = "127.0.0.1"

# Configura variables de entorno
def configure():
    parser = argparse.ArgumentParser(description="Servidor WebSocket para un mapa del juego.")
    parser.add_argument("--host", type=str, help="Dirección IP del servidor")
    parser.add_argument("--port", type=int, help="Puerto del servidor")
    parser.add_argument("--world", type=str, help="Identificador del mapa (ej: mapa1, mapa2)")
    parser.add_argument("--server-id", type=str, help="ID único de esta instancia de sala")
    parser.add_argument("--max-players", type=int, help="Capacidad máxima de jugadores")
    parser.add_argument("--public-url", type=str, help="URL directa (pruebas locales sin NGINX)")
    parser.add_argument("--public-path", type=str, help="Ruta detrás de NGINX (ej: /room/10.0.1.5)")

    args = parser.parse_args()
    interactive = sys.stdin is not None and sys.stdin.isatty()

    host = args.host or os.getenv("GAME_HOST")
    if not host:
        host = (input("Introduce la IP del servidor [0.0.0.0]: ").strip() or "0.0.0.0") if interactive else "0.0.0.0"

    srv_port = args.port
    if not srv_port:
        env_port = os.getenv("GAME_PORT")
        if env_port:
            srv_port = int(env_port)
        elif interactive:
            raw_port = input("Introduce el puerto del servidor [8081]: ").strip()
            srv_port = int(raw_port) if raw_port else 8081
        else:
            srv_port = 8081

    world_id = args.world or os.getenv("GAME_WORLD") or os.getenv("GAME_MAP")
    if not world_id:
        world_id = (input("Introduce el nombre/ID del mapa [mapa1]: ").strip() or "mapa1") if interactive else "mapa1"

    server_id = (
        args.server_id
        or os.getenv("GAME_SERVER_ID")
        or f"{world_id}-{socket.gethostname()}"
    ).strip()
    max_players = args.max_players or int(os.getenv("GAME_MAX_PLAYERS", "20"))
    internal_host = resolve_internal_host()
    public_url = (args.public_url or os.getenv("GAME_PUBLIC_URL", "")).strip()
    public_path = (args.public_path or os.getenv("GAME_PUBLIC_PATH", "") or f"/room/{internal_host}").strip()

    return host, srv_port, world_id.strip(), server_id, max_players, internal_host, public_url, public_path


def get_player_id(ws):
    return str(ws.id)

# Mensaje con los datos del servidor
def build_switch_message(target_server):
    return {
        "TYPE": "SWITCH_SERVER",
        "WORLD": target_server["world"],
        "SERVER_ID": target_server["server_id"],
        "SERVER_URL": target_server.get("public_url", ""),
        "SERVER_PATH": target_server.get("public_path", ""),
        "PLAYERS": int(target_server.get("players", 0)),
        "MAX_PLAYERS": int(target_server.get("max_players", 0)),
    }

# Mensajes de error
def build_change_world_error(code, target_world):
    messages = {
        "INVALID_WORLD": "El mapa solicitado no es válido.",
        "ALREADY_IN_WORLD": f"Ya estás en el mapa '{target_world}'.",
        "WORLD_NOT_FOUND": f"No hay servidores activos para el mapa '{target_world}'.",
        "WORLD_FULL": f"Todos los servidores del mapa '{target_world}' están llenos.",
        "REDIS_UNAVAILABLE": "No se pudo consultar Redis para elegir servidor.",
    }
    return {
        "TYPE": "CHANGE_WORLD_ERROR",
        "CODE": code,
        "WORLD": target_world,
        "MESSAGE": messages.get(code, "No se pudo cambiar de mapa."),
    }

# Contador de clientes conectados
async def publish_player_count():
    if registry is not None:
        await registry.publish_state(len(connected_players))

# Mensaje init (Datos del mundo para clientes recién conectados)
async def init(webs):
    message = {
        "TYPE": "INIT",
        "ID": get_player_id(webs),
        "X": player_position[webs][0],
        "Y": player_position[webs][1],
        "WORLD": WORLD_ID,
        "SERVER_ID": SERVER_ID,
    }
    await unicast(message, webs)

    for ws in list(connected_players): # Manda al resto de clientes los datos del cliente recién conectado
        if ws != webs:
            other_msg = {
                "TYPE": "PLAYER_RESET",
                "ID": get_player_id(ws),
                "X": player_position[ws][0],
                "Y": player_position[ws][1],
            }
            await unicast(other_msg, webs)

# Mensaje para jugadores que se han movido
async def handle_player_move(web, data):
    data_to_send = {
        "TYPE": "PLAYER_MOVED",
        "X": data["X"],
        "Y": data["Y"],
        "ID": get_player_id(web),
    }
    player_position[web] = (data["X"], data["Y"])
    await broadcast(data_to_send, web)

# Solicitud para cambiar de mundo por portal
async def handle_change_world(ws, data):
    target_world = data.get("WORLD")
    if not isinstance(target_world, str) or not target_world.strip():
        await unicast(build_change_world_error("INVALID_WORLD", ""), ws)
        return

    target_world = target_world.strip()
    if target_world == WORLD_ID:
        await unicast(build_change_world_error("ALREADY_IN_WORLD", target_world), ws)
        return

    if registry is None:
        await unicast(build_change_world_error("REDIS_UNAVAILABLE", target_world), ws)
        return

    best_server, error_code = await registry.select_best_server(target_world)
    if error_code or best_server is None:
        await unicast(build_change_world_error(error_code or "WORLD_NOT_FOUND", target_world), ws)
        return

    print(
        f"Cambiando jugador {get_player_id(ws)} de {SERVER_ID} ({WORLD_ID}) "
        f"a {best_server['server_id']} ({best_server['world']})"
    )
    await unicast(build_switch_message(best_server), ws)

# Mensaje en caso de que sea necesario reiniciar el mundo
async def player_reset(ws):
    message = {
        "TYPE": "PLAYER_RESET",
        "X": player_position[ws][0],
        "Y": player_position[ws][1],
        "ID": get_player_id(ws),
    }
    await broadcast(message, ws)

# Verificador de conexion con token manager
async def verify_connection(data, ws):
    if not isinstance(data, dict):
        return False

    token = data.get("TOKEN")
    if await verify_token(token):
        player_position[ws] = (0.0, 0.0)
        return True

    print("Token invalido")
    return False

# Verificador de token con token manager
async def verify_token(token):
    if os.getenv("SKIP_TOKEN_VALIDATION", "").strip().lower() in ("1", "true", "yes"):
        return True

    if not isinstance(token, str) or not token:
        return False

    url = os.getenv("TOKEN_MANAGER_URL", "ws://cimsi-token_token-manager:8765")

    try:
        async with websockets.connect(url) as cliente:
            message = {
                "ACTION": "validar_token",
                "TOKEN": token,
            }
            await cliente.send(json.dumps(message))
            respuesta = json.loads(await asyncio.wait_for(cliente.recv(), timeout=5.0))
    except (OSError, asyncio.TimeoutError, ConnectionClosed, json.JSONDecodeError) as e:
        print(f"No se pudo validar la sesión con Token Manager: {e}")
        return False

    return (
        respuesta.get("TYPE") == "token_valido"
        and respuesta.get("VALID") is True
    )

# Cierra la conexión con un cliente
async def disconnect(ws):
    removed = False
    if ws in connected_players:
        connected_players.remove(ws)
        removed = True
    player_position.pop(ws, None)

    if removed:
        message = {
            "TYPE": "DISCONNECT",
            "ID": get_player_id(ws),
        }
        await broadcast(message, ws)
        await publish_player_count()

# Envia el mensaje a un solo cliente
async def unicast(message, ws):
    try:
        await ws.send(json.dumps(message))
    except ConnectionClosed:
        pass

# Envia el mensaje a todos los clientes (pudiendo exceptuar uno)
async def broadcast(message, avoid_ws=None):
    payload = json.dumps(message)
    for ws in list(connected_players):
        if ws is avoid_ws:
            continue
        try:
            await ws.send(payload)
        except ConnectionClosed:
            continue


# Espera a que el cliente cierre la conexión tras avisarle de la redirección; si no lo hace en 1 segundo, la cierra el servidor
async def close_after_redirect(websocket, reason="Redirigiendo"):
    try:
        await asyncio.wait_for(websocket.wait_closed(), timeout=1.0)
    except asyncio.TimeoutError:
        await websocket.close(code=1000, reason=reason)


async def handler(websocket):
    print(f"¡Cliente conectado en {SERVER_ID} ({WORLD_ID})!")

    try:
        connection_info = await asyncio.wait_for(websocket.recv(), timeout=10.0)
        parsed_info = json.loads(connection_info)
    except (asyncio.TimeoutError, ConnectionClosed, json.JSONDecodeError):
        await websocket.close()
        return

    if not await verify_connection(parsed_info, websocket):
        await websocket.close(code=4001, reason="Token invalido")
        return

    # 1. Si esta sala está llena, redirigir a otra instancia libre del mismo mapa
    # (si no hay ninguna libre, se avisa al cliente con WORLD_FULL y se cierra la conexión)
    if len(connected_players) >= MAX_PLAYERS:
        if registry is not None:
            alt_server, _ = await registry.select_best_server(WORLD_ID, exclude_server_id=SERVER_ID)
            if alt_server is not None:
                print(
                    f"Sala {SERVER_ID} llena ({len(connected_players)}/{MAX_PLAYERS}), "
                    f"redirigiendo a {alt_server['server_id']}"
                )
                await unicast(build_switch_message(alt_server), websocket)
                await close_after_redirect(websocket, "Sala llena, redirigiendo")
                return
        await unicast(build_change_world_error("WORLD_FULL", WORLD_ID), websocket)
        await websocket.close(code=4002, reason="Servidor lleno")
        return

    # 2. Agrupar jugadores en la sala más llena que aún tenga hueco (evita dispersión por round-robin de Swarm)
    if registry is not None:
        best_server, _ = await registry.select_best_server(WORLD_ID)
        if best_server is not None and best_server.get("server_id") != SERVER_ID:
            best_players = int(best_server.get("players", 0))
            best_id = str(best_server.get("server_id", ""))
            my_players = len(connected_players)
            # Solo se redirige si la otra sala tiene más jugadores; en empate gana el server_id menor
            # para que dos salas iguales no se manden el jugador la una a la otra
            if best_players > my_players or (best_players == my_players and best_id < SERVER_ID):
                print(
                    f"Redirigiendo entrada en {SERVER_ID} ({my_players}/{MAX_PLAYERS}) "
                    f"hacia {best_id} ({best_players}/{best_server.get('max_players', MAX_PLAYERS)})"
                )
                await unicast(build_switch_message(best_server), websocket)
                await close_after_redirect(websocket, "Redirigiendo a sala mas llena")
                return

    # 3. El jugador se queda en esta sala: se añade a la lista y se actualiza el contador en Redis
    connected_players.append(websocket)
    await publish_player_count()

    try:
        await init(websocket)
        await player_reset(websocket)

        async for msg in websocket:
            try:
                data = json.loads(msg)
            except json.JSONDecodeError:
                continue
            if not isinstance(data, dict):
                continue

            match data.get("TYPE"):
                case "PLAYER_MOVE":
                    await handle_player_move(websocket, data)
                case "CHANGE_WORLD":
                    await handle_change_world(websocket, data)

    except ConnectionClosed:
        pass
    finally:
        await disconnect(websocket)


async def main():
    global ip, port, WORLD_ID, SERVER_ID, MAX_PLAYERS, INTERNAL_HOST, PUBLIC_URL, PUBLIC_PATH, registry

    (
        ip,
        port,
        WORLD_ID,
        SERVER_ID,
        MAX_PLAYERS,
        INTERNAL_HOST,
        PUBLIC_URL,
        PUBLIC_PATH,
    ) = configure()

    registry = RedisRegistry(
        server_id=SERVER_ID,
        world_id=WORLD_ID,
        max_players=MAX_PLAYERS,
        internal_host=INTERNAL_HOST,
        internal_port=port,
        public_url=PUBLIC_URL,
        public_path=PUBLIC_PATH,
        redis_host=os.getenv("REDIS_HOST", "cimsi-redis_redis"),
        redis_port=int(os.getenv("REDIS_PORT", "6379")),
        redis_password=read_redis_password(),
    )

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    await registry.start_heartbeat(lambda: len(connected_players))
    print(
        f"Servidor '{SERVER_ID}' (mapa='{WORLD_ID}') escuchando en ws://{ip}:{port} "
        f"| ruta='{PUBLIC_PATH}' | url_publica='{PUBLIC_URL or '(via NGINX)'}'"
    )

    try:
        async with websockets.serve(handler, ip, port):
            await stop_event.wait()
    finally:
        await registry.unregister()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
