"""SIMULACIÓN VIRTUAL COMPLETA: sin ESP32, sin protoboard y sin Mosquitto.

Con un solo comando arranca todo el sistema en esta PC:
  nodos virtuales (sensor + aspersor)  --UDP 5005 lecturas / TCP 5006 eventos--> servidor_central
  motor de reglas virtual (3 niveles + desconexión)  --TCP: comando abrir/cerrar--> servidor_central
  servidor_central --> panel web http://127.0.0.1:8080/ , API HTTP, SQLite

Todo viaja por la red real (UDP/TCP/HTTP en 127.0.0.1): los clientes, el cortafuegos y el monitoreo
funcionan igual que con hardware. Los datos de temperatura son simulados.

Niveles:  NORMAL -> ALERTA -> ALARMA (abre el aspersor)  |  SIN DATOS (nodo desconectado)

Escenarios por zona:
  normal       temperatura ambiente estable
  alerta       sube a la zona de ALERTA, se queda un rato y vuelve a normal
  incendio     sube hasta ALARMA; se abre el aspersor, enfría y se cierra al volver a normal
  desconexion  opera normal, se cae (Last Will -> offline, luego SIN DATOS) y se reconecta
  parpadeo     se cae y se reconecta varias veces (enlace inestable)
  ciclo        recorre todo: normal -> alerta -> alarma -> enfriamiento -> desconexión -> reconexión
  aleatorio    fases al azar sin parar (para dejarlo corriendo)

Ejemplos:
  python simulacion_virtual.py                                  # zona1=ciclo, zona2=alerta, zona3=desconexion
  python simulacion_virtual.py --zonas zona1:incendio,zona2:normal
  python simulacion_virtual.py --alerta 29 --alarma 32 --perdida 0.1
Comandos mientras corre (escríbelos en esta terminal):
  zona1 fuego | zona1 alerta | zona1 normal | zona1 caer | zona1 volver | estado | salir
También sirven los botones Abrir/Cerrar del panel web y cliente_tcp.py / cliente_http.py (comando).
"""
import argparse
import json
import math
import random
import socket
import subprocess
import sys
import threading
import time
from collections import deque

import config
import red_config as rc

ESCENARIOS = {
    # ("t", segundos, temperatura objetivo) | ("off", segundos)  ; None = para siempre
    "normal":      [("t", None, 25)],
    "alerta":      [("t", 15, 25), ("t", 25, 31), ("t", None, 25)],
    "incendio":    [("t", 12, 25), ("t", 35, 45), ("t", None, 25)],
    "desconexion": [("t", 15, 25), ("off", 20), ("t", None, 25)],
    "parpadeo":    [("t", 10, 25), ("off", 12), ("t", 10, 25), ("off", 12), ("t", None, 25)],
    "ciclo":       [("t", 15, 25), ("t", 22, 31), ("t", 30, 45), ("t", 40, 25), ("off", 20), ("t", None, 25)],
}
COL = {"normal": "\033[92m", "alerta": "\033[93m", "alarma": "\033[91m", "sin_datos": "\033[90m", "info": "\033[96m", "fin": "\033[0m"}
LOCK_PRINT = threading.Lock()
PARAR = threading.Event()


def ahora():
    return time.strftime("%H:%M:%S")


def say(clase, texto):
    with LOCK_PRINT:
        print(f"{COL.get(clase, '')}[{ahora()}] {texto}{COL['fin']}", flush=True)


# ------------------------------------------------------------------ canal TCP persistente
class Canal:
    """Conexión TCP persistente al servidor central con reconexión automática (JSON por línea)."""
    def __init__(self):
        self.s = None; self.f = None; self.lock = threading.Lock()

    def _abrir(self):
        self.s = socket.create_connection((rc.SERVIDOR_HOST, rc.PUERTO_TCP), timeout=5)
        self.f = self.s.makefile("rb")

    def pedir(self, obj):
        with self.lock:
            for intento in (1, 2):
                try:
                    if self.s is None:
                        self._abrir()
                    self.s.sendall((json.dumps(obj) + "\n").encode())
                    linea = self.f.readline()
                    if not linea:
                        raise ConnectionError("cerrada")
                    return json.loads(linea)
                except (OSError, ConnectionError, ValueError):
                    try: self.s.close()
                    except Exception: pass
                    self.s = None
                    if intento == 2:
                        return None


