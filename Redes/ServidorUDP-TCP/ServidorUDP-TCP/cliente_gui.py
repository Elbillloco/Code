"""
Práctica UC3 — Cliente TCP / UDP con interfaz gráfica (tkinter)

  - Se elige el protocolo: TCP (con conexión) o UDP (sin conexión)
  - El texto se escribe en la ventana en lugar de usar input() (Parte C)
  - Envía {"mensaje": "..."} y muestra la respuesta {"eco": ..., "longitud": n} (Parte D)
  - Cambiando la IP se conecta a otro equipo (Parte E)

Ejecutar:  python cliente_gui.py
(Puedes abrir varias ventanas del cliente a la vez, unas en TCP y otras en UDP.)
"""

import json
import queue
import socket
import threading
from datetime import datetime

import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox


def a_bytes(texto):
    """dict -> texto JSON -> bytes (lo que viaja por la red)."""
    cadena = json.dumps({"mensaje": texto}, ensure_ascii=False)
    return cadena, (cadena + "\n").encode("utf-8")


# ----------------------------------------------------------------------
# Lógica de red (independiente de la interfaz)
# ----------------------------------------------------------------------
class ClienteTCP:
    protocolo = "TCP"

    def __init__(self, eventos):
        self.eventos = eventos
        self.sock = None
        self.conectado = False

    def conectar(self, host, port):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)   # STREAM = TCP
        self.sock.settimeout(5)                    # para no quedarse colgado si no hay servidor
        self.sock.connect((host, port))            # aquí ocurre el 3-way handshake
        self.sock.settimeout(None)
        self.conectado = True
        threading.Thread(target=self._escuchar, daemon=True).start()

    def puerto_local(self):
        return self.sock.getsockname()[1] if self.sock else None

    def enviar(self, texto):
        cadena, datos = a_bytes(texto)
        self.sock.sendall(datos)                   # no se indica destino: ya hay conexión
        return cadena

    def _escuchar(self):
        buffer = ""
        try:
            while self.conectado:
                datos = self.sock.recv(1024)
                if not datos:
                    break
                buffer += datos.decode("utf-8")    # bytes -> texto
                while "\n" in buffer:
                    linea, buffer = buffer.split("\n", 1)
                    if linea.strip():
                        self.eventos.put(("respuesta", (linea, json.loads(linea))))
        except (OSError, json.JSONDecodeError):
            pass
        finally:
            if self.conectado:
                self.conectado = False
                self.eventos.put(("cerrado", None))

    def desconectar(self):
        self.conectado = False
        if self.sock:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.sock.close()
            self.sock = None


class ClienteUDP:
    """UDP no establece conexión: solo se crea el socket y se manda cada datagrama con sendto()."""
    protocolo = "UDP"

    def __init__(self, eventos):
        self.eventos = eventos
        self.sock = None
        self.destino = None
        self.conectado = False          # aquí significa "socket listo", no "conexión"

    def conectar(self, host, port):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)    # DGRAM = UDP
        self.sock.bind(("0.0.0.0", 0))  # el sistema asigna un puerto local libre
        self.destino = (host, port)     # no se contacta al servidor todavía
        self.conectado = True
        threading.Thread(target=self._escuchar, daemon=True).start()

    def puerto_local(self):
        return self.sock.getsockname()[1] if self.sock else None

    def enviar(self, texto):
        cadena, datos = a_bytes(texto)
        self.sock.sendto(datos, self.destino)      # cada envío lleva su destino
        return cadena

    def _escuchar(self):
        while self.conectado:
            try:
                datos, addr = self.sock.recvfrom(4096)
            except ConnectionResetError:
                # Windows avisa así cuando el datagrama llegó a un puerto sin servidor
                self.eventos.put(("inalcanzable", None))
                continue
            except OSError:
                break
            try:
                linea = datos.decode("utf-8").strip()
                self.eventos.put(("respuesta", (linea, json.loads(linea))))
            except json.JSONDecodeError:
                pass

    def desconectar(self):
        self.conectado = False
        if self.sock:
            self.sock.close()
            self.sock = None


