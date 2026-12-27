import os
from pathlib import Path

from dotenv import load_dotenv

# Load environment variables
load_dotenv()


class Config:
    MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY", "")
    MISTRAL_MODEL = os.getenv("MISTRAL_MODEL", "mistral-ocr-latest")

    # Clients must send this value in the X-API-Key header; blank disables authentication
    API_KEY = os.getenv("API_KEY", "")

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
        if (
            not cls.MISTRAL_API_KEY
            or cls.MISTRAL_API_KEY == "your_mistral_api_key_here"
        ):
            print(
                "[WARNING] MISTRAL_API_KEY is not set or is using the default placeholder!"
            )
        if not cls.API_KEY:
            print(
                "[WARNING] API_KEY is not set: the API accepts unauthenticated calls!"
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
