import argparse
import asyncio
from collections import Counter
from dataclasses import dataclass, field
import json
import math
import time

import websockets
from websockets.exceptions import ConnectionClosed


# Aquí guardamos las cositas de cada bot para que no se nos olviden
@dataclass
class BotData:
    username: str
    login_ms: float = 0.0
    world_id: str = ""
    server_id: str = ""
    moves_sent: int = 0
    moves_received: int = 0
    peers_seen: int = 0
    errors: list[str] = field(default_factory=list)


# Esta función junta la url con la barra para que quede bonita
def build_url(base_url, path="/"):
    if path.startswith(("ws://", "wss://")):
        return path
    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


# Manda un mensaje al servidor en formato json (que es como texto con llaves)
async def unicast(message, webs):
    try:
        await webs.send(json.dumps(message))
    except ConnectionClosed:
        # Si se ha cerrado pues nada, no hacemos nada
        pass


# Espera a que el servidor nos diga algo y lo convierte en diccionario
async def recv_json(webs, timeout=15.0):
    try:
        raw = await asyncio.wait_for(webs.recv(), timeout=timeout)
    except ConnectionClosed:
        return None
    if isinstance(raw, bytes):
        # Si viene en bytes lo pasamos a letras normales
        raw = raw.decode("utf-8")
    return json.loads(raw)


# Pide el token para poder entrar. Si no existe el usuario lo creamos sobre la marcha
async def get_token(base_url, username, password, sem, timeout):
    token_url = build_url(base_url, "/tokens")
    async with sem:
        t0 = time.perf_counter()

        # Primero probamos a iniciar sesión normal
        try:
            async with websockets.connect(token_url, open_timeout=timeout, close_timeout=5) as webs:
                await unicast({"ACTION": "iniciar_sesion", "NAME": username, "PASSWORD": password}, webs)
                resp = await recv_json(webs, timeout=timeout)
        except Exception as exc:
            return None, (time.perf_counter() - t0) * 1000, f"Error conectando a /tokens: {exc}"

        if resp and resp.get("TYPE") in ("sesion_valida", "token_renovado") and resp.get("TOKEN"):
            return str(resp["TOKEN"]), (time.perf_counter() - t0) * 1000, None

        # Si no nos deja entrar seguramente es porque no está registrado, así que lo registramos
        try:
            async with websockets.connect(token_url, open_timeout=timeout, close_timeout=5) as webs:
                await unicast(
                    {
                        "ACTION": "registro",
                        "NAME": username,
                        "PASSWORD": password,
                        "EMAIL": f"{username}@loadtest.cimsi.local",
                    },
                    webs,
                )
                reg_resp = await recv_json(webs, timeout=timeout)
        except Exception as exc:
            return None, (time.perf_counter() - t0) * 1000, f"Error en registro: {exc}"

        elapsed_ms = (time.perf_counter() - t0) * 1000
        if reg_resp and reg_resp.get("TYPE") == "registro" and reg_resp.get("TOKEN"):
            return str(reg_resp["TOKEN"]), elapsed_ms, None

        return None, elapsed_ms, f"Auth fallida: {reg_resp or resp}"


# Entra al juego y si nos mandan a otra sala pues vamos para allá (máximo 5 veces por si acaso)
async def open_game_connection(base_url, token, timeout):
    path = "/"
    for _ in range(5):
        webs = await websockets.connect(build_url(base_url, path), open_timeout=timeout, close_timeout=5)
        await unicast({"TYPE": "CONNECTION_INFO", "TOKEN": token}, webs)
        init_msg = await recv_json(webs, timeout=timeout)

        if not init_msg:
            await webs.close()
            raise ConnectionError("El servidor cerró sin responder")

        # Ups, esta sala está llena o nos redirige, probamos en la que nos dicen
        if init_msg.get("TYPE") == "SWITCH_SERVER":
            path = init_msg.get("SERVER_URL") or init_msg.get("SERVER_PATH") or "/"
            await webs.close()
            continue

        # Ya estamos dentro
        if init_msg.get("TYPE") == "INIT":
            return webs, init_msg

        await webs.close()
        raise RuntimeError(f"Respuesta inesperada en INIT: {init_msg}")

    raise RuntimeError("Demasiadas redirecciones al conectar")


