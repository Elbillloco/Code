"""Servidor central: UDP (lecturas) + TCP (eventos/consultas/comandos) + HTTP (API y panel).

Flujo:
  sensor/puente --UDP--> lecturas  ┐
  puente        --TCP--> eventos   ├-> SQLite (datos/central.db) -> API HTTP / panel web
  clientes      --TCP--> consultas ┘
  HTTP o TCP "comando" -> se publica por MQTT (si hay broker) hacia el aspersor

Uso:  python servidor_central.py [--sin-mqtt]
"""
import argparse
import json
import socket
import socketserver
import sqlite3
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import red_config as rc
import os

BLOQUEO = threading.Lock()
LOG_CONEXIONES = deque(maxlen=200)          # registro de conexiones para el panel
ESTADO = {}                                  # última lectura/estado por zona
STATS = {"udp_recibidos": 0, "udp_invalidos": 0, "udp_perdidos": 0, "udp_desordenados": 0,
         "udp_duplicados": 0, "tcp_conexiones": 0, "tcp_mensajes": 0, "tcp_errores": 0,
         "http_peticiones": 0, "inicio": time.time()}
SEQ = {}                                     # zona -> (mayor seq recibida, set de vistas)
MQTT = {"cliente": None}                     # cliente MQTT opcional para comandos
PENDIENTES = {}                              # zona -> órdenes en cola para nodos virtuales (modo sin broker)


def ahora():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def log(proto, origen, texto):
    with BLOQUEO:
        LOG_CONEXIONES.appendleft({"hora": ahora(), "proto": proto, "origen": origen, "detalle": texto})
    print(f"[{time.strftime('%H:%M:%S')}] {proto:4} {origen:21} {texto}", flush=True)


