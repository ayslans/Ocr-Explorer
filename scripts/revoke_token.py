"""
revoke_token.py — Revoga um token JWT pelo identificador (jti) exibido na emissão.

Uso:
  python scripts/revoke_token.py 3f2b9c...
"""

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv


def main():
    parser = argparse.ArgumentParser(description="Revoga um token JWT de acesso à API")
    parser.add_argument("jti", help="Identificador exibido por create_token.py")
    jti = parser.parse_args().jti
    if not jti or "." in jti or jti.split() != [jti]:
        parser.error("informe o identificador (jti), não o token")

    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env")
    data_dir = root / os.getenv("DATA_DIR", "data")
    data_dir.mkdir(parents=True, exist_ok=True)
    # Leading line break: the file may have been edited without a final one
    with open(data_dir / "revoked_tokens.txt", "a", encoding="utf-8") as f:
        f.write(f"\n{jti}\n")
    print(f"Token {jti} revogado")


if __name__ == "__main__":
    main()
