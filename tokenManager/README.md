Autor: David Rodríguez López

MEMORIA TRABAJO CIMSI

---------------------------------------------------------------------------------INTRODUCCIÓN---------------------------------------------------------------------------------------------------
Propósito del microservicio tokenManager: Este microservicio se encarga de el inicio, cierre y manejo de sesiones en el videojuego. 
Para cumplir este propósito, el módulo se encarga de mantener una comunicación constante con la base de datos persistente PosgreSQL, con la base de datos volátil
Redis, con el cliente de juegos de Godot y con el servidor de juegos de Godot. Para ello se incluyen varias funciones asíncronas y protocolos que se explicarán con más detalle en lo que
sigue de documento. En adición, este servicio es stateless, es decir, no almacena ningún estado en local ni en memoria (en la misma máquina donde se aloja), pero sí manda datos a guardar
a las bases de datos utilizadas en la infraestructura del servicio.

1) Funciones: A continuación, se procede a presentar las funciones utilizadas para el correcto funcionamiento del servicio:
  - guardar_token_redis: Esta función se encarga de mandar una petición a Redis para que almacene en su base de datos tanto el usuario con el token que posee como el token con el usuario
    el cual es dueño de ese token. Puede parecer redundante, pero es necesario para obtener el nombre de usuario dado un token (para saber si este usuario contiene un token) como obtener el
    token de sesión dado un usuario (para que si ese usuario tiene un token, dárselo al cliente para que lo use más adelante).

  - refresh_token_ttl: Esta función se encarga de actualizar la fecha de caducidad de un token, esto es, que retrasa la fecha de caducidad en ambos registros de redis dado un usuario, un token
    y un tiempo de expiración. El tiempo de expiración puede variar entre 15 minutos, un día y 3 meses, dependiendo de la acción que se cometa se enviará un tiempo de expiración u otro.

  - validate_user_token: Esta función se encarga de comprobar si un token es válido, esto es, que exista en la base de datos de Redis. Esta función devuelve el nombre de usuario asociado
    a ese token (token válido) o None si no encontró nada (token caducado, inventado, inexistente o formato inválido).

  - generate_new_token: Esta función se encarga de generar un token nuevo. Para tal generación, primero se inserta la cadena "token_" seguido del nombre de usuario (para facilitar la búsqueda
   en la base de datos), el caracter '_' y una cadena de texto aleatoria y segura de unos 43 caracteres la cual está codificada en base 64 con 32 bytes de entropía, o lo que es lo mismo, 256
   bits.

  - cerrar_tras_respuesta: Esta función se encarga de cerrar la conexión. Primero, intenta el cierre de conexión de manera no forzosa con 
    "await asyncio.wait_for(websocket.wait_closed(), timeout=1)", ese timeout de 1 segundo es el tiempo que se espera a que el cliente cierre la conexión. Si tras pasar ese segundo, el 
    cliente no ha cerrado conexión, se lanzará la excepción "TimeoutError", la cual forzará un cierre de conexión.

  - manage_connections: Esta función se encarga de todo el manejo de conexiones mediante una serie de protocolos los cuales se explicarán con detalle más adelante. 
    Sin entrar en la explicación de estos protocolos de manera detallada, la función espera a recibir primero el mensaje a evaluar mediante un await, luego carga dicho mensaje y si este
    es válido, cargará en una variable la acción que se pretende tratar (permitiendo así seleccionar el protocolo correcto para el manejo de tal acción). Si no es correcto, se cortará la 
    conexión.

  - main: Esta función se encarga de crear una variable global la cual es un pool de conexiones a PostgreSQL ( un número de conexiones abiertas entre 2 y 10 en este caso, para evitar el protocolo
    handshake TCP cada vez que se abre una conexión, si el número de conexiones supera el máximo permitido (10), las siguientes entrarán en cola para ser atendidas), con usuario, contraseña
    base de datos, puerto y host los cuales tienen que estar previamente configurados en las variables de entorno.
    
2) Protocolos: En esta sección, se procede a explicar detalladamente los distintos protocolos utilizados para el manejo de conexiones en este servicio:
   - registro: Este protocolo se encarga de registrar un usuario nuevo en PostgreSQL. Para ello sigue los siguientes pasos:
     1. En primer lugar, se recoge el nombre de usuario introducido, su contraseña y un correo electrónico de manera opcional, para luego comprobar si este nombre existe
     en la base de datos persistente de PostgreSQL. Si ya existe el nombre o el correo electrónico en la base de datos, si el correo electrónico es una cadena de espacios o caracteres
     no visibles, no ha mandado contraseña, no es válida esa contraseña, no ha mandado nombre de usuario o no es válido ese nombre, se mandará un mensaje de error y cerrará la conexión.

     2. 

4) Seguridad: 

5) Configuración

6) Posibles mejoras

7) Conclusión
