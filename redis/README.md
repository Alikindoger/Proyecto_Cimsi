# Redis

Esta carpeta contiene la configuración de Redis y dos definiciones de
despliegue para proyecto CIMSI. Redis funciona como almacenamiento en
memoria para datos temporales de sesión; el servicio `redis-exporter` expone
métricas para Prometheus.

## Contenido

| Archivo | Descripción |
| --- | --- |
| `redis.conf` | Configuración del servidor Redis usada por ambos manifiestos de esta carpeta. |
| `docker-compose.yml` | Despliegue local con Docker Compose. Publica Redis y el endpoint de métricas en el equipo anfitrión. |
| `docker-stack.yml` | Despliegue como stack de Docker Swarm. Usa una red overlay externa y no publica puertos en el anfitrión. |

## Configuración de Redis

`redis.conf` define los siguientes valores:

| Parámetro | Uso |
| --- | --- |
| `bind 0.0.0.0` | Acepta conexiones por las interfaces de red del contenedor. |
| `port 6379` | Puerto de Redis. |
| `protected-mode yes` | Mantiene activado el modo de protección de Redis. |
| `requirepass` | Exige autenticación. El valor debe coincidir con la contraseña configurada para `redis-exporter` y con la que usan los clientes. |
| `maxmemory 256mb` | Limita la memoria que Redis puede utilizar para datos. |
| `maxmemory-policy allkeys-lru` | Cuando se alcanza el límite de memoria, permite expulsar claves menos recientemente usadas, incluidas claves sin TTL. |
| `save 60 100` | Activa una instantánea RDB si hay al menos 100 cambios en un periodo de 60 segundos. |
| `dir /data` | Guarda los archivos de persistencia en `/data`. |
| `loglevel notice` | Establece el nivel habitual de registro del servidor. |

Los dos manifiestos montan `redis.conf` en modo de solo lectura y montan el
volumen Docker `redis_data` en `/data`. El volumen sobrevive al borrado o
recreación del contenedor; eliminar el volumen sí elimina los datos persistidos.

## Despliegue local con Docker Compose

Desde la raíz del repositorio:

```powershell
docker compose -f .\redis\docker-compose.yml up -d
docker compose -f .\redis\docker-compose.yml ps
```

Este modo:

- Ejecuta `redis:7-alpine` y el exportador `oliver006/redis_exporter`.
- Publica Redis en `localhost:6379` y las métricas en `localhost:9121`.
- Conecta el exportador a Redis en la red privada de Compose.
- Reinicia Redis salvo que se detenga explícitamente.

El endpoint de métricas queda disponible en `http://localhost:9121/metrics`.
Para detener los contenedores sin borrar el volumen:

```powershell
docker compose -f .\redis\docker-compose.yml down
```

No añadas `--volumes` (`-v`) si quieres conservar los datos de Redis.

## Despliegue con Docker Swarm

`docker-stack.yml` necesita que Swarm esté inicializado y que exista la red
overlay externa `cimsi_net`. Si la red aún no existe, créala en un manager:

```powershell
docker swarm init
docker network create --driver overlay --attachable cimsi_net
```

Despliega el stack desde la raíz del repositorio:

```powershell
docker stack deploy -c .\redis\docker-stack.yml cimsi-redis-local
docker service ls
```

Los servicios se conectan a `cimsi_net` y Redis no publica `6379` en el
anfitrión: los clientes deben conectarse desde un servicio conectado a esa
red. El exportador tampoco publica `9121`; Prometheus u otro recolector debe
tener conectividad de red con el servicio para consultar `/metrics`.
El stack utiliza el volumen `redis_data` y configura una réplica de Redis y
una del exportador.

Para retirar el stack:

```powershell
docker stack rm cimsi-redis-local
```

Esto elimina los servicios, no necesariamente el volumen asociado. Comprueba
los volúmenes antes de eliminar datos manualmente.

> **Nota:** este `docker-stack.yml` reutiliza `redis.conf` y establece la
> contraseña del exportador directamente en el manifiesto. Para el despliegue
> Swarm con contraseñas gestionadas como secretos, el repositorio también
> incluye `dockerSwarm/redis-swarm.yml` y
> `dockerSwarm/redis-exporter-swarm.yml`; consulta
> [la guía de Docker Swarm](../dockerSwarm/README.md).

## Integración con la aplicación

`tokenManager` utiliza Redis para guardar y validar tokens de sesión. Su
cliente se configura mediante estas variables de entorno:

| Variable | Valor predeterminado en el cliente | Descripción |
| --- | --- | --- |
| `REDIS_HOST` | `redis` | Nombre DNS o dirección del servicio Redis. |
| `REDIS_PORT` | `6379` | Puerto del servicio. |
| `REDIS_PASSWORD` | Sin contraseña si no se define | Contraseña exigida por Redis. |

En Compose, los servicios se descubren por el nombre del servicio dentro de la
red del proyecto. En Swarm, usa el nombre DNS del servicio Redis desplegado y
conecta TokenManager a la misma red overlay. Configura en los clientes la
misma contraseña que en Redis.

Los tokens se guardan en pares de claves asociados al usuario y al token, con
un TTL definido por TokenManager. Por tanto, aunque RDB permita recuperar
datos tras un reinicio, la política `allkeys-lru` puede expulsar claves bajo
presión de memoria y hacer que una sesión deje de ser válida antes de su TTL.
Redis aquí no sustituye a la base de datos persistente PostgreSQL.

## Seguridad y mantenimiento

- Los manifiestos de Compose y el stack de esta carpeta contienen la
  configuración de autenticación; no publiques contraseñas reales ni las
  reutilices fuera de entornos de desarrollo. Para producción, gestiona las
  credenciales con secretos de Docker Swarm y evita guardarlas en archivos
  versionados.
- Si cambias la contraseña de Redis, actualiza también la credencial del
  exportador y la de cada cliente, y vuelve a desplegar los servicios.
- `docker-compose.yml` publica los puertos en todas las interfaces por defecto.
  Limita su exposición con el firewall o modifica el mapeo de puertos si solo
  necesitas acceso local.
- Revisa regularmente el uso de memoria y las métricas de Redis; el límite de
  memoria y la expulsión LRU pueden afectar sesiones activas.
- Antes de borrar `redis_data`, detén los servicios y confirma que no necesitas
  los datos. Si necesitas una copia recuperable, respalda el archivo RDB del
  volumen con Redis detenido o mediante un procedimiento compatible con Redis.