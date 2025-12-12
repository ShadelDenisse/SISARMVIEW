from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from database.connection import get_connection
from io import BytesIO
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

app = Flask(__name__)
app.secret_key = "super-secreto-cámbialo"


# ---------- FUNCIONES DE BASE DE DATOS ----------

def get_db_connection():
    """
    Abre una conexión a MySQL usando la configuración
    definida en database/connection.py
    """
    conn = get_connection()
    return conn



def init_db():
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)


    # Tabla de usuarios (admin / despachante) en MySQL
    cur.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INT AUTO_INCREMENT PRIMARY KEY,
        username VARCHAR(100) UNIQUE NOT NULL,
        password VARCHAR(255) NOT NULL,
        role VARCHAR(20) NOT NULL,   -- 'admin' o 'despachante'
        licencia VARCHAR(20) DEFAULT '1 año',
        estado   VARCHAR(20) DEFAULT 'activo'
    )
""")


        # Tabla de aranceles en MySQL
    cur.execute("""
        CREATE TABLE IF NOT EXISTS aranceles (
            id INT AUTO_INCREMENT PRIMARY KEY,
            partida VARCHAR(20) NOT NULL,
            descripcion TEXT NOT NULL,
            tasa DECIMAL(10,2) NOT NULL
        )
    """)

    # Tabla de historial de búsquedas (para el despachante)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS historial_busquedas (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            codigo_subpartida VARCHAR(20) NOT NULL,
            descripcion TEXT NOT NULL,
            fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

        # Tabla de log de búsquedas (texto que escribe el usuario)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS log_busquedas (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            criterio VARCHAR(255) NOT NULL,
            tipo_busqueda VARCHAR(20) NOT NULL,  -- 'codigo' o 'descripcion'
            fecha TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)
        # Tabla de novedades (movimientos del sistema)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS novedades (
            id INT AUTO_INCREMENT PRIMARY KEY,
            tipo VARCHAR(50) NOT NULL,              -- alta_usuario, edicion_arancel, baja_arancel...
            usuario VARCHAR(100) NOT NULL,          -- admin que realizó el cambio
            referencia VARCHAR(255),                -- ej: código del arancel o nombre del usuario
            mensaje TEXT NOT NULL,                  -- descripción del cambio
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)





    # Crear un admin por defecto si no existe
    cur.execute("SELECT * FROM users WHERE username = %s", ("admin",))
    existe_admin = cur.fetchone()
    if not existe_admin:
        password_hash = generate_password_hash("admin123")
        cur.execute(
            "INSERT INTO users (username, password, role) VALUES (%s, %s, %s)",
            ("admin", password_hash, "admin")
        )
        print("Usuario admin creado: admin / admin123")

    # Crear un despachante de prueba
    cur.execute("SELECT * FROM users WHERE username = %s", ("despachante",))
    existe_desp = cur.fetchone()
    if not existe_desp:
        password_hash = generate_password_hash("desp123")
        cur.execute(
            "INSERT INTO users (username, password, role) VALUES (%s, %s, %s)",
            ("despachante", password_hash, "despachante")
        )
        print("Usuario despachante creado: despachante / desp123")

    conn.commit()
    conn.close()


# Ejecutar init_db solo una vez al inicio
db_initialized = False

@app.before_request
def initialize_database():
    global db_initialized
    if not db_initialized:
        init_db()
        db_initialized = True


# ---------- HELPERS DE AUTENTICACIÓN ----------

def login_required(role=None):
    def wrapper(fn):
        def decorated_view(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("login"))
            if role and session.get("role") != role:
                flash("No tienes permiso para acceder a esta sección.", "error")
                return redirect(url_for("home"))
            return fn(*args, **kwargs)
        decorated_view.__name__ = fn.__name__
        return decorated_view
    return wrapper


# ---------- RUTAS ----------

@app.route("/")
def home():
    # Si está logueado, lo mandamos a su panel
    if "user_id" in session:
        if session["role"] == "admin":
            return redirect(url_for("admin_dashboard"))
        elif session["role"] == "despachante":
            # Ahora el despachante entra primero a INICIO
            return redirect(url_for("despachante_inicio"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT * FROM users WHERE username = %s", (username,))
        user = cur.fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            session["role"] = user["role"]

            flash("Inicio de sesión correcto", "success")
            if user["role"] == "admin":
                return redirect(url_for("admin_dashboard"))
            else:
                # Despachante -> va al INICIO
                return redirect(url_for("despachante_inicio"))
        else:
            flash("Usuario o contraseña incorrectos", "error")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Sesión cerrada", "success")
    return redirect(url_for("login"))


# ---------- PANEL ADMIN ----------

@app.route("/admin", methods=["GET", "POST"])
@login_required(role="admin")
def admin_dashboard():
    """
    Panel del administrador.
    Ahora el buscador funciona de forma similar al del despachante:
    busca en subpartidas + despacho_aduanero.
    """
    criterio = ""
    resultados = []

    if request.method == "POST":
        criterio = request.form.get("criterio", "").strip()

        if criterio:
            criterio_like = f"%{criterio}%"

            conn = get_db_connection()
            cur = conn.cursor(dictionary=True)

            # búsqueda combinada: subpartidas + aranceles (tabla aranceles)
            cur.execute("""
                SELECT 
                    s.codigo_subpartida,
                    s.descripcion_subpartida,
                    d.ga_porcentaje,
                    d.porcentaje_iehd,
                    d.unidad_medida,
                    d.medida_en_frontera,
                    d.tipo_documento,
                    d.tipo_entidad_emite,
                    d.disp_legal,
                    d.documento,
                    d.observaciones
                FROM subpartidas s
                LEFT JOIN despacho_aduanero d
                    ON s.codigo_subpartida = d.codigo_subpartida
                WHERE s.codigo_subpartida LIKE %s
                    OR s.descripcion_subpartida LIKE %s

                UNION

                SELECT
                    a.partida AS codigo_subpartida,
                    a.descripcion AS descripcion_subpartida,
                    a.tasa AS ga_porcentaje,
                    NULL AS porcentaje_iehd,
                    NULL AS unidad_medida,
                    NULL AS medida_en_frontera,
                    NULL AS tipo_documento,
                    NULL AS tipo_entidad_emite,
                    NULL AS disp_legal,
                    NULL AS documento,
                    NULL AS observaciones
                FROM aranceles a
                WHERE a.partida LIKE %s
                    OR a.descripcion LIKE %s

                ORDER BY codigo_subpartida
                LIMIT 100
            """, (criterio_like, criterio_like, criterio_like, criterio_like))
            resultados = cur.fetchall()

            conn.close()

    # Movimientos reales: leer la tabla 'novedades'
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT 
            DATE_FORMAT(created_at, '%%Y-%%m-%%d') AS fecha,
            tipo,
            referencia,
            mensaje
        FROM novedades
        ORDER BY created_at DESC
        LIMIT 10
    """)
    novedades_rows = cur.fetchall()
    conn.close()

    movimientos = []
    for n in novedades_rows:
        # convertimos tipo a texto legible (puedes ajustar)
        accion = "Alta" if (n.get("tipo") or "").startswith("alta") else \
                 "Edición" if (n.get("tipo") or "").startswith("edicion") else \
                 "Baja" if (n.get("tipo") or "").startswith("baja") else n.get("tipo")
        movimientos.append({
            "fecha": n.get("fecha"),
            "accion": accion,
            "detalle": n.get("mensaje")
        })


    return render_template(
        "admin_panel.html",
        movimientos=movimientos,
        active_tab="aranceles",
        criterio=criterio,
        resultados=resultados,
    )


