# Prototipo local: monitoreo de temperatura para aspersores

Todo en Python y 100 % local (sin MySQL ni Telegram todavía).

```
ESP32 + DHT11  --Wi-Fi-->  Mosquitto (en tu PC)  <-->  reglas.py   (decide alerta/alarma, manda "abrir")
 (MicroPython)                                    <-->  registro.py (guarda CSV)
                                                  <-->  control.py  (abrir/cerrar/umbrales a mano)
simulador.py = ESP32 virtual (mismos tópicos, sin hardware)
```

## 0. Tres avisos importantes

1. **DHT11 en lugar del DS18B20 de la propuesta.** Tienes un DHT11, así que el prototipo usa ese. Sirve para validar todo el flujo, pero mide solo **0-50 °C, con ±2 °C y en enteros**. Para cumplir el objetivo de ±1 °C y los umbrales de 45/57 °C de la propuesta hay que cambiarlo después por el DS18B20 (solo cambia la función de lectura en `esp32/main.py`).
2. **Umbrales de prueba.** Como el DHT11 no llega a 57 °C, se usan alerta = 32 °C y alarma = 36 °C (`config.py`). Ajústalos a tu ambiente: alerta ≈ ambiente + 4 °C, alarma ≈ ambiente + 8 °C. Se pueden cambiar en vivo con `control.py`.
3. **Sin fuego real.** Para calentar el sensor usa la mano, el aliento o una secadora a baja temperatura y a distancia. Nunca flama, encendedor ni pistola de calor.

## 1. Conexiones

Mira `diagrama_conexiones.png`. Todo va a **3.3 V** (nunca a VIN/5 V).

| Desde (ESP32) | Hacia | Cable sugerido |
|---|---|---|
| 3V3 | pata **+** (VCC) del módulo DHT11 | rojo |
| GND | pata **-** (GND) del módulo DHT11 | negro |
| D4 (GPIO4) | pata **S** (señal) del módulo DHT11 | amarillo |
| D5 (GPIO5) | resistencia 220 Ω, luego pata **larga** del LED (opcional) | verde |
| GND (otro pin GND) | pata **corta** del LED (opcional) | negro |

- El **LED azul integrado** del ESP32 (GPIO2) no lleva cable: parpadea como alerta local.
- El **LED externo** es opcional: representa el aspersor. Si no lo conectas, el estado del aspersor se ve igual en la terminal.
- **Lee la serigrafía del módulo DHT11** (`S`, `+`/`VCC`, `-`/`GND`): el orden cambia entre fabricantes y conectar + y - al revés puede dañar el sensor.
- El módulo de 3 patas ya trae su resistencia pull-up, así que no necesita las resistencias de la foto. (Si fuera un DHT11 suelto de 4 patas: 10 kΩ entre VCC y DATA.)
- Resistencia del LED: lee las bandas. Rojo-rojo-marrón = 220 Ω, naranja-naranja-marrón = 330 Ω, marrón-negro-rojo = 1 kΩ. Cualquiera de 220 Ω a 1 kΩ sirve.

### En la protoboard (tienes dos)

1. **Protoboard 1:** clava el ESP32 cruzando el canal central, con el USB hacia el borde. Junto a cada pin queda un hueco libre: ahí entra el jumper de ese pin. (Si tu ESP32 no tiene pines soldados, hay que soldarlos antes.)
2. **Protoboard 2:** clava el módulo DHT11 con cada pata en una fila distinta (del mismo lado). En la misma fila, en otro hueco, conecta el jumper que va al ESP32. Haz lo mismo con la resistencia y el LED.
3. Conecta el USB de datos (no uno de solo carga) a la PC.

## 2. Preparar la PC (Windows)

1. Python 3.10 o superior. En esta carpeta: `pip install -r requirements.txt`
2. Instala **Mosquitto** desde https://mosquitto.org/download/ (Windows).
3. Abre una terminal en esta carpeta y arranca el broker:
   ```
   "C:\Program Files\mosquitto\mosquitto.exe" -c mosquitto.conf -v
   ```
   Si Windows pide permiso del firewall, permite **redes privadas**. Si el ESP32 no llega después, ejecuta como administrador:
   `netsh advfirewall firewall add rule name="Mosquitto 1883" dir=in action=allow protocol=TCP localport=1883`

## 3. Prueba VIRTUAL (sin ESP32)

Abre cada comando en una terminal distinta, en esta carpeta:

```
python reglas.py          # motor de reglas
python registro.py        # muestra y guarda datos/registro_AAAA-MM-DD.csv
python simulador.py --escenario incendio
```

Debes ver: `normal -> ALERTA -> ALARMA`, el comando `abrir`, el aspersor abierto, la temperatura bajando, `-> NORMAL` y el comando `cerrar`.

Otros escenarios y pruebas:

| Prueba | Comando | Qué debe pasar |
|---|---|---|
| Todo normal | `python simulador.py --escenario normal` | Siempre `normal`, sin comandos |
| Nodo que se cae | `python simulador.py --escenario desconexion` | A los 20 s se corta; el broker publica `offline` |
| Dos zonas | segundo simulador con `--zona 2` | Cada zona con su nivel |
| Abrir a mano | `python control.py abrir --zona 1` | El aspersor pasa a `abierto` |
| Cambiar umbrales | `python control.py umbrales --alerta 30 --alarma 33` | Reglas y ESP32 los aplican sin reiniciar |

