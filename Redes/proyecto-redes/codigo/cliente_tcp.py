"""Cliente TCP: consultas, eventos y comandos al servidor central (mensajes JSON, uno por línea).

TCP se usa aquí porque estos mensajes SÍ deben llegar completos y en orden:
un comando 'abrir aspersor' o un evento de alarma no se puede perder.

Uso:
  python cliente_tcp.py ping
  python cliente_tcp.py estado
  python cliente_tcp.py historial --zona zona1 -n 5
  python cliente_tcp.py eventos
  python cliente_tcp.py comando abrir --zona zona1 [--token CLAVE]
  python cliente_tcp.py crudo '{"op":"x"}'      # para probar el manejo de errores
"""
import argparse
import json
import socket
import sys

import red_config as rc


def pedir(obj, host=None, puerto=None, timeout=5):
    """Envía un objeto JSON y devuelve la respuesta. Lanza ConnectionError si no hay servidor."""
    texto = obj if isinstance(obj, str) else json.dumps(obj)
    try:
        with socket.create_connection((host or rc.SERVIDOR_HOST, puerto or rc.PUERTO_TCP), timeout=timeout) as s:
            s.sendall((texto + "\n").encode("utf-8"))
            f = s.makefile("rb")
            linea = f.readline()
            if not linea:
                raise ConnectionError("el servidor cerró la conexión sin responder")
            return json.loads(linea.decode("utf-8"))
    except socket.timeout:
        raise ConnectionError(f"tiempo agotado ({timeout}s): ¿puerto bloqueado por el cortafuegos?")
    except ConnectionRefusedError:
        raise ConnectionError("conexión rechazada: el servidor no está escuchando en ese puerto")
    except OSError as e:
        raise ConnectionError(f"error de red: {e}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("accion", choices=["ping", "estado", "historial", "eventos", "red", "comando", "crudo"])
    ap.add_argument("valor", nargs="?", help="abrir|cerrar (comando) o texto JSON (crudo)")
    ap.add_argument("--zona", default=None)
    ap.add_argument("-n", type=int, default=10)
    ap.add_argument("--host", default=rc.SERVIDOR_HOST)
    ap.add_argument("--puerto", type=int, default=rc.PUERTO_TCP)
    ap.add_argument("--token", default=rc.TOKEN)
    a = ap.parse_args()

    if a.accion == "ping": msg = {"op": "ping"}
    elif a.accion == "estado": msg = {"op": "consulta", "que": "estado"}
    elif a.accion == "historial": msg = {"op": "consulta", "que": "lecturas", "zona": a.zona, "n": a.n}
    elif a.accion == "eventos": msg = {"op": "consulta", "que": "eventos", "zona": a.zona, "n": a.n}
    elif a.accion == "red": msg = {"op": "consulta", "que": "red"}
    elif a.accion == "comando":
        if a.valor not in ("abrir", "cerrar"):
            sys.exit("Indica abrir o cerrar.")
        msg = {"op": "comando", "zona": a.zona or "zona1", "orden": a.valor, "token": a.token}
    else:
        msg = a.valor or ""
    try:
        resp = pedir(msg, a.host, a.puerto)
    except ConnectionError as e:
        sys.exit(f"ERROR: {e}")
    print(json.dumps(resp, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