# ---------- GESTIÓN DE USUARIOS (ADMIN) ----------

@app.route("/admin/usuarios")
@login_required(role="admin")
def admin_usuarios():
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)

    cur.execute("SELECT COUNT(*) AS total FROM users")
    total_usuarios = cur.fetchone()["total"]

    cur.execute("SELECT COUNT(*) AS activos FROM users WHERE role IN ('admin','despachante')")
    usuarios_activos = cur.fetchone()["activos"]

    usuarios_inactivos = total_usuarios - usuarios_activos

    cur.execute("SELECT id, username, role, licencia, estado FROM users ORDER BY id")
    usuarios = cur.fetchall()

    conn.close()

    return render_template(
        "admin_usuarios.html",
        usuarios=usuarios,
        total_usuarios=total_usuarios,
        usuarios_activos=usuarios_activos,
        usuarios_inactivos=usuarios_inactivos,
    )




@app.route("/admin/aranceles")
@login_required(role="admin")
def admin_aranceles():
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT * FROM aranceles ORDER BY partida")
    aranceles = cur.fetchall()
    conn.close()
    return render_template("admin_aranceles.html", aranceles=aranceles)



@app.route("/admin/aranceles/nuevo", methods=["POST"])
@login_required(role="admin")
def admin_arancel_nuevo():
    partida = request.form["partida"]
    descripcion = request.form["descripcion"]
    tasa = request.form["tasa"]

    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    cur.execute(
        "INSERT INTO aranceles (partida, descripcion, tasa) VALUES (%s, %s, %s)",
        (partida, descripcion, tasa),
    )
    conn.commit()
    conn.close()
    flash("Arancel creado correctamente", "success")
    return redirect(url_for("admin_dashboard"))

# ---------- API Y ACCIONES: VER / EDITAR / ELIMINAR ARANCEL ----------
from decimal import Decimal
import datetime

def _serialize_row(row):
    # convierte Decimal / datetime a tipos JSON-serializables
    clean = {}
    if not row:
        return clean
    for k, v in row.items():
        if isinstance(v, Decimal):
            clean[k] = float(v)
        elif isinstance(v, (datetime.date, datetime.datetime)):
            clean[k] = v.isoformat()
        else:
            clean[k] = v
    return clean

@app.route("/api/arancel/<codigo>")
@login_required(role="admin")  # quita el role si también quieres que despachantes lo usen
def api_arancel(codigo):
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    cur.execute("""
        SELECT 
            s.codigo_subpartida,
            s.descripcion_subpartida,
            d.ga_porcentaje,
            d.porcentaje_iehd,
            d.unidad_medida,
            d.medida_en_frontera,
            d.tipo_documento,
            d.tipo_entidad_emite,
            d.disp_legal,
            d.documento,
            d.observaciones
        FROM subpartidas s
        LEFT JOIN despacho_aduanero d
            ON s.codigo_subpartida = d.codigo_subpartida
        WHERE s.codigo_subpartida = %s
        LIMIT 1
    """, (codigo,))
    fila = cur.fetchone()
    conn.close()
    if not fila:
        return jsonify({"ok": False, "mensaje": "Arancel no encontrado."}), 404
    return jsonify({"ok": True, "arancel": _serialize_row(fila)})




