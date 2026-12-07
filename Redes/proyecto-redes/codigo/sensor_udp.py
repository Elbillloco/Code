"""Cliente UDP: sensor virtual que envía lecturas al servidor central.

UDP se usa aquí porque una lectura por segundo que se pierde no importa (llega la siguiente)
y se evita la espera de reintentos de TCP. Cada datagrama lleva un número de secuencia (seq)
para que el servidor detecte pérdidas, desorden y duplicados.

Uso:
  python sensor_udp.py                       # 1 lectura/s, temperatura ambiente simulada
  python sensor_udp.py --escenario incendio  # sube la temperatura
  python sensor_udp.py --perdida 0.2 --desorden 0.1 --duplicados 0.05 -n 60   # red mala simulada
"""
import argparse
import json
import math
import random
import socket
import time

import red_config as rc


def temperatura(t, escenario):
    base = 26 + 0.5 * math.sin(t / 15) + random.uniform(-0.3, 0.3)
    if escenario == "incendio":
        base += min(max(0, t - 10) * 0.6, 12)      # sube ~0.6 °C/s hasta +12 °C
    return round(base, 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zona", default="zona1")
    ap.add_argument("--host", default=rc.SERVIDOR_HOST)
    ap.add_argument("--puerto", type=int, default=rc.PUERTO_UDP)
    ap.add_argument("--escenario", choices=["normal", "incendio"], default="normal")
    ap.add_argument("-n", type=int, default=0, help="cantidad de lecturas (0 = infinito)")
    ap.add_argument("--periodo", type=float, default=1.0)
    ap.add_argument("--perdida", type=float, default=0.0, help="probabilidad de NO enviar (simula pérdida)")
    ap.add_argument("--desorden", type=float, default=0.0, help="probabilidad de retrasar un datagrama")
    ap.add_argument("--duplicados", type=float, default=0.0, help="probabilidad de enviar dos veces")
    a = ap.parse_args()

    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    destino = (a.host, a.puerto)
    seq, retenido, t0 = 0, None, time.time()
    sid = random.getrandbits(31)   # identificador de sesión: distingue ejecuciones del sensor
    print(f"Enviando lecturas UDP de {a.zona} a {a.host}:{a.puerto} (Ctrl+C para detener)")
    try:
        while a.n == 0 or seq < a.n:
            seq += 1
            t = temperatura(time.time() - t0, a.escenario)
            msg = json.dumps({"v": 1, "sid": sid, "seq": seq, "zona": a.zona, "t": t,
                              "h": round(55 + random.uniform(-2, 2), 1), "ts": time.time()}).encode()
            accion = "enviado"
            if random.random() < a.perdida:
                accion = "PERDIDO (simulado)"
            elif retenido is None and random.random() < a.desorden:
                retenido = msg; accion = "retenido (llegará desordenado)"
            else:
                try:
                    s.sendto(msg, destino)
                except OSError as e:
                    accion = f"ERROR de red: {e}"
                else:
                    if random.random() < a.duplicados:
                        s.sendto(msg, destino); accion += " (duplicado)"
                    if retenido is not None:
                        s.sendto(retenido, destino); retenido = None; accion += " + liberado el retenido"
            print(f"seq={seq:4d} T={t:5.1f} °C  {accion}")
            time.sleep(a.periodo)
    except KeyboardInterrupt:
        print("\nSensor detenido.")


if __name__ == "__main__":
    main()
