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
            port = int(input("Introduce el puerto del servidor [8081]: ").strip()) == 0 or 8081  # Se pide un puerto o se deja por defecto en 8081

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
    message["Y"] = player_position[ws][0]
    message["ID"] = ws.id.int

    await broadcast(message,ws)

async def verify_connection(data,ws):
        
    #comprobación token (por implementar)

    if (await verify_token(data["TOKEN"])):

        # Se guarda la conexión entrante si el token es correcto
        connected_players.append(ws)
        player_position[ws] = (0.0,0.0) # posicion de inicio (cambiar con redis)
        #envia toda al información a los 
        await init(ws)
        await player_reset(ws)
    else:
        print("Token invalido") # TO-DO: Protocolo conexion invalida


async def verify_token(token):
        url = os.getenv("TOKEN_MANAGER_URL", "ws://192.168.1.12:XXXX") # TODO no sabemos

        try:
            async with websockets.connect(url) as cliente: # Creamos la conexion con el tokenManager y le enviamos el token a validar
                    message = {}
                    message["ACTION"] = "PLAYER_RESET" 
                    message["TOKEN"] = token 

                    await cliente.send(json.dumps(message)) 

                    respuesta = json.loads(await asyncio.wait_for(cliente.recv())) # Pasa JSON a python DICT

        except (OSError):
            print("No se pudo validar la sesión con Token Manager")
            return False

        return (
            respuesta.get("TYPE") == "token_valido"
            and respuesta.get("VALID")
        )

# Protocolo para cuando se desconecta un usuario
async def disconnect(ws):
    connected_players.remove(ws)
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

    connection_info = await asyncio.wait_for(websocket.recv()) #esperamos el primer mensaje del cliente
    if not await verify_connection(json.loads(connection_info), websocket):
        await websocket.close() # cerramos conexion si no se verifica
        return
    # si verdadero, iniciamos la conexión al servidor

    connected_players.append(websocket)

    try:
        await init(websocket)
        await player_reset(websocket)

        async for msg in websocket:
            data = json.loads(msg) # Pasa JSON a python DICT

            match data["TYPE"]:
                case "PLAYER_MOVE":
                   await handle_player_move(websocket, data) 

    except websockets.ConnectionClosed:
            print(msg)

            await disconnect(websocket)
        
async def main():
    print("Servidor escuchando")
    async with websockets.serve(handler, ip, port): # Abre la conexión con el cliente
        await asyncio.Future()

if __name__ == "__main__":
    asyncio.run(main())
