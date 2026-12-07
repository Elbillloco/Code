"""Utilidades comunes de los scripts de la PC (paho-mqtt 2.x)."""
import os
import sys
import time

import paho.mqtt.client as mqtt

import config

if os.name == "nt":
    os.system("")  # activa los colores ANSI en la terminal de Windows

_COLORES = {
    "normal": "\033[92m", "alerta": "\033[93m", "alarma": "\033[91m",
    "gris": "\033[90m", "azul": "\033[96m", "fin": "\033[0m",
}


def color(texto, nombre):
    return f"{_COLORES[nombre]}{texto}{_COLORES['fin']}"


def hora():
    return time.strftime("%H:%M:%S")


def topic(zona, *partes):
    """topic('zona1', 'sensor01', 'temperatura') -> bodega/zona1/sensor01/temperatura"""
    return "/".join([config.PROYECTO, zona, *partes])


def crear_cliente(client_id):
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    if config.MQTT_USER:
        c.username_pw_set(config.MQTT_USER, config.MQTT_PASS)
    return c


def conectar_o_salir(c):
    try:
        c.connect(config.BROKER_HOST, config.BROKER_PORT, keepalive=15)
    except OSError as e:
        print(color(f"No se pudo conectar al broker {config.BROKER_HOST}:{config.BROKER_PORT} ({e}).", "alarma"))
        print("¿Está corriendo Mosquitto?  mosquitto.exe -c mosquitto.conf -v")
        sys.exit(1)
