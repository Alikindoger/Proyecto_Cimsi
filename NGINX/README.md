# NGINX

## Alta disponibilidad con keepalived

Con keepalived tenemos una IP virtual (VIP), la **192.168.1.100**, compartida entre Load-Manager-1 y Load-Manager-2 mediante VRRP. Los clientes siempre apuntan a la VIP, y si el LM que la tiene se cae, la coge el otro.

- **LM1 (192.168.1.13)**: `MASTER`, prioridad 100.
- **LM2 (192.168.1.14)**: `BACKUP`, prioridad 90.
- Las dos ejecutan `check_nginx.sh` cada 2 s. Si falla 2 veces seguidas, a esa máquina se le restan 20 de prioridad (`weight -20`). Así, si a LM1 se le cae el nginx, baja a 80 y LM2 (90) se queda la VIP.

### Ficheros y dónde va cada uno

| Fichero (en `NGINX/`)   | Máquina  | Ruta en la máquina                    |
|-------------------------|----------|---------------------------------------|
| `keepalived-lm1.conf`   | LM1      | `/etc/keepalived/keepalived.conf`     |
| `keepalived-lm2.conf`   | LM2      | `/etc/keepalived/keepalived.conf`     |
| `check_nginx.sh`        | LM1 y LM2| `/usr/local/bin/check_nginx.sh`       |
| `balanceador-lm2.conf`  | LM2      | `/etc/nginx/conf.d/balanceador.conf`  |

La clave VRRP (`auth_pass`) tiene que ser la misma en las dos máquinas.

### Cómo aplicarlo

En cada máquina, copiamos sus ficheros a su sitio y luego:

```bash
sudo chmod 755 /usr/local/bin/check_nginx.sh
```

Solo en LM2, para el nginx del sistema:

```bash
sudo nginx -t && sudo systemctl reload nginx
```

Y en las dos:

```bash
sudo systemctl restart keepalived
```

### Por qué está hecho así

- **El check hace `curl` a 127.0.0.1 en vez de mirar el proceso nginx.** En LM1 el puerto 80 lo sirve el NGINX del Docker Swarm, no un nginx instalado en el sistema, así que buscar el proceso no sirve. Lo que hacemos es pedir `http://127.0.0.1/` y dar por caído el balanceador si no responde (`000`) o si devuelve `502`/`504`. Cualquier otra respuesta cuenta como que está vivo. El mismo script vale para las dos máquinas.
- **LM2 reenvía al puerto 80 del Swarm.** LM2 no está en el Swarm, así que tiene su propio nginx del sistema (`balanceador.conf`). Este manda el tráfico a LM1 (`192.168.1.13:80`) y, de respaldo, a los Workers (`192.168.1.15` y `192.168.1.16`), donde la malla de enrutado del Swarm publica el puerto 80. Tiene las cabeceras `Upgrade`/`Connection` y un `proxy_read_timeout` de 1 h para que aguanten los WebSockets del juego.

### Cómo probar el failover

1. En LM1, paramos keepalived: `sudo systemctl stop keepalived`.
2. En LM2, comprobamos que tiene la VIP: `ip addr show eth0 | grep 192.168.1.100`.
3. En LM1, lo volvemos a arrancar: `sudo systemctl start keepalived`, y vemos que LM1 recupera la VIP.

En la prueba del 11 de diciembre, LM2 se quedó la VIP en menos de 1 s, y al arrancar keepalived otra vez LM1 la recuperó en unos 3,6 s.
