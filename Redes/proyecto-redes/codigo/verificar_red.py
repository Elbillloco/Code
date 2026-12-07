"""Verifica la conectividad con el servidor central: TCP, UDP y HTTP. Útil antes/después del cortafuegos.

Uso:  python verificar_red.py [--host IP]
Salida: una línea por servicio con ABIERTO o BLOQUEADO/SIN RESPUESTA.
"""
import argparse
import json
import socket
import time
import urllib.request

import red_config as rc


def tcp(host, puerto):
    t = time.time()
    try:
        with socket.create_connection((host, puerto), timeout=3):
            return True, f"{(time.time() - t) * 1000:.0f} ms"
    except socket.timeout:
        return False, "tiempo agotado (típico de un puerto bloqueado por cortafuegos)"
    except ConnectionRefusedError:
        return False, "rechazada (nadie escucha en ese puerto)"
    except OSError as e:
        return False, str(e)


def udp(host, puerto):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(3)
    try:
        t = time.time()
        s.sendto(b'{"op":"ping"}', (host, puerto))
        s.recvfrom(512)
        return True, f"{(time.time() - t) * 1000:.0f} ms"
    except socket.timeout:
        return False, "sin respuesta en 3 s (UDP no avisa: puede estar bloqueado o caído)"
    except OSError as e:
        return False, str(e)
    finally:
        s.close()


def http(host, puerto):
    try:
        with urllib.request.urlopen(f"http://{host}:{puerto}/api/estado", timeout=3) as r:
            return r.status == 200, f"HTTP {r.status}"
    except Exception as e:
        return False, e.__class__.__name__ + ": " + str(e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=rc.SERVIDOR_HOST)
    a = ap.parse_args()
    print(f"Verificando servidor central en {a.host}")
    for nombre, fn, p in (("TCP ", tcp, rc.PUERTO_TCP), ("UDP ", udp, rc.PUERTO_UDP), ("HTTP", http, rc.PUERTO_HTTP)):
        ok, det = fn(a.host, p)
        print(f"  {nombre} {p:5d}  {'ABIERTO ' if ok else 'BLOQUEADO'}  {det}")


if __name__ == "__main__":
    main()
