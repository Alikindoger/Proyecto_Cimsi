import asyncio
import websockets
import json
import os
import argparse
from websockets.exceptions import ConnectionClosed

# Parametros provisionales que se cambiarán cuando se despligue en la máquina
ip = os.getenv("GAME_HOST", "127.0.0.1")
port = 8081

# Lista que guarda todas las conexiones (websockets) de los usuarios conectados
connected_players = []

player_position = {}

def configure(): # Extrae los parametros del comando de inicio del servidor
    
    parser = argparse.ArgumentParser(description="Servidor WebSocket para un mundo de juego.")
    parser.add_argument("--host", type=str, help="Dirección IP del servidor")
    parser.add_argument("--port", type=int, help="Puerto del servidor")
    parser.add_argument("--world", type=str, help="Identificador o nombre del mundo")
    
    args = parser.parse_args()


    host = args.host or os.getenv("GAME_HOST") # O leemos el argumento dado o si es nulo lo obtenemos del SO.
    if not host:
        host = input("Introduce la IP del servidor [127.0.0.1]: ").strip() or "127.0.0.1" # Se pide una IP o se deja por defecto en local

    port = args.port
    if not port:
        env_port = os.getenv("GAME_PORT")
        if env_port:
            port = int(env_port)
        else:
            raw_port = input("Introduce el puerto del servidor [8081]: ").strip()
            port = int(raw_port) if raw_port else 8081  # Se pide un puerto o se deja por defecto en 8081

    world_id = args.world or os.getenv("GAME_WORLD") # O leemos el argumento dado o si es nulo lo obtenemos del SO.
    if not world_id:
        world_id = input("Introduce el nombre/ID del mundo [mundo_1]: ").strip() or "mundo_1" # Se pide un nombre de mundo o se deja en un mundo por defecto.

    return host, port, world_id # Devolvemos las variables


ip, port, WORLD_ID = configure()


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
    message["Y"] = player_position[ws][1]
    message["ID"] = ws.id.int

    await broadcast(message,ws)

async def verify_connection(data,ws):
    if not isinstance(data, dict):
        return False

    token = data.get("TOKEN")
    if await verify_token(token):
        player_position[ws] = (0.0,0.0) # posicion de inicio (cambiar con redis)
        return True
    else:
        print("Token invalido") # TO-DO: Protocolo conexion invalida
        return False


async def verify_token(token):
    if not isinstance(token, str) or not token:
        return False

    url = os.getenv("TOKEN_MANAGER_URL", "ws://cimsi-token_token-manager:8765")

    try:
        async with websockets.connect(url) as cliente: # Creamos la conexion con el tokenManager y le enviamos el token a validar
            message = {
                "ACTION": "validar_token",
                "TOKEN": token
            }

            await cliente.send(json.dumps(message))

            respuesta = json.loads(await asyncio.wait_for(cliente.recv(), timeout=5.0)) # Pasa JSON a python DICT

    except (OSError, asyncio.TimeoutError, ConnectionClosed, json.JSONDecodeError) as e:
        print(f"No se pudo validar la sesión con Token Manager: {e}")
        return False

    return (
        respuesta.get("TYPE") == "token_valido"
        and respuesta.get("VALID") is True
    )

# Protocolo para cuando se desconecta un usuario
async def disconnect(ws):
    if ws in connected_players:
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

    print("¡Cliente conectado!")

    try:
        connection_info = await asyncio.wait_for(websocket.recv(), timeout=10.0) # esperamos el primer mensaje del cliente
        parsed_info = json.loads(connection_info)
    except (asyncio.TimeoutError, ConnectionClosed, json.JSONDecodeError):
        await websocket.close()
        return

    if not await verify_connection(parsed_info, websocket):
        await websocket.close() # cerramos conexion si no se verifica
        return
    # si verdadero, iniciamos la conexión al servidor

    connected_players.append(websocket)

    try:
        await init(websocket)
        await player_reset(websocket)

        async for msg in websocket:
            data = json.loads(msg) # Pasa JSON a python DICT

            match data.get("TYPE"):
                case "PLAYER_MOVE":
                    await handle_player_move(websocket, data)

    except ConnectionClosed:
        pass
    finally:
        await disconnect(websocket)
        
async def main():
    print("Servidor escuchando")
    async with websockets.serve(handler, ip, port): # Abre la conexión con el cliente
        await asyncio.Future()

if __name__ == "__main__":
    asyncio.run(main())
