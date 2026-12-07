"""Cliente HTTP: consulta la API REST del servidor central (urllib de la biblioteca estándar).

Uso:
  python cliente_http.py estado
  python cliente_http.py lecturas --zona zona1 -n 5
  python cliente_http.py red
  python cliente_http.py comando abrir --zona zona1 [--token CLAVE]
"""
import argparse
import json
import sys
import urllib.error
import urllib.request

import red_config as rc


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("accion", choices=["estado", "lecturas", "eventos", "comandos", "red", "comando"])
    ap.add_argument("valor", nargs="?")
    ap.add_argument("--zona", default=None)
    ap.add_argument("-n", type=int, default=10)
    ap.add_argument("--host", default=rc.SERVIDOR_HOST)
    ap.add_argument("--puerto", type=int, default=rc.PUERTO_HTTP)
    ap.add_argument("--token", default=rc.TOKEN)
    a = ap.parse_args()
    base = f"http://{a.host}:{a.puerto}"
    try:
        if a.accion == "comando":
            if a.valor not in ("abrir", "cerrar"):
                sys.exit("Indica abrir o cerrar.")
            req = urllib.request.Request(base + "/api/comando", method="POST",
                                         data=json.dumps({"zona": a.zona or "zona1", "orden": a.valor}).encode(),
                                         headers={"Content-Type": "application/json", "X-Token": a.token})
        else:
            q = f"?n={a.n}" + (f"&zona={a.zona}" if a.zona else "")
            req = urllib.request.Request(f"{base}/api/{a.accion}{q}")
        with urllib.request.urlopen(req, timeout=5) as r:
            print(f"HTTP {r.status}")
            print(json.dumps(json.loads(r.read()), indent=2, ensure_ascii=False))
    except urllib.error.HTTPError as e:
        print(f"HTTP {e.code}: {e.read().decode(errors='ignore')}")
        sys.exit(1)
    except (urllib.error.URLError, TimeoutError) as e:
        sys.exit(f"ERROR de red: {e}")


if __name__ == "__main__":
    main()
