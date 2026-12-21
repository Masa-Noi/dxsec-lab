from io import BytesIO
import secrets
from unittest.mock import patch

import pytest
from PIL import Image
from werkzeug.security import generate_password_hash

from app import app, USERS


@pytest.fixture
def clients(tmp_path, monkeypatch):
    credentials = {u: secrets.token_urlsafe() for u in USERS}
    monkeypatch.setitem(app.config, "DATABASE", tmp_path / "test.db")
    monkeypatch.setitem(app.config, "ACCOUNTS", {
        u: generate_password_hash(p) for u, p in credentials.items()})
    monkeypatch.delenv("SMTP_HOST", raising=False)
    clients = []
    for user, value in credentials.items():
        client = app.test_client()
        client.get("/login")
        assert post(client, "/login", user=user, password=value).status_code == 302
        assert client.get("/").status_code == 200
        clients.append(client)
    return clients


def post(client, path, **data):
    with client.session_transaction() as session:
        data["csrf"] = session["csrf"]
    return client.post(path, data=data)


def picture(fmt="PNG"):
    buf = BytesIO()
    Image.new("RGB", (2000, 500)).save(buf, fmt)
    buf.seek(0)
    return buf, "../../photo." + fmt.lower()


fields = dict(equipment="ポンプA", inspected="2026-01-02", result="正常", notes="<test>")


def test_access(clients):
    admin, one, two = clients
    anon = app.test_client()
    for path in ("/", "/admin", "/records/1", "/records/1/photo", "/new"):
        assert anon.get(path).status_code == 302
    assert one.post("/new", data=fields).status_code == 403
    assert one.get("/new").status_code == 200
    assert post(one, "/new", **fields, photo=picture()).status_code == 302
    assert "ポンプA" not in two.get("/?q=A").text
    for path in ("/admin", "/records/1", "/records/1/photo", "/records/1/edit"):
        assert two.get(path).status_code == 403
    assert post(two, "/records/1/edit", **fields).status_code == 403
    assert post(one, "/records/1/delete").status_code == 403
    assert post(one, "/records/1/retry").status_code == 403
    assert "ポンプA" in admin.get("/admin").text
    assert "ポンプA" not in one.get("/?q=B").text
    assert "&lt;test&gt;" in one.get("/records/1").text
    assert one.get("/records/1/edit").status_code == 200
    assert post(one, "/records/1/edit", **dict(fields, result="要注意")).status_code == 302
    assert "要注意" in admin.get("/records/1").text
    img = Image.open(BytesIO(admin.get("/records/1/photo").data))
    assert img.format == "JPEG" and img.size == (1600, 400)
    assert post(admin, "/records/1/delete").status_code == 302
    assert one.get("/records/1/photo").status_code == 404


def test_validation(clients):
    _, one, _ = clients
    for upload in [(BytesIO(b"bad"), "a.png"), (picture()[0], "a.jpg"),
                   (picture()[0], "a.html"), (BytesIO(bytes(2097153)), "a.png")]:
        assert post(one, "/new", **fields, photo=upload).status_code == 400
    for fmt in ("JPEG", "WEBP"):
        assert post(one, "/new", **fields, photo=picture(fmt)).status_code == 302


def test_mail(clients, monkeypatch):
    admin, one, _ = clients
    abnormal = dict(fields, result="異常")
    assert post(one, "/new", **abnormal).status_code == 302
    assert "未送信" in admin.get("/records/1").text
    monkeypatch.setenv("MAIL_FROM", "app@example.invalid")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.invalid")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.invalid")
    monkeypatch.delenv("SMTP_USER", raising=False)
    with patch("app.smtplib.SMTP") as smtp:
        server = smtp.return_value.__enter__.return_value
        post(admin, "/records/1/retry")
        assert "未送信" not in admin.get("/records/1").text
        post(one, "/new", **abnormal)
        assert server.send_message.call_count == 2
        assert server.send_message.call_args.args[0]["To"] == "admin@example.invalid"


def test_ping_without_login(monkeypatch):
    monkeypatch.setenv("APP_VERSION", "test-123")
    response = app.test_client().get("/ping")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "version": "test-123"}
    assert "Set-Cookie" not in response.headers