# ---------------------------------------------------------------- base de datos
def bd():
    c = sqlite3.connect(rc.BD_RUTA, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def iniciar_bd():
    os.makedirs(rc.CARPETA_DATOS, exist_ok=True)
    with bd() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS lecturas(id INTEGER PRIMARY KEY, fecha TEXT, zona TEXT,
            temperatura REAL, humedad REAL, seq INTEGER, origen TEXT);
        CREATE TABLE IF NOT EXISTS eventos(id INTEGER PRIMARY KEY, fecha TEXT, zona TEXT,
            tipo TEXT, valor TEXT, origen TEXT);
        CREATE TABLE IF NOT EXISTS comandos(id INTEGER PRIMARY KEY, fecha TEXT, zona TEXT,
            orden TEXT, origen TEXT, resultado TEXT);
        """)


# ---------------------------------------------------------------- MQTT opcional
def iniciar_mqtt():
    try:
        import paho.mqtt.client as mqtt
        import config
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="servidor_central")
        c.connect(config.BROKER_HOST, config.BROKER_PORT, keepalive=15)
        c.loop_start()
        MQTT["cliente"] = c
        log("MQTT", "-", f"conectado a {config.BROKER_HOST}:{config.BROKER_PORT} (para comandos al aspersor)")
    except Exception as e:  # sin paho o sin broker: el servidor sigue funcionando
        log("MQTT", "-", f"sin broker ({e.__class__.__name__}); los comandos quedarán registrados sin enviarse")


def enviar_comando(zona, orden, origen):
    if orden not in ("abrir", "cerrar"):
        return False, "orden inválida (use abrir o cerrar)"
    resultado = "registrado (sin broker)"
    ok = False
    if MQTT["cliente"] is None:
        with BLOQUEO:                                   # modo virtual: el nodo consulta sus órdenes por TCP
            PENDIENTES.setdefault(zona, []).append(orden)
        resultado = "en cola para el nodo virtual"
    if MQTT["cliente"] is not None:
        import config
        info = MQTT["cliente"].publish(f"{config.PROYECTO}/{zona}/{config.ASPERSOR}/comando", orden, qos=1)
        ok = info.rc == 0
        resultado = "publicado por MQTT" if ok else f"fallo MQTT rc={info.rc}"
    with bd() as c:
        c.execute("INSERT INTO comandos(fecha,zona,orden,origen,resultado) VALUES(?,?,?,?,?)",
                  (ahora(), zona, orden, origen, resultado))
    return ok or MQTT["cliente"] is None, resultado


# ---------------------------------------------------------------- UDP
def registrar_secuencia(zona, seq, sid=0):
    """Detecta pérdida, desorden y duplicados con el número de secuencia por zona."""
    with BLOQUEO:
        clave = (zona, sid)     # sid = identificador de sesión del emisor: si se reinicia, la secuencia empieza de nuevo
        mayor, vistas = SEQ.get(clave, (None, set()))
        if seq in vistas:
            STATS["udp_duplicados"] += 1
            return "duplicado"
        estado = "ok"
        if mayor is not None and seq > mayor + 1:
            STATS["udp_perdidos"] += seq - mayor - 1     # huecos (si luego llegan, se descuentan)
            estado = f"hueco de {seq - mayor - 1}"
        elif mayor is not None and seq < mayor:
            STATS["udp_desordenados"] += 1
            STATS["udp_perdidos"] = max(0, STATS["udp_perdidos"] - 1)   # llegó tarde: no estaba perdido
            estado = "desordenado"
        vistas.add(seq)
        if len(vistas) > 5000:
            vistas.discard(min(vistas))
        SEQ[clave] = (seq if mayor is None else max(mayor, seq), vistas)
        return estado


def servidor_udp():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((rc.ESCUCHA_HOST, rc.PUERTO_UDP))
    log("UDP", "-", f"escuchando en {rc.ESCUCHA_HOST}:{rc.PUERTO_UDP}")
    vistos = set()
    while True:
        datos, addr = s.recvfrom(2048)
        origen = f"{addr[0]}:{addr[1]}"
        try:
            m = json.loads(datos.decode("utf-8"))
            if m.get("op") == "ping":                                  # prueba de conectividad
                s.sendto(b'{"ok":true,"pong":true}', addr)
                log("UDP", origen, "ping -> pong")
                continue
            zona = str(m["zona"]); t = float(m["t"]); seq = int(m["seq"]); sid = int(m.get("sid", 0))
            h = None if m.get("h") is None else float(m["h"])
            if not (-40 <= t <= 125):
                raise ValueError("temperatura fuera de rango")
        except (ValueError, KeyError, TypeError, UnicodeDecodeError) as e:
            with BLOQUEO:
                STATS["udp_invalidos"] += 1
            log("UDP", origen, f"datagrama inválido descartado ({e.__class__.__name__})")
            continue
        estado_seq = registrar_secuencia(zona, seq, sid)
        if estado_seq == "duplicado":
            continue
        if addr[0] not in vistos:
            vistos.add(addr[0]); log("UDP", origen, "nuevo origen de datos")
        with BLOQUEO:
            STATS["udp_recibidos"] += 1
            e = ESTADO.setdefault(zona, {})
            if estado_seq != "desordenado":      # un dato viejo no debe pisar al más reciente
                e.update(temperatura=t, humedad=h, ultima_lectura=ahora(), seq=seq, origen=origen)
        with bd() as c:
            c.execute("INSERT INTO lecturas(fecha,zona,temperatura,humedad,seq,origen) VALUES(?,?,?,?,?,?)",
                      (ahora(), zona, t, h, seq, origen))
        if estado_seq != "ok":
            log("UDP", origen, f"{zona} seq={seq} {estado_seq}")


# ---------------------------------------------------------------- TCP
def procesar_tcp(m, origen):
    op = m.get("op")
    if op == "ping":
        return {"ok": True, "pong": True}
    if op == "evento":
        zona, tipo, valor = str(m["zona"]), str(m["tipo"]), str(m.get("valor", ""))
        with BLOQUEO:
            e = ESTADO.setdefault(zona, {})
            if tipo == "alerta":
                e["nivel"] = valor
            elif tipo == "aspersor":
                e["aspersor"] = valor
            elif tipo == "nodo":
                e["nodo"] = valor
        with bd() as c:
            c.execute("INSERT INTO eventos(fecha,zona,tipo,valor,origen) VALUES(?,?,?,?,?)",
                      (ahora(), zona, tipo, valor, origen))
        return {"ok": True, "guardado": True}
    if op == "consulta":
        return {"ok": True, "datos": consultar(m.get("que", "estado"), m.get("zona"), int(m.get("n", 10)))}
    if op == "pendientes":                       # un nodo virtual recoge sus órdenes (equivale a suscribirse al tópico de comando)
        with BLOQUEO:
            ordenes = PENDIENTES.pop(str(m["zona"]), [])
        return {"ok": True, "ordenes": ordenes}
    if op == "comando":
        if m.get("token") != rc.TOKEN:
            return {"ok": False, "error": "token inválido"}
        ok, res = enviar_comando(str(m["zona"]), str(m["orden"]), origen)
        return {"ok": ok, "resultado": res}
    return {"ok": False, "error": f"operación desconocida: {op!r}"}


class ManejadorTCP(socketserver.StreamRequestHandler):
    def handle(self):
        origen = f"{self.client_address[0]}:{self.client_address[1]}"
        with BLOQUEO:
            STATS["tcp_conexiones"] += 1
        log("TCP", origen, "conexión abierta")
        self.request.settimeout(rc.TIMEOUT_TCP_S)
        try:
            while True:
                linea = self.rfile.readline(rc.MAX_LINEA + 1)
                if not linea:
                    break
                if len(linea) > rc.MAX_LINEA:
                    self.responder({"ok": False, "error": "mensaje demasiado largo"}); break
                try:
                    m = json.loads(linea.decode("utf-8"))
                    if not isinstance(m, dict):
                        raise ValueError("se esperaba un objeto JSON")
                    resp = procesar_tcp(m, origen)
                    with BLOQUEO:
                        STATS["tcp_mensajes"] += 1
                except (ValueError, KeyError, TypeError, UnicodeDecodeError) as e:
                    with BLOQUEO:
                        STATS["tcp_errores"] += 1
                    resp = {"ok": False, "error": f"mensaje inválido: {e.__class__.__name__}: {e}"}
                self.responder(resp)
        except socket.timeout:
            log("TCP", origen, f"inactivo {rc.TIMEOUT_TCP_S}s: cerrando")
        except (ConnectionResetError, BrokenPipeError):
            log("TCP", origen, "conexión interrumpida por el cliente")
        log("TCP", origen, "conexión cerrada")

    def responder(self, obj):
        self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))


class ServidorTCP(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


# ---------------------------------------------------------------- consultas (TCP y HTTP)
def consultar(que, zona=None, n=10):
    n = max(1, min(n, 500))
    if que == "estado":
        with BLOQUEO:
            return json.loads(json.dumps(ESTADO))
    if que in ("lecturas", "eventos", "comandos"):
        sql = f"SELECT * FROM {que}"
        args = []
        if zona:
            sql += " WHERE zona=?"; args.append(zona)
        sql += " ORDER BY id DESC LIMIT ?"; args.append(n)
        with bd() as c:
            return [dict(r) for r in c.execute(sql, args)]
    if que == "red":
        with BLOQUEO:
            s = dict(STATS)
            s["segundos_activo"] = int(time.time() - s.pop("inicio"))
            esperados = s["udp_recibidos"] + s["udp_perdidos"]
            s["udp_pct_perdida"] = round(100 * s["udp_perdidos"] / esperados, 1) if esperados else 0.0
            return {"stats": s, "puertos": {"udp": rc.PUERTO_UDP, "tcp": rc.PUERTO_TCP, "http": rc.PUERTO_HTTP},
                    "conexiones": list(LOG_CONEXIONES)[:30]}
    raise ValueError(f"consulta desconocida: {que}")


# ---------------------------------------------------------------- HTTP
PANEL = """<!doctype html><html lang="es"><meta charset="utf-8"><title>Panel de red - Aspersores</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{font:14px Arial,sans-serif;margin:16px;background:#f6f6f4;color:#222}h1{font-size:20px}
.g{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}
.c{background:#fff;border:1px solid #ddd;border-radius:8px;padding:12px}.c h2{font-size:15px;margin:0 0 8px}
.n{font-size:30px;font-weight:bold}.sin_datos{color:#868e96}.normal{color:#2b8a3e}.alerta{color:#e67700}.alarma{color:#c92a2a}
table{border-collapse:collapse;width:100%;font-size:12px}td,th{border-bottom:1px solid #eee;padding:3px 6px;text-align:left}
button{padding:6px 10px;margin-right:6px}small{color:#666}</style>
<h1>Panel de monitoreo de red - Aspersores <small id="hora"></small></h1>
<div class="g" id="zonas"></div><br>
<div class="g"><div class="c"><h2>Tráfico y estadísticas</h2><table id="stats"></table></div>
<div class="c"><h2>Registro de conexiones</h2><table id="con"></table></div></div>
<script>
const t=localStorage;async function j(u){return (await fetch(u)).json()}
async function cmd(z,o){const k=prompt('Clave de control:');if(!k)return;
 const r=await fetch('/api/comando',{method:'POST',headers:{'Content-Type':'application/json','X-Token':k},body:JSON.stringify({zona:z,orden:o})});
 alert(JSON.stringify(await r.json()))}
async function ref(){try{const e=await j('/api/estado'),r=await j('/api/red');
 document.getElementById('hora').textContent=new Date().toLocaleTimeString();
 document.getElementById('zonas').innerHTML=Object.entries(e).map(([z,v])=>`<div class="c"><h2>${z}</h2>
 <div class="n ${v.nivel||'normal'}">${v.temperatura??'--'} &deg;C</div>
 Humedad: ${v.humedad??'--'} %<br>Nivel: <b class="${v.nivel||'normal'}">${(v.nivel||'normal').toUpperCase().replace('_',' ')}</b><br>
 Aspersor: <b>${v.aspersor||'?'}</b> &middot; Nodo: <b class="${v.nodo==='offline'?'alarma':'normal'}">${v.nodo||'?'}</b><br><small>&Uacute;ltima lectura: ${v.ultima_lectura||'-'}</small><br><br>
 <button onclick="cmd('${z}','abrir')">Abrir</button><button onclick="cmd('${z}','cerrar')">Cerrar</button></div>`).join('')||'<div class="c">Sin datos todav&iacute;a</div>';
 const s=r.stats;document.getElementById('stats').innerHTML=Object.entries(s).map(([k,v])=>`<tr><td>${k}</td><td><b>${v}</b></td></tr>`).join('')+
 `<tr><td>puertos</td><td>UDP ${r.puertos.udp} / TCP ${r.puertos.tcp} / HTTP ${r.puertos.http}</td></tr>`;
 document.getElementById('con').innerHTML='<tr><th>Hora</th><th>Proto</th><th>Origen</th><th>Detalle</th></tr>'+r.conexiones.map(c=>`<tr><td>${c.hora.slice(11)}</td><td>${c.proto}</td><td>${c.origen}</td><td>${c.detalle}</td></tr>`).join('')}catch(x){}}
ref();setInterval(ref,2000)</script></html>"""


class ManejadorHTTP(BaseHTTPRequestHandler):
    server_version = "AspersoresHTTP/1.0"

    def log_message(self, fmt, *args):
        log("HTTP", f"{self.client_address[0]}:{self.client_address[1]}", fmt % args)

    def enviar(self, codigo, cuerpo, tipo="application/json; charset=utf-8"):
        datos = cuerpo.encode("utf-8") if isinstance(cuerpo, str) else cuerpo
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(datos)))
        self.end_headers()
        self.wfile.write(datos)

    def do_GET(self):
        with BLOQUEO:
            STATS["http_peticiones"] += 1
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path in ("/", "/panel"):
                return self.enviar(200, PANEL, "text/html; charset=utf-8")
            rutas = {"/api/estado": "estado", "/api/lecturas": "lecturas", "/api/eventos": "eventos",
                     "/api/comandos": "comandos", "/api/red": "red"}
            if u.path in rutas:
                datos = consultar(rutas[u.path], q.get("zona", [None])[0], int(q.get("n", ["10"])[0]))
                return self.enviar(200, json.dumps(datos, ensure_ascii=False))
            self.enviar(404, json.dumps({"ok": False, "error": "ruta no encontrada"}))
        except (ValueError, sqlite3.Error) as e:
            self.enviar(400, json.dumps({"ok": False, "error": str(e)}))

    def do_POST(self):
        with BLOQUEO:
            STATS["http_peticiones"] += 1
        if urlparse(self.path).path != "/api/comando":
            return self.enviar(404, json.dumps({"ok": False, "error": "ruta no encontrada"}))
        if self.headers.get("X-Token") != rc.TOKEN:
            return self.enviar(401, json.dumps({"ok": False, "error": "token inválido"}))
        try:
            largo = int(self.headers.get("Content-Length", "0"))
            if largo > rc.MAX_LINEA:
                raise ValueError("cuerpo demasiado grande")
            m = json.loads(self.rfile.read(largo).decode("utf-8"))
            ok, res = enviar_comando(str(m["zona"]), str(m["orden"]), self.client_address[0])
            self.enviar(200 if ok else 400, json.dumps({"ok": ok, "resultado": res}))
        except (ValueError, KeyError, TypeError) as e:
            self.enviar(400, json.dumps({"ok": False, "error": f"petición inválida: {e}"}))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sin-mqtt", action="store_true", help="no conectar a Mosquitto (solo UDP/TCP/HTTP)")
    a = ap.parse_args()
    iniciar_bd()
    if not a.sin_mqtt:
        iniciar_mqtt()
    threading.Thread(target=servidor_udp, daemon=True).start()
    tcp = ServidorTCP((rc.ESCUCHA_HOST, rc.PUERTO_TCP), ManejadorTCP)
    threading.Thread(target=tcp.serve_forever, daemon=True).start()
    log("TCP", "-", f"escuchando en {rc.ESCUCHA_HOST}:{rc.PUERTO_TCP}")
    http = ThreadingHTTPServer((rc.ESCUCHA_HOST, rc.PUERTO_HTTP), ManejadorHTTP)
    log("HTTP", "-", f"panel en http://127.0.0.1:{rc.PUERTO_HTTP}/")
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor detenido.")


if __name__ == "__main__":
    main()