@app.route("/admin/usuarios/nuevo", methods=["POST"])
@login_required(role="admin")
def admin_usuario_nuevo():
    """
    Crea un nuevo usuario desde el formulario del modal.
    Registra además una entrada en la tabla 'novedades' para notificar a despachantes.
    """
    username  = request.form.get("username", "").strip()
    password1 = request.form.get("password1", "")
    password2 = request.form.get("password2", "")
    role      = request.form.get("role", "despachante")
    licencia  = request.form.get("licencia", "1 año")
    estado    = request.form.get("estado", "activo")

    # Validaciones básicas
    if not username or not password1 or not password2:
        flash("Debes completar usuario y contraseñas.", "error")
        return redirect(url_for("admin_usuarios"))

    if password1 != password2:
        flash("Las contraseñas no coinciden.", "error")
        return redirect(url_for("admin_usuarios"))

    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)

    # Verificar si ya existe el usuario
    cur.execute("SELECT id FROM users WHERE username = %s", (username,))
    existe = cur.fetchone()
    if existe:
        conn.close()
        flash("Ya existe un usuario con ese nombre.", "error")
        return redirect(url_for("admin_usuarios"))

    # Crear usuario
    password_hash = generate_password_hash(password1)

    try:
        cur.execute("""
            INSERT INTO users (username, password, role, licencia, estado)
            VALUES (%s, %s, %s, %s, %s)
        """, (username, password_hash, role, licencia, estado))
        conn.commit()

        # Registrar novedad (opcional): el despachante verá esto en 'Novedades'
        try:
            usuario_session = session.get("username", "admin")  # quien creó el usuario
            tipo = "alta_usuario"
            referencia = username
            mensaje = f"Se creó el usuario '{username}' con rol '{role}'."
            cur.execute(
                "INSERT INTO novedades (tipo, usuario, referencia, mensaje) VALUES (%s, %s, %s, %s)",
                (tipo, usuario_session, referencia, mensaje)
            )
            conn.commit()
        except Exception as e_n:
            # no romper la creación si falla la novedad, solo logueamos
            print("Error insertando novedad (alta usuario):", e_n)
            conn.rollback()

        flash("Usuario creado correctamente ✅", "success")
    except Exception as e:
        conn.rollback()
        flash("Error al crear usuario: " + str(e), "error")
    finally:
        conn.close()

    return redirect(url_for("admin_usuarios"))


@app.route("/admin/usuarios/editar/<int:user_id>", methods=["POST", "GET"])
@login_required(role="admin")
def admin_usuario_editar(user_id):
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)

    # Verificar que el usuario exista
    cur.execute("SELECT * FROM users WHERE id = %s", (user_id,))
    usuario = cur.fetchone()

    if not usuario:
        conn.close()
        flash("Usuario no encontrado.", "error")
        return redirect(url_for("admin_usuarios"))

    # Si viene por GET, volvemos simplemente al listado
    if request.method == "GET":
        conn.close()
        return redirect(url_for("admin_usuarios"))

    # POST: guardar cambios
    username = request.form.get("username", "").strip()
    role     = request.form.get("role", "despachante")
    licencia = request.form.get("licencia", "1 año")
    estado   = request.form.get("estado", "activo")

    try:
        cur.execute("""
            UPDATE users
            SET username=%s, role=%s, licencia=%s, estado=%s
            WHERE id=%s
        """, (username, role, licencia, estado, user_id))
        conn.commit()

        # Registrar novedad: edición de usuario
        try:
            usuario_session = session.get("username", "admin")
            tipo = "edicion_usuario"
            referencia = username
            mensaje = f"Edición de usuario id={user_id} -> username='{username}', role='{role}', estado='{estado}'"
            cur.execute(
                "INSERT INTO novedades (tipo, usuario, referencia, mensaje) VALUES (%s, %s, %s, %s)",
                (tipo, usuario_session, referencia, mensaje)
            )
            conn.commit()
        except Exception as e_n:
            print("Error insertando novedad (edicion usuario):", e_n)
            conn.rollback()

        flash("Usuario actualizado correctamente ✔️", "success")
    except Exception as e:
        conn.rollback()
        flash("Error al actualizar usuario: " + str(e), "error")
    finally:
        conn.close()

    return redirect(url_for("admin_usuarios"))



@app.route("/admin/usuarios/eliminar/<int:user_id>", methods=["POST"])
@login_required(role="admin")
def admin_usuario_eliminar(user_id):
    # Evitar que se borre a sí mismo
    if session.get("user_id") == user_id:
        flash("No puedes eliminar tu propio usuario mientras estás conectado.", "error")
        return redirect(url_for("admin_usuarios"))

    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)
    try:
        # obtener username para referencia
        cur.execute("SELECT username FROM users WHERE id = %s", (user_id,))
        fila = cur.fetchone()
        username_ref = fila["username"] if fila else str(user_id)

        cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
        conn.commit()

        # Registrar novedad: eliminación de usuario
        try:
            usuario_session = session.get("username", "admin")
            tipo = "baja_usuario"
            referencia = username_ref
            mensaje = f"Eliminado usuario id={user_id} username='{username_ref}'"
            cur.execute(
                "INSERT INTO novedades (tipo, usuario, referencia, mensaje) VALUES (%s, %s, %s, %s)",
                (tipo, usuario_session, referencia, mensaje)
            )
            conn.commit()
        except Exception as e_n:
            print("Error insertando novedad (baja usuario):", e_n)
            conn.rollback()

        flash("Usuario eliminado correctamente 🗑️", "success")
    except Exception as e:
        conn.rollback()
        flash("Error al eliminar usuario: " + str(e), "error")
    finally:
        conn.close()

    return redirect(url_for("admin_usuarios"))



