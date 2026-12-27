import asyncio
import gc
import json
import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path, PureWindowsPath
from typing import Any
from uuid import uuid4

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile

from app.auth import require_jwt
from app.config import Config
from app.crypto import CryptoEngine
from app.extractor import OpenAIOCRExtractor
from app.monitor import log_audit_event
from scripts.credential_scan import find_exe, scan_all_credentials

MAX_PDF_BYTES = 50_000_000  # OpenAI file input limit
RETENTION_INTERVAL_SECONDS = 24 * 60 * 60


async def retention_loop() -> None:
    """Enforces data retention at startup and then once per interval."""
    while True:
        try:
            await asyncio.to_thread(enforce_lgpd_retention)
        except Exception as e:  # noqa: BLE001
            log_audit_event(
                user_id="system",
                action="LGPD_RETENTION_CHECK",
                resource=str(Config.DATA_DIR),
                status="FAILED",
                details=f"Error: {e!s}",
            )
        await asyncio.sleep(RETENTION_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    task = asyncio.create_task(retention_loop())
    yield
    task.cancel()


app = FastAPI(
    title="OpenAI OCR Extractor API (LGPD & ISO 27004/2016)",
    description="API com suporte a LGPD, auditoria e telemetria de segurança.",
    version="1.0.0",
    lifespan=lifespan,
    openapi_url="/openapi.json" if Config.ENABLE_DOCS else None,
    dependencies=[Depends(require_jwt)],
)


def _save_file(path: Path, content: str):
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def _save_binary_file(path: Path, content: bytes):
    with open(path, "wb") as f:
        f.write(content)


async def run_subprocess_tool(command: list[str]) -> dict[str, Any]:
    """Runs a terminal tool asynchronously and returns stdout/stderr/status."""
    try:
        process = await asyncio.create_subprocess_exec(
            *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        stdout, stderr = await process.communicate()
        return {
            "status": "SUCCESS" if process.returncode == 0 else "WARNINGS_FOUND",
            "returncode": process.returncode,
            "stdout": stdout.decode("utf-8", errors="ignore").strip(),
            "stderr": stderr.decode("utf-8", errors="ignore").strip(),
        }
    except Exception as e:  # noqa: BLE001
        return {"status": "ERROR", "details": str(e)}


@app.get("/quality")
async def health_security_and_quality_check() -> dict[str, Any]:
    """
    Primeira rota da aplicação:
    0. Varre toda a aplicação em busca de credenciais expostas (Bandit + detect-secrets).
    1. Testa a segurança do ambiente/container utilizando o Aikido Security.
    2. Valida a qualidade de código utilizando Black, Ruff (rufus) e Vulture.
    3. DEBUGGER: Análise estática de tipos com Mypy.
    4. DEBUGGER: Execução de testes automatizados com pytest + cobertura.
    """
    workspace = Path(__file__).resolve().parents[1]

    black_exe = find_exe("black", workspace)
    ruff_exe = find_exe("ruff", workspace)
    vulture_exe = find_exe("vulture", workspace)
    mypy_exe = find_exe("mypy", workspace)
    pytest_exe = find_exe("pytest", workspace)

    app_dir = str(workspace / "app")
    tests_dir = str(workspace / "tests")

    # 0. Credential Scan — Varredura de credenciais em toda a aplicação
    credential_report = await asyncio.to_thread(scan_all_credentials, workspace)

    # 1. Aikido Security Scan Check
    aikido_api_key = os.getenv("AIKIDO_API_KEY", "")
    aikido_status = {}
    # pragma: allowlist nextline secret
    if not aikido_api_key or aikido_api_key == "your_aikido_api_key_here":
        aikido_status = {
            "status": "SKIPPED",
            "message": "AIKIDO_API_KEY não foi configurada ou está utilizando placeholder. Configure o .env para habilitar.",
        }
    else:
        image_name = "ocr_lac_extractor:v1"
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
            aikido_api_key,
        ]
        aikido_status = await run_subprocess_tool(docker_command)

    # 2. Black (Code Style check without changing code)
    black_status = await run_subprocess_tool([black_exe, "--check", app_dir])

    # 3. Ruff (Linter validation check)
    ruff_status = await run_subprocess_tool([ruff_exe, "check", app_dir])

    # 4. Vulture (Dead/Orphan Code validation check)
    whitelist_file = str(workspace / "scripts" / "vulture_whitelist.py")
    vulture_status = await run_subprocess_tool([vulture_exe, app_dir, whitelist_file])

    # 5. DEBUGGER — Mypy (Análise Estática de Tipos)
    mypy_status = await run_subprocess_tool(
        [mypy_exe, app_dir, "--ignore-missing-imports", "--check-untyped-defs"]
    )

    # 6. DEBUGGER — pytest (Testes Automatizados + Cobertura)
    pytest_status = await run_subprocess_tool(
        [
            pytest_exe,
            tests_dir,
            "-v",
            "--tb=short",
            f"--cov={app_dir}",
            "--cov-report=term-missing",
            "--no-header",
            "-q",
        ]
    )

    # Overall system health check status
    overall_status = "HEALTHY"

    # Credential exposure é o alerta mais crítico
    if credential_report.get("overall_status") == "CREDENTIALS_EXPOSED":
        overall_status = "CRITICAL_CREDENTIALS_EXPOSED"
    elif mypy_status.get("returncode", 0) > 0 or pytest_status.get("returncode", 0) > 0:
        overall_status = "WARNING_DEBUGGER_ISSUES"
    elif (
        black_status.get("status") == "ERROR"
        or ruff_status.get("status") == "ERROR"
        or vulture_status.get("status") == "ERROR"
        or vulture_status.get("returncode", 0) > 0
        or ruff_status.get("returncode", 0) > 0
        or black_status.get("returncode", 0) > 0
    ):
        overall_status = "WARNING_CODE_QUALITY"
    elif (
        aikido_status.get("status") == "WARNINGS_FOUND"
        or aikido_status.get("status") == "ERROR"
    ):
        overall_status = "WARNING_SECURITY_VULNERABILITIES"

    report = {
        "timestamp": datetime.now(UTC).isoformat(),
        "overall_status": overall_status,
        "credential_scan": credential_report,
        "security": {"aikido_scan": aikido_status},
        "quality": {
            "black_formatting": black_status,
            "ruff_linter": ruff_status,
            "vulture_orphan_checker": vulture_status,
        },
        "debugger": {
            "mypy_type_checker": mypy_status,
            "pytest_test_suite": pytest_status,
        },
    }

    # Log audit event for quality and security verification run
    log_audit_event(
        user_id="system_health_route",
        action="SYSTEM_HEALTH_CHECK",
        resource="app/",
        status="SUCCESS",
        details=f"Overall status determined: {overall_status}. Credentials: {credential_report.get('overall_status')}",
    )

    return report


def enforce_lgpd_retention(user_id: str = "system"):
    """
    Enforces LGPD data retention policies:
    Removes input, raw and sanitized files that exceed DATA_RETENTION_DAYS.
    """
    retention_limit = datetime.now(UTC) - timedelta(days=Config.DATA_RETENTION_DAYS)
    for folder in ("input", "raw", "sanitized"):
        _delete_expired_files(Config.DATA_DIR / folder, retention_limit, user_id)


def _delete_expired_files(directory: Path, retention_limit: datetime, user_id: str):
    if not directory.exists():
        return

    log_audit_event(
        user_id=user_id,
        action="LGPD_RETENTION_CHECK",
        resource=str(directory),
        status="STARTED",
        details=f"Checking files older than {Config.DATA_RETENTION_DAYS} days",
    )

    deleted_count = 0
    for file_path in directory.glob("*"):
        # Files from older versions may be named after the patient
        is_id = re.fullmatch(r"[0-9a-f]{32}", file_path.stem)
        resource = str(directory / (file_path.name if is_id else "[nome omitido]"))
        try:
            if not file_path.is_file():
                continue
            file_mtime = datetime.fromtimestamp(file_path.stat().st_mtime, tz=UTC)
            if file_mtime >= retention_limit:
                continue
            file_path.unlink()
            deleted_count += 1
            log_audit_event(
                user_id=user_id,
                action="LGPD_RETENTION_DELETE",
                resource=resource,
                status="SUCCESS",
                details=f"Retention period of {Config.DATA_RETENTION_DAYS} days exceeded",
            )
        except FileNotFoundError:
            continue  # a request has just removed its own file
        except Exception as e:  # noqa: BLE001
            log_audit_event(
                user_id=user_id,
                action="LGPD_RETENTION_DELETE",
                resource=resource,
                status="FAILED",
                details=f"Error: {type(e).__name__}",  # the message quotes the path
            )

    log_audit_event(
        user_id=user_id,
        action="LGPD_RETENTION_CHECK",
        resource=str(directory),
        status="SUCCESS",
        details=f"Retention check complete. Deleted {deleted_count} files.",
    )


@app.post("/extract")
async def extract_and_sanitize_pdf(
    file: UploadFile = File(...),  # noqa: B008
    include_raw: bool = False,
    user_id: str = Depends(require_jwt),
) -> dict[str, Any]:
    """
    Realiza a extração OCR assíncrona usando a OpenAI e aplica a pseudonimização LGPD.
    Mede a latência e atualiza os indicadores para fins da ISO 27004/2016.
    """
    # Drop any client-sent folder; PureWindowsPath splits on both "/" and "\\"
    filename = PureWindowsPath(file.filename or "").name
    if not filename:
        raise HTTPException(status_code=400, detail="Arquivo sem nome não é permitido.")

    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400, detail="Apenas arquivos PDF são permitidos."
        )

    if (file.size or 0) > MAX_PDF_BYTES:
        raise HTTPException(status_code=413, detail="O PDF excede o limite de 50 MB.")

    # Files are named by id: names may repeat or contain patient data
    document_id = uuid4().hex
    input_dir = Config.DATA_DIR / "input"
    sanitized_output_dir = Config.DATA_DIR / "sanitized"

    # Ensure directories exist
    input_dir.mkdir(parents=True, exist_ok=True)
    sanitized_output_dir.mkdir(parents=True, exist_ok=True)

    # Save incoming PDF temporarily
    pdf_path = input_dir / f"{document_id}.pdf"
    try:
        content = await file.read()
        await asyncio.to_thread(_save_binary_file, pdf_path, content)
        del content
        gc.collect()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=500, detail=f"Erro ao salvar arquivo de entrada: {e!s}"
        )

    try:
        extractor = OpenAIOCRExtractor()
        extraction = await extractor.extract_and_sanitize(
            pdf_path=pdf_path, user_id=user_id
        )
        sanitized_text = extraction.sanitized_text

        sanitized_file_path = sanitized_output_dir / f"{document_id}.txt"
        await asyncio.to_thread(_save_file, sanitized_file_path, sanitized_text)

        log_audit_event(
            user_id=user_id,
            action="WRITE_SANITIZED_DATA",
            resource=str(sanitized_file_path),
            status="SUCCESS",
            details="Saved sanitized/pseudonymized medical extraction text",
        )

        # Cleanup input PDF after successful extraction (LGPD Data Minimization)
        try:
            pdf_path.unlink()
            log_audit_event(
                user_id=user_id,
                action="INPUT_PDF_CLEANUP",
                resource=str(pdf_path),
                status="SUCCESS",
                details="Removed original input PDF after successful extraction",
            )
        except Exception as e:  # noqa: BLE001
            print(f"Failed to delete original PDF: {e}")

        # Encrypt the payload to protect transit to the overlay .exe application
        payload_data = {
            "sanitized_text": sanitized_text,
            "pii_occurrences_pseudonymized": extraction.replaced_pii,
            "unverified_numbers": extraction.unverified_numbers,
            "verification_method": extraction.verification_method,
            "unverified_lines": extraction.unverified_lines,
            "review_required": extraction.review_required,
            "timestamp": datetime.now(UTC).isoformat(),
        }
        if include_raw:
            payload_data["raw_text"] = extraction.raw_text
        encrypted_payload = CryptoEngine.encrypt(
            json.dumps(payload_data), Config.CRYPTO_KEY
        )

        # Prevenção contra Memory Scraping (Pentest): deletar payload sensível em texto puro da memória
        del payload_data
        del extraction
        del sanitized_text
        gc.collect()

        log_audit_event(
            user_id=user_id,
            action="SECURE_TRANSIT_ENCRYPTION",
            resource=document_id,
            status="SUCCESS",
            details="Encrypted extraction payload using Config.CRYPTO_KEY for secure transit to overlay .exe",
        )

        return {
            "status": "SUCCESS",
            "document_id": document_id,
            "filename": filename,
            "encrypted_data": encrypted_payload,
            "encryption_protocol": "Fernet Symmetric Encryption (AES-128-CBC / HMAC-SHA256)",
        }

    except Exception as e:  # noqa: BLE001
        # Cleanup input on failure
        if pdf_path.exists():
            pdf_path.unlink()
        raise HTTPException(status_code=500, detail=f"Erro no processamento OCR: {e!s}")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
