"""
conftest.py — Fixtures compartilhadas para toda a suíte de testes.
Garante que os módulos da aplicação sejam importáveis e fornece
objetos reutilizáveis (FastAPI TestClient, chaves crypto, etc.).
"""

import os
import secrets
import sys
import tempfile
from pathlib import Path

import pytest

# Garantir que o root do projeto esteja no sys.path para imports
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Sobrescreve o ambiente: a rota /quality roda os testes herdando o .env real
os.environ["OPENAI_API_KEY"] = "test_mock_key_for_pytest"  # pragma: allowlist secret
os.environ["OPENAI_MODEL"] = "gpt-6.2-sol"
os.environ["OPENAI_SECOND_MODEL"] = ""
os.environ["ANONYMIZATION_SALT"] = "pytest_salt_deterministic_12345"
os.environ["DATA_RETENTION_DAYS"] = "30"
os.environ["AUDIT_LOG_PATH"] = "logs/audit_test.log"
os.environ["ISO_METRICS_PATH"] = "logs/iso_metrics_test.json"
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="ocr_tests_")
os.environ["CRYPTO_KEY"] = ""
os.environ["ENABLE_DOCS"] = ""
os.environ["JWT_SECRET"] = secrets.token_hex(32)
os.environ["AIKIDO_API_KEY"] = "test_aikido_key"  # pragma: allowlist secret


@pytest.fixture
def sample_medical_text() -> str:
    """Texto médico de exemplo com PII para testes de pseudonimização."""
    return (
        "RELATÓRIO MÉDICO DE SOLICITAÇÃO\n"
        "Paciente: João da Silva\n"
        "CPF: 123.456.789-00\n"
        "E-mail: joao.silva@email.com\n"
        "Telefone: (11) 98765-4321\n"
        "Médico Solicitante: Dr. Carlos Ferreira\n"
        "CRM: 12345-SP\n"
        "Descrição: Solicitação de exames laboratoriais completos.\n"
    )


@pytest.fixture
def crypto_key() -> str:
    """Gera uma chave Fernet válida para testes de criptografia."""
    from app.crypto import CryptoEngine

    return CryptoEngine.generate_key()


@pytest.fixture
def temp_pdf(tmp_path: Path) -> Path:
    """Cria um arquivo PDF temporário (dummy) para testes de upload."""
    pdf_file = tmp_path / "test_medical.pdf"
    # PDF mínimo válido (header + empty body)
    pdf_content = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF"
    pdf_file.write_bytes(pdf_content)
    return pdf_file
