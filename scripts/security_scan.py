import os
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv

# Load env file
workspace = Path(__file__).resolve().parents[1]
load_dotenv(workspace / ".env")


def run_aikido_scan():
    api_key = os.getenv("AIKIDO_API_KEY", "")

    if not api_key or api_key == "your_aikido_api_key_here":  # pragma: allowlist secret
        print("[WARNING] AIKIDO_API_KEY não foi configurada no arquivo .env.")
        print(
            "Por favor, crie uma chave no painel do Aikido Security (Local Scanner) e configure-a."
        )
        sys.exit(1)

    image_name = "ocr_lac_extractor:v1"

    print("=== Iniciando Verificação de Segurança (Aikido Security) ===")
    print(f"Alvo: Imagem Docker '{image_name}'")

    # Run the Aikido local scanner docker image
    docker_command = [
        "docker",
        "run",
        "--rm",
        "-v",
        "/var/run/docker.sock:/var/run/docker.sock",
        "aikidosecurity/local-scanner",
        "image-scan",
        image_name,
        "--apikey",
        api_key,
    ]

    try:
        print(f"Executando scanner: {' '.join(docker_command[:-2])} --apikey ****")
        result = subprocess.run(
            docker_command, capture_output=True, text=True, check=False
        )

        if result.stdout:
            print("[STDOUT]")
            print(result.stdout.strip())
        if result.stderr:
            print("[STDERR]")
            print(result.stderr.strip())

        if result.returncode == 0:
            print(
                "-> Verificação do Aikido finalizada com sucesso! Nenhum bloqueio detectado."
            )
            sys.exit(0)
        else:
            print(
                f"-> O scanner Aikido reportou vulnerabilidades críticas (código de saída: {result.returncode})"
            )
            sys.exit(result.returncode)

    except FileNotFoundError:
        print(
            "[ERROR] O utilitário 'docker' não está instalado ou disponível no PATH do host."
        )
        print(
            "Para rodar o scanner local do Aikido, certifique-se de que o Docker Desktop está rodando."
        )
        sys.exit(1)


if __name__ == "__main__":
    run_aikido_scan()
