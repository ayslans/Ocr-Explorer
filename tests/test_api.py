"""
test_api.py — Testes de integração para as rotas FastAPI (app/main.py).

Valida:
  - GET / (health check, retorna status com credential scan e quality)
  - POST /extract rejeita arquivos não-PDF
  - POST /extract processa PDF e retorna payload criptografado
  - Payload criptografado é decifrável com a chave correta
"""

import json

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.crypto import CryptoEngine
from app.main import app


@pytest.fixture
def client():
    """TestClient síncrono do FastAPI para testes de rotas."""
    return TestClient(app)


class TestHealthRoute:
    """Testes para GET /"""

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
        assert "raw_text" in payload
        assert "sanitized_text" in payload
        assert "pii_occurrences_pseudonymized" in payload
        assert "timestamp" in payload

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
