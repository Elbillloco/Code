"""Registro local: guarda TODO lo que pasa por el broker en un CSV diario
(datos/registro_AAAA-MM-DD.csv) y lo muestra en pantalla.
Más adelante este mismo flujo se cambia por MySQL.

Uso:  python registro.py
"""
import csv
import os
import time

import config
from comun import color, conectar_o_salir, crear_cliente, hora

COLUMNAS = ["fecha_hora", "zona", "dispositivo", "magnitud", "valor", "retenido", "topic"]


class Archivo:
    def __init__(self):
        self.dia = None
        self.f = None
        self.w = None

    def escribir(self, fila):
        dia = time.strftime("%Y-%m-%d")
        if dia != self.dia:
            if self.f:
                self.f.close()
            os.makedirs(config.CARPETA_DATOS, exist_ok=True)
            ruta = os.path.join(config.CARPETA_DATOS, f"registro_{dia}.csv")
            nuevo = not os.path.exists(ruta)
            self.f = open(ruta, "a", newline="", encoding="utf-8")
            self.w = csv.writer(self.f)
            if nuevo:
                self.w.writerow(COLUMNAS)
            self.dia = dia
            print(f"Guardando en {ruta}")
        self.w.writerow(fila)
        self.f.flush()


archivo = Archivo()


def on_connect(c, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        print(color(f"Conexión rechazada: {reason_code}", "alarma"))
        return
    print(f"[{hora()}] Registro conectado, escuchando {config.PROYECTO}/#")
    c.subscribe(f"{config.PROYECTO}/#", qos=1)


def on_message(c, userdata, msg):
    partes = msg.topic.split("/")
    valor = msg.payload.decode(errors="ignore").strip()
    if len(partes) == 4:
        zona, dispositivo, magnitud = partes[1], partes[2], partes[3]
    elif len(partes) == 3:
        zona, dispositivo, magnitud = partes[1], "", partes[2]
    else:
        zona, dispositivo, magnitud = "", "", msg.topic
    archivo.escribir([time.strftime("%Y-%m-%d %H:%M:%S"), zona, dispositivo, magnitud,
                      valor, int(msg.retain), msg.topic])
    nivel = valor if (magnitud == "alerta" and valor in ("normal", "alerta", "alarma")) else "gris"
    print(color(f"[{hora()}] {msg.topic} = {valor}{'  (retenido)' if msg.retain else ''}", nivel))


def main():
    c = crear_cliente("py_logger")
    c.on_connect = on_connect
    c.on_message = on_message
    conectar_o_salir(c)
    try:
        c.loop_forever()
    except KeyboardInterrupt:
        print("\nRegistro detenido.")
        c.disconnect()


if __name__ == "__main__":
    main()