# ---------- PANEL DESPACHANTE (INICIO) ----------

@app.route("/despachante")
@login_required(role="despachante")
def despachante_inicio():
    """
    Pantalla de inicio del despachante.
    Muestra favoritos + estadísticas de uso del buscador.
    """
    user_id = session["user_id"]

    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)

    # --------- FAVORITOS (igual que antes) ---------
    cur.execute("""
        SELECT codigo_subpartida, descripcion_subpartida, created_at
        FROM favoritos
        WHERE user_id = %s
        ORDER BY created_at DESC
        LIMIT 5
    """, (user_id,))
    favoritos = cur.fetchall()

    # --------- 1) ARANCEL MÁS BUSCADO (historial_busquedas) ---------
    cur.execute("""
        SELECT 
            codigo_subpartida,
            descripcion,
            COUNT(*) AS veces
        FROM historial_busquedas
        WHERE user_id = %s
        GROUP BY codigo_subpartida, descripcion
        ORDER BY veces DESC
        LIMIT 1
    """, (user_id,))
    top_row = cur.fetchone()

    cur.execute("""
        SELECT COUNT(*) AS total
        FROM historial_busquedas
        WHERE user_id = %s
    """, (user_id,))
    total_hist_row = cur.fetchone()
    total_historial = total_hist_row["total"] if total_hist_row else 0

    stats_top = {
        "codigo": None,
        "descripcion": None,
        "veces": 0,
        "porcentaje": 0.0,
        "hay_datos": False,
    }

    if top_row and total_historial > 0:
        stats_top["codigo"] = top_row["codigo_subpartida"]
        stats_top["descripcion"] = top_row["descripcion"]
        stats_top["veces"] = top_row["veces"]
        stats_top["porcentaje"] = round(
            (top_row["veces"] / total_historial) * 100, 1
        )
        stats_top["hay_datos"] = True

    # --------- 2) TIPOS DE BÚSQUEDA (log_busquedas) ---------
    cur.execute("""
        SELECT tipo_busqueda, COUNT(*) AS total
        FROM log_busquedas
        WHERE user_id = %s
        GROUP BY tipo_busqueda
    """, (user_id,))
    tipos_rows = cur.fetchall()

    busq_codigo = 0
    busq_descripcion = 0
    for fila in tipos_rows:
        if fila["tipo_busqueda"] == "codigo":
            busq_codigo = fila["total"]
        elif fila["tipo_busqueda"] == "descripcion":
            busq_descripcion = fila["total"]

    total_tipos = busq_codigo + busq_descripcion
    if total_tipos > 0:
        pct_codigo = round(busq_codigo * 100 / total_tipos, 1)
        pct_descripcion = round(busq_descripcion * 100 / total_tipos, 1)
    else:
        pct_codigo = pct_descripcion = 0.0

    stats_tipos = {
        "codigo": busq_codigo,
        "descripcion": busq_descripcion,
        "pct_codigo": pct_codigo,
        "pct_descripcion": pct_descripcion,
    }

    # --------- 3) BÚSQUEDAS RECIENTES (última semana vs mes) ---------
    # Total mes
    cur.execute("""
        SELECT COUNT(*) AS total
        FROM log_busquedas
        WHERE user_id = %s
          AND fecha >= DATE_SUB(NOW(), INTERVAL 1 MONTH)
    """, (user_id,))
    fila_mes = cur.fetchone()
    total_mes = fila_mes["total"] if fila_mes else 0

    # Total semana
    cur.execute("""
        SELECT COUNT(*) AS total
        FROM log_busquedas
        WHERE user_id = %s
          AND fecha >= DATE_SUB(NOW(), INTERVAL 7 DAY)
    """, (user_id,))
    fila_semana = cur.fetchone()
    total_semana = fila_semana["total"] if fila_semana else 0

    if total_mes > 0:
        pct_semana_en_mes = round(total_semana * 100 / total_mes, 1)
    else:
        pct_semana_en_mes = 0.0

    stats_recientes = {
        "total_mes": total_mes,
        "total_semana": total_semana,
        "pct_semana_en_mes": pct_semana_en_mes,
    }

    # --------- 4) NOVEDADES (últimos cambios del administrador) ---------
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)

    cur.execute("""
        SELECT tipo, usuario, referencia, mensaje, created_at
        FROM novedades
        ORDER BY created_at DESC
        LIMIT 10
    """)
    novedades = cur.fetchall()

    conn.close()

    return render_template(
        "despachante_inicio.html",
        active_tab="inicio",
        favoritos=favoritos,
        stats_top=stats_top,
        stats_tipos=stats_tipos,
        stats_recientes=stats_recientes,
        novedades=novedades   # 👈 ahora se envía al template
    )



# ---------- FAVORITOS DESPACHANTE ----------

