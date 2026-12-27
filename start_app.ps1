# start_app.ps1

Write-Host "=============================================" -ForegroundColor Cyan
Write-Host "   Iniciando Preparação do Ambiente OCR_LAB" -ForegroundColor Cyan
Write-Host "=============================================" -ForegroundColor Cyan

# 1. Tentar execução via Docker
$dockerExists = Get-Command "docker" -ErrorAction SilentlyContinue
if ($dockerExists) {
    Write-Host "[OK] Docker encontrado. Construindo e iniciando containers..." -ForegroundColor Green
    docker compose up -d --build
    if ($LASTEXITCODE -eq 0) {
        Write-Host "=======================================================" -ForegroundColor Green
        Write-Host " Aplicação iniciada via Docker! " -ForegroundColor Green
        Write-Host " Endereço: http://localhost:8000" -ForegroundColor Green
        Write-Host " Documentação da API: http://localhost:8000/docs" -ForegroundColor Green
        Write-Host "=======================================================" -ForegroundColor Green
        exit 0
    } else {
        Write-Host "[AVISO] Falha no Docker Compose. Tentando fallback para Python nativo..." -ForegroundColor Yellow
    }
} else {
    Write-Host "[AVISO] Docker não encontrado. Verificando Python nativo..." -ForegroundColor Yellow
}

# 2. Tentar execução via Python
# Na máquina atual, as chamadas para python estão apontando para um alias do Windows Store quebrado ou inexistente.
$pythonWorks = $false
try {
    $out = & python --version 2>&1
    if ($out -match "Python") { $pythonWorks = $true }
} catch { }

if (-not $pythonWorks) {
    Write-Host "==========================================================================" -ForegroundColor Red
    Write-Host " ERRO CRÍTICO: Nenhuma estrutura de execução válida foi encontrada." -ForegroundColor Red
    Write-Host " O 'docker' não está instalado/configurado no PATH." -ForegroundColor Red
    Write-Host " O 'python' não está instalado ou o alias do Windows App está corrompido." -ForegroundColor Red
    Write-Host "==========================================================================" -ForegroundColor Red
    Write-Host "Para executar esta aplicação, por favor instale uma das opções:" -ForegroundColor White
    Write-Host " Opção A: Instale o Docker Desktop para Windows." -ForegroundColor White
    Write-Host " Opção B: Instale o Python (3.11+) baixando do site oficial python.org" -ForegroundColor White
    Write-Host "          (Lembre-se de marcar 'Add Python to PATH' na instalação)." -ForegroundColor White
    Write-Host "==========================================================================" -ForegroundColor Red
    exit 1
}

Write-Host "[OK] Python funcional encontrado. Validando ambiente virtual (.venv)..." -ForegroundColor Green

# 3. Limpar .venv corrompido (se existir)
if (Test-Path ".venv") {
    $venvPythonWorks = $false
    try {
        $outVenv = & .\.venv\Scripts\python.exe --version 2>&1
        if ($LASTEXITCODE -eq 0 -and $outVenv -match "Python") { $venvPythonWorks = $true }
    } catch { }

    if (-not $venvPythonWorks) {
        Write-Host "[INFO] Ambiente virtual (.venv) atual parece estar corrompido. Recriando..." -ForegroundColor Yellow
        Remove-Item -Recurse -Force ".venv"
        & python -m venv .venv
    } else {
        Write-Host "[OK] Ambiente virtual existente é válido." -ForegroundColor Green
    }
} else {
    Write-Host "[INFO] Criando novo ambiente virtual (.venv)..." -ForegroundColor Cyan
    & python -m venv .venv
}

# 4. Instalar Dependências
Write-Host "[INFO] Sincronizando dependências do requirements.txt..." -ForegroundColor Cyan
& .\.venv\Scripts\pip.exe install -r requirements.txt

if ($LASTEXITCODE -ne 0) {
    Write-Host "[ERRO] Falha ao instalar dependências pelo PIP." -ForegroundColor Red
    exit 1
}

# 5. Executar a aplicação
Write-Host "=======================================================" -ForegroundColor Green
Write-Host " Ambiente preparado com sucesso! Iniciando Uvicorn... " -ForegroundColor Green
Write-Host " Endereço: http://localhost:8000" -ForegroundColor Green
Write-Host " Para parar o servidor, pressione CTRL+C." -ForegroundColor Green
Write-Host "=======================================================" -ForegroundColor Green

& .\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --reload
