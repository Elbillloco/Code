# Qué se agregó para el proyecto de Redes (y qué NO se tocó)

## Sin cambios (función original intacta)
`esp32/main.py`, `esp32/settings.py`, `reglas.py`, `registro.py`, `simulador.py`, `control.py`, `config.py`,
`comun.py`, `interfaz_aspersores.py`, `mosquitto.conf`. El flujo sigue siendo:
ESP32 → MQTT → Mosquitto → reglas.py (alerta/alarma, abre aspersor) y registro.py (CSV).

## Requisito del PDF → qué había → qué se hizo
| Requisito | Antes | Ahora (archivo) |
|---|---|---|
| 1. Diseño de red (físico, lógico, 2+ subredes, justificación) | Una sola LAN plana | 3 subredes con VLSM y ACL: `docs/diagrama_fisico.png`, `diagrama_logico.png`, `simulacion/configuracion_router_packet_tracer.txt` (el .pkt hay que armarlo en Packet Tracer) |
| 2. Cliente/servidor TCP **y** UDP con JSON y manejo de errores | Solo MQTT | `servidor_central.py` (UDP 5005 + TCP 5006), `sensor_udp.py`, `cliente_tcp.py`, `puente.py`; UDP con secuencia para pérdida/desorden/duplicados |
| 3. Protocolo de aplicación (HTTP/POP3/FTP) | No | HTTP 8080 en `servidor_central.py` (API REST + panel web) y `cliente_http.py` |
| 4. Seguridad y monitoreo (netstat, cortafuegos antes/después) | No | `seguridad/firewall_windows.bat`, `monitoreo_windows.bat`, `firewall_linux.sh`, `verificar_red.py`, token en comandos, validación de entradas |
| 5. Documentación (PDF, repo, README) | Parcial | `docs/Reporte_Proyecto_Final_Redes.pdf`, `README.md` |
| Punto extra: panel de monitoreo | Interfaz Tkinter | Panel web en `http://127.0.0.1:8080/` con estado, tráfico y registro de conexiones |

## Nuevo flujo de trabajo
```
ESP32 --MQTT--> Mosquitto --> reglas.py                      (igual que antes)
                    |
                    +--> puente.py --UDP 5005 (lecturas)--> servidor_central.py --> SQLite
                                   --TCP 5006 (eventos: alerta/aspersor/nodo, con reintentos)
cliente_tcp.py / cliente_http.py / navegador --> consultas y comandos --> servidor_central --> MQTT --> aspersor
```
Las lecturas (frecuentes, reemplazables) van por UDP; las alertas y órdenes (críticas) por TCP.

## Orden de arranque (dentro de codigo/)
1. `mosquitto -c mosquitto.conf -v`  2. `python servidor_central.py`  3. `python reglas.py`
4. `python puente.py`  5. ESP32 real o `python simulador.py --escenario incendio`  6. Abrir http://127.0.0.1:8080/

## Pendiente de hacer en sus equipos
- Ejecutar con Mosquitto y el ESP32 reales (aquí se probó el puente solo inyectando mensajes MQTT).
- Capturas en Windows (netstat y netsh) con los scripts de `seguridad/`.
- Armar el .pkt, grabar el video (5-10 min), subir a GitHub y pegar el enlace en el reporte.
- Escribir las conclusiones personales y confirmar el reparto de tareas en el reporte.

## Modo virtual (agregado después, porque ya no hay hardware)
- Nuevo `codigo/simulacion_virtual.py`: un comando arranca servidor, nodos virtuales y reglas. No requiere ESP32, protoboard ni Mosquitto.
- Cubre los 3 niveles (normal, alerta, alarma), apertura/cierre del aspersor, desconexión (offline tras 6 s, "sin datos" tras 10 s) y reconexión.
- `servidor_central.py` cambió poco: si no hay broker MQTT, guarda las órdenes al aspersor en una cola y el nodo virtual las recoge por TCP (`op: pendientes`); el panel muestra SIN DATOS y nodo OFFLINE.
- Con hardware real y Mosquitto todo sigue funcionando igual que antes.
