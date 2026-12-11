# DOCUMENTACIÓN TOKEN MANAGER

**Autor:** David Rodríguez López

---

## INTRODUCCIÓN

**Propósito del microservicio `tokenManager`:** Este microservicio se encarga del inicio, cierre y manejo de sesiones en el videojuego.

Para cumplir este propósito, el módulo se encarga de mantener una comunicación constante con la base de datos persistente PostgreSQL, con la base de datos volátil Redis, con el cliente de juegos de Godot y con el servidor de juegos de Godot. Para ello se incluyen varias funciones asíncronas y protocolos que se explicarán con más detalle en lo que sigue de documento. En adición, este servicio es *stateless*, es decir, no almacena ningún estado en local ni en memoria (en la misma máquina donde se aloja), pero sí manda datos a guardar a las bases de datos utilizadas en la infraestructura del servicio.

---

## 1) Funciones

A continuación, se procede a presentar las funciones utilizadas para el correcto funcionamiento del servicio:

- **`guardar_token_redis`:** Esta función se encarga de mandar una petición a Redis para que almacene en su base de datos tanto el usuario con el token que posee como el token con el usuario el cual es dueño de ese token. Puede parecer redundante, pero es necesario para obtener el nombre de usuario dado un token (para saber si este usuario contiene un token) como obtener el token de sesión dado un usuario (para que si ese usuario tiene un token, dárselo al cliente para que lo use más adelante).

- **`refresh_token_ttl`:** Esta función se encarga de actualizar la fecha de caducidad de un token, esto es, que retrasa la fecha de caducidad en ambos registros de redis dado un usuario, un token y un tiempo de expiración. El tiempo de expiración puede variar entre 15 minutos, un día y 3 meses, dependiendo de la acción que se cometa se enviará un tiempo de expiración u otro.

- **`validate_user_token`:** Esta función se encarga de comprobar si un token es válido, esto es, que exista en la base de datos de Redis. Esta función devuelve el nombre de usuario asociado a ese token (token válido) o `None` si no encontró nada (token caducado, inventado, inexistente o formato inválido).

- **`generate_new_token`:** Esta función se encarga de generar un token nuevo. Para tal generación, primero se inserta la cadena `"token_"` seguido del nombre de usuario (para facilitar la búsqueda en la base de datos), el caracter `'_'` y una cadena de texto aleatoria y segura de unos 43 caracteres la cual está codificada en base 64 con 32 bytes de entropía, o lo que es lo mismo, 256 bits.

- **`cerrar_tras_respuesta`:** Esta función se encarga de cerrar la conexión. Primero, intenta el cierre de conexión de manera no forzosa con `"await asyncio.wait_for(websocket.wait_closed(), timeout=1)"`, ese timeout de 1 segundo es el tiempo que se espera a que el cliente cierre la conexión. Si tras pasar ese segundo, el cliente no ha cerrado conexión, se lanzará la excepción `"TimeoutError"`, la cual forzará un cierre de conexión.

- **`manage_connections`:** Esta función se encarga de todo el manejo de conexiones mediante una serie de protocolos los cuales se explicarán con detalle más adelante. Sin entrar en la explicación de estos protocolos de manera detallada, la función espera a recibir primero el mensaje a evaluar mediante un `await`, luego carga dicho mensaje y si este es válido, cargará en una variable la acción que se pretende tratar (permitiendo así seleccionar el protocolo correcto para el manejo de tal acción). Si no es correcto, se cortará la conexión.

- **`main`:** Esta función se encarga de crear una variable global la cual es un pool de conexiones a PostgreSQL (un número de conexiones abiertas entre 2 y 10 en este caso, para evitar el protocolo handshake TCP cada vez que se abre una conexión, si el número de conexiones supera el máximo permitido (10), las siguientes entrarán en cola para ser atendidas), con usuario, contraseña base de datos, puerto y host los cuales tienen que estar previamente configurados en las variables de entorno.

---

## 2) Protocolos

En esta sección, se procede a explicar detalladamente los distintos protocolos utilizados para el manejo de conexiones en este servicio:

### `registro`
Este protocolo se encarga de registrar un usuario nuevo en PostgreSQL. Para ello sigue los siguientes pasos:
- **Paso 1:** En primer lugar, se recoge el nombre de usuario introducido, su contraseña y un correo electrónico de manera opcional, para luego comprobar si este nombre existe en la base de datos persistente de PostgreSQL. Si ya existe el nombre o el correo electrónico en la base de datos, si no se ha mandado contraseña, no es válida esa contraseña, no se ha mandado nombre de usuario o no es válido ese nombre, se mandará un mensaje de error y cerrará la conexión.
- **Paso 2:** Una vez se compruebe que no existe el nombre de usuario en la base de datos persistente, se genera un token nuevo de sesión y se guarda en Redis con una duración de 15 minutos.
- **Paso 3:** Una vez generado el token, le enviamos al cliente su token y otros datos.

