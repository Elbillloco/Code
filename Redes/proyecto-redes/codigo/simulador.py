"""Nodo VIRTUAL: se comporta igual que el ESP32 (mismos tópicos), sin hardware.
Sirve para probar reglas, registro y (más adelante) tablero/Telegram.

Escenarios:
  normal       temperatura ambiente estable con ruido
  incendio     la temperatura sube hasta la alarma; al abrirse el aspersor se enfría
  desconexion  opera normal 20 s y luego se corta de golpe (el broker publica 'offline')

Ejemplos:
  python simulador.py --escenario incendio
  python simulador.py --escenario incendio --zona 2 --base 24
No lo corras a la vez que el ESP32 real en la misma zona (usa --zona 2 para convivir).
"""
import argparse
import os
import random
import time

import config
from comun import color, conectar_o_salir, crear_cliente, hora, topic


def main():
    ap = argparse.ArgumentParser(description="Nodo virtual sensor + aspersor")
    ap.add_argument("--zona", type=int, default=1)
    ap.add_argument("--escenario", choices=["normal", "incendio", "desconexion"], default="normal")
    ap.add_argument("--base", type=float, default=25.0, help="temperatura ambiente (°C)")
    ap.add_argument("--periodo", type=float, default=2.0, help="segundos entre lecturas")
    ap.add_argument("--velocidad", type=float, default=0.5, help="°C/s que sube en el incendio")
    ap.add_argument("--ruido", type=float, default=0.3)
    args = ap.parse_args()

    zona = f"zona{args.zona}"
    t_temp = topic(zona, config.SENSOR, "temperatura")
    t_hum = topic(zona, config.SENSOR, "humedad")
    t_estado = topic(zona, config.SENSOR, "estado")
    t_cmd = topic(zona, config.ASPERSOR, "comando")
    t_asp = topic(zona, config.ASPERSOR, "estado")
    asp = {"abierto": False, "desde": 0.0}

    c = crear_cliente(f"sim_{zona}")
    c.will_set(t_estado, "offline", qos=1, retain=True)

    def on_connect(cl, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(color(f"Conexión rechazada: {reason_code}", "alarma"))
            return
        cl.subscribe(t_cmd, qos=1)
        cl.publish(t_estado, "online", qos=1, retain=True)
        cl.publish(t_asp, "cerrado", qos=1, retain=True)

    def on_message(cl, userdata, msg):
        orden = msg.payload.decode(errors="ignore").strip()
        if orden == "abrir" and not asp["abierto"]:
            asp["abierto"], asp["desde"] = True, time.time()
            cl.publish(t_asp, "abierto", qos=1, retain=True)
            print(color(f"[{hora()}] [sim {zona}] ASPERSOR ABIERTO", "azul"))
        elif orden == "cerrar" and asp["abierto"]:
            asp["abierto"] = False
            cl.publish(t_asp, "cerrado", qos=1, retain=True)
            print(color(f"[{hora()}] [sim {zona}] aspersor cerrado", "azul"))

    c.on_connect = on_connect
    c.on_message = on_message
    conectar_o_salir(c)
    c.loop_start()

    t = args.base
    fuego = args.escenario == "incendio"
    inicio = time.time()
    print(f"[sim {zona}] escenario={args.escenario}, base={args.base} °C. Ctrl+C para salir.")
    try:
        while True:
            dt = args.periodo
            if fuego:
                t += args.velocidad * dt
            if asp["abierto"]:
                t = max(args.base, t - 1.0 * dt)            # el agua enfría
                if time.time() - asp["desde"] > 8:
                    fuego = False                           # el fuego se apaga
            elif not fuego:
                t += (args.base - t) * 0.1                  # vuelve al ambiente
            lectura = t + random.uniform(-args.ruido, args.ruido)
            c.publish(t_temp, f"{lectura:.1f}", qos=0)
            c.publish(t_hum, f"{random.uniform(40, 50):.0f}", qos=0)
            print(f"[{hora()}] [sim {zona}] T={lectura:5.1f} °C  aspersor={'abierto' if asp['abierto'] else 'cerrado'}")
            if args.escenario == "desconexion" and time.time() - inicio > 20:
                print(color("[sim] corte abrupto (sin DISCONNECT): el broker debe publicar 'offline'", "alarma"))
                os._exit(0)
            time.sleep(dt)
    except KeyboardInterrupt:
        print("\nSimulador detenido.")
        c.publish(t_estado, "offline", qos=1, retain=True).wait_for_publish(2)
        c.loop_stop()
        c.disconnect()


if __name__ == "__main__":
    main()
