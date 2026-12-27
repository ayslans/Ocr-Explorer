"""
create_token.py — Emite um token JWT de acesso à API, assinado com JWT_SECRET.

Uso:
  python scripts/create_token.py ana              # válido por 8 horas
  python scripts/create_token.py ana --hours 720
"""

import argparse
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
from dotenv import load_dotenv


def main():
    parser = argparse.ArgumentParser(description="Emite um token JWT de acesso à API")
    parser.add_argument("operator", help="Operador registrado na auditoria")
    parser.add_argument("--hours", type=int, default=8, help="Validade (padrão: 8)")
    args = parser.parse_args()

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    secret = os.getenv("JWT_SECRET", "")
    if len(secret) < 32:
        parser.error("defina JWT_SECRET no .env com pelo menos 32 caracteres")

    expires = datetime.now(timezone.utc) + timedelta(hours=args.hours)
    print(jwt.encode({"sub": args.operator, "exp": expires}, secret, "HS256"))


if __name__ == "__main__":
    main()
