"""Control manual por MQTT (equivale a mosquitto_pub, pero en Python).

  python control.py abrir  --zona 1       abre el aspersor de la zona 1
  python control.py cerrar --zona 1       lo cierra
  python control.py umbrales --alerta 30 --alarma 33   cambia los umbrales en vivo
"""
import argparse

import config
from comun import conectar_o_salir, crear_cliente, topic


def main():
    ap = argparse.ArgumentParser(description="Control manual del prototipo")
    sub = ap.add_subparsers(dest="accion", required=True)
    for nombre in ("abrir", "cerrar"):
        p = sub.add_parser(nombre)
        p.add_argument("--zona", type=int, default=1)
    u = sub.add_parser("umbrales")
    u.add_argument("--alerta", type=float)
    u.add_argument("--alarma", type=float)
    args = ap.parse_args()

    c = crear_cliente("py_control")
    conectar_o_salir(c)
    c.loop_start()
    pendientes = []
    if args.accion in ("abrir", "cerrar"):
        pendientes.append(c.publish(topic(f"zona{args.zona}", config.ASPERSOR, "comando"), args.accion, qos=1))
    else:
        for nombre in ("alerta", "alarma"):
            valor = getattr(args, nombre)
            if valor is not None:
                pendientes.append(c.publish(f"{config.PROYECTO}/sistema/umbrales/{nombre}", str(valor), qos=1, retain=True))
    for p in pendientes:
        p.wait_for_publish(5)
    print("Enviado.")
    c.loop_stop()
    c.disconnect()


if __name__ == "__main__":
    main()