# ------------------------------------------------------------------ motor de reglas virtual
class ZonaReglas:
    def __init__(self, nombre):
        self.nombre = nombre; self.nivel = "normal"; self.hist = deque()
        self.ultimo = None; self.sin_datos = False; self.aspersor = "cerrado"; self.nodo = "online"


class Reglas:
    """Misma lógica que reglas.py (histéresis y subida rápida) pero sin MQTT: habla con el servidor por TCP."""
    def __init__(self, alerta, alarma, auto):
        self.U = {"alerta": alerta, "alarma": alarma}; self.auto = auto
        self.z = {}; self.canal = Canal(); self.lock = threading.Lock()

    def zona(self, n):
        return self.z.setdefault(n, ZonaReglas(n))

    def evaluar(self, z, t, ahora_):
        z.hist.append((ahora_, t))
        while z.hist and ahora_ - z.hist[0][0] > config.SUBIDA_VENTANA_S:
            z.hist.popleft()
        subida = t - min(x for _, x in z.hist); h = config.HISTERESIS
        if t >= self.U["alarma"] or (z.nivel == "alarma" and t > self.U["alarma"] - h):
            return "alarma"
        if (t >= self.U["alerta"] or (z.nivel in ("alerta", "alarma") and t > self.U["alerta"] - h)
                or subida >= config.SUBIDA_RAPIDA_C):
            return "alerta"
        return "normal"

    def evento(self, zona, tipo, valor):
        self.canal.pedir({"op": "evento", "zona": zona, "tipo": tipo, "valor": valor})

    def orden(self, z, orden):
        r = self.canal.pedir({"op": "comando", "zona": z.nombre, "orden": orden, "token": rc.TOKEN})
        say("info", f"{z.nombre}: reglas ordenan '{orden}' al aspersor ({(r or {}).get('resultado', 'sin respuesta del servidor')})")

    def cambiar(self, z, nuevo):
        if nuevo == z.nivel:
            return
        ant, z.nivel = z.nivel, nuevo
        say(nuevo, f"{z.nombre}: {ant.upper().replace('_', ' ')} -> {nuevo.upper().replace('_', ' ')}")
        self.evento(z.nombre, "alerta", nuevo)
        if nuevo == "alarma" and z.aspersor != "abierto":
            self.orden(z, "abrir")
        elif nuevo == "normal" and self.auto and z.aspersor == "abierto":
            self.orden(z, "cerrar")

    def lectura(self, nombre, t):
        with self.lock:
            z = self.zona(nombre); z.ultimo = time.time()
            if z.sin_datos or z.nodo == "offline":
                z.sin_datos = False; z.nodo = "online"
                say("normal", f"{nombre}: CONEXIÓN RESTABLECIDA, vuelven los datos")
                self.evento(nombre, "nodo", "online"); z.hist.clear()
                if z.nivel == "sin_datos":
                    z.nivel = "normal"; self.evento(nombre, "alerta", "normal")   # sale del estado SIN DATOS
            self.cambiar(z, self.evaluar(z, t, time.time()))

    def estado_aspersor(self, nombre, estado):
        with self.lock:
            self.zona(nombre).aspersor = estado
        say("info", f"{nombre}: aspersor {estado.upper()}")
        self.evento(nombre, "aspersor", estado)

    def vigilar(self):
        """Last Will simulado (offline a los LWT_S s sin datos) y aviso 'sin datos' (SIN_DATOS_S)."""
        LWT_S = 6
        n = 0
        while not PARAR.is_set():
            time.sleep(1); n += 1
            if n % 5 == 0: self.canal.pedir({"op": "ping"})      # mantiene viva la conexión TCP (el servidor cierra a los 10 s de inactividad)
            with self.lock:
                for z in self.z.values():
                    if z.ultimo is None: continue
                    silencio = time.time() - z.ultimo
                    if silencio > LWT_S and z.nodo == "online":
                        z.nodo = "offline"; say("alerta", f"{z.nombre}: nodo OFFLINE (Last Will simulado tras {LWT_S} s de silencio)")
                        self.evento(z.nombre, "nodo", "offline")
                    if silencio > config.SIN_DATOS_S and not z.sin_datos:
                        z.sin_datos = True; ant = z.nivel; z.nivel = "sin_datos"
                        say("sin_datos", f"{z.nombre}: SIN DATOS ({int(silencio)} s sin lecturas)")
                        self.evento(z.nombre, "alerta", "sin_datos")


