"""
debug_server.py — Inicia o servidor FastAPI com debugpy acoplado.

Permite attach remoto via VS Code, PyCharm ou qualquer cliente DAP
(Debug Adapter Protocol) na porta 5678.

Uso:
  python scripts/debug_server.py              # Aguarda attach do debugger
  python scripts/debug_server.py --no-wait    # Inicia sem esperar o attach

Docker:
  Exponha a porta 5678 no docker-compose.yml e execute este script
  como entrypoint alternativo para sessões de debugging.
"""

import argparse
import sys
from pathlib import Path

# Garantir que o root do projeto esteja no path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def main():
    parser = argparse.ArgumentParser(description="Debug Server com debugpy")
    parser.add_argument(
        "--no-wait",
        action="store_true",
        help="Inicia sem aguardar o attach do debugger",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=5678,
        help="Porta do debugpy (padrão: 5678)",
    )
    parser.add_argument(
        "--host",
        default="0.0.0.0",
        help="Host de escuta do debugpy (padrão: 0.0.0.0)",
    )
    args = parser.parse_args()

    import debugpy  # noqa: T100

    debugpy.listen((args.host, args.port))  # noqa: T100
    print(f"🐛 debugpy escutando em {args.host}:{args.port}")

    if not args.no_wait:
        print("⏳ Aguardando attach do debugger... (use --no-wait para pular)")
        debugpy.wait_for_client()  # noqa: T100
        print("✅ Debugger conectado!")

    # Iniciar o servidor FastAPI via uvicorn
    import uvicorn

    print("🚀 Iniciando FastAPI com debugger acoplado...")
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=False,  # reload não funciona com debugpy
        log_level="debug",
    )


if __name__ == "__main__":
    main()