@app.route("/despachante/favoritos/agregar", methods=["POST"])
@login_required(role="despachante")
def agregar_favorito():
    """
    Guarda un arancel en la tabla 'favoritos' para el usuario logueado.
    Se llama vía fetch() desde el botón ⭐ del modal.
    """
    data = request.get_json() or {}

    codigo = data.get("codigo_subpartida")
    descripcion = data.get("descripcion_subpartida")
    user_id = session.get("user_id")

    if not user_id or not codigo or not descripcion:
        return jsonify({
            "ok": False,
            "mensaje": "Datos incompletos para guardar el favorito."
        }), 400

    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)

    # Verificar si ya existe ese favorito para ese usuario
    cur.execute("""
        SELECT id
        FROM favoritos
        WHERE user_id = %s AND codigo_subpartida = %s
    """, (user_id, codigo))

    existe = cur.fetchone()

    if existe:
        conn.close()
        return jsonify({
            "ok": True,
            "mensaje": "Este arancel ya está en tus favoritos. ✅"
        })

    # Insertar nuevo favorito
    cur.execute("""
        INSERT INTO favoritos (user_id, codigo_subpartida, descripcion_subpartida)
        VALUES (%s, %s, %s)
    """, (user_id, codigo, descripcion))

    conn.commit()
    conn.close()

    return jsonify({
        "ok": True,
        "mensaje": "Arancel añadido a tus favoritos ✨"
    })

# ---------- HISTORIAL DE BÚSQUEDAS (API) ----------

@app.route("/registrar_busqueda", methods=["POST"])
@login_required(role="despachante")
def registrar_busqueda():
    """
    Guarda en la tabla historial_busquedas cada vez que el despachante
    hace clic en 'Ver detalles' de un arancel.
    """
    data = request.get_json() or {}

    codigo = data.get("codigo")
    descripcion = data.get("descripcion", "")
    user_id = session.get("user_id")

    # Validaciones básicas
    if not user_id or not codigo:
        return jsonify({
            "ok": False,
            "mensaje": "Datos incompletos para registrar la búsqueda."
        }), 400

    conn = get_db_connection()
    cur = conn.cursor()

    cur.execute("""
        INSERT INTO historial_busquedas (user_id, codigo_subpartida, descripcion)
        VALUES (%s, %s, %s)
    """, (user_id, codigo, descripcion))

    conn.commit()
    conn.close()

    return jsonify({"ok": True})


# ---------- PANEL DESPACHANTE (BÚSQUEDA) ----------

@app.route("/despachante/historial")
@login_required(role="despachante")
def despachante_historial():
    """
    Muestra el historial de búsquedas del usuario logueado,
    permitiendo filtrar por día, semana o mes.
    """
    user_id = session.get("user_id")
    # puede ser: 'todos', 'dia', 'semana', 'mes'
    rango = request.args.get("rango", "todos")

    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)

    query = """
        SELECT codigo_subpartida, descripcion, fecha
        FROM historial_busquedas
        WHERE user_id = %s
    """
    params = [user_id]

    if rango == "dia":
        query += " AND fecha >= DATE_SUB(NOW(), INTERVAL 1 DAY)"
    elif rango == "semana":
        query += " AND fecha >= DATE_SUB(NOW(), INTERVAL 7 DAY)"
    elif rango == "mes":
        query += " AND fecha >= DATE_SUB(NOW(), INTERVAL 1 MONTH)"

    query += " ORDER BY fecha DESC LIMIT 100"

    cur.execute(query, params)
    registros = cur.fetchall()
    conn.close()

    total_busquedas = len(registros)

    return render_template(
        "despachante_historial.html",
        active_tab="historial",
        total_busquedas=total_busquedas,
        ultimas_busquedas=registros,
        rango=rango,   # 👈 importante para el filtro y export
    )

@app.route("/despachante/historial/exportar")
@login_required(role="despachante")
def despachante_historial_exportar():
    """
    Exporta a PDF el historial de búsquedas del usuario logueado,
    usando el mismo filtro de rango (dia, semana, mes, todos).
    """
    user_id = session.get("user_id")
    rango = request.args.get("rango", "todos")

    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)

    # Mismo filtro que en despachante_historial
    query = """
        SELECT codigo_subpartida, descripcion, fecha
        FROM historial_busquedas
        WHERE user_id = %s
    """
    params = [user_id]

    if rango == "dia":
        query += " AND fecha >= DATE_SUB(NOW(), INTERVAL 1 DAY)"
    elif rango == "semana":
        query += " AND fecha >= DATE_SUB(NOW(), INTERVAL 7 DAY)"
    elif rango == "mes":
        query += " AND fecha >= DATE_SUB(NOW(), INTERVAL 1 MONTH)"

    query += " ORDER BY fecha DESC"

    cur.execute(query, params)
    registros = cur.fetchall()
    conn.close()

    # Etiqueta bonita según rango
    if rango == "dia":
        etiqueta_rango = "Último día"
    elif rango == "semana":
        etiqueta_rango = "Última semana"
    elif rango == "mes":
        etiqueta_rango = "Último mes"
    else:
        etiqueta_rango = "Todas las fechas"

    # Crear PDF en memoria
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter

    # Márgenes
    x_margin = 50
    y = height - 60

    # Título
    c.setFont("Helvetica-Bold", 16)
    c.drawString(x_margin, y, "Historial de búsquedas SISARM")
    y -= 24

    # Info de rango
    c.setFont("Helvetica", 11)
    c.drawString(x_margin, y, f"Rango: {etiqueta_rango}")
    y -= 16
    c.drawString(x_margin, y, f"Total de búsquedas: {len(registros)}")
    y -= 24

    # Encabezados de columnas
    c.setFont("Helvetica-Bold", 11)
    c.drawString(x_margin, y, "Código")
    c.drawString(x_margin + 120, y, "Descripción")
    c.drawString(x_margin + 360, y, "Fecha y hora")
    y -= 16
    c.line(x_margin, y, width - x_margin, y)
    y -= 12

    # Contenido
    c.setFont("Helvetica", 10)
    for reg in registros:
        codigo = reg["codigo_subpartida"]
        desc = reg["descripcion"]
        fecha = reg["fecha"].strftime("%Y-%m-%d %H:%M:%S") if reg["fecha"] else ""

        # Si no hay espacio en la página, crear una nueva
        if y < 80:
            c.showPage()
            y = height - 60
            c.setFont("Helvetica-Bold", 11)
            c.drawString(x_margin, y, "Historial de búsquedas (continuación)")
            y -= 24
            c.setFont("Helvetica", 10)

        # Código
        c.drawString(x_margin, y, codigo)

        # Descripción (recortada)
        desc_corta = (desc[:60] + "...") if len(desc) > 60 else desc
        c.drawString(x_margin + 120, y, desc_corta)

        # Fecha
        c.drawString(x_margin + 360, y, fecha)

        y -= 14

    c.showPage()
    c.save()
    buffer.seek(0)

    nombre_pdf = "historial_busquedas.pdf"
    return send_file(
        buffer,
        as_attachment=True,
        download_name=nombre_pdf,
        mimetype="application/pdf"
    )





