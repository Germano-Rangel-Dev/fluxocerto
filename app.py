import os
import sqlite3
from datetime import datetime
from functools import wraps

import pandas as pd
from dotenv import load_dotenv
from flask import (
    Flask, render_template, request, redirect, url_for,
    session, flash, send_file
)
from werkzeug.utils import secure_filename

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "chave_padrao")

UPLOAD_FOLDER = "uploads"
OUTPUT_FOLDER = "outputs"
DATABASE = "database.db"

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["OUTPUT_FOLDER"] = OUTPUT_FOLDER

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

ALLOWED_EXTENSIONS = {"csv", "xlsx"}


# =========================
# FUNÇÕES DE BANCO DE DADOS
# =========================

def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            plan TEXT NOT NULL DEFAULT 'free',
            uploads_used INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            original_filename TEXT NOT NULL,
            cleaned_filename TEXT NOT NULL,
            report_filename TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    """)

    conn.commit()
    conn.close()


# =========================
# FUNÇÕES AUXILIARES
# =========================

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("Faça login para acessar esta página.", "warning")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated_function


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get("admin_logged"):
            flash("Acesso restrito ao administrador.", "danger")
            return redirect(url_for("admin_login"))
        return f(*args, **kwargs)
    return decorated_function


def get_plan_limit(plan):
    if plan == "free":
        return 3
    if plan == "pro":
        return 50
    if plan == "business":
        return 300
    return 3


def clean_spreadsheet(input_path, output_path):
    report_data = {}

    if input_path.endswith(".csv"):
        df = pd.read_csv(input_path)
    else:
        df = pd.read_excel(input_path)

    original_rows = len(df)
    original_columns = list(df.columns)

    df.columns = [str(col).strip().lower().replace(" ", "_") for col in df.columns]

    duplicate_rows = df.duplicated().sum()
    df = df.drop_duplicates()

    empty_rows_before = len(df)
    df = df.dropna(how="all")
    empty_rows_removed = empty_rows_before - len(df)

    for col in df.select_dtypes(include="object").columns:
        df[col] = df[col].astype(str).str.strip()

    final_rows = len(df)
    final_columns = list(df.columns)

    if output_path.endswith(".csv"):
        df.to_csv(output_path, index=False)
    else:
        df.to_excel(output_path, index=False)

    report_data["linhas_originais"] = original_rows
    report_data["linhas_finais"] = final_rows
    report_data["duplicadas_removidas"] = int(duplicate_rows)
    report_data["linhas_vazias_removidas"] = int(empty_rows_removed)
    report_data["colunas_originais"] = original_columns
    report_data["colunas_finais"] = final_columns

    return report_data


def create_report_file(report_data, report_path, original_filename):
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("RELATÓRIO DE LIMPEZA - FLUXOCERTO\n")
        f.write("=" * 50 + "\n\n")
        f.write(f"Arquivo original: {original_filename}\n")
        f.write(f"Data de processamento: {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}\n\n")

        f.write("RESUMO:\n")
        f.write(f"- Linhas originais: {report_data['linhas_originais']}\n")
        f.write(f"- Linhas finais: {report_data['linhas_finais']}\n")
        f.write(f"- Duplicadas removidas: {report_data['duplicadas_removidas']}\n")
        f.write(f"- Linhas vazias removidas: {report_data['linhas_vazias_removidas']}\n\n")

        f.write("COLUNAS ORIGINAIS:\n")
        for col in report_data["colunas_originais"]:
            f.write(f"- {col}\n")

        f.write("\nCOLUNAS FINAIS:\n")
        for col in report_data["colunas_finais"]:
            f.write(f"- {col}\n")


# =========================
# ROTAS PRINCIPAIS
# =========================

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/pricing")
def pricing():
    mp_pro = os.getenv("MERCADO_PAGO_PRO_URL", "#")
    mp_business = os.getenv("MERCADO_PAGO_BUSINESS_URL", "#")
    hotmart_pro = os.getenv("HOTMART_PRO_URL", "#")
    hotmart_business = os.getenv("HOTMART_BUSINESS_URL", "#")

    return render_template(
        "pricing.html",
        mp_pro=mp_pro,
        mp_business=mp_business,
        hotmart_pro=hotmart_pro,
        hotmart_business=hotmart_business
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"].strip()

        if not name or not email or not password:
            flash("Preencha todos os campos.", "warning")
            return redirect(url_for("register"))

        conn = get_db_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                INSERT INTO users (name, email, password, plan, uploads_used, created_at)
                VALUES (?, ?, ?, 'free', 0, ?)
            """, (name, email, password, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
            conn.commit()
            flash("Cadastro realizado com sucesso. Faça login.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Este e-mail já está cadastrado.", "danger")
            return redirect(url_for("register"))
        finally:
            conn.close()

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"].strip()

        conn = get_db_connection()
        user = conn.execute(
            "SELECT * FROM users WHERE email = ? AND password = ?",
            (email, password)
        ).fetchone()
        conn.close()

        if user:
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            flash("Login realizado com sucesso.", "success")
            return redirect(url_for("dashboard"))
        else:
            flash("E-mail ou senha inválidos.", "danger")
            return redirect(url_for("login"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Você saiu da sua conta.", "info")
    return redirect(url_for("index"))


@app.route("/dashboard", methods=["GET", "POST"])
@login_required
def dashboard():
    conn = get_db_connection()
    user = conn.execute(
        "SELECT * FROM users WHERE id = ?",
        (session["user_id"],)
    ).fetchone()

    reports = conn.execute("""
        SELECT * FROM reports
        WHERE user_id = ?
        ORDER BY id DESC
    """, (session["user_id"],)).fetchall()

    if request.method == "POST":
        if "file" not in request.files:
            flash("Nenhum arquivo enviado.", "warning")
            conn.close()
            return redirect(url_for("dashboard"))

        file = request.files["file"]

        if file.filename == "":
            flash("Escolha um arquivo.", "warning")
            conn.close()
            return redirect(url_for("dashboard"))

        if not allowed_file(file.filename):
            flash("Envie apenas arquivos CSV ou XLSX.", "danger")
            conn.close()
            return redirect(url_for("dashboard"))

        plan_limit = get_plan_limit(user["plan"])
        if user["uploads_used"] >= plan_limit:
            flash("Você atingiu o limite do seu plano. Faça upgrade.", "danger")
            conn.close()
            return redirect(url_for("pricing"))

        original_filename = secure_filename(file.filename)
        timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
        extension = original_filename.rsplit(".", 1)[1].lower()

        saved_input_name = f"{session['user_id']}_{timestamp}_{original_filename}"
        cleaned_name = f"cleaned_{session['user_id']}_{timestamp}.{extension}"
        report_name = f"report_{session['user_id']}_{timestamp}.txt"

        input_path = os.path.join(app.config["UPLOAD_FOLDER"], saved_input_name)
        output_path = os.path.join(app.config["OUTPUT_FOLDER"], cleaned_name)
        report_path = os.path.join(app.config["OUTPUT_FOLDER"], report_name)

        file.save(input_path)

        report_data = clean_spreadsheet(input_path, output_path)
        create_report_file(report_data, report_path, original_filename)

        conn.execute("""
            INSERT INTO reports (user_id, original_filename, cleaned_filename, report_filename, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (
            session["user_id"],
            original_filename,
            cleaned_name,
            report_name,
            datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        ))

        conn.execute("""
            UPDATE users
            SET uploads_used = uploads_used + 1
            WHERE id = ?
        """, (session["user_id"],))

        conn.commit()
        flash("Planilha processada com sucesso.", "success")

        user = conn.execute(
            "SELECT * FROM users WHERE id = ?",
            (session["user_id"],)
        ).fetchone()

        reports = conn.execute("""
            SELECT * FROM reports
            WHERE user_id = ?
            ORDER BY id DESC
        """, (session["user_id"],)).fetchall()

    conn.close()

    plan_limit = get_plan_limit(user["plan"])

    return render_template(
        "dashboard.html",
        user=user,
        reports=reports,
        plan_limit=plan_limit
    )


@app.route("/download/cleaned/<filename>")
@login_required
def download_cleaned(filename):
    path = os.path.join(app.config["OUTPUT_FOLDER"], filename)
    return send_file(path, as_attachment=True)


@app.route("/download/report/<filename>")
@login_required
def download_report(filename):
    path = os.path.join(app.config["OUTPUT_FOLDER"], filename)
    return send_file(path, as_attachment=True)


# =========================
# ADMIN
# =========================

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = request.form["username"].strip()
        password = request.form["password"].strip()

        admin_user = os.getenv("ADMIN_USER", "admin")
        admin_password = os.getenv("ADMIN_PASSWORD", "123456")

        if username == admin_user and password == admin_password:
            session["admin_logged"] = True
            flash("Login de administrador realizado com sucesso.", "success")
            return redirect(url_for("admin_dashboard"))
        else:
            flash("Usuário ou senha de administrador inválidos.", "danger")

    return render_template("admin_login.html")


@app.route("/admin/dashboard", methods=["GET", "POST"])
@admin_required
def admin_dashboard():
    conn = get_db_connection()

    if request.method == "POST":
        user_id = request.form["user_id"]
        new_plan = request.form["plan"]

        conn.execute(
            "UPDATE users SET plan = ? WHERE id = ?",
            (new_plan, user_id)
        )
        conn.commit()
        flash("Plano do usuário atualizado com sucesso.", "success")

    users = conn.execute("SELECT * FROM users ORDER BY id DESC").fetchall()
    conn.close()

    return render_template("admin_dashboard.html", users=users)


@app.route("/admin/logout")
def admin_logout():
    session.pop("admin_logged", None)
    flash("Administrador desconectado.", "info")
    return redirect(url_for("admin_login"))


if __name__ == "__main__":
    init_db()
    app.run(debug=True)