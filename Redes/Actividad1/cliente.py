import json
import socket

c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
c.connect(("127.0.0.1", 5000))
texto = input("Escribe un mensaje (o 'salir' para cerrar el servidor): ")
solicitud = {"mensaje": texto}
c.sendall(json.dumps(solicitud).encode("utf-8"))
respuesta = c.recv(1024)
datos_respuesta = json.loads(respuesta.decode("utf-8"))
print(datos_respuesta["respuesta"])
c.close()