@app.route("/despachante/buscar", methods=["GET", "POST"])
@login_required(role="despachante")
def despachante_buscar():
    resultados = []
    criterio = ""

    if request.method == "POST":
        criterio = request.form["criterio"].strip()
        criterio_like = f"%{criterio}%"

        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)

        # Buscamos en la tabla real SISARM
        # subpartidas + info de despacho_aduanero
        cur.execute("""
            SELECT 
                s.codigo_subpartida,
                s.descripcion_subpartida,
                d.ga_porcentaje,
                d.porcentaje_iehd,
                d.unidad_medida,
                d.medida_en_frontera,
                d.tipo_documento,
                d.tipo_entidad_emite,
                d.disp_legal,
                d.documento,
                d.observaciones
            FROM subpartidas s
            LEFT JOIN despacho_aduanero d
                ON s.codigo_subpartida = d.codigo_subpartida
            WHERE s.codigo_subpartida LIKE %s
               OR s.descripcion_subpartida LIKE %s
            ORDER BY s.codigo_subpartida
            LIMIT 100
        """, (criterio_like, criterio_like))

        resultados = cur.fetchall()

        # --------- NUEVO: registrar tipo de búsqueda ---------
        # Si el criterio parece un código arancelario (solo números, puntos o espacios), lo tomamos como "codigo"
        texto_prueba = criterio.replace(".", "").replace(" ", "")
        if texto_prueba.isdigit() and texto_prueba != "":
            tipo_busqueda = "codigo"
        else:
            tipo_busqueda = "descripcion"

        # Guardamos en log_busquedas
        try:
            cur.execute("""
                INSERT INTO log_busquedas (user_id, criterio, tipo_busqueda)
                VALUES (%s, %s, %s)
            """, (session["user_id"], criterio, tipo_busqueda))
            conn.commit()
        except Exception as e:
            # Si algo falla, no rompemos el flujo del usuario
            print("Error registrando log_busquedas:", e)

        conn.close()

    return render_template(
        "despachante_buscar.html",
        resultados=resultados,
        criterio=criterio,
        active_tab="buscador",
    )

@app.route("/test_db")
def test_db():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM secciones")
    resultado = cur.fetchone()
    conn.close()

    total = resultado[0] if resultado else 0
    return f"Conexión OK. Total de filas en secciones: {total}"

# ---------- PANEL DESPACHANTE (CLASIFICACIÓN) ----------

# ---------- PANEL DESPACHANTE (CLASIFICACIÓN) ----------

# ---------- PANEL DESPACHANTE (CLASIFICACIÓN) ----------

