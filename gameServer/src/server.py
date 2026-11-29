import asyncio
import websockets
import json
import os
from websockets.exceptions import ConnectionClosed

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
    #TO-DO: conectar al servidor de verificacion de tokens
    pass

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
    connected_players.append(websocket)

    try:
        await init(websocket)
        await player_reset(websocket)

        async for msg in websocket:
            data = json.loads(msg)

            match data["TYPE"]:
                case "CONNECTION_INFO":
                    await verify_connection()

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