### `iniciar_sesion`
Este protocolo se encarga del manejo de inicio de sesión del juego. Para ello se sigue el siguiente flujo de datos:

El protocolo primero recibe los datos del cliente y según lo que se haya recibido, hay 2 casos de inicio de sesión:

#### CASO A: INICIO DE SESIÓN CON TOKEN
En el caso de que se haya recibido únicamente un token de sesión se debe seguir el siguiente esquema:
- **Paso 1:** Comprobamos si Redis contiene el token que nos ha llegado desde el cliente.
  - **Paso 2A:** Si sí existe, actualizamos el contador de caducidad del token en Redis y mandamos de vuelta un mensaje de inicio de sesión correcto, el token facilitado y el nombre de usuario del token.
  - **Paso 2B:** Si no existe, mandamos un mensaje de error indicando que el token ha caducado.

#### CASO B: INICIO DE SESIÓN SIN TOKEN
En el otro caso de que se reciba el nombre de usuario y su contraseña, debemos realizar lo siguiente:
- **Paso 1:** Buscamos en la base de datos persistente si el nombre de usuario existe, si no existe o la contraseña es incorrecta enviamos un mensaje de error indicando que las credenciales son incorrectas.
- **Paso 2:** Si sí existe, actualizamos en la base de datos persistente la última fecha de inicio de sesión (para facilitar manejo de posibles errores).
- **Paso 3:** Revisamos si el usuario tenía un token válido en Redis.
  - **Paso 4A:** Si sí tenía uno, actualizamos su fecha de caducidad a 1 día y lo devolvemos en un mensaje de inicio de sesión satisfactorio junto con el nombre de usuario.
  - **Paso 4B:** Si no tenía un token, generamos uno nuevo, lo guardamos en Redis con una caducidad de 1 día y lo devolvemos en un mensaje de inicio de sesión satisfactorio junto con el nombre de usuario.

> En el caso que no se reciba token, nombre de usuario o contraseña o estos no sean válidos, se mandará un mensaje de error indicando que los datos de inicio de sesión son incorrectos.

### `validar_token`
Este protocolo se encarga de revisar si un token es válido. Este protocolo está pensado para que el servidor de juegos pueda revisar siempre que quiera la veracidad del token que le da un usuario, para realizar tal acción correctamente se hace lo siguiente:
- **Paso 1:** Primero, recibe el token que le da el servidor de juegos para luego revisar en Redis si existe un jugador con ese token.
  - **Paso 2A:** Si no existe un jugador, enviará un mensaje de error que indicará que el token es erróneo o caducó.
  - **Paso 2B:** Si existe un jugador, mandará de vuelta que tal token es válido y el nombre de usuario del token (para que el servidor de juegos pueda verificar que se trata del mismo jugador).

### `jugar`
Este protocolo se encarga de permitir el acceso al juego en sí. Realiza lo siguiente:
- **Paso 1:** Recibe el token de sesión y comprobamos si es válido.
  - **Paso 2A:** Si el token es válido, actualizamos su tiempo de caducidad a 3 meses, y enviamos de vuelta un mensaje de que todo salió bien.
  - **Paso 2B:** Si el token es inválido o caducado, envía de vuelta un mensaje de error.

### `cerrar_sesion`
Este protocolo se encarga del manejo de cierre de sesión. Realiza las siguientes acciones:
- **Paso 1:** Recibimos el token para comprobar si es válido.
  - **Paso 2A:** Si el token es válido, actualizamos su tiempo de caducidad a un día y enviamos un mensaje de éxito.
  - **Paso 2B:** Si el token no es válido, no se hace nada.

> Si se intenta realizar alguna acción distinta a las mencionadas en este apartado, se mandará un mensaje de acción no reconocida.

---

## 3) Seguridad

En esta sección, se procederá a explicar las medidas de seguridad en este servicio.

En este servicio se utiliza como medidas de seguridad, guardar la contraseña encriptada con `bcrypt` y no en claro, esto es una buena idea debido a que si algún atacante consigue irrumpir en la base de datos y robar las contraseñas, no podrá saber inmediatamente cuáles son, tendrá que gastar tiempo y recursos en ir probando contraseñas mediante fuerza bruta o buscar alguna colisión en la función hash para conseguir el mismo hash con otro texto distinto (no utilizamos un algoritmo vulnerable como MD5, haciendo que sea muy difícil encontrar una colisión).

