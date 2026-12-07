"""Puente MQTT -> red cliente-servidor. NO modifica el flujo MQTT original; solo lo "escucha".

  temperatura/humedad (MQTT) --> datagrama UDP  --> servidor_central   (rápido, tolera pérdida)
  alerta / estado aspersor / estado nodo --> TCP --> servidor_central   (fiable, con reintentos)

Los eventos TCP se guardan en una cola; si el servidor no responde, se reintentan sin perder orden.

Uso:  python puente.py
"""
import json
import queue
import socket
import threading
import time

import config
import red_config as rc
from cliente_tcp import pedir
from comun import color, conectar_o_salir, crear_cliente, hora

P = config.PROYECTO
udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
cola_tcp = queue.Queue()
seq = {}
ultima_h = {}
SESION = __import__("random").getrandbits(31)   # identificador de sesión (el servidor lo usa para no confundir reinicios con duplicados)
contador = {"udp": 0, "tcp_ok": 0, "tcp_reint": 0}


def enviar_udp(zona, t):
    seq[zona] = seq.get(zona, 0) + 1
    msg = {"v": 1, "sid": SESION, "seq": seq[zona], "zona": zona, "t": t, "h": ultima_h.get(zona), "ts": time.time()}
    try:
        udp.sendto(json.dumps(msg).encode(), (rc.SERVIDOR_HOST, rc.PUERTO_UDP))
        contador["udp"] += 1
    except OSError as e:
        print(color(f"[{hora()}] UDP no enviado: {e}", "alerta"))


def hilo_tcp():
    """Entrega fiable: reintenta cada 3 s el mismo evento hasta que el servidor confirme."""
    while True:
        ev = cola_tcp.get()
        while True:
            try:
                r = pedir(ev, timeout=5)
                if r.get("ok"):
                    contador["tcp_ok"] += 1
                    print(color(f"[{hora()}] TCP evento entregado: {ev['zona']} {ev['tipo']}={ev['valor']}", "azul"))
                    break
                print(color(f"[{hora()}] TCP el servidor rechazó el evento: {r}", "alerta"))
                break
            except ConnectionError as e:
                contador["tcp_reint"] += 1
                print(color(f"[{hora()}] TCP sin servidor ({e}); reintento en 3 s", "alerta"))
                time.sleep(3)


def on_connect(c, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        print(color(f"Conexión rechazada: {reason_code}", "alarma"))
        return
    print(f"[{hora()}] Puente conectado a MQTT. Destino: {rc.SERVIDOR_HOST} UDP {rc.PUERTO_UDP} / TCP {rc.PUERTO_TCP}")
    c.subscribe([(f"{P}/+/+/temperatura", 0), (f"{P}/+/+/humedad", 0), (f"{P}/+/+/estado", 1), (f"{P}/+/alerta", 1)])


def on_message(c, userdata, msg):
    p = msg.topic.split("/")
    val = msg.payload.decode(errors="ignore").strip()
    if p[0] != P or len(p) < 3:
        return
    zona = p[1]
    try:
        if p[-1] == "temperatura":
            enviar_udp(zona, float(val))
        elif p[-1] == "humedad":
            ultima_h[zona] = float(val)
        elif p[-1] == "alerta":
            cola_tcp.put({"op": "evento", "zona": zona, "tipo": "alerta", "valor": val})
        elif p[-1] == "estado" and len(p) == 4:
            tipo = "aspersor" if p[2].startswith("aspersor") else "nodo"
            cola_tcp.put({"op": "evento", "zona": zona, "tipo": tipo, "valor": val})
    except ValueError:
        print(color(f"[{hora()}] Dato no numérico ignorado en {msg.topic}: {val!r}", "alerta"))


def main():
    threading.Thread(target=hilo_tcp, daemon=True).start()
    c = crear_cliente("puente_red")
    c.on_connect, c.on_message = on_connect, on_message
    conectar_o_salir(c)
    try:
        c.loop_forever()
    except KeyboardInterrupt:
        print(f"\nPuente detenido. UDP enviados={contador['udp']}  TCP ok={contador['tcp_ok']}  reintentos={contador['tcp_reint']}")


if __name__ == "__main__":
    main()
