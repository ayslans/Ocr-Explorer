import os
from pathlib import Path

from dotenv import load_dotenv

# Load environment variables
load_dotenv()


class Config:
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
    OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-6.2-sol")
    # Compares with the first reading of scanned documents
    OPENAI_SECOND_MODEL = os.getenv("OPENAI_SECOND_MODEL") or OPENAI_MODEL

    # Signs and verifies the JWTs required on every route
    JWT_SECRET = os.getenv("JWT_SECRET", "")

    # Interactive docs describe the API without a token, so they are opt-in
    ENABLE_DOCS = os.getenv("ENABLE_DOCS", "").lower() == "true"

    # LGPD settings
    ANONYMIZATION_SALT = os.getenv("ANONYMIZATION_SALT", "default_salt_needs_change")
    DATA_RETENTION_DAYS = int(os.getenv("DATA_RETENTION_DAYS", "30"))

    # ISO 27004 Monitoring directories & files
    AUDIT_LOG_PATH = Path(os.getenv("AUDIT_LOG_PATH", "logs/audit.log"))
    ISO_METRICS_PATH = Path(os.getenv("ISO_METRICS_PATH", "logs/iso_metrics.json"))
    DATA_DIR = Path(os.getenv("DATA_DIR", "data"))

    # Cryptography configuration key (Fernet Key)
    # Generate dynamically if missing so the system remains functional and secure by default
    CRYPTO_KEY = os.getenv("CRYPTO_KEY", "")
    if not CRYPTO_KEY:
        from app.crypto import CryptoEngine

        CRYPTO_KEY = CryptoEngine.generate_key()
        os.environ["CRYPTO_KEY"] = CRYPTO_KEY
        print(
            "[WARNING] CRYPTO_KEY is not set: using a temporary key, so clients cannot decrypt /extract responses!"
        )

    @classmethod
    def validate(cls):
        # Validate critical configs
        if len(cls.JWT_SECRET) < 32:
            raise RuntimeError("JWT_SECRET must be set with at least 32 characters")
        if cls.DATA_RETENTION_DAYS < 1:
            raise RuntimeError("DATA_RETENTION_DAYS must be at least 1")
        # pragma: allowlist nextline secret
        if not cls.OPENAI_API_KEY or cls.OPENAI_API_KEY == "your_openai_api_key_here":
            print(
                "[WARNING] OPENAI_API_KEY is not set or is using the default placeholder!"
            )
        if cls.ANONYMIZATION_SALT in (
            "",
            "default_salt_needs_change",
            "lgpd_deterministic_salt_change_me_12345",
        ):
            print(
                "[WARNING] ANONYMIZATION_SALT is using the default placeholder! Please change it for production security."
            )

        # Ensure log and data directories exist
        cls.AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        cls.ISO_METRICS_PATH.parent.mkdir(parents=True, exist_ok=True)
        cls.DATA_DIR.mkdir(parents=True, exist_ok=True)


# Run validation on import
Config.validate()