---

## 4) Configuración

En este apartado, se facilitará la configuración del servicio.

### 4.1) Variables de entorno

| Variable de entorno | Valor por defecto | Valor en producción | Descripción |
| :--- | :--- | :--- | :--- |
| `REDIS_HOST` | `"redis"` | `192.168.1.18` | IP o nombre de host de Redis |
| `REDIS_PORT` | `6379` | `6379` | Puerto TCP de Redis |
| `REDIS_PASSWORD` | `None` | `???` | Contraseña de Redis |
| `POSTGRES_HOST` | `"postgres"` | `192.168.1.18` | IP o nombre de host de PostgreSQL |
| `POSTGRES_PORT` | `5432` | `5432` | Puerto TCP de PostgreSQL |
| `POSTGRES_DB` | `"cimsi_game"` | `cimsi_game` | Nombre de la base de datos del proyecto |
| `POSTGRES_USER` | `"cimsi_user"` | `cimsi_user` | Usuario con permisos sobre la base de datos |
| `POSTGRES_PASSWORD` | `None` | `???` | Contraseña de PostgreSQL |

### 4.2) Parámetros de sesión

Tiempos de expiración de Redis (TTL) en segundos:

```python
TOKEN_INACTIVO = 900 
TOKEN_ACTIVO   = 86400
TOKEN_JUGANDO  = 7776000
```

### 4.3) Contenerización

En el `Dockerfile`, utilizamos la imagen base `python:3.11-slim` para reducir lo máximo posible el tamaño del contenedor. Para evitar generar archivos `.pyc` utilizamos `PYTHONDONTWRITEBYTECODE=1` y para forzar la salida de logs por consola utilizamos `PYTHONUNBUFFERED=1`.

Las dependencias se encuentran en `requirements.txt`, las cuales son: `websockets`, `asyncpg`, `redis` y `bcrypt`.

### 4.4) Despliegue

Se implementa una política de reinicio en Docker para levantar el contenedor de manera automática ante algún fallo o reinicio. Por otro lado, para monitorizar el servicio, se realiza un despliegue en paralelo del contenedor `"prom/node-exporter"` con `--net="host"` en el puerto `9100`, permitiendo así la exposición de métricas de hardware de la VM a Prometheus.

**EJEMPLO DE EJECUCIÓN:**

```bash
docker run -d \
  --name token-manager \
  --restart always \
  -p 8765:8765 \
  -e REDIS_HOST=192.168.1.18 \
  -e REDIS_PASSWORD=<CONTRASEÑA_REDIS> \
  -e POSTGRES_HOST=192.168.1.18 \
  -e POSTGRES_PASSWORD=<CONTRASEÑA_POSTGRES> \
  token-manager
```

---

## 5) Posibles mejoras

Algunas posibles mejoras que se pueden implementar en este servicio son las siguientes:

1. **Actualización de `last_login` en inicios de sesión con token:** Actualmente, solo se modifica la fecha de actualización de inicio de sesión de PostgreSQL cuando alguien inicia sesión con nombre de usuario y contraseña, sin dejar una trazabilidad consistente de los inicios de sesión que se realizan.
2. **Comprobación de correo electrónico válido mediante expresiones regulares:** Añadir una comprobación de formato de correos electrónicos mediante expresiones regulares para asegurar que siga un formato válido sería una buena forma de asegurar que los datos sean correctos y no coloquen cualquier texto basura.
3. **Longitud mínima de contraseña o formato de contraseña:** Exigir una longitud mínima de contraseña o que esta siga un formato específico (alguna mayúscula, no repetir un número 3 veces seguidas, etc).
4. **Limitación de peticiones:** Añadir un contador de intentos fallidos de inicio de sesión para mitigar ataques de fuerza bruta.

---

## 6) Conclusión

Para finalizar, el microservicio `tokenManager` logra cubrir la gestión de sesiones de los jugadores dentro del sistema distribuido del juego. Gracias a la programación asíncrona de Python, la rapidez de consulta y manejos de tiempos de caducidad de Redis y la persistencia de datos mediante un pool de PostgreSQL, el servicio permite mantener tiempos de respuesta bajos. Además, al tratarse de un servicio *stateless* contenerizado en Docker y parametrizado mediante variables de entorno el despliegue, mantenimiento y escalabilidad se mantienen simples. Aunque quedan pendientes algunas mejoras de seguridad y buenas prácticas las cuales están indicadas en el apartado anterior, haciendo hincapié en la longitud y patrón de contraseñas y la limitación del número de intentos de inicio de sesión, el servicio cumple su función principal. 
