# Interfaz gráfica para el sistema ESP32 + DHT11 + MQTT

## Funciones
- Ventana de escritorio para introducir SSID, contraseña Wi-Fi, puerto COM e IP LAN de la PC que ejecuta Mosquitto.
- Genera `settings.py`, lo copia al ESP32 por USB mediante `mpremote` y reinicia la placa.
- Se conecta al broker MQTT local y lee temperatura, humedad, estado del nodo, estado del aspersor y alerta por zona.
- Gráfica de temperatura en vivo, tendencia y media de la hora actual.
- Muestra los tópicos MQTT completos de cada zona.
- Guarda un resumen independiente cada 5 minutos en Excel: temperatura final, media, mínima, máxima, humedad final/media y estados.
- Pestaña para consultar el historial, filtrar por zona y graficar las medias de cada intervalo.

## Importante: dos frecuencias separadas
La interfaz no modifica el bucle de adquisición del firmware. Las lecturas en vivo se muestran conforme llegan por MQTT. El temporizador de 300 segundos se ejecuta en la PC y guarda un resumen estadístico de las lecturas recibidas en ese intervalo; no pausa ni ralentiza el ESP32.

**Diferencia encontrada en los archivos previos:** `settings.py` tiene `PERIODO_S = 1`, mientras que el README del proyecto describe lecturas cada 2 segundos. Para respetar el archivo settings.py compartido, el generador conserva `PERIODO_S = 1`. Si tu firmware instalado ya está midiendo cada 2 segundos, conserva ese valor en el archivo generado antes de copiarlo al ESP32. No se necesita cambiarlo para usar el histórico de 5 minutos.

## Requisitos
- Windows 10/11, Python 3.10 o posterior.
- Mosquitto instalado y ejecutándose en esta PC, puerto 1883.
- ESP32 conectado por USB al configurar Wi-Fi; firmware MicroPython y `main.py` ya instalados.
- Wi-Fi de 2.4 GHz; PC y ESP32 en la misma red.
- Permitir Mosquitto en el firewall de Windows para redes privadas.

## Instalación
1. Descomprime la carpeta.
2. Abre CMD dentro de ella y ejecuta:
   `python -m pip install -r requirements.txt`
3. Inicia Mosquitto, por ejemplo:
   `mosquitto -c mosquitto.conf -v`
4. Ejecuta:
   `python interfaz_aspersores.py`
5. Escribe SSID, contraseña, COM e IP LAN de la PC. La IP se obtiene con `ipconfig`.
6. Deja `Broker MQTT en esta PC` como `127.0.0.1` si Mosquitto corre en la misma computadora.
7. Pulsa **Enviar Wi-Fi al ESP32 por USB**. Cierra Thonny/monitor serial si está usando el puerto COM.
8. Pulsa **Conectar MQTT**.
9. Consulta el histórico en la pestaña correspondiente. El primer corte se crea cinco minutos después de iniciar la interfaz y recibir datos.

## Tópicos MQTT observados
- `bodega/<zona>/sensor01/temperatura`
- `bodega/<zona>/sensor01/humedad`
- `bodega/<zona>/sensor01/estado`
- `bodega/<zona>/aspersor01/estado`
- `bodega/<zona>/alerta`

## Archivo histórico
Por defecto se crea `historial_aspersores_5min.xlsx` junto al programa. Cada fila representa una zona y un corte de cinco minutos. Si el libro está abierto en Excel justo cuando toca guardar, ciérralo y espera el siguiente corte.

## Problemas comunes
- **No conecta MQTT:** verifica Mosquitto, puerto 1883, firewall y host.
- **ESP32 no conecta:** verifica SSID/contraseña, banda 2.4 GHz e IP LAN de la PC.
- **No copia settings.py:** revisa COM, cierra Thonny y confirma `mpremote` instalado.
- **No aparecen lecturas:** comprueba que el firmware publique los tópicos indicados.

## Seguridad
El archivo `settings.py` generado contiene la contraseña Wi-Fi: no lo compartas ni lo publiques. La configuración MQTT base usa `MQTT_USER = None` y `MQTT_PASS = None`; úsala solo en una red privada de pruebas. Este prototipo académico no sustituye un sistema certificado contra incendios.