@app.route("/despachante/clasificacion")
@login_required(role="despachante")
def despachante_clasificacion():
    """
    Pantalla de clasificación arancelaria.
    Muestra, en la pestaña CAPÍTULOS, la misma tabla del buscador
    pero filtrada por capítulo (primeros 2 dígitos).
    """

    # 1) Capítulo seleccionado por el usuario (por defecto 01)
    capitulo = request.args.get("capitulo", "01")

    # 1.b) Nuevos filtros desde GET
    tipo_documento = request.args.get("tipo_documento", "")         # valores: "", "C", "C-CITES", etc.
    entidad_competente = request.args.get("entidad_competente", "") # valores: "", "SENASAG", "IBMETRO", "ADUANA", etc.

    # 2) Consulta a la BD con parametros dinámicos
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)

    # Base de la query (filtramos siempre por capítulo)
    query = """
        SELECT 
            s.codigo_subpartida,
            s.descripcion_subpartida,
            d.ga_porcentaje,
            d.porcentaje_iehd,
            d.unidad_medida,
            d.medida_en_frontera,
            d.tipo_documento,
            d.tipo_entidad_emite,
            d.disp_legal,
            d.documento,
            d.observaciones
        FROM subpartidas s
        LEFT JOIN despacho_aduanero d
            ON s.codigo_subpartida = d.codigo_subpartida
        WHERE LEFT(s.codigo_subpartida, 2) = %s
    """
    params = [capitulo]

    # Añadir filtro por tipo_documento si fue enviado
    if tipo_documento:
        # la columna en la tabla es d.tipo_documento (según tu plantilla)
        query += " AND d.tipo_documento = %s"
        params.append(tipo_documento)

    # Añadir filtro por entidad competente si fue enviado
    if entidad_competente:
        # en la plantilla usas tipo_entidad_emite, así que filtramos por esa columna
        query += " AND d.tipo_entidad_emite = %s"
        params.append(entidad_competente)

    # finalizar orden y ejecutar
    query += " ORDER BY s.codigo_subpartida"

    cur.execute(query, tuple(params))
    resultados = cur.fetchall()
    conn.close()


    # 3) Lista de capítulos para el dropdown
    capitulos = [
        {"codigo": "01", "titulo": "Capítulo 1 - Animales vivos"},
        {"codigo": "02", "titulo": "Capítulo 2 - Carnes y despojos comestibles"},
        {"codigo": "03", "titulo": "Capítulo 3 - Pescados y crustáceos, moluscos…"},
    ]

    # 4) Dejamos tus datos de ejemplo para las pestañas Partidas y Subpartidas
    partidas = [
        {
            "capitulo": "01",
            "codigo": "0101",
            "descripcion": "Caballos, asnos, mulos y burdéganos vivos"
        },
        {
            "capitulo": "01",
            "codigo": "0105",
            "descripcion": "Aves de corral vivas"
        },
        {
            "capitulo": "02",
            "codigo": "0201",
            "descripcion": "Carne de animales de la especie bovina, fresca o refrigerada"
        },
    ]

    subpartidas = [
        {
            "capitulo": "01",
            "partida": "0101",
            "codigo": "0101.21.00.00",
            "descripcion": "Reproductores de raza pura",
            "ga": "0.00",
            "unidad": "U"
        },
        {
            "capitulo": "02",
            "partida": "0203",
            "codigo": "0203.11.00.00",
            "descripcion": "Carne de porcino, fresca: canales y medias canales",
            "ga": "10.00",
            "unidad": "kg"
        },
        {
            "capitulo": "03",
            "partida": "0303",
            "codigo": "0303.11.00.00",
            "descripcion": "Salmón atlántico congelado",
            "ga": "5.00",
            "unidad": "kg"
        },
    ]

    return render_template(
        "despachante_clasificacion.html",
        active_tab="clasificacion",
        capitulos=capitulos,
        partidas=partidas,
        subpartidas=subpartidas,
        resultados=resultados,
        capitulo_seleccionado=capitulo,
    )

@app.route("/despachante/favoritos/quitar", methods=["POST"])
@login_required(role="despachante")
def quitar_favorito():
    data = request.get_json() or {}
    codigo = data.get("codigo_subpartida")
    user_id = session.get("user_id")
    if not user_id or not codigo:
        return jsonify({"ok": False, "mensaje": "Datos incompletos."}), 400

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM favoritos WHERE user_id = %s AND codigo_subpartida = %s", (user_id, codigo))
        conn.commit()
        if cur.rowcount == 0:
            mensaje = "No se encontró ese favorito."
        else:
            mensaje = "Favorito eliminado."
    except Exception as e:
        print("Error al quitar favorito:", e)
        conn.rollback()
        conn.close()
        return jsonify({"ok": False, "mensaje": "Error al eliminar favorito."}), 500

    conn.close()
    return jsonify({"ok": True, "mensaje": mensaje})

@app.route("/debug_endpoints")
def debug_endpoints():
    # muestra todos los endpoints registrados (útil para depurar)
    return "<br>".join(sorted(repr(r) for r in app.url_map.iter_rules()))


# ---------- API / ACCIONES: VER / EDITAR / ELIMINAR ARANCEL ----------
from decimal import Decimal
import datetime

def _serialize_row(row):
    clean = {}
    if not row:
        return clean
    for k, v in row.items():
        if isinstance(v, Decimal):
            clean[k] = float(v)
        elif isinstance(v, (datetime.date, datetime.datetime)):
            clean[k] = v.isoformat()
        else:
            clean[k] = v
    return clean

@app.route("/api/arancel/<codigo>")
def api_arancel_detalle(codigo):
    conn = get_db_connection()
    cur = conn.cursor(dictionary=True)

    # 1) Intentamos primero obtener el registro completo desde subpartidas + despacho_aduanero
    cur.execute("""
        SELECT 
            s.codigo_subpartida,
            s.descripcion_subpartida,
            d.ga_porcentaje,
            d.porcentaje_iehd,
            d.unidad_medida,
            d.medida_en_frontera,
            d.tipo_documento,
            d.tipo_entidad_emite,
            d.disp_legal,
            d.documento,
            d.observaciones
        FROM subpartidas s
        LEFT JOIN despacho_aduanero d
            ON s.codigo_subpartida = d.codigo_subpartida
        WHERE s.codigo_subpartida = %s
        LIMIT 1
    """, (codigo,))
    arancel = cur.fetchone()

    # 2) Si no encontramos en subpartidas, buscamos en la tabla 'aranceles' (la de tus "borradores")
    if not arancel:
        cur.execute("""
            SELECT 
                a.partida        AS codigo_subpartida,
                a.descripcion    AS descripcion_subpartida,
                a.tasa           AS ga_porcentaje
            FROM aranceles a
            WHERE a.partida = %s
            LIMIT 1
        """, (codigo,))
        row = cur.fetchone()
        if row:
            # Mapear a la misma estructura que la query principal (completando con None si no existe)
            arancel = {
                "codigo_subpartida": row.get("codigo_subpartida"),
                "descripcion_subpartida": row.get("descripcion_subpartida"),
                "ga_porcentaje": row.get("ga_porcentaje"),
                "porcentaje_iehd": None,
                "unidad_medida": None,
                "medida_en_frontera": None,
                "tipo_documento": None,
                "tipo_entidad_emite": None,
                "disp_legal": None,
                "documento": None,
                "observaciones": None
            }
        else:
            conn.close()
            return jsonify({"ok": False, "mensaje": "Arancel no encontrado."})

    conn.close()
    return jsonify({"ok": True, "arancel": arancel})