## 4. Prueba REAL (ESP32)

### 4.1 Instalar MicroPython en el ESP32 (una sola vez)

1. Descarga el firmware `ESP32_GENERIC` (.bin) de https://micropython.org/download/ESP32_GENERIC/ (en la foto parece un ESP32 clásico WROOM-32; si tu placa dice S3 o C3 descarga el de ese modelo).
2. Mira el puerto en el Administrador de dispositivos > Puertos (COM), por ejemplo `COM5`. Si no aparece, instala el driver CP210x o CH340 según tu placa.
3. Borra y graba (si se queda en "Connecting...", mantén pulsado el botón BOOT):
   ```
   python -m esptool --chip esp32 --port COM5 erase_flash
   python -m esptool --chip esp32 --port COM5 --baud 460800 write_flash -z 0x1000 ESP32_GENERIC-xxxx.bin
   ```

### 4.2 Configurar

- Averigua la IP de tu PC con `ipconfig` (Dirección IPv4 del adaptador Wi-Fi).
- Edita `esp32/settings.py`: `WIFI_SSID`, `WIFI_PASS` y `BROKER_IP` (la IP de tu PC).
- El ESP32 solo usa Wi-Fi de **2.4 GHz**. Si la red de la escuela aísla a los dispositivos entre sí, usa el hotspot de tu celular (o el "punto de acceso móvil" de Windows).

### 4.3 Subir el programa

```
python -m mpremote connect COM5 mip install umqtt.simple
python -m mpremote connect COM5 fs cp esp32/settings.py :settings.py
python -m mpremote connect COM5 fs cp esp32/main.py :main.py
python -m mpremote connect COM5 reset
python -m mpremote connect COM5 repl
```

(Si `mip` falla, en Thonny: Herramientas > Administrar paquetes > `micropython-umqtt.simple`.) En el REPL verás `Wi-Fi OK`, `MQTT conectado` y una línea `T=.. H=..` cada 2 s. Para salir del REPL: `Ctrl + ]`.

### 4.4 Probar

Con `mosquitto`, `reglas.py` y `registro.py` corriendo:

1. **Normal:** el LED azul apagado y `registro.py` mostrando temperatura cada 2 s.
2. **Alerta:** calienta el sensor con la mano o el aliento hasta pasar el umbral de alerta. El LED azul parpadea lento y `reglas.py` muestra `ALERTA`.
3. **Alarma:** sigue hasta el umbral de alarma. El LED azul parpadea rápido, `reglas.py` envía `abrir` y el LED externo (aspersor) se enciende.
4. **Recuperación:** deja enfriar. Vuelve a `normal` y se envía `cerrar`.
5. **Nodo caído:** desconecta el USB de golpe. En unos 22 s (keepalive de 15 s x 1.5) el broker publica `offline` y `reglas.py` avisa `SIN DATOS`.
6. **Edge:** apaga `mosquitto` con el ESP32 encendido y calienta el sensor. El LED azul sigue parpadeando (lógica local sin red); puede detenerse hasta 3 s en cada intento de reconexión, que se repite cada 5 s.

## 5. Problemas comunes

| Síntoma | Causa probable |
|---|---|
| `Error leyendo el DHT11` | Cables flojos, señal en otro pin, o + y - cambiados |
| `El broker ... no responde` | IP incorrecta en `settings.py`, firewall, o red que aísla dispositivos |
| Se queda en `Conectando al Wi-Fi` | Nombre o clave mal escritos, o red de 5 GHz |
| `reglas.py` no ve datos | Mosquitto apagado o dos programas con el mismo `client_id` |
| Mosquitto solo acepta conexiones locales | Falta `listener 1883` / `allow_anonymous true` (ya están en `mosquitto.conf`; úsalo con `-c`) |
| La temperatura salta 1-2 °C | Normal en el DHT11 (±2 °C, enteros) |

## 6. Siguiente etapa

- Reemplazar `registro.py` (CSV) por inserciones en **MySQL** (las columnas ya vienen separadas: fecha, zona, dispositivo, magnitud, valor).
- Agregar el **bot de Telegram** como un cliente más que escucha `bodega/+/alerta`.
- Activar **usuarios y ACL** en Mosquitto (y TLS en el puerto 8883) como en la propuesta; `config.py` y `settings.py` ya tienen `MQTT_USER` y `MQTT_PASS`.
- Cambiar el DHT11 por el **DS18B20** y agregar un segundo nodo (`ZONA = "zona2"`).

## Archivos

| Archivo | Para qué sirve |
|---|---|
| `esp32/main.py`, `esp32/settings.py` | Firmware MicroPython del ESP32 |
| `reglas.py` | Motor de reglas (umbrales, histéresis, subida rápida, comando al aspersor) |
| `registro.py` | Registro en pantalla y CSV |
| `simulador.py` | Nodo virtual con escenarios |
| `control.py` | Comandos manuales y cambio de umbrales |
| `config.py`, `comun.py` | Configuración y utilidades de la PC |
| `mosquitto.conf` | Configuración mínima del broker local |
