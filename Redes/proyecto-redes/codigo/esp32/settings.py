# settings.py  -  EDITA ESTOS VALORES antes de subirlo al ESP32

WIFI_SSID = "TU_RED_WIFI"          # red de 2.4 GHz (el ESP32 no usa 5 GHz)
WIFI_PASS = "TU_CLAVE_WIFI"

BROKER_IP = "192.168.1.100"        # IP de tu PC en esa red (comando: ipconfig)
BROKER_PORT = 1883
MQTT_USER = None                   # por ahora sin usuario (broker local de pruebas)
MQTT_PASS = None

ZONA = "zona1"
SENSOR = "sensor01"
ASPERSOR = "aspersor01"

# Pines (numeración GPIO)
PIN_DHT = 4            # señal del módulo DHT11
PIN_LED_LOCAL = 2      # LED azul integrado: alerta local (parpadea)
PIN_LED_ASPERSOR = 5   # LED externo opcional (con resistencia): aspersor simulado

PERIODO_S = 2          # segundos entre lecturas

# Umbrales de respaldo (si el motor de reglas no está disponible).
# Normalmente se reciben por MQTT y estos valores se sobreescriben.
UMBRAL_ALERTA = 32.0
UMBRAL_ALARMA = 36.0
HISTERESIS = 1.0
