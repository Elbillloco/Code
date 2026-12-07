"""
Práctica UC3 — Servidor TCP / UDP con interfaz gráfica (tkinter)

Se elige el protocolo en la ventana: TCP, UDP o ambos a la vez en el mismo puerto
(TCP 5000 y UDP 5000 pueden convivir porque son protocolos distintos).

Cubre las partes de la práctica:
  A. Servidor TCP básico (socket, bind, listen, accept, recv, sendall)
  B. Botón para ejecutar netstat y ver los estados del puerto (LISTENING, ESTABLISHED, TIME_WAIT...)
  C. Atiende varios clientes: accept() dentro de un ciclo while True, un hilo por cliente
  D. Protocolo JSON: recibe {"mensaje": ...} y responde {"eco": ..., "longitud": n}

Ejecutar:  python servidor_gui.py
"""

import json
import platform
import queue
import socket
import subprocess
import threading
from datetime import datetime

import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox


# ----------------------------------------------------------------------
# Lógica de red (independiente de la interfaz)
# ----------------------------------------------------------------------
def procesar_mensaje(texto_json):
    """Recibe el texto JSON del cliente y devuelve el diccionario de respuesta."""
    try:
        datos = json.loads(texto_json)
        mensaje = str(datos.get("mensaje", ""))
    except (json.JSONDecodeError, AttributeError):
        # Si el cliente manda texto plano (versión de la Parte A), también se atiende
        mensaje = texto_json
    return {"eco": mensaje.upper(), "longitud": len(mensaje)}


class ServidorTCP:
    """Servidor TCP que atiende varios clientes. Comunica eventos por una cola."""

    def __init__(self, host, port, eventos):
        self.host = host
        self.port = port
        self.eventos = eventos            # queue.Queue con tuplas (tipo, datos)
        self.srv = None
        self.activo = False
        self.clientes = {}                # addr -> socket
        self.lock = threading.Lock()

    def iniciar(self):
        # Esta parte queda FUERA del ciclo: el socket se crea y se enlaza una sola vez
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind((self.host, self.port))
        self.srv.listen()
        self.activo = True
        threading.Thread(target=self._aceptar, daemon=True).start()
        self.eventos.put(("log", f"Servidor TCP en espera en {self.host}:{self.port}"))

    def _aceptar(self):
        while self.activo:                # Parte C: accept() dentro del ciclo
            try:
                conn, addr = self.srv.accept()
            except OSError:
                break                     # el socket se cerró al detener el servidor
            with self.lock:
                self.clientes[addr] = conn
            self.eventos.put(("conectado", addr))
            threading.Thread(target=self._atender, args=(conn, addr), daemon=True).start()

    def _atender(self, conn, addr):
        buffer = ""
        try:
            while self.activo:
                datos = conn.recv(1024)
                if not datos:             # el cliente cerró la conexión
                    break
                buffer += datos.decode("utf-8")

                # Cada mensaje termina en "\n". Si no trae "\n" (cliente de consola),
                # se intenta procesar el bloque completo tal cual.
                if "\n" in buffer:
                    *mensajes, buffer = buffer.split("\n")
                else:
                    mensajes, buffer = [buffer], ""

                for texto in mensajes:
                    if not texto.strip():
                        continue
                    respuesta = procesar_mensaje(texto)
                    salida = json.dumps(respuesta, ensure_ascii=False)
                    conn.sendall((salida + "\n").encode("utf-8"))
                    self.eventos.put(("mensaje", (addr, texto, salida, "TCP")))
        except (ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            conn.close()
            with self.lock:
                self.clientes.pop(addr, None)
            self.eventos.put(("desconectado", addr))

    def detener(self):
        self.activo = False
        with self.lock:
            for conn in self.clientes.values():
                try:
                    conn.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                conn.close()
            self.clientes.clear()
        if self.srv:
            self.srv.close()
        self.eventos.put(("log", "Servidor TCP detenido"))


class ServidorUDP:
    """Servidor UDP: no hay listen() ni accept(); cada datagrama llega solo con recvfrom()."""

    def __init__(self, host, port, eventos):
        self.host = host
        self.port = port
        self.eventos = eventos
        self.srv = None
        self.activo = False
        self.vistos = set()               # direcciones que ya enviaron algo

    def iniciar(self):
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)   # DGRAM = UDP
        self.srv.bind((self.host, self.port))
        self.activo = True
        threading.Thread(target=self._recibir, daemon=True).start()
        self.eventos.put(("log", f"Servidor UDP esperando datagramas en {self.host}:{self.port}"))

    def _recibir(self):
        while self.activo:
            try:
                datos, addr = self.srv.recvfrom(4096)   # devuelve datos Y quién los mandó
            except ConnectionResetError:
                continue      # Windows: un cliente anterior ya cerró su puerto; se ignora
            except OSError:
                break         # el socket se cerró al detener el servidor
            if addr not in self.vistos:
                self.vistos.add(addr)
                self.eventos.put(("visto_udp", addr))
            texto = datos.decode("utf-8").strip()
            respuesta = procesar_mensaje(texto)
            salida = json.dumps(respuesta, ensure_ascii=False)
            self.srv.sendto((salida + "\n").encode("utf-8"), addr)    # se indica el destino
            self.eventos.put(("mensaje", (addr, texto, salida, "UDP")))

    def detener(self):
        self.activo = False
        if self.srv:
            self.srv.close()
        self.eventos.put(("log", "Servidor UDP detenido"))


