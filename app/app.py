import os
import secrets
import smtplib
import sqlite3
import ssl
from datetime import date
from email.message import EmailMessage
from io import BytesIO
from pathlib import Path

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   send_file, session, url_for)
from PIL import Image, ImageOps
from werkzeug.security import check_password_hash, generate_password_hash


app = Flask(__name__, static_folder=None)
app.config.update(
    SECRET_KEY=os.environ["SECRET_KEY"],
    DATABASE=Path(__file__).with_name("inspections.db"),
    MAX_CONTENT_LENGTH=3 * 1024 * 1024,
    SESSION_COOKIE_SAMESITE="Lax",
)
RESULTS = ("正常", "要注意", "異常")
USERS = ("admin", "staff1", "staff2")
app.config["ACCOUNTS"] = {}
for name in USERS:
    value = os.getenv(name.upper() + "_PASSWORD")
    if not value and __name__ == "__main__":
        value = secrets.token_urlsafe(10)
        print(f"今回のログイン情報  {name}  {value}", flush=True)
    if value:
        app.config["ACCOUNTS"][name] = generate_password_hash(value)
del value


def db():
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("""CREATE TABLE IF NOT EXISTS records (
            id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL,
            equipment TEXT NOT NULL, inspected TEXT NOT NULL,
            result TEXT NOT NULL, notes TEXT NOT NULL, photo BLOB,
            pending INTEGER NOT NULL DEFAULT 0)""")
    return g.db


@app.teardown_appcontext
def close_db(error):
    if "db" in g:
        g.db.close()


@app.before_request
def authorize():
    if request.endpoint == "ping":
        return None
    g.user = session.get("user")
    g.admin = g.user == "admin"
    if request.endpoint != "login" and g.user not in app.config["ACCOUNTS"]:
        return redirect(url_for("login"))
    if request.endpoint in ("admin", "delete", "retry") and not g.admin:
        abort(403)
    if request.method == "POST":
        if not session.get("csrf") or request.form.get("csrf") != session["csrf"]:
            abort(403)
    elif "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe()


@app.after_request
def headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; "
        "base-uri 'none'; form-action 'self'")
    return response


@app.get("/ping")
def ping():
    return {"status": "ok", "version": os.getenv("APP_VERSION")}


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = request.form.get("user", "")
        digest = app.config["ACCOUNTS"].get(user)
        if digest and check_password_hash(digest, request.form.get("password", "")):
            session.clear()
            session["user"] = user
            return redirect("/")
        flash("ユーザー名またはパスワードが違います。")
        return render_template("login.html"), 401
    return render_template("login.html")


@app.post("/logout")
def logout():
    session.clear()
    return redirect("/login")


def listing():
    query = request.args.get("q", "").strip()
    rows = db().execute("""SELECT id, owner, equipment, inspected, result, notes,
        photo IS NOT NULL AS has_photo, pending FROM records
        WHERE (owner = ? OR ? = 1) AND instr(lower(equipment), lower(?)) > 0
        ORDER BY inspected DESC, id DESC""", (g.user, g.admin, query)).fetchall()
    return render_template("list.html", rows=rows, query=query)


app.add_url_rule("/", "index", listing)
app.add_url_rule("/admin", "admin", listing)


def record(rid, edit=False):
    row = db().execute("SELECT * FROM records WHERE id = ?", (rid,)).fetchone()
    if row is None:
        abort(404)
    if row["owner"] != g.user and (edit or not g.admin):
        abort(403)
    return row


@app.get("/records/<int:rid>")
def detail(rid):
    return render_template("detail.html", row=record(rid))


@app.get("/records/<int:rid>/photo")
def photo(rid):
    data = record(rid)["photo"]
    if not data:
        abort(404)
    return send_file(BytesIO(data), mimetype="image/jpeg", download_name=f"{rid}.jpg")


def read_photo():
    upload = request.files.get("photo")
    if not upload:
        return None
    formats = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}
    fmt = formats.get(Path(upload.filename).suffix.lower())
    data = upload.stream.read(2097153)
    if not fmt or len(data) > 2097152:
        raise ValueError
    with Image.open(BytesIO(data), formats=[fmt]) as image:
        if image.width * image.height > 25000000:
            raise ValueError
        image.thumbnail((1600, 1600))
        output = BytesIO()
        ImageOps.exif_transpose(image).convert("RGB").save(output, "JPEG", quality=88)
        return output.getvalue()


def notify(rid):
    row = record(rid)
    if not row["pending"]:
        return
    try:
        msg = EmailMessage()
        msg["From"] = os.environ["MAIL_FROM"]
        msg["To"] = os.environ["ADMIN_EMAIL"]
        msg["Subject"] = f"設備点検 異常報告 #{rid}"
        msg.set_content("\n".join(row[k] for k in ("equipment", "inspected", "owner", "result", "notes")))
        with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), timeout=5) as server:
            server.starttls(context=ssl.create_default_context())
            if os.getenv("SMTP_USER"):
                server.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            server.send_message(msg)
    except (KeyError, ValueError, OSError, smtplib.SMTPException):
        flash("記録は保存済みです。メールは未送信です。管理者が詳細画面から再送できます。")
        return
    with db():
        db().execute("UPDATE records SET pending=0 WHERE id=?", (rid,))


@app.post("/records/<int:rid>/retry")
def retry(rid):
    notify(rid)
    return redirect(url_for("detail", rid=rid))


@app.route("/new", methods=["GET", "POST"])
@app.route("/records/<int:rid>/edit", methods=["GET", "POST"])
def edit(rid=None):
    row = record(rid, edit=True) if rid is not None else None
    if g.admin:
        abort(403)
    if request.method == "POST":
        equipment, inspected, result, notes = (
            request.form.get(k, "").strip() for k in ("equipment", "inspected", "result", "notes"))
        try:
            date.fromisoformat(inspected)
            if not 1 <= len(equipment) <= 120 or result not in RESULTS or len(notes) > 5000:
                raise ValueError
        except ValueError:
            abort(400, "設備名・日付・結果・所見の入力を確認してください。")
        try:
            data = read_photo()
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            abort(400, "2MB以下、2500万画素以下のJPEG・PNG・WebP画像を選んでください。")
        fields = (equipment, inspected, result, notes, data, result == "異常")
        with db():
            if row is None:
                rid = db().execute("""INSERT INTO records
                    (equipment, inspected, result, notes, photo, pending, owner)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""", fields + (g.user,)).lastrowid
            else:
                db().execute("""UPDATE records SET equipment=?, inspected=?, result=?,
                    notes=?, photo=coalesce(?,photo), pending=? WHERE id=? AND owner=?""",
                             fields + (rid, g.user))
        if result == "異常":
            notify(rid)
        return redirect(url_for("detail", rid=rid))
    return render_template("edit.html", row=row, results=RESULTS, today=date.today().isoformat())


@app.post("/records/<int:rid>/delete")
def delete(rid):
    record(rid)
    with db():
        db().execute("DELETE FROM records WHERE id=?", (rid,))
    flash("記録を削除しました。")
    return redirect("/")


# 演習4：写真を明るくする処理と、そのテスト（photo_light.py）
from photo_light import PhotoCheck  # noqa: E402

app.wsgi_app = PhotoCheck(app.wsgi_app)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8080, debug=False)