# ------------------------------------------------------------------ nodo virtual (ESP32 + DHT11 + aspersor)
class Nodo(threading.Thread):
    def __init__(self, zona, escenario, reglas, base, periodo, perdida, semilla):
        super().__init__(daemon=True)
        self.zona = zona; self.fases = list(ESCENARIOS.get(escenario, [])) if escenario != "aleatorio" else None
        self.escenario = escenario; self.reglas = reglas; self.base = base; self.periodo = periodo; self.perdida = perdida
        self.rnd = random.Random(semilla); self.T = base + self.rnd.uniform(-.5, .5)
        self.abierto = False; self.conectado = True; self.objetivo = base
        self.forzado = None          # ("t", objetivo) | ("off",) por comando del usuario
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.seq = 0; self.sid = self.rnd.getrandbits(31)
        self.canal = Canal(); self.fase_fin = 0; self.fase = None; self.t0 = time.time()

    def siguiente_fase(self):
        if self.escenario == "aleatorio":
            tipo = self.rnd.choices(["normal", "alerta", "alarma", "off"], [4, 3, 3, 2])[0]
            dur = self.rnd.randint(12, 30)
            self.fase = ("off", dur) if tipo == "off" else ("t", dur, {"normal": 25, "alerta": 31, "alarma": 45}[tipo])
        elif self.fases:
            self.fase = self.fases.pop(0)
        self.fase_fin = time.time() + (self.fase[1] or 10 ** 9)
        if self.fase[0] == "off": self.cortar()
        else: self.objetivo = self.fase[2]; self.reconectar()

    def cortar(self):
        if self.conectado:
            self.conectado = False; say("alerta", f"{self.zona}: [nodo virtual] pierde la conexión")

    def reconectar(self):
        if not self.conectado:
            self.conectado = True; say("normal", f"{self.zona}: [nodo virtual] se reconecta")

    def dinamica(self):
        # El aspersor abierto enfría hacia temperatura ambiente; si no, la temperatura sigue la fase del escenario.
        if self.abierto: objetivo, k = self.base - 2, 0.07
        else: objetivo, k = self.objetivo, 0.16
        self.T += (objetivo - self.T) * k + self.rnd.uniform(-.25, .25)

    def ordenes(self):
        r = self.canal.pedir({"op": "pendientes", "zona": self.zona})
        for o in (r or {}).get("ordenes", []):
            nuevo = o == "abrir"
            if nuevo != self.abierto:
                self.abierto = nuevo
                self.reglas.estado_aspersor(self.zona, "abierto" if nuevo else "cerrado")

    def enviar_udp(self, t):
        self.seq += 1
        h = round(55 - (t - 25) * 0.8 + self.rnd.uniform(-1.5, 1.5), 1)
        msg = json.dumps({"v": 1, "sid": self.sid, "seq": self.seq, "zona": self.zona, "t": round(t, 1), "h": h, "ts": time.time()}).encode()
        if self.rnd.random() < self.perdida:
            return False
        try: self.udp.sendto(msg, (rc.SERVIDOR_HOST, rc.PUERTO_UDP))
        except OSError: return False
        return True

    def run(self):
        self.reglas.estado_aspersor(self.zona, "cerrado"); self.reglas.evento(self.zona, "nodo", "online")
        self.siguiente_fase()
        while not PARAR.is_set():
            if self.forzado is None and time.time() >= self.fase_fin and (self.fases or self.escenario == "aleatorio"):
                self.siguiente_fase()
            if self.forzado:
                if self.forzado[0] == "off": self.cortar()
                else: self.reconectar(); self.objetivo = self.forzado[1]
            self.dinamica()
            if self.conectado:
                if self.enviar_udp(self.T): self.reglas.lectura(self.zona, round(self.T, 1))
                else: say("sin_datos", f"{self.zona}: datagrama UDP perdido (simulado)")
                self.ordenes()
            time.sleep(self.periodo)


