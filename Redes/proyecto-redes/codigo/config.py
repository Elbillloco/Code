"""Configuración de los scripts de la PC (reglas, registro, simulador, control)."""

# --- Broker MQTT (Mosquitto corriendo en esta misma PC) ---
BROKER_HOST = "127.0.0.1"
BROKER_PORT = 1883
MQTT_USER = None      # se usará cuando activemos usuarios/ACL
MQTT_PASS = None

# --- Nombres de tópicos: bodega/<zona>/<dispositivo>/<magnitud> ---
PROYECTO = "bodega"
SENSOR = "sensor01"
ASPERSOR = "aspersor01"

# --- Umbrales de PRUEBA ---
# El DHT11 solo mide de 0 a 50 °C, así que los 45/57 °C de la propuesta no se pueden
# alcanzar con él. Ajusta estos valores a tu temperatura ambiente:
#   alerta ≈ ambiente + 4 °C   |   alarma ≈ ambiente + 8 °C
UMBRAL_ALERTA = 32.0
UMBRAL_ALARMA = 36.0
HISTERESIS = 1.5            # °C que debe bajar del umbral para salir del nivel

# Regla de velocidad de aumento: si la temperatura sube SUBIDA_RAPIDA_C grados
# dentro de SUBIDA_VENTANA_S segundos, se declara "alerta" aunque no llegue al umbral.
SUBIDA_RAPIDA_C = 4.0
SUBIDA_VENTANA_S = 20

SIN_DATOS_S = 10            # avisar si una zona deja de reportar temperatura
AUTO_CIERRE = True          # cerrar el aspersor al volver a "normal"

CARPETA_DATOS = "datos"     # aquí se guardan los CSV del registro
