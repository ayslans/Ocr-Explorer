import subprocess
import sys
from pathlib import Path

from scripts.credential_scan import scan_all_credentials


def run_tool(name: str, command: list[str]) -> bool:
    print(f"\n=== Executando {name} ===")
    print(f"Comando: {' '.join(command)}")
    result = subprocess.run(command, capture_output=True, text=True, check=False)

    if result.stdout:
        print("[STDOUT]")
        print(result.stdout.strip())
    if result.stderr:
        print("[STDERR]")
        print(result.stderr.strip())

    if result.returncode == 0:
        print(f"-> {name} finalizado com SUCESSO!")
        return True
    else:
        print(f"-> {name} encontrou problemas (código de saída: {result.returncode})")
        return False


def main():
    workspace = Path(__file__).resolve().parents[1]
    venv_bin = workspace / ".venv" / "Scripts"

    # Executables
    black_exe = str(venv_bin / "black.exe")
    ruff_exe = str(venv_bin / "ruff.exe")
    vulture_exe = str(venv_bin / "vulture.exe")
    pytest_exe = str(venv_bin / "pytest.exe")
    mypy_exe = str(venv_bin / "mypy.exe")

    app_dir = str(workspace / "app")

    success = True

    # ──────────────────────────────────────────────────────────────
    # 0. VARREDURA DE CREDENCIAIS (Bandit + detect-secrets)
    #    Varre TODA a aplicação em busca de segredos expostos.
    # ──────────────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("  ETAPA 0 — VARREDURA DE CREDENCIAIS")
    print("=" * 60)

    cred_report = scan_all_credentials(workspace)

    if cred_report["overall_status"] == "CREDENTIALS_EXPOSED":
        print(
            f"⛔ {cred_report['total_findings']} credencial(is) exposta(s) detectada(s)!"
        )
        bandit = cred_report["bandit"]
        if bandit.get("findings"):
            print("\n  [Bandit]")
            for f in bandit["findings"]:
                print(
                    f"    ⚠ {f['file']}:{f['line']} [{f['test_id']}] {f['description']}"
                )
        ds = cred_report["detect_secrets"]
        if ds.get("findings"):
            print("\n  [detect-secrets]")
            for f in ds["findings"]:
                print(f"    ⚠ {f['file']}:{f['line']} [{f['type']}]")
        success = False
    else:
        print("✅ Nenhuma credencial exposta detectada em nenhum artefato.")

    # ──────────────────────────────────────────────────────────────
    # 1. Black (Formatação e Correção de Estilo)
    # ──────────────────────────────────────────────────────────────
    success &= run_tool("Black (Formatador)", [black_exe, app_dir])

    # ──────────────────────────────────────────────────────────────
    # 2. Ruff (Linter e Correções Automáticas)
    # ──────────────────────────────────────────────────────────────
    success &= run_tool("Ruff (Linter & Fix)", [ruff_exe, "check", app_dir, "--fix"])

    # ──────────────────────────────────────────────────────────────
    # 3. Vulture (Detecção de Códigos/Classes Órfãs)
    # ──────────────────────────────────────────────────────────────
    whitelist_file = str(workspace / "scripts" / "vulture_whitelist.py")
    run_tool("Vulture (Código/Classes Órfãs)", [vulture_exe, app_dir, whitelist_file])

    # ──────────────────────────────────────────────────────────────
    # 4. DEBUGGER — Mypy (Análise Estática de Tipos)
    #    Detecta bugs de tipo antes do runtime.
    # ──────────────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("  ETAPA 4 — DEBUGGER: Mypy (Análise Estática de Tipos)")
    print("=" * 60)
    success &= run_tool(
        "Mypy (Type Checker)",
        [mypy_exe, app_dir, "--ignore-missing-imports", "--check-untyped-defs"],
    )

    # ──────────────────────────────────────────────────────────────
    # 5. DEBUGGER — pytest (Suíte de Testes com Cobertura)
    #    Executa todos os testes e gera relatório de cobertura.
    # ──────────────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("  ETAPA 5 — DEBUGGER: pytest (Testes + Cobertura)")
    print("=" * 60)
    tests_dir = str(workspace / "tests")
    success &= run_tool(
        "pytest (Testes Automatizados + Coverage)",
        [
            pytest_exe,
            tests_dir,
            "-v",
            "--tb=long",
            f"--cov={app_dir}",
            "--cov-report=term-missing",
            f"--cov-report=html:{workspace / 'logs' / 'coverage_html'}",
            "--no-header",
        ],
    )

    print("\n==========================================")
    if success:
        print("Pipeline de qualidade + debugger finalizado com sucesso!")
        sys.exit(0)
    else:
        print("Avisos: Alguns analisadores detectaram problemas ajustáveis.")
        sys.exit(1)


if __name__ == "__main__":
    main()
