"""Configuración de la capa de red (proyecto final de Redes).

Se separa de config.py para no tocar la parte MQTT original.
Las IP corresponden al plan de direccionamiento del reporte (sección 3);
para pruebas en una sola PC se deja todo en 127.0.0.1.
"""
import os

# Dirección del servidor central. En la red diseñada: 192.168.20.10 (subred de servidores).
SERVIDOR_HOST = os.environ.get("SERVIDOR_HOST", "127.0.0.1")
# Dirección en la que ESCUCHA el servidor ("0.0.0.0" = todas las interfaces de la PC).
ESCUCHA_HOST = os.environ.get("ESCUCHA_HOST", "0.0.0.0")

PUERTO_UDP = 5005    # lecturas de sensores (rápidas, se tolera pérdida)
PUERTO_TCP = 5006    # eventos de alerta, consultas y comandos (deben llegar)
PUERTO_HTTP = 8080   # API REST + panel web de monitoreo

# Clave compartida para ordenar acciones sobre el aspersor (control básico de acceso).
TOKEN = os.environ.get("TOKEN_ASPERSORES", "redes2026")

CARPETA_DATOS = "datos"
BD_RUTA = os.path.join(CARPETA_DATOS, "central.db")
TIMEOUT_TCP_S = 10          # tiempo máximo de espera en una conexión TCP
MAX_LINEA = 4096            # tamaño máximo de un mensaje TCP (protección básica)
