import json
import socket

HOST, PORT = "0.0.0.0", 5000
srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
srv.bind((HOST, PORT))
srv.listen()
print("Servidor en espera en el puerto", PORT)

try:
    while True:
        conn, addr = srv.accept()
        with conn:
            print("Conectado: ", addr)
            datos = conn.recv(1024)
            solicitud = json.loads(datos.decode("utf-8"))
            texto = solicitud["mensaje"]
            print("Mensaje recibido:", texto, flush=True)

            if texto.lower() == "salir":
                respuesta = {"respuesta": "Servidor cerrado"}
                conn.sendall(json.dumps(respuesta).encode("utf-8"))
                print("Cerrando servidor")
                break

            respuesta = {"respuesta": texto.upper()}
            conn.sendall(json.dumps(respuesta).encode("utf-8"))
finally:
    srv.close()