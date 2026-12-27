"""
test_api.py — Testes de integração para as rotas FastAPI (app/main.py).

Valida:
  - GET /quality (health check, retorna status com credential scan e quality)
  - POST /extract rejeita arquivos não-PDF
  - POST /extract processa PDF e retorna payload criptografado
  - Payload criptografado é decifrável com a chave correta
  - Todas as rotas exigem um token JWT válido
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.crypto import CryptoEngine
from app.main import app, enforce_lgpd_retention


@pytest.fixture
def client():
    """TestClient síncrono do FastAPI, autenticado como "ana"."""
    return TestClient(app, headers={"Authorization": f"Bearer {make_token()}"})


def make_token(key=None, algorithm="HS256", **claims) -> str:
    """Token válido por padrão; um claim None é removido."""
    payload = {"sub": "ana", "exp": time.time() + 60, "jti": "valido"} | claims
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, key or Config.JWT_SECRET, algorithm)


@pytest.fixture(autouse=True)
def fake_tools(monkeypatch):
    """Sem isto, /quality roda o pytest, que chama /quality outra vez."""

    async def fake_run(command):
        return {"status": "SUCCESS", "returncode": 0}

    monkeypatch.setattr("app.main.run_subprocess_tool", fake_run)
    monkeypatch.setattr(
        "app.main.scan_all_credentials", lambda _: {"overall_status": "CLEAN"}
    )


class TestHealthRoute:
    """Testes para GET /quality"""

    def test_health_returns_200(self, client: TestClient):
        response = client.get("/quality")
        assert response.status_code == 200

    def test_health_contains_overall_status(self, client: TestClient):
        data = client.get("/quality").json()
        assert "overall_status" in data

    def test_health_contains_credential_scan(self, client: TestClient):
        data = client.get("/quality").json()
        assert "credential_scan" in data

    def test_health_contains_quality_section(self, client: TestClient):
        data = client.get("/quality").json()
        assert "quality" in data
        assert "black_formatting" in data["quality"]
        assert "ruff_linter" in data["quality"]
        assert "vulture_orphan_checker" in data["quality"]

    def test_health_contains_timestamp(self, client: TestClient):
        data = client.get("/quality").json()
        assert "timestamp" in data


class TestExtractRoute:
    """Testes para POST /extract"""

    def upload(self, client, name="laudo.pdf", query=""):
        return client.post(f"/extract{query}", files={"file": (name, b"%PDF-1.4")})

    def payload(self, response):
        encrypted = response.json()["encrypted_data"]
        return json.loads(CryptoEngine.decrypt(encrypted, Config.CRYPTO_KEY))

    def test_same_name_keeps_both_and_no_raw_on_disk(
        self, client, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(Config, "DATA_DIR", tmp_path)
        ids = {self.upload(client).json().get("document_id") for _ in range(2)}
        stored = [f for f in tmp_path.rglob("*") if f.is_file()]
        assert len(ids) == 2
        assert {f.stem for f in stored} == ids
        assert {f.parent.name for f in stored} == {"sanitized"}

    def test_raw_text_only_on_request(self, client):
        assert "raw_text" not in self.payload(self.upload(client))
        with_raw = self.upload(client, query="?include_raw=true")
        assert "raw_text" in self.payload(with_raw)

    def test_uppercase_extension_is_accepted(self, client):
        assert self.upload(client, name="LAUDO.PDF").status_code == 200

    def test_oversized_pdf_is_rejected(self, client, monkeypatch):
        monkeypatch.setattr("app.main.MAX_PDF_BYTES", 5, raising=False)
        assert self.upload(client).status_code == 413

    def test_reject_non_pdf(self, client: TestClient):
        response = client.post(
            "/extract",
            files={"file": ("document.txt", b"texto simples", "text/plain")},
        )
        assert response.status_code == 400
        assert "PDF" in response.json()["detail"]

    def test_accept_pdf_returns_encrypted(self, client: TestClient, temp_pdf):
        with open(temp_pdf, "rb") as f:
            response = client.post(
                "/extract",
                files={"file": ("medical.pdf", f, "application/pdf")},
            )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "SUCCESS"
        assert "encrypted_data" in data
        assert "encryption_protocol" in data

    def test_encrypted_payload_is_decryptable(self, client: TestClient, temp_pdf):
        with open(temp_pdf, "rb") as f:
            response = client.post(
                "/extract",
                files={"file": ("medical.pdf", f, "application/pdf")},
            )
        encrypted = response.json()["encrypted_data"]
        decrypted_json = CryptoEngine.decrypt(encrypted, Config.CRYPTO_KEY)
        payload = json.loads(decrypted_json)
        assert "raw_text" not in payload
        assert payload["unverified_numbers"] is None
        assert payload["verification_method"] is None
        assert "sanitized_text" in payload
        assert "pii_occurrences_pseudonymized" in payload
        assert "timestamp" in payload
        assert payload["unverified_lines"] is None
        assert payload["review_required"] is True

    @pytest.mark.security
    def test_encrypted_payload_not_plaintext(self, client: TestClient, temp_pdf):
        with open(temp_pdf, "rb") as f:
            response = client.post(
                "/extract",
                files={"file": ("medical.pdf", f, "application/pdf")},
            )
        encrypted = response.json()["encrypted_data"]
        # Não deve conter texto legível do relatório
        assert "Paciente" not in encrypted
        assert "CPF" not in encrypted

    @pytest.mark.security
    @pytest.mark.parametrize("prefix", ["../", "..\\\\", "/pasta/", "C:\\\\pasta\\\\"])
    def test_client_folder_is_dropped(self, client: TestClient, prefix: str):
        body = (
            '--x\r\nContent-Disposition: form-data; name="file"; '
            f'filename="{prefix}laudo.pdf"\r\n'
            "Content-Type: application/pdf\r\n\r\n%PDF-1.4\r\n--x--\r\n"
        )
        response = client.post(
            "/extract",
            content=body.encode(),
            headers={"Content-Type": "multipart/form-data; boundary=x"},
        )
        assert response.status_code == 200
        assert response.json()["filename"] == "laudo.pdf"


@pytest.mark.security
class TestJwtAuth:
    """Autenticação por Authorization: Bearer <JWT>."""

    @pytest.mark.parametrize(
        "make_header",
        [
            lambda: None,
            lambda: "Bearer nao-e-jwt",
            lambda: f"Basic {make_token()}",
            lambda: f"Bearer {make_token(key='x' * 32)}",
            lambda: f"Bearer {make_token(algorithm='HS512')}",
            lambda: f"Bearer {jwt.encode({'sub': 'ana', 'exp': time.time() + 60}, None, 'none')}",
            lambda: f"Bearer {make_token(exp=time.time() - 1)}",
            lambda: f"Bearer {make_token(exp=None)}",
            lambda: f"Bearer {make_token(sub=None)}",
            lambda: f"Bearer {make_token(jti=None)}",
        ],
        ids=[
            "ausente",
            "malformado",
            "esquema",
            "assinatura",
            "algoritmo",
            "sem-assinatura",
            "expirado",
            "sem-exp",
            "sem-sub",
            "sem-jti",
        ],
    )
    @pytest.mark.parametrize(
        ("method", "path"), [("GET", "/quality"), ("POST", "/extract")]
    )
    def test_invalid_token_is_rejected(self, make_header, method, path):
        header = make_header()
        response = TestClient(app).request(
            method,
            path,
            headers={"Authorization": header} if header else {},
            files={"file": ("a.pdf", b"%PDF-1.4")} if method == "POST" else None,
        )
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"

    def test_operator_comes_from_token(self, client: TestClient, temp_pdf, monkeypatch):
        operators = set()
        monkeypatch.setattr(
            "app.main.log_audit_event",
            lambda user_id, **event: operators.add(user_id),
        )
        response = client.post(
            "/extract?user_id=outra-pessoa",
            files={"file": ("medical.pdf", temp_pdf.read_bytes())},
        )
        assert response.status_code == 200
        assert operators == {"ana"}

    def test_script_token_is_accepted(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "create_token.py"
        token = subprocess.run(
            [sys.executable, str(script), "ana"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        # 400 = passou pela autenticação e parou na validação do PDF
        response = TestClient(app).post(
            "/extract",
            files={"file": ("a.txt", b"x")},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 400

    def revoke(self, jti, data_dir):
        script = Path(__file__).resolve().parents[1] / "scripts" / "revoke_token.py"
        env = os.environ | {"DATA_DIR": str(data_dir)}
        command = [sys.executable, str(script), jti]
        return subprocess.run(command, env=env, capture_output=True).returncode

    def test_revoked_token_is_rejected(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Config, "DATA_DIR", tmp_path)
        # Edited on Windows: CRLF, blank line and no final line break
        (tmp_path / "revoked_tokens.txt").write_bytes(b"\r\noutro\r\nmais-um")
        assert self.revoke("abc", tmp_path) == 0

        def status(jti):
            headers = {"Authorization": f"Bearer {make_token(jti=jti)}"}
            files = {"file": ("a.txt", b"x")}
            return (
                TestClient(app)
                .post("/extract", files=files, headers=headers)
                .status_code
            )

        revoked = [status(jti) for jti in ("abc", "outro", "mais-um")]
        assert revoked == [401, 401, 401]
        assert status("valido") == 400

    def test_revoking_a_whole_token_is_refused(self, tmp_path):
        assert self.revoke(make_token(), tmp_path / "novo") == 2
        assert self.revoke("abc", tmp_path / "novo") == 0

    @pytest.mark.parametrize("secret", ["", "curto"])
    def test_weak_secret_blocks_startup(self, monkeypatch, secret):
        monkeypatch.setattr(Config, "JWT_SECRET", secret)
        with pytest.raises(RuntimeError, match="JWT_SECRET"):
            Config.validate()


def test_retention_covers_every_data_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path)
    expired = time.time() - (Config.DATA_RETENTION_DAYS + 1) * 86400
    for folder in ("input", "raw", "sanitized"):
        (tmp_path / folder).mkdir()
        for name in ("old.txt", "new.txt"):
            (tmp_path / folder / name).write_text("x")
        os.utime(tmp_path / folder / "old.txt", (expired, expired))

    enforce_lgpd_retention()

    assert sorted(f.name for f in tmp_path.rglob("*.txt")) == ["new.txt"] * 3


def test_retention_survives_file_removed_by_a_request(tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path)
    for folder in ("input", "raw"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "old.txt").write_text("x")
        os.utime(tmp_path / folder / "old.txt", (0, 0))
    real_is_file = Path.is_file

    def is_file_then_removed(path):
        found = real_is_file(path)
        if path.parent.name == "input":
            path.unlink(missing_ok=True)
        return found

    monkeypatch.setattr(Path, "is_file", is_file_then_removed)
    enforce_lgpd_retention()

    assert not list(tmp_path.rglob("*.txt"))


@pytest.mark.parametrize("fails", [False, True])
def test_retention_audit_omits_old_file_names(tmp_path, monkeypatch, caplog, fails):
    monkeypatch.setattr(Config, "DATA_DIR", tmp_path)
    (tmp_path / "raw").mkdir()
    document_id = "a" * 32
    for name in ("ana_lima_raw.txt", f"{document_id}.txt"):
        (tmp_path / "raw" / name).write_text("x")
        os.utime(tmp_path / "raw" / name, (0, 0))
    if fails:

        def locked(path):
            raise PermissionError(13, "em uso", str(path))

        monkeypatch.setattr(Path, "unlink", locked)

    with caplog.at_level("INFO", logger="audit_logger"):
        enforce_lgpd_retention()

    assert "ana_lima" not in caplog.text
    assert f"{document_id}.txt" in caplog.text
    assert caplog.text.count("LGPD_RETENTION_DELETE") == 2


def test_retention_requires_at_least_one_day(monkeypatch):
    monkeypatch.setattr(Config, "DATA_RETENTION_DAYS", 0)
    with pytest.raises(RuntimeError, match="DATA_RETENTION_DAYS"):
        Config.validate()


def test_retention_runs_on_startup_and_survives_errors(monkeypatch):
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise OSError("disco indisponível")

    monkeypatch.setattr("app.main.enforce_lgpd_retention", flaky)
    monkeypatch.setattr("app.main.RETENTION_INTERVAL_SECONDS", 0.01, raising=False)
    with TestClient(app):
        time.sleep(0.3)
    assert len(calls) >= 2


@pytest.mark.security
@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_docs_are_closed_by_default(path):
    assert TestClient(app).get(path).status_code == 404
