# Monitoreo de temperatura para aspersores contra incendios - Proyecto final de Redes

Aplicación cliente-servidor sobre una red de tres subredes. Extiende el prototipo IoT original
(ESP32 + DHT11 + MQTT/Mosquitto) **sin cambiar su función**: el puente solo escucha los tópicos MQTT.

```
ESP32 --MQTT--> Mosquitto --> reglas.py (alerta/alarma, abre aspersor)      <- original, sin cambios
                    |
                    +--> puente.py --UDP 5005 (lecturas)--> servidor_central.py --> SQLite
                                   --TCP 5006 (eventos)  -->        |
cliente_tcp.py  --TCP 5006-->  consultas / comandos  ---------------+--> HTTP 8080: API REST + panel web
cliente_http.py --HTTP 8080-->
```

## Modo virtual (sin ESP32, sin protoboard y sin Mosquitto)
```
cd codigo
python simulacion_virtual.py              # zona1=ciclo, zona2=alerta, zona3=desconexion; umbrales 29/32 °C
```
Abre http://127.0.0.1:8080/ . Arranca el servidor, nodos virtuales y las reglas (3 niveles NORMAL/ALERTA/ALARMA,
apertura y cierre del aspersor, desconexión OFFLINE/SIN DATOS y reconexión). Opciones: `--zonas zona1:incendio,zona2:normal`,
`--alerta 29 --alarma 32`, `--perdida 0.1` (pierde datagramas UDP), `--sin-autocierre`. Escenarios: normal, alerta, incendio,
desconexion, parpadeo, ciclo, aleatorio. Comandos en la terminal: `zona1 fuego|alerta|normal|caer|volver`, `estado`, `salir`.

## Estructura
```
proyecto-redes/
  README.md
  codigo/        servidores, clientes y módulos Python (+ firmware ESP32 en codigo/esp32)
  docs/          reporte PDF, diagramas, evidencias (capturas y salidas de comandos)
  seguridad/     scripts de cortafuegos y monitoreo (Windows y Linux)
  simulacion/    guía de Packet Tracer (configuración del router y direcciones)
```

## Requisitos
Python 3.10+. Solo el MQTT original necesita paquetes externos: `pip install -r codigo/requirements.txt`.
Los módulos nuevos (UDP, TCP, HTTP, SQLite) usan únicamente la biblioteca estándar.

## Ejecución (todo en una PC, varias terminales, dentro de `codigo/`)
```
mosquitto -c mosquitto.conf -v        # 1. broker (flujo original)
python servidor_central.py            # 2. servidor central (UDP 5005, TCP 5006, HTTP 8080)
python reglas.py                      # 3. motor de reglas (original)
python puente.py                      # 4. puente MQTT -> UDP/TCP
python simulador.py --escenario incendio   # 5. nodo virtual MQTT (o el ESP32 real)
```
Abre http://127.0.0.1:8080/ para el panel de monitoreo. Sin broker, prueba solo la parte de red:
`python servidor_central.py --sin-mqtt` y `python sensor_udp.py --escenario incendio`.

### Clientes
```
python cliente_tcp.py estado | historial --zona zona1 -n 5 | eventos | red | ping
python cliente_tcp.py comando abrir --zona zona1 --token redes2026
python cliente_http.py estado | lecturas -n 5 | red | comando abrir --zona zona1
python sensor_udp.py --perdida 0.2 --desorden 0.15 --duplicados 0.1 -n 40   # UDP con red mala simulada
python verificar_red.py [--host IP]                                          # conectividad TCP/UDP/HTTP
```
Variables de entorno: `SERVIDOR_HOST` (IP del servidor), `ESCUCHA_HOST`, `TOKEN_ASPERSORES`.

## Seguridad y monitoreo
- Windows (CMD como administrador): `seguridad\firewall_windows.bat abrir|bloquear|estado|quitar` y `seguridad\monitoreo_windows.bat`.
- Linux: `seguridad/firewall_linux.sh bloquear|abrir|estado`.
- Ejecuta `python verificar_red.py` antes y después de bloquear para ver el efecto.
- Los comandos al aspersor requieren el token (cámbialo con `TOKEN_ASPERSORES`).

## Uso de herramientas de IA y de terceros
Este proyecto se desarrolló con apoyo de Claude (Anthropic) para generar y depurar código; el equipo debe
poder explicar cada parte. Bibliotecas de terceros: paho-mqtt, matplotlib, openpyxl, mpremote; Mosquitto como broker.

## Integrantes
Roberth Amarillas · Alexis Lopez · Gael Rodriguez — Docente: Vinko Antonio Nevescanin Moreno — Materia: Redes
