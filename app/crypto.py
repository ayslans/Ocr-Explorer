from cryptography.fernet import Fernet


class CryptoEngine:
    @staticmethod
    def generate_key() -> str:
        """Generates a random Fernet key."""
        return Fernet.generate_key().decode()

    @staticmethod
    def encrypt(data: str, key: str) -> str:
        """Encrypts data using Fernet symmetric encryption."""
        if not key:
            raise ValueError("Chave de criptografia vazia ou inválida.")
        f = Fernet(key.encode())
        return f.encrypt(data.encode()).decode()

    @staticmethod
    def decrypt(token: str, key: str) -> str:
        """Decrypts data using Fernet symmetric encryption."""
        if not key:
            raise ValueError("Chave de criptografia vazia ou inválida.")
        f = Fernet(key.encode())
        return f.decrypt(token.encode()).decode()
