"""
test_crypto.py — Testes unitários e de segurança para app/crypto.py.

Valida:
  - Geração de chaves Fernet válidas
  - Ciclo completo encrypt → decrypt (roundtrip)
  - Rejeição de chaves vazias/inválidas
  - Integridade da cifra (dados adulterados falham)
  - Isolamento de chaves (chave A não decifra dados da chave B)
"""

import pytest

from app.crypto import CryptoEngine


class TestCryptoKeyGeneration:
    """Testes de geração de chaves."""

    def test_generate_key_returns_string(self):
        key = CryptoEngine.generate_key()
        assert isinstance(key, str)

    def test_generate_key_is_base64(self):
        key = CryptoEngine.generate_key()
        # Fernet keys are 44 chars base64 URL-safe
        assert len(key) == 44

    def test_generate_key_unique(self):
        key1 = CryptoEngine.generate_key()
        key2 = CryptoEngine.generate_key()
        assert key1 != key2, "Cada chamada deve gerar uma chave única"


class TestCryptoEncryptDecrypt:
    """Testes de ciclo encrypt/decrypt."""

    def test_roundtrip_simple_text(self, crypto_key: str):
        plaintext = "Dados sensíveis do paciente"
        encrypted = CryptoEngine.encrypt(plaintext, crypto_key)
        decrypted = CryptoEngine.decrypt(encrypted, crypto_key)
        assert decrypted == plaintext

    def test_roundtrip_json_payload(self, crypto_key: str):
        import json

        payload = {"cpf": "123.456.789-00", "nome": "João da Silva"}
        plaintext = json.dumps(payload)
        encrypted = CryptoEngine.encrypt(plaintext, crypto_key)
        decrypted = CryptoEngine.decrypt(encrypted, crypto_key)
        assert json.loads(decrypted) == payload

    def test_roundtrip_unicode_medical_text(self, crypto_key: str):
        text = "Diagnóstico: Não há evidências de patologias. Médico: Dr. José Müller"
        encrypted = CryptoEngine.encrypt(text, crypto_key)
        decrypted = CryptoEngine.decrypt(encrypted, crypto_key)
        assert decrypted == text

    def test_encrypted_differs_from_plaintext(self, crypto_key: str):
        plaintext = "Dados confidenciais"
        encrypted = CryptoEngine.encrypt(plaintext, crypto_key)
        assert encrypted != plaintext

    def test_encryption_is_non_deterministic(self, crypto_key: str):
        """Fernet usa IV aleatório — mesma entrada gera cifras diferentes."""
        plaintext = "Same input"
        enc1 = CryptoEngine.encrypt(plaintext, crypto_key)
        enc2 = CryptoEngine.encrypt(plaintext, crypto_key)
        assert enc1 != enc2, "Criptografia deve usar IV aleatório"


@pytest.mark.security
class TestCryptoSecurityConstraints:
    """Testes de segurança e rejeição de uso indevido."""

    def test_empty_key_encrypt_raises(self):
        with pytest.raises(ValueError, match="vazia ou inválida"):
            CryptoEngine.encrypt("data", "")

    def test_empty_key_decrypt_raises(self):
        with pytest.raises(ValueError, match="vazia ou inválida"):
            CryptoEngine.decrypt("token", "")

    def test_wrong_key_cannot_decrypt(self):
        key_a = CryptoEngine.generate_key()
        key_b = CryptoEngine.generate_key()
        encrypted = CryptoEngine.encrypt("segredo", key_a)
        with pytest.raises(Exception):  # noqa: B017
            CryptoEngine.decrypt(encrypted, key_b)

    def test_tampered_ciphertext_fails(self, crypto_key: str):
        encrypted = CryptoEngine.encrypt("dados protegidos", crypto_key)
        # Adultera o ciphertext
        tampered = encrypted[:-4] + "XXXX"
        with pytest.raises(Exception):  # noqa: B017
            CryptoEngine.decrypt(tampered, crypto_key)