# Esta función es lo que hace cada bot desde que nace hasta que se desconecta
async def run_bot(idx, args, sem):
    username = f"{args.prefix}{idx:02d}"
    bot_data = BotData(username=username)

    # Esperamos un poco para no entrar todos de golpe y atascarnos en la puerta
    if args.stagger > 0:
        await asyncio.sleep(idx * args.stagger)

    token, login_ms, err = await get_token(args.url, username, args.password, sem, args.timeout)
    bot_data.login_ms = login_ms
    if err or not token:
        bot_data.errors.append(err or "Token invalido")
        return bot_data

    reader_task = None

    # Esto se queda escuchando en segundo plano todo lo que pasa en el mapa
    async def listen(webs):
        while True:
            try:
                data = await recv_json(webs, timeout=1.0)
            except asyncio.TimeoutError:
                continue
            except Exception:
                break
            if not data:
                break

            match data.get("TYPE"):
                case "PLAYER_RESET":
                    # Hemos visto a otro jugador por ahí
                    bot_data.peers_seen += 1
                case "PLAYER_MOVED":
                    # Alguien se ha movido
                    bot_data.moves_received += 1

    try:
        webs, init_msg = await open_game_connection(args.url, token, args.timeout)
        async with webs:
            bot_data.world_id = str(init_msg.get("WORLD", ""))
            bot_data.server_id = str(init_msg.get("SERVER_ID", ""))

            reader_task = asyncio.create_task(listen(webs))
            # Matemáticas para dar vueltas en círculo como un perro persiguiéndose la cola
            angle = idx * 0.7
            radius = 25.0 + (idx % 5) * 10.0
            t_start = time.perf_counter()

            # Mientras no se acabe el tiempo seguimos dando vueltas o quietos
            while (time.perf_counter() - t_start) < args.duration:
                if args.move:
                    angle += 0.25
                    x = round(math.cos(angle) * radius, 2)
                    y = round(math.sin(angle) * radius, 2)
                    await unicast({"TYPE": "PLAYER_MOVE", "X": x, "Y": y}, webs)
                    bot_data.moves_sent += 1
                    await asyncio.sleep(0.1)
                else:
                    # No hacemos nada, solo miramos el paisaje
                    await asyncio.sleep(0.25)

    except Exception as exc:
        bot_data.errors.append(str(exc))
    finally:
        # Apagamos la tarea de escuchar para que no se quede pillada
        if reader_task is not None:
            reader_task.cancel()
            try:
                await reader_task
            except asyncio.CancelledError:
                pass

    return bot_data


# Saca por pantalla los numeritos del final para ver si ha explotado algo
def print_summary(results, args):
    ok_bots = [r for r in results if not r.errors]
    err_bots = [r for r in results if r.errors]
    avg_login = sum(r.login_ms for r in results) / max(len(results), 1)
    rooms = Counter(f"{r.world_id} -> {r.server_id}" for r in results if r.server_id)

    print("\n" + "=" * 60)
    print(f"RESUMEN ({len(results)} bots -> {args.url})")
    print("=" * 60)
    print(f"Exitosos: {len(ok_bots)}/{len(results)} | Errores: {len(err_bots)}")
    print(f"Login medio: {avg_login:.0f} ms")
    print(f"Movimientos env/rec: {sum(r.moves_sent for r in results)} / {sum(r.moves_received for r in results)}")

    if rooms:
        print("\nDistribución por sala:")
        for room, count in sorted(rooms.items()):
            print(f"  - {room}: {count}")

    if err_bots:
        print("\nDetalle de errores:")
        for r in err_bots[:10]:
            print(f"  - {r.username}: {'; '.join(r.errors)}")
        if len(err_bots) > 10:
            print(f"  ... y {len(err_bots) - 10} más")
    print("=" * 60)


# Función principal que arranca todo el tinglado
async def main():
    parser = argparse.ArgumentParser(description="Cliente de prueba para el servidor del juego.")
    parser.add_argument("--url", default="ws://100.103.158.48", help="URL base del servidor")
    parser.add_argument("--bots", type=int, default=5, help="Número de bots")
    parser.add_argument("--duration", type=float, default=15.0, help="Duración en segundos")
    parser.add_argument("--move", action="store_true", help="Mueve los bots en círculo")
    parser.add_argument("--stagger", type=float, default=0.15, help="Retardo entre bots (s)")
    parser.add_argument("--login-concurrency", type=int, default=4, help="Logins simultáneos máximos")
    parser.add_argument("--timeout", type=float, default=20.0, help="Timeout por operación (s)")
    parser.add_argument("--prefix", default="bot_cimsi_", help="Prefijo de usuario")
    parser.add_argument("--password", default="cimsi2627", help="Contraseña")
    args = parser.parse_args()

    # El semáforo sirve para que no hagan login demasiados a la vez
    sem = asyncio.Semaphore(max(1, args.login_concurrency))
    tasks = [asyncio.create_task(run_bot(i + 1, args, sem)) for i in range(args.bots)]
    results = await asyncio.gather(*tasks)
    print_summary(results, args)
    return 0 if not any(r.errors for r in results) else 1


# Por aquí empieza el programa cuando le damos al play
if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        # Si pulsamos Ctrl+C salimos sin que salga un error feo
        pass