# ---- PEGAR UNA SOLA VEZ: RUTAS EDITAR y ELIMINAR ----

@app.route("/admin/arancel/editar", methods=["POST"])
@login_required(role="admin")
def admin_arancel_editar():
    """
    Recibe FormData desde el modal (edición) y actualiza despacho_aduanero y/o subpartidas.
    Devuelve JSON { ok: True/False, mensaje: ... }
    """
    try:
        # si venís por fetch(FormData) no podés usar request.get_json()
        codigo = request.form.get("codigo_subpartida") or request.form.get("codigo")  # hidden
        descripcion = request.form.get("descripcion", "").strip()
        ga = request.form.get("ga_porcentaje") or request.form.get("ga")
        iehd = request.form.get("porcentaje_iehd")
        unidad = request.form.get("unidad_medida") or request.form.get("unidad")
        medida_f = request.form.get("medida_en_frontera") or request.form.get("medida")
        tipo_doc = request.form.get("tipo_documento") or request.form.get("tipo_doc")
        entidad = request.form.get("tipo_entidad_emite") or request.form.get("entidad")
        disp_legal = request.form.get("disp_legal") or request.form.get("form_disp_legal")
        documento = request.form.get("documento") or request.form.get("form_documento")
        observ = request.form.get("observaciones") or request.form.get("observaciones")

        if not codigo:
            return jsonify({"ok": False, "mensaje": "Falta código de subpartida"}), 400

        conn = get_db_connection()
        cur = conn.cursor()

        # 1) actualizar tabla subpartidas (si existe la columna descripcion_subpartida)
        try:
            cur.execute("""
                UPDATE subpartidas
                SET descripcion_subpartida = %s
                WHERE codigo_subpartida = %s
            """, (descripcion, codigo))
        except Exception:
            # si tabla/columnas diferentes, ignorar y continuar
            pass

        # 2) actualizar tabla despacho_aduanero (insertar si no existe)
        # Intentamos UPDATE primero
        cur.execute("""
            SELECT id FROM despacho_aduanero WHERE codigo_subpartida = %s
        """, (codigo,))
        existe = cur.fetchone()

        if existe:
            cur.execute("""
                UPDATE despacho_aduanero
                SET ga_porcentaje=%s,
                    porcentaje_iehd=%s,
                    unidad_medida=%s,
                    medida_en_frontera=%s,
                    tipo_documento=%s,
                    tipo_entidad_emite=%s,
                    disp_legal=%s,
                    documento=%s,
                    observaciones=%s
                WHERE codigo_subpartida=%s
            """, (ga or None, iehd or None, unidad or None, medida_f or None,
                  tipo_doc or None, entidad or None, disp_legal or None, documento or None, observ or None, codigo))
        else:
            cur.execute("""
                INSERT INTO despacho_aduanero (
                    codigo_subpartida, ga_porcentaje, porcentaje_iehd, unidad_medida,
                    medida_en_frontera, tipo_documento, tipo_entidad_emite,
                    disp_legal, documento, observaciones
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (codigo, ga or None, iehd or None, unidad or None, medida_f or None,
                  tipo_doc or None, entidad or None, disp_legal or None, documento or None, observ or None))

        conn.commit()
        conn.close()

        return jsonify({"ok": True, "mensaje": "Arancel actualizado."})
    except Exception as e:
        try:
            conn.rollback()
            conn.close()
        except Exception:
            pass
        return jsonify({"ok": False, "mensaje": "Error: " + str(e)}), 500


@app.route("/admin/arancel/eliminar", methods=["POST"])
@login_required(role="admin")
def admin_arancel_eliminar():
    """
    Elimina el registro relacionado con la subpartida.
    Recibe JSON { codigo_subpartida: "0101..." } o FormData con ese campo.
    """
    try:
        data = {}
        if request.is_json:
            data = request.get_json()
        else:
            # por seguridad aceptar form data tambien
            data["codigo_subpartida"] = request.form.get("codigo_subpartida") or request.form.get("codigo")

        codigo = data.get("codigo_subpartida")
        if not codigo:
            return jsonify({"ok": False, "mensaje": "Falta código para eliminar."}), 400

        conn = get_db_connection()
        cur = conn.cursor()

        # eliminar en despacho_aduanero primero (si corresponde)
        cur.execute("DELETE FROM despacho_aduanero WHERE codigo_subpartida = %s", (codigo,))
        # opcional: eliminar en subpartidas si querés (comentar si no aplica)
        # cur.execute("DELETE FROM subpartidas WHERE codigo_subpartida = %s", (codigo,))

        conn.commit()
        conn.close()

        return jsonify({"ok": True, "mensaje": "Arancel eliminado."})
    except Exception as e:
        try:
            conn.rollback()
            conn.close()
        except Exception:
            pass
        return jsonify({"ok": False, "mensaje": "Error: " + str(e)}), 500





if __name__ == "__main__":
    app.run(debug=True)
