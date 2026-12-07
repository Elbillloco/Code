# Catálogo de videojuegos — Manual de uso y explicación del código

Aplicación en 5 partes:

| # | Parte | Tecnología | Dónde está |
|---|-------|-----------|------------|
| 1 | API REST | Python + Django | `backend/` |
| 2 | Interfaz gráfica | Java Swing | `cliente-java/` |
| 3 | Intercambio y respaldo de datos | JSON | La API y el cliente hablan JSON; la API guarda `backend/data/videojuegos.json` |
| 4 | Base de datos | MySQL | `sql/schema.sql` + modelo de Django |
| 5 | CRUD | Crear, Leer, Actualizar, Eliminar | Botones en Swing → endpoints en Django → tabla en MySQL |

La entidad es una sola, **Videojuego**, con los campos `id`, `nombre`, `descripcion`, `precio_promedio` y `plataforma`.

---

## 1. Cómo funciona (visión general)

```
 ┌────────────────────┐   HTTP + JSON    ┌─────────────────────┐   SQL    ┌─────────┐
 │  Cliente Java Swing│ ───────────────► │  API Django (Python)│ ───────► │  MySQL  │
 │  (ventana, botones)│ ◄─────────────── │  http://127.0.0.1:8000        │ ◄─────── │
 └────────────────────┘                  └──────────┬──────────┘          └─────────┘
                                                    │ después de cada cambio
                                                    ▼
                                        backend/data/videojuegos.json
```

- El **cliente Java nunca toca MySQL**. Solo manda peticiones HTTP con JSON a la API.
- La **API** valida los datos, los guarda en MySQL y después actualiza el archivo JSON de respaldo.
- **MySQL es la fuente principal.** El JSON es una copia que se puede exportar o importar con los botones de la ventana.

---

## 2. Requisitos

- **Python 3.10+** y `pip`
- **MySQL 8** (o MariaDB) funcionando en tu equipo
- **Java 11+** (JDK). Para NetBeans/Maven o para compilar con `javac`

El cliente Java **no usa librerías externas** (ni Gson ni Jackson): trae su propio lector de JSON mínimo (`Json.java`), así que no hace falta descargar nada.

---

## 3. Instalación paso a paso

### 3.1 Crear la base de datos en MySQL

Ejecuta el script `sql/schema.sql` (en MySQL Workbench o en terminal):

```bash
mysql -u root -p < sql/schema.sql
```

Solo crea la base `catalogo_videojuegos`. **La tabla la crea Django** en el paso 3.3.

### 3.2 Preparar el entorno de Python

Desde la carpeta `backend/`:

```bash
python -m venv venv

# Windows (PowerShell):
venv\Scripts\Activate.ps1
# Windows (cmd):
venv\Scripts\activate.bat
# Linux / macOS:
source venv/bin/activate

pip install -r requirements.txt
```

Configura la conexión a MySQL con variables de entorno (así no escribes tu contraseña en el código):

```bash
# Windows (PowerShell):
$env:DB_PASSWORD = "tu_contraseña"
# Windows (cmd):
set DB_PASSWORD=tu_contraseña
# Linux / macOS:
export DB_PASSWORD="tu_contraseña"
```

Variables disponibles (todas opcionales excepto la contraseña si tu MySQL la tiene):

| Variable | Valor por defecto |
|----------|-------------------|
| `DB_NAME` | `catalogo_videojuegos` |
| `DB_USER` | `root` |
| `DB_PASSWORD` | *(vacía)* |
| `DB_HOST` | `127.0.0.1` |
| `DB_PORT` | `3306` |

> Para probar **sin MySQL**, define `DB_ENGINE=sqlite` antes de los comandos de abajo y Django usará un archivo `db.sqlite3`.

### 3.3 Crear la tabla y arrancar la API

```bash
python manage.py makemigrations juegos
python manage.py migrate
python manage.py runserver
```

- `makemigrations` lee `models.py` y genera el "plano" de la tabla.
- `migrate` ejecuta ese plano en MySQL y crea la tabla `videojuegos`.
- `runserver` deja la API escuchando en `http://127.0.0.1:8000/api/`. **Deja esta terminal abierta.**

Para comprobar que funciona, abre en el navegador `http://127.0.0.1:8000/api/videojuegos/`. Debe mostrar `[]`.

### 3.4 Ejecutar la interfaz Java

**Opción A — NetBeans:** abre la carpeta `cliente-java` como proyecto Maven (Archivo → Abrir proyecto) y pulsa Ejecutar (F6).

**Opción B — terminal**, desde `cliente-java/`:

```bash
javac -encoding UTF-8 -d out src/main/java/catalogo/*.java
java -cp out catalogo.Main
```

Si tu API corre en otra dirección o puerto, pásala como argumento:
`java -cp out catalogo.Main http://127.0.0.1:9000/api`

