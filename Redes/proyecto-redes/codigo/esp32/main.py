# main.py  -  Nodo ESP32: sensor DHT11 + aspersor simulado  (MicroPython)
#
# * Lee temperatura y humedad cada PERIODO_S segundos y las publica por MQTT.
# * Lógica local (edge): LED integrado parpadea lento en "alerta" y rápido en
#   "alarma", aunque no haya Wi-Fi ni broker.
# * Recibe "abrir"/"cerrar" del motor de reglas y enciende/apaga el LED del aspersor.
# * Last Will: si se corta de golpe, el broker publica "offline" en .../estado.
import socket
import time

import dht
import machine
import network
from umqtt.simple import MQTTClient

import settings as S

P = "bodega"
T_TEMP = "{}/{}/{}/temperatura".format(P, S.ZONA, S.SENSOR)
T_HUM = "{}/{}/{}/humedad".format(P, S.ZONA, S.SENSOR)
T_ESTADO = "{}/{}/{}/estado".format(P, S.ZONA, S.SENSOR)
T_CMD = "{}/{}/{}/comando".format(P, S.ZONA, S.ASPERSOR)
T_ASP_EST = "{}/{}/{}/estado".format(P, S.ZONA, S.ASPERSOR)
T_U_ALERTA = P + "/sistema/umbrales/alerta"
T_U_ALARMA = P + "/sistema/umbrales/alarma"
CLIENT_ID = "esp32_" + S.ZONA

led_local = machine.Pin(S.PIN_LED_LOCAL, machine.Pin.OUT)
led_asp = machine.Pin(S.PIN_LED_ASPERSOR, machine.Pin.OUT)
sensor = dht.DHT11(machine.Pin(S.PIN_DHT))
wlan = network.WLAN(network.STA_IF)

u_alerta = S.UMBRAL_ALERTA
u_alarma = S.UMBRAL_ALARMA
nivel = 0                 # 0 normal, 1 alerta, 2 alarma
aspersor_abierto = False
pendiente_estado = True   # hay que publicar el estado del aspersor
client = None
NOMBRES = ("normal", "alerta", "alarma")


def clasificar(t, previo):
    if t >= u_alarma or (previo == 2 and t > u_alarma - S.HISTERESIS):
        return 2
    if t >= u_alerta or (previo >= 1 and t > u_alerta - S.HISTERESIS):
        return 1
    return 0


def poner_aspersor(abierto):
    global aspersor_abierto, pendiente_estado
    aspersor_abierto = abierto
    led_asp.value(1 if abierto else 0)
    pendiente_estado = True
    print("Aspersor:", "ABIERTO" if abierto else "cerrado")


def on_msg(topic, msg):
    # Se ejecuta dentro de check_msg(); aquí NO se publica, solo se actualiza el estado.
    global u_alerta, u_alarma
    topic = topic.decode()
    texto = msg.decode().strip()
    try:
        if topic == T_CMD:
            if texto == "abrir":
                poner_aspersor(True)
            elif texto == "cerrar":
                poner_aspersor(False)
        elif topic == T_U_ALERTA:
            u_alerta = float(texto)
            print("Umbral alerta =", u_alerta)
        elif topic == T_U_ALARMA:
            u_alarma = float(texto)
            print("Umbral alarma =", u_alarma)
    except ValueError:
        print("Mensaje no válido en", topic, texto)


def broker_alcanzable():
    # Prueba rápida (máx. 3 s) para no bloquear el LED local si el broker no responde.
    s = socket.socket()
    s.settimeout(3)
    try:
        s.connect(socket.getaddrinfo(S.BROKER_IP, S.BROKER_PORT)[0][-1])
        return True
    except OSError:
        return False
    finally:
        s.close()


def conectar(estado):
    """Un intento de conexión (Wi-Fi y luego MQTT). Devuelve el cliente o None."""
    if not wlan.isconnected():
        if estado["t_wifi"] is None or time.ticks_diff(time.ticks_ms(), estado["t_wifi"]) > 15000:
            wlan.active(True)
            wlan.connect(S.WIFI_SSID, S.WIFI_PASS)
            estado["t_wifi"] = time.ticks_ms()
            print("Conectando al Wi-Fi", S.WIFI_SSID, "...")
        return None
    if not estado["ip_mostrada"]:
        print("Wi-Fi OK, IP del ESP32:", wlan.ifconfig()[0])
        estado["ip_mostrada"] = True
    if not broker_alcanzable():
        print("El broker", S.BROKER_IP, "no responde (¿Mosquitto/firewall/IP?)")
        return None
    try:
        c = MQTTClient(CLIENT_ID, S.BROKER_IP, port=S.BROKER_PORT,
                       user=S.MQTT_USER, password=S.MQTT_PASS, keepalive=15)
        c.set_last_will(T_ESTADO.encode(), b"offline", retain=True, qos=1)
        c.set_callback(on_msg)
        c.connect()
        c.subscribe(T_CMD.encode(), 1)
        c.subscribe(T_U_ALERTA.encode(), 1)
        c.subscribe(T_U_ALARMA.encode(), 1)
        c.publish(T_ESTADO.encode(), b"online", retain=True, qos=1)
        print("MQTT conectado al broker", S.BROKER_IP)
        return c
    except OSError as e:
        print("Fallo MQTT:", e)
        return None


def publicar_estado_aspersor():
    global pendiente_estado
    client.publish(T_ASP_EST.encode(), b"abierto" if aspersor_abierto else b"cerrado", retain=True, qos=1)
    pendiente_estado = False


def leer():
    try:
        sensor.measure()
        return sensor.temperature(), sensor.humidity()
    except OSError:
        return None, None


def actualizar_led(ahora):
    if nivel == 0:
        led_local.value(0)
    elif nivel == 1:
        led_local.value((ahora // 500) % 2)     # parpadeo lento
    else:
        led_local.value((ahora // 125) % 2)     # parpadeo rápido


def main():
    global client, nivel
    estado = {"t_wifi": None, "ip_mostrada": False}
    t_intento = time.ticks_add(time.ticks_ms(), -5000)
    t_lectura = time.ticks_add(time.ticks_ms(), -S.PERIODO_S * 1000)
    print("Nodo", CLIENT_ID, "iniciado. Umbrales:", u_alerta, u_alarma)
    while True:
        ahora = time.ticks_ms()

        if client is None and time.ticks_diff(ahora, t_intento) >= 5000:
            t_intento = ahora
            client = conectar(estado)

        if client is not None:
            try:
                client.check_msg()
                if pendiente_estado:
                    publicar_estado_aspersor()
            except OSError as e:
                print("Conexión MQTT perdida:", e)
                client = None

        if time.ticks_diff(ahora, t_lectura) >= S.PERIODO_S * 1000:
            t_lectura = ahora
            t, h = leer()
            if t is None:
                print("Error leyendo el DHT11 (revisa cables)")
            else:
                nivel = clasificar(t, nivel)
                print("T={} C  H={} %  nivel={}  mqtt={}".format(t, h, NOMBRES[nivel], client is not None))
                if client is not None:
                    try:
                        client.publish(T_TEMP.encode(), "{:.1f}".format(t).encode(), qos=0)
                        client.publish(T_HUM.encode(), str(h).encode(), qos=0)
                    except OSError as e:
                        print("Conexión MQTT perdida:", e)
                        client = None

        actualizar_led(ahora)
        time.sleep_ms(50)


main()