# ------------------------------------------------------------------ arranque
def puerto_abierto():
    try:
        socket.create_connection((rc.SERVIDOR_HOST, rc.PUERTO_TCP), timeout=1).close(); return True
    except OSError: return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zonas", default="zona1:ciclo,zona2:alerta,zona3:desconexion", help="zona:escenario separados por coma")
    ap.add_argument("--alerta", type=float, default=29.0); ap.add_argument("--alarma", type=float, default=32.0)
    ap.add_argument("--base", type=float, default=25.0, help="temperatura ambiente (°C)")
    ap.add_argument("--periodo", type=float, default=1.0, help="segundos entre lecturas")
    ap.add_argument("--perdida", type=float, default=0.0, help="probabilidad de perder un datagrama UDP")
    ap.add_argument("--sin-autocierre", action="store_true"); ap.add_argument("--sin-servidor", action="store_true", help="no arrancar servidor_central (ya está corriendo)")
    ap.add_argument("--semilla", type=int, default=None)
    a = ap.parse_args()
    if a.alerta >= a.alarma: sys.exit("El umbral de alerta debe ser menor que el de alarma.")
    pares = []
    for p in a.zonas.split(","):
        z, _, e = p.partition(":"); e = e or "normal"
        if e not in ESCENARIOS and e != "aleatorio": sys.exit(f"Escenario desconocido: {e}. Opciones: {', '.join(list(ESCENARIOS) + ['aleatorio'])}")
        pares.append((z.strip(), e.strip()))
    srv = None
    if not a.sin_servidor and not puerto_abierto():
        srv = subprocess.Popen([sys.executable, "servidor_central.py", "--sin-mqtt"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(30):
            if puerto_abierto(): break
            time.sleep(0.2)
    if not puerto_abierto(): sys.exit("No hay servidor_central en el puerto TCP %d. Ejecuta 'python servidor_central.py --sin-mqtt' o quita --sin-servidor." % rc.PUERTO_TCP)
    reglas = Reglas(a.alerta, a.alarma, not a.sin_autocierre)
    say("info", f"Simulación virtual: umbrales alerta={a.alerta:g} °C, alarma={a.alarma:g} °C · panel: http://127.0.0.1:{rc.PUERTO_HTTP}/")
    threading.Thread(target=reglas.vigilar, daemon=True).start()
    nodos = {}
    for i, (z, e) in enumerate(pares):
        nodos[z] = Nodo(z, e, reglas, a.base, a.periodo, a.perdida, (a.semilla or 0) + i); nodos[z].start()
        say("info", f"{z}: escenario '{e}'")
    say("info", "Comandos: zonaN fuego|alerta|normal|caer|volver · estado · salir  (Ctrl+C para terminar)")
    try:
        while not PARAR.is_set():
            try: linea = sys.stdin.readline()
            except KeyboardInterrupt: raise
            if not linea:                        # sin terminal interactiva: solo esperar
                time.sleep(1); continue
            p = linea.split()
            if not p: continue
            if p[0] == "salir": break
            if p[0] == "estado":
                for z, n in nodos.items():
                    zr = reglas.zona(z); say("info", f"{z}: T={n.T:.1f} °C nivel={zr.nivel} aspersor={zr.aspersor} nodo={'online' if n.conectado else 'OFFLINE'}")
                continue
            if len(p) == 2 and p[0] in nodos:
                n, acc = nodos[p[0]], p[1]
                if acc == "fuego": n.forzado = ("t", 45)
                elif acc == "alerta": n.forzado = ("t", (a.alerta + a.alarma) / 2)
                elif acc == "normal": n.forzado = ("t", a.base)
                elif acc == "caer": n.forzado = ("off",)
                elif acc == "volver": n.forzado = ("t", a.base)
                else: say("alerta", "Acciones: fuego, alerta, normal, caer, volver"); continue
                say("info", f"{p[0]}: {acc}")
            else: say("alerta", "Comando no reconocido.")
    except KeyboardInterrupt:
        pass
    PARAR.set(); say("info", "Simulación detenida.")
    if srv: srv.terminate()


if __name__ == "__main__":
    main()
