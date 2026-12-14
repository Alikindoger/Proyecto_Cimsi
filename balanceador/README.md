# Balanceador de carga (NGINX + Keepalived)

## Arquitectura
Dos máquinas (LB1 192.168.1.13, LB2 192.168.1.14) con NGINX como
balanceador y Keepalived compartiendo la IP virtual 192.168.1.100.
LB1 es MASTER (prioridad 100) y LB2 es BACKUP (prioridad 90).

## Archivos
- nginx/balanceador.conf: upstream de websockets y proxy_pass
- keepalived/: configuración VRRP de cada nodo (auth_pass omitido)
- scripts/check_nginx.sh: baja la prioridad si NGINX cae

## Failover
Si cae NGINX o la máquina, la IP virtual pasa a LB2 en unos segundos.
Las conexiones websocket abiertas se cortan y el cliente debe reconectar.

## Monitorización
prometheus-node-exporter en el puerto 9100 de ambos nodos.