def ejecutar_netstat(port):
    """Parte B: devuelve las líneas de netstat que mencionan el puerto."""
    if platform.system() == "Windows":
        cmd = "netstat -ano"
    else:
        cmd = "netstat -an 2>/dev/null || ss -tan"
    try:
        salida = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                                timeout=10).stdout
    except Exception as e:
        return f"No se pudo ejecutar netstat: {e}"
    lineas = [l for l in salida.splitlines() if f":{port}" in l or f".{port} " in l]
    encabezado = f"> netstat (filtrado por el puerto {port})\n"
    return encabezado + ("\n".join(lineas) if lineas else "(sin resultados para ese puerto)")


# ----------------------------------------------------------------------
# Interfaz gráfica
# ----------------------------------------------------------------------
class VentanaServidor(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Servidor TCP / UDP · Práctica UC3 S02")
        self.geometry("760x560")
        self.minsize(640, 480)

        self.eventos = queue.Queue()
        self.servidores = []
        self.total_mensajes = 0

        self._construir()
        self.after(100, self._revisar_eventos)
        self.protocol("WM_DELETE_WINDOW", self._cerrar)

    def _construir(self):
        # --- Configuración ---
        marco_cfg = ttk.LabelFrame(self, text="Configuración")
        marco_cfg.pack(fill="x", padx=10, pady=(10, 5))

        ttk.Label(marco_cfg, text="Host:").grid(row=0, column=0, padx=5, pady=5)
        self.var_host = tk.StringVar(value="0.0.0.0")
        ttk.Entry(marco_cfg, textvariable=self.var_host, width=15).grid(row=0, column=1)

        ttk.Label(marco_cfg, text="Puerto:").grid(row=0, column=2, padx=5)
        self.var_port = tk.StringVar(value="5000")
        ttk.Entry(marco_cfg, textvariable=self.var_port, width=8).grid(row=0, column=3)

        ttk.Label(marco_cfg, text="Protocolo:").grid(row=0, column=4, padx=5)
        self.var_proto = tk.StringVar(value="TCP")
        self.cmb_proto = ttk.Combobox(marco_cfg, textvariable=self.var_proto, width=10,
                                      state="readonly", values=["TCP", "UDP", "TCP + UDP"])
        self.cmb_proto.grid(row=0, column=5)

        self.btn_iniciar = ttk.Button(marco_cfg, text="▶ Iniciar", command=self._iniciar)
        self.btn_iniciar.grid(row=1, column=0, padx=5, pady=5, sticky="w")
        self.btn_detener = ttk.Button(marco_cfg, text="■ Detener", command=self._detener,
                                      state="disabled")
        self.btn_detener.grid(row=1, column=1, padx=5, sticky="w")
        ttk.Button(marco_cfg, text="netstat", command=self._netstat).grid(row=1, column=2,
                                                                          padx=5, sticky="w")

        self.lbl_estado = ttk.Label(marco_cfg, text="● Detenido", foreground="gray")
        self.lbl_estado.grid(row=1, column=3, columnspan=3, padx=10, sticky="w")

        ttk.Label(marco_cfg, text=f"IP de este equipo: {self._ip_local()}",
                  foreground="gray").grid(row=2, column=0, columnspan=6, sticky="w", padx=5)

        # --- Cuerpo: clientes + registro ---
        cuerpo = ttk.PanedWindow(self, orient="horizontal")
        cuerpo.pack(fill="both", expand=True, padx=10, pady=5)

        marco_cli = ttk.LabelFrame(cuerpo, text="Clientes conectados")
        self.lista_clientes = tk.Listbox(marco_cli, width=24)
        self.lista_clientes.pack(fill="both", expand=True, padx=5, pady=5)
        cuerpo.add(marco_cli, weight=1)

        marco_log = ttk.LabelFrame(cuerpo, text="Registro")
        self.txt_log = scrolledtext.ScrolledText(marco_log, state="disabled",
                                                 font=("Consolas", 10), wrap="word")
        self.txt_log.pack(fill="both", expand=True, padx=5, pady=5)
        self.txt_log.tag_config("con", foreground="#1a7f37")
        self.txt_log.tag_config("des", foreground="#b35900")
        self.txt_log.tag_config("rx", foreground="#0b5cad")
        self.txt_log.tag_config("tx", foreground="#6f42c1")
        self.txt_log.tag_config("sis", foreground="gray")
        cuerpo.add(marco_log, weight=3)

        # --- Barra inferior ---
        barra = ttk.Frame(self)
        barra.pack(fill="x", padx=10, pady=(0, 10))
        self.lbl_stats = ttk.Label(barra, text="Clientes atendidos: 0 · Mensajes: 0")
        self.lbl_stats.pack(side="left")
        ttk.Button(barra, text="Limpiar registro", command=self._limpiar).pack(side="right")
        self.total_clientes = 0

    # --- utilidades ---
    @staticmethod
    def _ip_local():
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))   # no envía nada, solo elige la interfaz de salida
            ip = s.getsockname()[0]
            s.close()
            return ip
        except OSError:
            return "127.0.0.1"

    def _log(self, texto, tag="sis"):
        hora = datetime.now().strftime("%H:%M:%S")
        self.txt_log.configure(state="normal")
        self.txt_log.insert("end", f"[{hora}] {texto}\n", tag)
        self.txt_log.see("end")
        self.txt_log.configure(state="disabled")

    def _limpiar(self):
        self.txt_log.configure(state="normal")
        self.txt_log.delete("1.0", "end")
        self.txt_log.configure(state="disabled")

    def _actualizar_stats(self):
        self.lbl_stats.config(
            text=f"Clientes atendidos: {self.total_clientes} · Mensajes: {self.total_mensajes}")

    # --- acciones ---
    def _iniciar(self):
        try:
            port = int(self.var_port.get())
        except ValueError:
            messagebox.showerror("Error", "El puerto debe ser un número")
            return
        host, proto = self.var_host.get().strip(), self.var_proto.get()
        clases = {"TCP": [ServidorTCP], "UDP": [ServidorUDP],
                  "TCP + UDP": [ServidorTCP, ServidorUDP]}[proto]
        try:
            for clase in clases:
                srv = clase(host, port, self.eventos)
                srv.iniciar()
                self.servidores.append(srv)
        except OSError as e:
            messagebox.showerror("No se pudo iniciar", f"{e}\n\n¿El puerto ya está en uso?")
            self._detener()
            return
        self.btn_iniciar.config(state="disabled")
        self.btn_detener.config(state="normal")
        self.cmb_proto.config(state="disabled")
        textos = {"TCP": "● TCP escuchando (LISTENING)",
                  "UDP": "● UDP recibiendo (sin estado)",
                  "TCP + UDP": "● TCP LISTENING + UDP recibiendo"}
        self.lbl_estado.config(text=textos[proto], foreground="#1a7f37")

    def _detener(self):
        for srv in self.servidores:
            srv.detener()
        self.servidores = []
        self.lista_clientes.delete(0, "end")
        self.btn_iniciar.config(state="normal")
        self.btn_detener.config(state="disabled")
        self.cmb_proto.config(state="readonly")
        self.lbl_estado.config(text="● Detenido", foreground="gray")

    def _netstat(self):
        port = self.var_port.get().strip()
        self._log("Ejecutando netstat...", "sis")

        def tarea():
            self.eventos.put(("netstat", ejecutar_netstat(port)))
        threading.Thread(target=tarea, daemon=True).start()

    # --- eventos que llegan desde los hilos de red ---
    def _revisar_eventos(self):
        try:
            while True:
                tipo, datos = self.eventos.get_nowait()
                if tipo == "log":
                    self._log(datos)
                elif tipo == "conectado":
                    self.total_clientes += 1
                    self.lista_clientes.insert("end", f"TCP {datos[0]}:{datos[1]}")
                    self._log(f"[TCP] Conectado (3-way handshake completo): {datos}", "con")
                elif tipo == "desconectado":
                    texto = f"TCP {datos[0]}:{datos[1]}"
                    elementos = self.lista_clientes.get(0, "end")
                    if texto in elementos:
                        self.lista_clientes.delete(elementos.index(texto))
                    self._log(f"[TCP] Desconectado: {datos}", "des")
                elif tipo == "visto_udp":
                    # UDP no tiene conexión: solo sabemos que esta dirección mandó algo
                    self.total_clientes += 1
                    self.lista_clientes.insert("end", f"UDP {datos[0]}:{datos[1]}")
                    self._log(f"[UDP] Primer datagrama de {datos} (sin conexión previa)", "con")
                elif tipo == "mensaje":
                    addr, recibido, enviado, proto = datos
                    self.total_mensajes += 1
                    self._log(f"[{proto}] {addr[0]}:{addr[1]} → {recibido}", "rx")
                    self._log(f"[{proto}] respuesta ← {enviado}", "tx")
                elif tipo == "netstat":
                    self._log(datos, "sis")
                self._actualizar_stats()
        except queue.Empty:
            pass
        self.after(100, self._revisar_eventos)

    def _cerrar(self):
        for srv in self.servidores:
            srv.detener()
        self.destroy()


if __name__ == "__main__":
    VentanaServidor().mainloop()
