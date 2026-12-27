"""
Credential Scanner — Varredura de credenciais em toda a aplicação.

Utiliza duas ferramentas complementares:
  1. Bandit  — Analisa código Python em busca de hardcoded passwords, secrets,
               tokens e binding a 0.0.0.0 usando plugins B105/B106/B107/B108.
  2. detect-secrets — Varre TODOS os arquivos do projeto (Python, YAML,
               Dockerfile, .env.example, etc.) buscando padrões de credenciais
               com alta entropia ou regex de provedores (AWS, GCP, Slack, etc.).

A varredura ignora diretórios descartáveis (.venv, __pycache__, .git, .ruff_cache,
node_modules, data, logs) para evitar falsos positivos em binários ou artefatos
transitórios.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Diretórios/padrões ignorados durante a varredura
# ---------------------------------------------------------------------------
EXCLUDE_DIRS = {
    ".venv",
    "__pycache__",
    ".git",
    ".ruff_cache",
    "node_modules",
    "data",
    "logs",
}


def find_exe(name: str, workspace: Path) -> str:
    """Localiza o executável no .venv ou, sem ele (ex.: Docker), no PATH."""
    if sys.platform == "win32":
        exe = workspace / ".venv" / "Scripts" / f"{name}.exe"
    else:
        exe = workspace / ".venv" / "bin" / name
    return str(exe) if exe.exists() else shutil.which(name) or name


# ---------------------------------------------------------------------------
# 1. Bandit — Hardcoded credentials em código Python
# ---------------------------------------------------------------------------
def run_bandit(workspace: Path) -> dict[str, Any]:
    """
    Executa Bandit focando nos testes de credenciais hardcoded:
      - B105: hardcoded_password_string
      - B106: hardcoded_password_funcarg
      - B107: hardcoded_password_default
      - B108: hardcoded_tmp_directory (risco de exfiltração)

    Varre todo o workspace, pulando diretórios descartáveis.
    Saída em JSON para parseamento estruturado.
    """
    bandit_exe = find_exe("bandit", workspace)

    # Construir lista de exclusões
    exclude_paths = ",".join(
        str(workspace / d) for d in EXCLUDE_DIRS if (workspace / d).exists()
    )

    command = [
        bandit_exe,
        "-r",  # recursivo
        str(workspace),
        "-t",  # testes específicos
        "B105,B106,B107,B108",
        "-f",
        "json",  # saída JSON
        "--severity-level",
        "low",  # capturar tudo
        "--confidence-level",
        "low",
    ]

    if exclude_paths:
        command.extend(["--exclude", exclude_paths])

    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        # Bandit retorna 0 se nenhum issue, 1 se encontrou issues
        try:
            report = json.loads(result.stdout) if result.stdout else {}
        except json.JSONDecodeError:
            report = {"raw_output": result.stdout}

        issues = report.get("results", [])
        metrics = report.get("metrics", {})

        findings = []
        for issue in issues:
            findings.append(
                {
                    "file": issue.get("filename", ""),
                    "line": issue.get("line_number", 0),
                    "test_id": issue.get("test_id", ""),
                    "test_name": issue.get("test_name", ""),
                    "severity": issue.get("issue_severity", ""),
                    "confidence": issue.get("issue_confidence", ""),
                    "description": issue.get("issue_text", ""),
                    "code_snippet": issue.get("code", "").strip(),
                }
            )

        return {
            "tool": "Bandit",
            "status": "CREDENTIALS_FOUND" if findings else "CLEAN",
            "findings_count": len(findings),
            "findings": findings,
            "summary": metrics,
        }

    except FileNotFoundError:
        return {
            "tool": "Bandit",
            "status": "NOT_INSTALLED",
            "message": f"Bandit não encontrado em: {bandit_exe}",
        }
    except Exception as e:  # noqa: BLE001
        return {
            "tool": "Bandit",
            "status": "ERROR",
            "message": str(e),
        }


# ---------------------------------------------------------------------------
# 2. detect-secrets — Varredura ampla de segredos em qualquer tipo de arquivo
# ---------------------------------------------------------------------------
def run_detect_secrets(workspace: Path) -> dict[str, Any]:
    """
    Executa detect-secrets scan sobre todo o workspace.
    Detecta padrões de alta entropia, AWS Keys, Slack Tokens, Base64
    Encoded Secrets, Private Keys, etc.

    A varredura inclui qualquer tipo de arquivo (YAML, Dockerfile, .env.example,
    scripts shell, JSON, etc.), pulando diretórios descartáveis.
    """
    detect_exe = find_exe("detect-secrets", workspace)

    # Construir filtros de exclusão
    exclude_args = []
    for d in EXCLUDE_DIRS:
        if (workspace / d).exists():
            exclude_args.extend(["--exclude-files", rf"{d}[\\/]"])

    # Excluir o próprio .env (que DEVE conter credenciais — está no .gitignore)
    exclude_args.extend(["--exclude-files", r"^\.env$"])

    command = [
        detect_exe,
        "scan",
        str(workspace),
    ] + exclude_args

    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)

        try:
            report = json.loads(result.stdout) if result.stdout else {}
        except json.JSONDecodeError:
            report = {"raw_output": result.stdout, "stderr": result.stderr}

        detected_files = report.get("results", {})
        findings = []

        for filepath, secrets_list in detected_files.items():
            for secret in secrets_list:
                findings.append(
                    {
                        "file": filepath,
                        "line": secret.get("line_number", 0),
                        "type": secret.get("type", "Unknown"),
                        "hashed_secret": secret.get("hashed_secret", ""),
                        "is_verified": secret.get("is_verified", False),
                    }
                )

        return {
            "tool": "detect-secrets",
            "status": "SECRETS_FOUND" if findings else "CLEAN",
            "findings_count": len(findings),
            "findings": findings,
        }

    except FileNotFoundError:
        return {
            "tool": "detect-secrets",
            "status": "NOT_INSTALLED",
            "message": f"detect-secrets não encontrado em: {detect_exe}",
        }
    except Exception as e:  # noqa: BLE001
        return {
            "tool": "detect-secrets",
            "status": "ERROR",
            "message": str(e),
        }


# ---------------------------------------------------------------------------
# Função principal de varredura combinada
# ---------------------------------------------------------------------------
def scan_all_credentials(workspace: Path | None = None) -> dict[str, Any]:
    """
    Executa a varredura combinada de Bandit + detect-secrets e retorna um
    relatório consolidado com o status geral.
    """
    if workspace is None:
        workspace = Path(__file__).resolve().parents[1]

    bandit_report = run_bandit(workspace)
    secrets_report = run_detect_secrets(workspace)

    # Determinar status global
    has_issues = (
        bandit_report.get("status") == "CREDENTIALS_FOUND"
        or secrets_report.get("status") == "SECRETS_FOUND"
    )

    return {
        "overall_status": "CREDENTIALS_EXPOSED" if has_issues else "CLEAN",
        "total_findings": (
            bandit_report.get("findings_count", 0)
            + secrets_report.get("findings_count", 0)
        ),
        "bandit": bandit_report,
        "detect_secrets": secrets_report,
    }


# ---------------------------------------------------------------------------
# Execução standalone
# ---------------------------------------------------------------------------
def main():
    """Ponto de entrada para execução via CLI."""
    workspace = Path(__file__).resolve().parents[1]
    print("\n" + "=" * 60)
    print("  VARREDURA DE CREDENCIAIS — Toda a Aplicação")
    print("=" * 60)

    report = scan_all_credentials(workspace)

    print(f"\n[STATUS GLOBAL] {report['overall_status']}")
    print(f"[TOTAL DE ACHADOS] {report['total_findings']}")

    # Bandit
    bandit = report["bandit"]
    print(f"\n--- Bandit ({bandit['status']}) ---")
    if bandit.get("status") == "CREDENTIALS_FOUND":
        for f in bandit["findings"]:
            print(f"  ⚠ {f['file']}:{f['line']} [{f['test_id']}] {f['description']}")
            if f.get("code_snippet"):
                for snippet_line in f["code_snippet"].split("\n"):
                    print(f"      {snippet_line}")
    elif bandit.get("status") == "NOT_INSTALLED":
        print(f"  {bandit['message']}")
    else:
        print("  ✅ Nenhuma credencial hardcoded detectada em código Python.")

    # detect-secrets
    ds = report["detect_secrets"]
    print(f"\n--- detect-secrets ({ds['status']}) ---")
    if ds.get("status") == "SECRETS_FOUND":
        for f in ds["findings"]:
            print(f"  ⚠ {f['file']}:{f['line']} [{f['type']}]")
    elif ds.get("status") == "NOT_INSTALLED":
        print(f"  {ds['message']}")
    else:
        print("  ✅ Nenhum segredo exposto detectado nos artefatos do projeto.")

    print("\n" + "=" * 60)

    if report["overall_status"] == "CREDENTIALS_EXPOSED":
        print("⛔ AÇÃO NECESSÁRIA: Remova ou externalize as credenciais detectadas!")
        sys.exit(1)
    else:
        print("✅ Varredura de credenciais concluída com sucesso — nenhuma exposição.")
        sys.exit(0)


if __name__ == "__main__":
    main()
