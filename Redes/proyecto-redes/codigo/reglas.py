"""Motor de reglas (capa 3).

Escucha las temperaturas de todas las zonas y decide el nivel:
    normal -> alerta -> alarma
Publica el nivel en  bodega/<zona>/alerta  (retenido) y, al llegar a "alarma",
manda "abrir" al aspersor:  bodega/<zona>/aspersor01/comando

Uso:  python reglas.py
"""
import threading
import time
from collections import deque

import config
from comun import color, conectar_o_salir, crear_cliente, hora, topic

P = config.PROYECTO
U = {"alerta": config.UMBRAL_ALERTA, "alarma": config.UMBRAL_ALARMA}
zonas = {}
candado = threading.Lock()


class Zona:
    def __init__(self, nombre):
        self.nombre = nombre
        self.nivel = "normal"
        self.historial = deque()     # (tiempo, temperatura) dentro de la ventana
        self.ultimo = None           # última vez que llegó una temperatura
        self.aspersor = "cerrado"
        self.sin_datos = False


def zona(nombre):
    if nombre not in zonas:
        zonas[nombre] = Zona(nombre)
    return zonas[nombre]


recibidos = set()


def publicar_umbrales(c):
    for nombre, valor in U.items():
        c.publish(f"{P}/sistema/umbrales/{nombre}", str(valor), qos=1, retain=True)


def on_connect(c, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        print(color(f"Conexión rechazada: {reason_code}", "alarma"))
        return
    print(f"[{hora()}] Motor de reglas conectado. Umbrales: alerta={U['alerta']} °C, alarma={U['alarma']} °C")
    c.subscribe([(f"{P}/+/+/temperatura", 0), (f"{P}/+/+/estado", 1), (f"{P}/sistema/umbrales/+", 1)])
    # No pisar los umbrales retenidos (los de la interfaz/control.py):
    # solo se publican los de config.py si el broker no tiene ninguno.
    recibidos.clear()
    def _por_defecto():
        if not recibidos:
            publicar_umbrales(c)
    threading.Timer(1.5, _por_defecto).start()


def evaluar(z, t, ahora):
    """Devuelve el nivel que corresponde a la temperatura t (con histéresis)."""
    z.historial.append((ahora, t))
    while z.historial and ahora - z.historial[0][0] > config.SUBIDA_VENTANA_S:
        z.historial.popleft()
    subida = t - min(x for _, x in z.historial)
    h = config.HISTERESIS
    if t >= U["alarma"] or (z.nivel == "alarma" and t > U["alarma"] - h):
        return "alarma"
    if (t >= U["alerta"] or (z.nivel in ("alerta", "alarma") and t > U["alerta"] - h)
            or subida >= config.SUBIDA_RAPIDA_C):
        return "alerta"
    return "normal"


def comando(c, z, orden):
    c.publish(topic(z.nombre, config.ASPERSOR, "comando"), orden, qos=1)
    print(color(f"[{hora()}] {z.nombre}: comando '{orden}' enviado al aspersor", "azul"))


def cambiar_nivel(c, z, nuevo):
    if nuevo == z.nivel:
        return
    anterior, z.nivel = z.nivel, nuevo
    c.publish(topic(z.nombre, "alerta"), nuevo, qos=1, retain=True)
    print(color(f"[{hora()}] {z.nombre}: {anterior} -> {nuevo.upper()}", nuevo))
    if nuevo == "alarma" and z.aspersor != "abierto":
        comando(c, z, "abrir")
    elif nuevo == "normal" and config.AUTO_CIERRE and z.aspersor == "abierto":
        comando(c, z, "cerrar")


def manejar_temperatura(c, nombre_zona, payload):
    try:
        t = float(payload)
    except ValueError:
        print(color(f"[{hora()}] {nombre_zona}: dato no numérico '{payload}'", "gris"))
        return
    ahora = time.time()
    with candado:
        z = zona(nombre_zona)
        z.ultimo = ahora
        if z.sin_datos:
            z.sin_datos = False
            print(color(f"[{hora()}] {nombre_zona}: vuelven los datos", "normal"))
        cambiar_nivel(c, z, evaluar(z, t, ahora))
        print(color(f"[{hora()}] {z.nombre:<6} {t:5.1f} °C  nivel={z.nivel:<6}  aspersor={z.aspersor}", z.nivel))


def manejar_estado(nombre_zona, dispositivo, payload):
    with candado:
        z = zona(nombre_zona)
        if dispositivo.startswith("aspersor"):
            z.aspersor = payload
            print(color(f"[{hora()}] {nombre_zona}: aspersor {payload}", "azul"))
        else:
            print(color(f"[{hora()}] {nombre_zona}: {dispositivo} {payload}", "normal" if payload == "online" else "alarma"))


def manejar_umbral(nombre, payload):
    recibidos.add(nombre)
    try:
        valor = float(payload)
    except ValueError:
        return
    if nombre in U and U[nombre] != valor:
        U[nombre] = valor
        print(color(f"[{hora()}] Umbral '{nombre}' ahora es {valor} °C", "azul"))
        if U["alerta"] >= U["alarma"]:
            print(color("  Aviso: el umbral de alerta debería ser menor que el de alarma.", "alerta"))


def on_message(c, userdata, msg):
    partes = msg.topic.split("/")
    payload = msg.payload.decode(errors="ignore").strip()
    if len(partes) != 4:
        return
    if partes[1] == "sistema" and partes[2] == "umbrales":
        manejar_umbral(partes[3], payload)
    elif partes[3] == "temperatura":
        manejar_temperatura(c, partes[1], payload)
    elif partes[3] == "estado":
        manejar_estado(partes[1], partes[2], payload)


def vigilar():
    """Avisa si una zona deja de enviar temperatura."""
    while True:
        time.sleep(2)
        ahora = time.time()
        with candado:
            for z in zonas.values():
                if z.ultimo and not z.sin_datos and ahora - z.ultimo > config.SIN_DATOS_S:
                    z.sin_datos = True
                    print(color(f"[{hora()}] {z.nombre}: SIN DATOS hace más de {config.SIN_DATOS_S} s", "alarma"))


def main():
    c = crear_cliente("py_reglas")
    c.on_connect = on_connect
    c.on_message = on_message
    conectar_o_salir(c)
    threading.Thread(target=vigilar, daemon=True).start()
    try:
        c.loop_forever()
    except KeyboardInterrupt:
        print("\nMotor de reglas detenido.")
        c.disconnect()


if __name__ == "__main__":
    main()