---

## 4. Cómo usar la ventana

A la izquierda está la **tabla** con todos los videojuegos; a la derecha el **formulario**.

| Botón | Qué hace |
|-------|----------|
| **Crear** | Toma lo escrito en el formulario y crea un videojuego nuevo. El ID lo asigna la base de datos. |
| **Leer** | Vuelve a pedir la lista completa a la API y refresca la tabla. Además, **al hacer clic en una fila** se pide ese videojuego a la API y se llena el formulario. |
| **Actualizar** | Guarda los cambios hechos en el formulario sobre el videojuego seleccionado. |
| **Eliminar** | Borra el videojuego seleccionado (pide confirmación). |
| **Limpiar formulario** | Vacía los campos y quita la selección. |
| **Exportar JSON** | Guarda toda la base de datos en `backend/data/videojuegos.json`. |
| **Importar JSON** | Carga `backend/data/videojuegos.json` a la base de datos (crea los que no existen y actualiza los que ya existen por ID). |

**Flujos típicos**

- *Agregar:* escribe nombre, descripción, precio y plataforma → **Crear**.
- *Editar:* clic en la fila → cambia los campos → **Actualizar**.
- *Borrar:* clic en la fila → **Eliminar** → confirma.

**Reglas de validación:** el nombre y la plataforma son obligatorios; el precio debe ser un número mayor o igual a 0 (acepta `59.99` o `59,99`). Si algo está mal, aparece un aviso y no se envía nada.

La barra de abajo muestra el resultado de la última operación.

---

## 5. La API (para probarla sin la ventana)

Base: `http://127.0.0.1:8000/api`

| Método | Ruta | Operación | Respuesta |
|--------|------|-----------|-----------|
| `GET` | `/videojuegos/` | Leer todos | `200` + lista |
| `POST` | `/videojuegos/` | Crear | `201` + objeto creado |
| `GET` | `/videojuegos/<id>/` | Leer uno | `200` + objeto, o `404` |
| `PUT` | `/videojuegos/<id>/` | Actualizar | `200` + objeto, `400` o `404` |
| `DELETE` | `/videojuegos/<id>/` | Eliminar | `200` + mensaje, o `404` |
| `POST` | `/exportar/` | BD → archivo JSON | `200` + mensaje |
| `POST` | `/importar/` | Archivo JSON → BD | `200` + mensaje, `404` si no existe el archivo |

> Las rutas **terminan en `/`**. Es importante: Django no redirige las peticiones POST/PUT/DELETE que no la lleven.

Formato de un videojuego:

```json
{
  "id": 1,
  "nombre": "The Legend of Zelda: Breath of the Wild",
  "descripcion": "Aventura de mundo abierto",
  "precio_promedio": 49.99,
  "plataforma": "Nintendo Switch"
}
```

Los errores siempre llegan así: `{"error": "El nombre es obligatorio."}` con código `400` o `404`.

Ejemplos con `curl`:

```bash
# Crear
curl -X POST http://127.0.0.1:8000/api/videojuegos/ \
  -H "Content-Type: application/json" \
  -d '{"nombre":"Celeste","descripcion":"Plataformas","precio_promedio":19.99,"plataforma":"PC"}'

# Leer todos
curl http://127.0.0.1:8000/api/videojuegos/

# Actualizar el 1
curl -X PUT http://127.0.0.1:8000/api/videojuegos/1/ \
  -H "Content-Type: application/json" \
  -d '{"nombre":"Celeste","descripcion":"Plataformas difícil","precio_promedio":14.99,"plataforma":"PC"}'

# Eliminar el 1
curl -X DELETE http://127.0.0.1:8000/api/videojuegos/1/
```

(En PowerShell de Windows usa `curl.exe` en lugar de `curl`, y comillas dobles escapadas dentro de `-d`.)

---

## 6. Cómo funciona el código

### 6.1 Backend (Django)

```
backend/
├── manage.py                 Comandos de Django (runserver, migrate...)
├── requirements.txt          Django y PyMySQL
├── catalogo_api/             Configuración del proyecto
│   ├── __init__.py           Hace que PyMySQL funcione como el conector de MySQL
│   ├── settings.py           Base de datos, apps instaladas, ruta del JSON
│   ├── urls.py               Todo lo que empiece con "api/" se manda a la app "juegos"
│   └── wsgi.py               Punto de entrada del servidor
└── juegos/                   La app del catálogo
    ├── models.py             La entidad Videojuego
    ├── views.py              La lógica de cada endpoint
    ├── urls.py               Qué ruta llama a qué vista
    └── respaldo.py           Guardar y cargar el archivo JSON
```

**`models.py`** — Define la tabla. Cada línea es una columna:

```python
nombre = models.CharField(max_length=150)            # texto corto
descripcion = models.TextField(blank=True, default="")  # texto largo, puede ir vacío
precio_promedio = models.DecimalField(max_digits=8, decimal_places=2)  # dinero exacto
plataforma = models.CharField(max_length=60)
```

El `id` no aparece porque Django lo agrega solo (clave primaria autoincremental). `db_table = "videojuegos"` fija el nombre de la tabla en MySQL. El método `to_dict()` convierte un videojuego a diccionario para poder responder en JSON.

Con este modelo, el ORM de Django escribe el SQL por ti: `Videojuego.objects.all()` equivale a `SELECT * FROM videojuegos`, `.create(...)` a `INSERT`, `.save()` a `UPDATE` y `.delete()` a `DELETE`.

**`urls.py`** — Es la "tabla de rutas". `path("videojuegos/<int:pk>/", views.detalle)` significa: una petición a `/api/videojuegos/7/` ejecuta la función `detalle` con `pk=7`.

**`views.py`** — Tiene cuatro funciones y un validador:

- `_leer_datos(request)`: convierte el cuerpo de la petición de texto JSON a diccionario y valida: nombre y plataforma no vacíos (y no demasiado largos), precio numérico entre 0 y 999999.99. Devuelve `(datos, None)` si todo está bien o `(None, "mensaje de error")` si no.
- `lista_crear`: si la petición es `GET`, devuelve la lista; si es `POST`, valida y crea.
- `detalle`: busca el videojuego por `pk`. Si no existe responde `404`. Según el método (`GET`/`PUT`/`DELETE`) lo devuelve, lo modifica o lo borra.
- `exportar` / `importar`: llaman a `respaldo.py`.

El decorador `@require_http_methods([...])` rechaza con `405` cualquier método que no esté permitido en esa ruta. Después de cada crear, actualizar o eliminar se llama a `respaldo.guardar_json()`, así que el archivo JSON siempre refleja la base de datos.

**`respaldo.py`**

- `guardar_json()`: lee todos los videojuegos de MySQL, los convierte con `to_dict()` y los escribe en `backend/data/videojuegos.json` (con `ensure_ascii=False` para conservar acentos y `indent=2` para que sea legible).
- `cargar_json()`: lee el archivo y, por cada elemento, usa `update_or_create` si trae `id` (actualiza si ya existe, crea si no) o `create` si no lo trae. Si el archivo no existe o está mal formado, lanza un error con un mensaje claro que la vista convierte en respuesta `404`/`400`.

**`settings.py`** — Lo importante:

- `DATABASES`: lee usuario, contraseña, host y puerto de variables de entorno. Si `DB_ENGINE=sqlite`, usa SQLite.
- `MIDDLEWARE`: solo `CommonMiddleware`. No hay protección CSRF ni sesiones porque esto es una API para un programa de escritorio, no un sitio web con formularios. **Es adecuado para uso local; si algún día se publica en internet, habría que agregarle autenticación.**
- `RESPALDO_JSON`: ruta del archivo de respaldo.

### 6.2 Cliente (Java Swing)

```
cliente-java/src/main/java/catalogo/
├── Main.java             Arranca el programa y abre la ventana
├── VentanaPrincipal.java La interfaz: tabla, formulario y botones
├── ApiClient.java        Hace las peticiones HTTP a la API
├── Videojuego.java       Clase con los 5 campos
└── Json.java             Convierte texto JSON ↔ Map/List de Java
```

**`Videojuego.java`** — Clase simple con los cinco campos. `aMapa()` la convierte a un `Map` para escribirla como JSON, y `Videojuego.desde(mapa)` hace lo contrario. El `id` es `Integer` (puede ser `null` mientras el videojuego todavía no existe en la base de datos).

**`Json.java`** — Un lector/escritor de JSON escrito a mano para no depender de librerías:

- `Json.parse(texto)` devuelve un `Map` (si es objeto `{}`), una `List` (si es arreglo `[]`), `String`, `Double`, `Boolean` o `null`. Lleva un puntero `pos` que avanza por el texto leyendo valor por valor.
- `Json.escribir(objeto)` hace el camino inverso. Escapa comillas, saltos de línea y caracteres de control.

> Si prefieres una librería profesional (Gson o Jackson), solo habría que cambiar `Json.java` y el resto del código sigue igual, porque todo el programa pasa por `Json.parse` y `Json.escribir`.

**`ApiClient.java`** — Usa `java.net.http.HttpClient` (incluido desde Java 11). Cada método del CRUD es una línea que llama al método privado `enviar(metodo, ruta, cuerpo)`:

```java
public Videojuego crear(Videojuego v)       -> enviar("POST",   "/videojuegos/",      v.aMapa())
public List<Videojuego> listar()            -> enviar("GET",    "/videojuegos/",      null)
public Videojuego obtener(int id)           -> enviar("GET",    "/videojuegos/7/",    null)
public Videojuego actualizar(Videojuego v)  -> enviar("PUT",    "/videojuegos/7/",    v.aMapa())
public void eliminar(int id)                -> enviar("DELETE", "/videojuegos/7/",    null)
```

`enviar()` hace lo siguiente: arma la petición (convirtiendo el cuerpo a JSON con cabecera `Content-Type: application/json`), la manda, convierte la respuesta de texto a `Map`/`List` y, si el código HTTP es 400 o mayor, lanza un `IOException` con el mensaje que mandó la API (por ejemplo "El nombre es obligatorio."). Si el servidor no está encendido, el mensaje dice claramente que no se pudo conectar.

**`VentanaPrincipal.java`** — La interfaz:

- **Tabla** (`JTable` con un `DefaultTableModel` no editable): solo muestra datos.
- **Formulario**: `JTextField` para ID (solo lectura), nombre y precio; `JTextArea` para la descripción; `JComboBox` editable para la plataforma.
- **Botones**: cada uno llama a un método: `crear()`, `leer()`, `actualizar()`, `eliminar()`, `exportar()`, `importar()`.
- **`leerFormulario()`**: arma un `Videojuego` con lo escrito y valida (nombre, plataforma y precio). Si hay un error lanza `IllegalArgumentException`.
- **`ejecutar(accion)`**: envuelve toda acción de un botón. Si ocurre `IllegalArgumentException` (dato inválido) muestra un aviso amarillo; si ocurre `IOException` (error de red o de la API) muestra un aviso rojo. Así el programa nunca se cierra por un error.
- **Selección de fila**: el `ListSelectionListener` pide a la API ese videojuego por ID y llena el formulario. La bandera `cargando` evita que se dispare mientras la tabla se llena por código.

> **Nota sobre el diseño:** las peticiones se hacen en el mismo hilo de la interfaz para que el código sea fácil de seguir. Con la API en tu propio equipo la respuesta es instantánea. Si la API estuviera en un servidor lejano, la ventana se "congelaría" unos instantes durante cada operación, y la solución sería ejecutar las llamadas con `SwingWorker`.

### 6.3 Qué pasa al pulsar "Crear" (el recorrido completo)

1. `VentanaPrincipal.crear()` llama a `leerFormulario()`, que valida y arma un `Videojuego` sin ID.
2. `ApiClient.crear()` lo convierte a JSON: `{"nombre":"Celeste","descripcion":"...","precio_promedio":19.99,"plataforma":"PC"}`.
3. Se envía un `POST` a `http://127.0.0.1:8000/api/videojuegos/`.
4. Django enruta a `views.lista_crear`, que llama a `_leer_datos()` para validar.
5. `Videojuego.objects.create(...)` ejecuta el `INSERT` en MySQL, y la base asigna el `id`.
6. `respaldo.guardar_json()` reescribe `videojuegos.json`.
7. La API responde `201` con el videojuego ya con su `id`.
8. Java lo convierte de JSON a `Videojuego`, vuelve a leer la lista (`leer()`) y la tabla se actualiza.

---

## 7. Problemas comunes

| Síntoma | Causa y solución |
|---------|------------------|
| Java: *"No se pudo conectar con la API"* | `runserver` no está corriendo, o usa otro puerto. Arráncalo y revisa que `http://127.0.0.1:8000/api/videojuegos/` abra en el navegador. |
| Django: *"Access denied for user 'root'"* | Contraseña incorrecta. Revisa la variable `DB_PASSWORD` **en la misma terminal** donde ejecutas `manage.py`. |
| Django: *"Unknown database 'catalogo_videojuegos'"* | No ejecutaste `sql/schema.sql`. |
| Django: *"No module named 'pymysql'"* o *'django'* | No activaste el entorno virtual o no corriste `pip install -r requirements.txt`. |
| *"Table 'videojuegos' doesn't exist"* | Falta `python manage.py makemigrations juegos` y luego `migrate`. |
| MySQL 8: *"caching_sha2_password ... cryptography"* | Ejecuta `pip install cryptography` (PyMySQL lo necesita para ese tipo de autenticación). |
| Importar JSON dice *"No existe el archivo"* | Aún no hay respaldo: crea un videojuego o pulsa **Exportar JSON** primero. |
| Los acentos se ven mal en Java | Compila con `-encoding UTF-8` (NetBeans ya lo hace con el `pom.xml` incluido). |

---

## 8. Ideas para ampliar

- Buscar o filtrar por nombre o plataforma.
- Más entidades (por ejemplo, géneros o desarrolladoras) con relaciones entre tablas.
- Usar Django REST Framework en lugar de vistas manuales.
- Autenticación en la API.
- Ejecutar las llamadas HTTP con `SwingWorker` para no bloquear la ventana.