# ----------------------------------------------------------------------
# Interfaz gráfica
# ----------------------------------------------------------------------
ESPERA_UDP_MS = 2000      # tiempo para considerar que un datagrama UDP no tuvo respuesta


class VentanaCliente(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Cliente TCP / UDP · Práctica UC3 S02")
        self.geometry("640x520")
        self.minsize(560, 420)

        self.eventos = queue.Queue()
        self.cliente = None
        self.pendientes = []          # ids de datagramas UDP que aún esperan respuesta
        self.contador = 0

        self._construir()
        self.after(100, self._revisar_eventos)
        self.protocol("WM_DELETE_WINDOW", self._cerrar)

    def _construir(self):
        # --- Conexión ---
        marco = ttk.LabelFrame(self, text="Conexión")
        marco.pack(fill="x", padx=10, pady=(10, 5))

        ttk.Label(marco, text="IP del servidor:").grid(row=0, column=0, padx=5, pady=5)
        self.var_host = tk.StringVar(value="127.0.0.1")
        ttk.Entry(marco, textvariable=self.var_host, width=16).grid(row=0, column=1)

        ttk.Label(marco, text="Puerto:").grid(row=0, column=2, padx=5)
        self.var_port = tk.StringVar(value="5000")
        ttk.Entry(marco, textvariable=self.var_port, width=8).grid(row=0, column=3)

        ttk.Label(marco, text="Protocolo:").grid(row=0, column=4, padx=5)
        self.var_proto = tk.StringVar(value="TCP")
        self.cmb_proto = ttk.Combobox(marco, textvariable=self.var_proto, width=6,
                                      state="readonly", values=["TCP", "UDP"])
        self.cmb_proto.grid(row=0, column=5)

        self.btn_conectar = ttk.Button(marco, text="Conectar", command=self._alternar)
        self.btn_conectar.grid(row=1, column=0, padx=5, pady=5, sticky="w")

        self.lbl_estado = ttk.Label(marco, text="● Desconectado", foreground="gray")
        self.lbl_estado.grid(row=1, column=1, columnspan=5, padx=5, sticky="w")

        # --- Conversación ---
        marco_chat = ttk.LabelFrame(self, text="Mensajes (JSON)")
        marco_chat.pack(fill="both", expand=True, padx=10, pady=5)
        self.txt = scrolledtext.ScrolledText(marco_chat, state="disabled",
                                             font=("Consolas", 10), wrap="word")
        self.txt.pack(fill="both", expand=True, padx=5, pady=5)
        self.txt.tag_config("tx", foreground="#0b5cad")
        self.txt.tag_config("rx", foreground="#1a7f37")
        self.txt.tag_config("res", foreground="#6f42c1", font=("Consolas", 10, "bold"))
        self.txt.tag_config("aviso", foreground="#b35900")
        self.txt.tag_config("sis", foreground="gray")

        # --- Envío ---
        marco_env = ttk.Frame(self)
        marco_env.pack(fill="x", padx=10, pady=(0, 10))
        self.var_msg = tk.StringVar()
        self.ent_msg = ttk.Entry(marco_env, textvariable=self.var_msg, state="disabled")
        self.ent_msg.pack(side="left", fill="x", expand=True)
        self.ent_msg.bind("<Return>", lambda e: self._enviar())
        self.btn_enviar = ttk.Button(marco_env, text="Enviar", command=self._enviar,
                                     state="disabled")
        self.btn_enviar.pack(side="left", padx=(5, 0))

    def _log(self, texto, tag="sis"):
        hora = datetime.now().strftime("%H:%M:%S")
        self.txt.configure(state="normal")
        self.txt.insert("end", f"[{hora}] {texto}\n", tag)
        self.txt.see("end")
        self.txt.configure(state="disabled")

    def _modo_conectado(self, si):
        estado = "normal" if si else "disabled"
        self.ent_msg.config(state=estado)
        self.btn_enviar.config(state=estado)
        self.cmb_proto.config(state="disabled" if si else "readonly")
        if si:
            if self.cliente.protocolo == "TCP":
                self.btn_conectar.config(text="Desconectar")
                self.lbl_estado.config(text="● Conectado (ESTABLISHED)", foreground="#1a7f37")
            else:
                self.btn_conectar.config(text="Cerrar socket")
                self.lbl_estado.config(text="● Socket UDP listo (sin conexión)",
                                       foreground="#0b5cad")
            self.ent_msg.focus()
        else:
            self.btn_conectar.config(text="Conectar")
            self.lbl_estado.config(text="● Desconectado", foreground="gray")
            self.pendientes.clear()

    def _alternar(self):
        if self.cliente and self.cliente.conectado:
            self.cliente.desconectar()
            self._log(f"[{self.cliente.protocolo}] Socket cerrado por el cliente")
            self._modo_conectado(False)
            return
        try:
            host, port = self.var_host.get().strip(), int(self.var_port.get())
        except ValueError:
            messagebox.showerror("Error", "El puerto debe ser un número")
            return

        clase = ClienteTCP if self.var_proto.get() == "TCP" else ClienteUDP
        self.cliente = clase(self.eventos)
        try:
            self.cliente.conectar(host, port)
        except (OSError, socket.timeout) as e:
            messagebox.showerror("No se pudo conectar",
                                 f"{e}\n\n¿Está el servidor encendido en TCP? "
                                 "¿El firewall lo bloquea?")
            return

        local = self.cliente.puerto_local()
        if clase is ClienteTCP:
            self._log(f"[TCP] Conectado a {host}:{port} desde el puerto local {local}")
        else:
            self._log(f"[UDP] Socket listo en el puerto local {local}. "
                      f"No se contactó al servidor: cada mensaje viajará solo a {host}:{port}")
        self._modo_conectado(True)

    def _enviar(self):
        texto = self.var_msg.get().strip()
        if not texto or not self.cliente or not self.cliente.conectado:
            return
        proto = self.cliente.protocolo
        try:
            enviado = self.cliente.enviar(texto)
        except OSError as e:
            self._log(f"[{proto}] Error al enviar: {e}", "aviso")
            return
        self._log(f"[{proto}] Enviado  → {enviado}", "tx")
        self.var_msg.set("")

        if proto == "UDP":
            self.contador += 1
            ident = self.contador
            self.pendientes.append(ident)
            self.after(ESPERA_UDP_MS, lambda: self._revisar_udp(ident))

    def _revisar_udp(self, ident):
        if ident in self.pendientes:
            self.pendientes.remove(ident)
            self._log(f"[UDP] Sin respuesta en {ESPERA_UDP_MS / 1000:.0f} s: el datagrama "
                      "pudo perderse. UDP no confirma ni reenvía.", "aviso")

    def _revisar_eventos(self):
        try:
            while True:
                tipo, datos = self.eventos.get_nowait()
                proto = self.cliente.protocolo if self.cliente else ""
                if tipo == "respuesta":
                    if self.pendientes:
                        self.pendientes.pop(0)
                    linea, resp = datos
                    self._log(f"[{proto}] Recibido ← {linea}", "rx")
                    self._log(f"   eco: {resp.get('eco')}   ·   longitud: {resp.get('longitud')}",
                              "res")
                elif tipo == "inalcanzable":
                    if self.pendientes:
                        self.pendientes.pop(0)
                    self._log("[UDP] El sistema avisó que el puerto destino no tiene servidor "
                              "(mensaje ICMP 'puerto inalcanzable')", "aviso")
                elif tipo == "cerrado":
                    self._log("[TCP] El servidor cerró la conexión", "aviso")
                    self._modo_conectado(False)
        except queue.Empty:
            pass
        self.after(100, self._revisar_eventos)

    def _cerrar(self):
        if self.cliente:
            self.cliente.desconectar()
        self.destroy()


if __name__ == "__main__":
    VentanaCliente().mainloop()
