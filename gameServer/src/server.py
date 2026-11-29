import asyncio
import websockets
import json
import os
from websockets.exceptions import ConnectionClosed, WebSocketException

# Parametros provisionales que se cambiarán cuando se despligue en la máquina
ip = os.getenv("GAME_HOST", "127.0.0.1")
port = 8081

# Lista que guarda todas las conexiones (websockets) de los usuarios conectados
connected_players = []

player_position = {}

# Protocolo de inicio para que los usuarios que se conectan reciban la información sobre el servidor
async def init(webs):
    message = {}
    message["TYPE"] = "INIT"
    message["ID"] = webs.id.int
    message["X"] = player_position[webs][0] #nos manda nuestra posicon de inicio
    message["Y"] = player_position[webs][1]

    await unicast(message, webs)


    for ws in connected_players:
        if ws != webs:
            message.clear()
            message["TYPE"] = "PLAYER_RESET"
            message["ID"] = ws.id.int
            message["X"] = player_position[ws][0] #posicion de los otros jugadores ya conectados
            message["Y"] = player_position[ws][1]
            await unicast(message, webs)


async def handle_player_move(web, data):
    data_to_send = {}
    data_to_send["TYPE"] = "PLAYER_MOVED"
    data_to_send["X"] = data["X"]
    data_to_send["Y"] = data["Y"]
    data_to_send["ID"] = web.id.int

    player_position[web] = (data["X"],data["Y"]) # almacena informacion redis

    await broadcast(data_to_send,web)


# Protocolo para que el resto de usuarios (ya conectados) sepan cuando otro se conecta al servidor
async def player_reset(ws):
    message = {}
    message["TYPE"] = "PLAYER_RESET"
    message["X"] = player_position[ws][0]
    message["Y"] = player_position[ws][0]
    message["ID"] = ws.id.int

    await broadcast(message,ws)

async def verify_connection(data, ws):
    if not isinstance(data, dict) or data.get("TYPE") != "CONNECTION_INFO":
        return False
    if not await verify_token(data.get("TOKEN")):
        return False

    connected_players.append(ws)
    player_position[ws] = (0.0, 0.0)
    await init(ws)
    await player_reset(ws)
    return True


async def verify_token(token):
    if not isinstance(token, str) or not token:
        return False

    url = os.getenv("TOKEN_MANAGER_URL", "ws://token-manager:8765")
    try:
        async with websockets.connect(url, open_timeout=5, close_timeout=2) as cliente:
            await cliente.send(json.dumps({"ACTION": "validar_token", "TOKEN": token}))
            respuesta = json.loads(await asyncio.wait_for(cliente.recv(), timeout=5))
    except (OSError, TimeoutError, ValueError, WebSocketException):
        print("No se pudo validar la sesión con Token Manager")
        return False

    return (
        isinstance(respuesta, dict)
        and respuesta.get("TYPE") == "token_valido"
        and respuesta.get("VALID") is True
    )


# Protocolo para cuando se desconecta un usuario
async def disconnect(ws):
    connected_players.remove(ws)
    player_position.pop(ws, None)
    message = {}
    message["TYPE"] = "DISCONNECT"
    message["ID"] = ws.id.int
    await broadcast(message, ws)

# Manda un mensaje a un solo usuario
async def unicast(message,ws):
    await ws.send(json.dumps(message))

# Manda mensaje a todos los usuarios (pudiendose exceptuar uno de forma opcional)
async def broadcast(message, avoid_ws=None):
    for ws in connected_players.copy():
        if ws is avoid_ws:
            continue
        try:
            await ws.send(json.dumps(message))
        except ConnectionClosed:
            continue  # Envia el json al cliente

# Función que realiza todos los protocolos necesarios al conectarse un usuario
async def handler(websocket):
    try:
        primer_mensaje = await asyncio.wait_for(websocket.recv(), timeout=10)
        if not await verify_connection(json.loads(primer_mensaje), websocket):
            await websocket.close(code=1008, reason="Sesion no valida")
            return

        async for mensaje in websocket:
            datos = json.loads(mensaje)
            if isinstance(datos, dict) and datos.get("TYPE") == "PLAYER_MOVE":
                await handle_player_move(websocket, datos)
    except ConnectionClosed:
        pass
    except TimeoutError:
        await websocket.close(code=1008, reason="Sesion no recibida")
    except (ValueError, KeyError, TypeError):
        await websocket.close(code=1007, reason="Mensaje no valido")
    finally:
        if websocket in connected_players:
            await disconnect(websocket)


async def main():
    print("Servidor escuchando")
    async with websockets.serve(handler, ip, port): # Abre la conexión con el cliente
        await asyncio.Future()

if __name__ == "__main__":
    asyncio.run(main())

