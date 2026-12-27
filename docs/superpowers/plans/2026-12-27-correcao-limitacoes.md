# Correção das Limitações Conhecidas: Plano de Implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Corrigir as limitações listadas no README que dependem do código e reduzir o risco das que dependem da OpenAI.

**Architecture:** O fluxo de `POST /extract` continua o mesmo. O modelo passa a devolver, na mesma chamada, a transcrição e a lista de nomes e endereços, que alimenta a pseudonimização. Os arquivos em disco usam identificadores únicos e só o texto tratado é gravado. Um proxy Caddy entrega HTTPS à frente da API.

**Tech Stack:** Python 3.11, FastAPI, SDK `openai` (`responses.parse`), pypdf, PyJWT, pytest, Docker Compose, Caddy 2.

**Spec:** seção "Limitações conhecidas" do `README.md` no commit `de3ccc5`.

## Cobertura

| Limitação | Tratamento | Tarefa |
|---|---|---|
| Indicadores | Corrigida | 1 |
| Arquivos com o mesmo nome | Corrigida | 2 |
| Texto original | Corrigida: deixa de ir para o disco e só volta na resposta a pedido | 2 |
| Tamanho | Corrigida: `413` antes de gastar com a OpenAI | 2 |
| Retenção | Corrigida | 3 |
| Detecção por padrões | Reduzida: novos padrões e nomes sem rótulo | 4 e 5 |
| Transcrição por modelo generalista | Reduzida: conferência de números | 6 |
| Revogação de tokens | Corrigida | 7 |
| Documentação aberta | Corrigida | 8 |
| Transporte | Corrigida no Docker | 9 |
| Dados enviados a terceiros | Permanece: exige OCR local ou acordo de retenção zero com a OpenAI | nenhuma |

## Decisões que mudam o uso da API

Confirme antes da execução:

1. **`raw_text` sai da resposta por padrão.** Volta com `?include_raw=true`. Se o `.exe` usa esse campo, precisa enviar o parâmetro.
2. **`data/raw` deixa de receber arquivos.** Os textos existentes são removidos pela retenção.
3. **Tokens já emitidos deixam de valer**, pois passam a exigir o identificador `jti`. Emita novos.
4. **No Docker, o endereço passa a ser `https://localhost`.** A porta 8000 deixa de ser publicada.

## Global Constraints

- Trabalhar na WSL, em `~/projetos/ocr-explorer`, numa branch criada a partir de `origin/main`. Nunca gravar no disco D:, que está com defeito.
- Python 3.11. Nenhuma dependência nova em `requirements.txt`.
- Preparar uma vez: `uv venv --python 3.11 .venv && uv pip install -r requirements.txt httpx`. Os comandos abaixo supõem o `.venv` ativo.
- Dados pessoais nunca aparecem em `logs/audit.log` nem em mensagens de erro.
- README em português, sem travessão. Cada tarefa atualiza o README e remove a limitação que resolveu.
- Antes de cada commit: `black app tests scripts && python -m pytest -q --no-cov && python -m scripts.credential_scan`. Esperado: todos os testes passam e `[STATUS GLOBAL] CLEAN`.
- Preservar os testes atuais, exceto as asserções que cada tarefa manda trocar.

## Review Focus

1. Arquivo `LAUDO.PDF`, comum em scanners: deve ser aceito (Tarefa 2).
2. Falha ao apagar um arquivo na limpeza: a rotina registra e continua ativa (Tarefa 3).
3. Datas de exame e resultados laboratoriais: permanecem no texto tratado (Tarefa 4).
4. Nome em maiúsculas no cabeçalho e em minúsculas no corpo: as duas formas recebem o mesmo pseudônimo (Tarefa 5).
5. Lista de revogação editada no Windows, com CRLF e linhas vazias: continua funcionando (Tarefa 7).

---

### Task 1: Indicadores sem contagem dupla

**Files:**
- Modify: `app/monitor.py`, `app/extractor.py`, `README.md`
- Test: `tests/test_monitor.py`, `tests/test_extractor.py`

**Interfaces:**
- Produces: `ISOMetricsTracker.record_success(latency: float, pages: int) -> None` e `ISOMetricsTracker.record_pii(count: int) -> None`.

- [ ] **Step 1: Escrever o teste que falha** em `tests/test_extractor.py`

```python
async def test_one_extraction_counts_once(fake_openai, two_page_pdf, tmp_path, monkeypatch):
    fake_openai[1]["text"] = "CPF: 123.456.789-00"
    monkeypatch.setattr(Config, "ISO_METRICS_PATH", tmp_path / "metrics.json")

    await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)

    metrics = json.loads(Config.ISO_METRICS_PATH.read_text())
    assert metrics["total_files_processed"] == 1
    assert metrics["total_pages_ocr"] == 2
    assert metrics["total_pii_redacted"] == 1
```

- [ ] **Step 2: Confirmar a falha.** `python -m pytest --no-cov tests/test_extractor.py -k counts_once`. Esperado: `assert 2 == 1`.
- [ ] **Step 3: Implementar.** Remover `pii_count` de `record_success`. `record_pii` soma apenas em `total_pii_redacted`. `extract_and_sanitize` chama `record_pii` no lugar do segundo `record_success`.
- [ ] **Step 4: Ajustar `tests/test_monitor.py`:** retirar `pii_count` das chamadas e verificar `total_pii_redacted` após `record_pii(count=2)`.
- [ ] **Step 5: README.** Trocar a limitação "Indicadores" por uma nota: valores anteriores à correção continuam dobrados, e renomear `logs/iso_metrics.json` reinicia a contagem.
- [ ] **Step 6: Verificar e commitar:** `fix: conta cada extração uma única vez`

### Task 2: Arquivos únicos, texto original e limite de tamanho

**Files:**
- Modify: `app/main.py`, `README.md`, `CONTEXTO_APLICACAO.md`
- Test: `tests/test_api.py`

**Interfaces:**
- Produces: `MAX_PDF_BYTES = 50_000_000` em `app/main.py`. A resposta de `/extract` ganha `document_id: str` (32 caracteres hexadecimais). O parâmetro `include_raw: bool = False` controla `raw_text` no conteúdo cifrado. O texto tratado fica em `data/sanitized/{document_id}.txt`.

- [ ] **Step 1: Escrever os testes que falham** em `TestExtractRoute`

```python
    def upload(self, client, name="laudo.pdf", query=""):
        return client.post(f"/extract{query}", files={"file": (name, b"%PDF-1.4")})

    def payload(self, response):
        return json.loads(CryptoEngine.decrypt(response.json()["encrypted_data"], Config.CRYPTO_KEY))

    def test_same_name_keeps_both_and_no_raw_on_disk(self, client, tmp_path, monkeypatch):
        monkeypatch.setattr(Config, "DATA_DIR", tmp_path)
        ids = {self.upload(client).json()["document_id"] for _ in range(2)}
        stored = [f for f in tmp_path.rglob("*") if f.is_file()]
        assert len(ids) == 2
        assert {f.stem for f in stored} == ids
        assert {f.parent.name for f in stored} == {"sanitized"}

    def test_raw_text_only_on_request(self, client):
        assert "raw_text" not in self.payload(self.upload(client))
        assert "raw_text" in self.payload(self.upload(client, query="?include_raw=true"))

    def test_uppercase_extension_is_accepted(self, client):
        assert self.upload(client, name="LAUDO.PDF").status_code == 200

    def test_oversized_pdf_is_rejected(self, client, monkeypatch):
        monkeypatch.setattr("app.main.MAX_PDF_BYTES", 5)
        assert self.upload(client).status_code == 413
```

- [ ] **Step 2: Confirmar a falha.** `python -m pytest --no-cov tests/test_api.py -k "same_name or raw_text or uppercase or oversized"`. Esperado: 4 falhas.
- [ ] **Step 3: Implementar.** Usar `uuid4().hex` como `document_id` e nome em disco, também em `data/input`. Conferir `file.size` antes de ler o conteúdo. Remover a gravação em `raw` e o evento `WRITE_RAW_DATA`. O evento `SECURE_TRANSIT_ENCRYPTION` registra `resource=document_id`, sem o nome do arquivo, que pode conter o nome do paciente.
- [ ] **Step 4: Ajustar `test_encrypted_payload_is_decryptable`** para esperar a ausência de `raw_text`.
- [ ] **Step 5: README e contexto.** Descrever `document_id`, `include_raw` e o erro `413`. Remover as limitações "Texto original", "Arquivos com o mesmo nome" e "Tamanho".
- [ ] **Step 6: Verificar e commitar:** `feat: isola arquivos por documento e deixa de gravar o texto original`

### Task 3: Retenção agendada

**Files:**
- Modify: `app/main.py`, `README.md`
- Test: `tests/test_api.py`

**Interfaces:**
- Produces: `RETENTION_INTERVAL_SECONDS = 24 * 60 * 60`, `async def retention_loop() -> None` e `lifespan(app: FastAPI)`, passado a `FastAPI(lifespan=lifespan)`.

- [ ] **Step 1: Escrever os testes que falham**

```python
def test_retention_runs_on_startup_and_survives_errors(monkeypatch):
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise OSError("disco indisponível")

    monkeypatch.setattr("app.main.enforce_lgpd_retention", flaky)
    monkeypatch.setattr("app.main.RETENTION_INTERVAL_SECONDS", 0.01)
    with TestClient(app):
        time.sleep(0.3)
    assert len(calls) >= 2
```

Em `test_retention_covers_raw_and_sanitized`, incluir a pasta `input` e esperar três `new.txt`: PDFs deixados por uma queda do servidor também vencem.

- [ ] **Step 2: Confirmar a falha.** `python -m pytest --no-cov tests/test_api.py -k retention`. Esperado: 2 falhas.
- [ ] **Step 3: Implementar.** O laço executa `enforce_lgpd_retention` com `asyncio.to_thread`, registra falhas com `log_audit_event(action="LGPD_RETENTION_CHECK", status="FAILED")` e então espera o intervalo. O `lifespan` cria a tarefa e a cancela ao encerrar. Remover a chamada feita dentro de `/extract`.
- [ ] **Step 4: README.** Informar que a limpeza ocorre ao iniciar e a cada 24 horas. Remover a limitação "Retenção".
- [ ] **Step 5: Verificar e commitar:** `feat: agenda a retenção de dados`

### Task 4: Novos padrões de dados pessoais

**Files:**
- Modify: `app/privacy.py`, `README.md`
- Test: `tests/test_privacy.py`

**Interfaces:**
- Produces: a assinatura `sanitize_extracted_data(raw_text: str) -> tuple[str, int]` não muda.

- [ ] **Step 1: Escrever os testes que falham** em `TestSanitizeExtractedData`

```python
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("CNS: 898 0012 3456 7890", r"CNS: PSEUDO_\w{16}"),
            ("**RG:** 2001002003004", r"\*\*RG:\*\* PSEUDO_\w{16}"),
            ("RG nº 1234567-X", r"RG nº PSEUDO_\w{16}"),
            ("Data de Nascimento: 01/02/1980", r"Data de Nascimento: \[BIRTHDATE_REDACTED\]"),
            ("Nascida em 01/02/1980", r"Nascida em \[BIRTHDATE_REDACTED\]"),
            ("Endereço: Rua A, 10, Centro", r"Endereço: \[ADDRESS_REDACTED\]"),
            ("CEP 60160-230", r"CEP \[ADDRESS_REDACTED\]"),
        ],
    )
    def test_brazilian_identifiers(self, text, expected):
        assert re.fullmatch(expected, sanitize_extracted_data(text)[0])

    @pytest.mark.parametrize(
        "text",
        [
            "Data do exame: 10/12/2026",
            "Hemoglobina: 13,5 g/dL",
            "Leucócitos 7.200 /mm3 (4.000-11.000)",
            "CRM: 12345-SP",
        ],
    )
    def test_clinical_data_is_kept(self, text):
        assert sanitize_extracted_data(text) == (text, 0)
```

- [ ] **Step 2: Confirmar a falha.** `python -m pytest --no-cov tests/test_privacy.py -k "identifiers or clinical"`. Esperado: 7 falhas em `identifiers`.
- [ ] **Step 3: Implementar.** Aplicar estes padrões, já validados com os textos acima, nesta ordem e antes de CPF, e-mail e telefone. Substituir somente o grupo 1, quando existir. RG e CNS recebem `generate_pseudonym`.

```python
CNS_PATTERN = re.compile(r"\b\d{3}[ .]?\d{4}[ .]?\d{4}[ .]?\d{4}\b")
RG_PATTERN = re.compile(
    r"\bRG\b[^\w\n]{0,6}(?:n[º°o.]*[^\w\n]{0,3})?(\d[\d.\-]{3,12}[\dX])\b", re.IGNORECASE
)
BIRTHDATE_PATTERN = re.compile(
    r"(?:nascimento|nascid[oa]\s+em|\bnasc\.?|\bD\.?N\.?)[^\w\n]{0,6}"
    r"(\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4})\b",
    re.IGNORECASE,
)
ADDRESS_PATTERN = re.compile(r"\bendere[çc]o\b[*_ \t]*:[*_ \t]*([^\n|]+)", re.IGNORECASE)
CEP_PATTERN = re.compile(r"\b\d{5}-\d{3}\b")
```

- [ ] **Step 4: README.** Acrescentar os novos dados à tabela de tratamentos.
- [ ] **Step 5: Verificar e commitar:** `feat: protege RG, CNS, nascimento e endereço`

### Task 5: Nomes e endereços sem rótulo

**Files:**
- Modify: `app/extractor.py`, `app/privacy.py`, `README.md`
- Test: `tests/test_extractor.py`, `tests/test_privacy.py`

**Interfaces:**
- Produces, em `app/extractor.py`: `class Transcription(BaseModel)` com `markdown: str`, `person_names: list[str]` e `addresses: list[str]`. `extract_text_from_pdf(...) -> Transcription`.
- Produces, em `app/privacy.py`: `sanitize_extracted_data(raw_text: str, names: Iterable[str] = (), addresses: Iterable[str] = ()) -> tuple[str, int]`.

- [ ] **Step 1: Escrever os testes de privacidade que falham**

```python
    def test_unlabelled_names_and_addresses(self):
        text = "JOÃO DA SILVA mora na Rua A,\n10. João da Silva, Joãozinho."
        sanitized, _ = sanitize_extracted_data(text, ["João da Silva"], ["Rua A, 10"])
        pseudonym = generate_pseudonym("João da Silva")
        assert sanitized == (
            f"{pseudonym} mora na [ADDRESS_REDACTED]. {pseudonym}, Joãozinho."
        )

    def test_title_is_not_pseudonymized_twice(self):
        sanitized, _ = sanitize_extracted_data("Médico: Dr. Carlos Lima", ["Carlos Lima"])
        assert sanitized == f"Médico: Dr. {generate_pseudonym('Carlos Lima')}"

    def test_short_names_from_model_are_ignored(self):
        assert sanitize_extracted_data("Vitamina B e D", ["B", ""]) == ("Vitamina B e D", 0)
```

- [ ] **Step 2: Escrever os testes do extrator que falham.** A fixture `fake_openai` passa a responder `json.dumps({"markdown": reply["text"], "person_names": reply["names"], "addresses": []})`, com `names` padrão `[]`. Para o caso `truncado`, enviar somente os 30 primeiros caracteres desse JSON.

```python
async def test_model_names_reach_sanitization(fake_openai, two_page_pdf):
    fake_openai[1].update(text="Atendi Ana Lima hoje.", names=["Ana Lima"])
    _, sanitized, _ = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert "Ana Lima" not in sanitized


async def test_truncated_reply_does_not_leak_text(fake_openai, two_page_pdf, caplog):
    fake_openai[1].update(status="incomplete", text="Ana Lima, HIV positivo")
    with pytest.raises(RuntimeError, match="incompleta") as error:
        await OpenAIOCRExtractor().extract_text_from_pdf(two_page_pdf)
    assert "Ana" not in str(error.value) + caplog.text
```

- [ ] **Step 3: Confirmar as falhas.** `python -m pytest --no-cov tests/test_privacy.py tests/test_extractor.py`.
- [ ] **Step 4: Implementar o extrator.** Trocar `responses.create` por `responses.parse(..., text_format=Transcription)` e ler `response.output_parsed`, que vem `None` em recusas. Um JSON truncado gera `pydantic.ValidationError`, cuja mensagem contém trechos do laudo. Convertê-la em `RuntimeError("Transcrição incompleta")` com `from None`, antes do bloco que grava a auditoria. Acrescentar às instruções: "Em person_names, liste todas as pessoas citadas, exatamente como escritas e sem títulos como Dr. Em addresses, liste os endereços residenciais e profissionais." O laudo fictício devolve `person_names=["João da Silva", "Carlos Ferreira"]`.
- [ ] **Step 5: Implementar a sanitização.** Aplicar `names` antes de todos os padrões e `addresses` depois deles, do item mais longo para o mais curto. Ignorar itens com menos de 3 caracteres. Comparar sem diferenciar maiúsculas, com `(?<!\w)` e `(?!\w)` nas bordas e `\s+` entre as palavras. Na etapa de rótulos, ignorar os valores `Dr.` e `Dra.` isolados.
- [ ] **Step 6: README.** Reescrever a limitação "Detecção por padrões": nomes e endereços sem rótulo dependem do modelo, portanto a revisão humana continua necessária.
- [ ] **Step 7: Verificar e commitar:** `feat: usa o modelo para identificar nomes e endereços`

### Task 6: Conferência de números

**Files:**
- Create: `app/verification.py`, `tests/test_verification.py`
- Modify: `app/extractor.py`, `app/main.py`, `README.md`
- Test: `tests/test_extractor.py`, `tests/test_api.py`

**Interfaces:**
- Consumes: `Transcription` e `sanitize_extracted_data(raw_text, names, addresses)` da Tarefa 5.
- Produces: `find_missing_numbers(source: str, transcription: str) -> list[str] | None`. `Transcription` permanece igual, e `extract_text_from_pdf` passa a devolver `tuple[Transcription, str]`, em que o segundo item é o texto embutido no PDF, vazio em documentos digitalizados.
- Produces: `class Extraction(NamedTuple)` em `app/extractor.py`, com `raw_text: str`, `sanitized_text: str`, `replaced_pii: int` e `unverified_numbers: list[str] | None`. É o retorno de `extract_and_sanitize`.

- [ ] **Step 1: Escrever os testes que falham**

```python
@pytest.mark.parametrize(
    ("source", "transcription", "expected"),
    [
        ("Hb 13,5 dose 5mg", "Hb 13,5 dose 5 mg", []),
        ("Hb 13,5 dose 5mg", "Hb 18,5 dose 5mg", ["13,5"]),
        ("2 e 10, 2 e 7", "nada", ["2", "10", "7"]),
        ("PSEUDO_12AB34", "", []),
        ("  \n", "Hb 13,5", None),
    ],
)
def test_find_missing_numbers(source, transcription, expected):
    assert find_missing_numbers(source, transcription) == expected
```

Em `tests/test_api.py`, verificar que o conteúdo decifrado contém `unverified_numbers` igual a `None` no modo fictício.

- [ ] **Step 2: Confirmar a falha.** `python -m pytest --no-cov tests/test_verification.py`. Esperado: `ModuleNotFoundError`.
- [ ] **Step 3: Implementar** com `re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*")`, sem repetições e na ordem de aparição. Aplicar `sanitize_extracted_data` ao texto embutido, com os mesmos nomes e endereços, e comparar com `sanitized_text`, para que CPF e telefone não apareçam na lista. A contagem de dados pessoais da resposta considera apenas a transcrição. O texto embutido vem de `page.extract_text()`, no mesmo `asyncio.to_thread` que conta as páginas.
- [ ] **Step 4: Ajustar os retornos e preservar os indicadores.** Em `tests/test_extractor.py`, ler `sanitized_text` pelo nome e desempacotar o par devolvido por `extract_text_from_pdf`. Mover `record_leak_prevention` de dentro de `sanitize_extracted_data` para `extract_and_sanitize`, com uma única chamada `record_leak_prevention(count=replaced_pii)`. Assim, sanitizar duas vezes não dobra `data_leaks_prevented`.
- [ ] **Step 5: README.** Explicar `unverified_numbers`: lista vazia indica que todos os números do PDF foram encontrados, e `null` indica documento digitalizado, sem conferência possível. Manter a recomendação de revisão humana.
- [ ] **Step 6: Verificar e commitar:** `feat: aponta números ausentes na transcrição`

### Task 7: Revogação individual de tokens

**Files:**
- Create: `scripts/revoke_token.py`
- Modify: `app/auth.py`, `scripts/create_token.py`, `README.md`
- Test: `tests/test_api.py`

**Interfaces:**
- Produces: tokens com `jti` (`uuid4().hex`). Lista em `Config.DATA_DIR / "revoked_tokens.txt"`, um `jti` por linha. Uso: `python scripts/revoke_token.py <jti>`.

- [ ] **Step 1: Escrever os testes que falham** em `TestJwtAuth`

```python
    def test_revoked_token_is_rejected(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Config, "DATA_DIR", tmp_path)
        script = Path(__file__).resolve().parents[1] / "scripts" / "revoke_token.py"
        (tmp_path / "revoked_tokens.txt").write_bytes(b"\r\noutro\r\n")
        env = os.environ | {"DATA_DIR": str(tmp_path)}
        subprocess.run([sys.executable, str(script), "abc"], env=env, check=True)

        def status(jti):
            headers = {"Authorization": f"Bearer {make_token(jti=jti)}"}
            files = {"file": ("a.txt", b"x")}
            return TestClient(app).post("/extract", files=files, headers=headers).status_code

        assert [status("abc"), status("outro"), status("valido")] == [401, 401, 400]
```

Incluir `"jti": "valido"` no conteúdo padrão de `make_token` e o caso `sem-jti` em `test_invalid_token_is_rejected`.

- [ ] **Step 2: Confirmar a falha.** `python -m pytest --no-cov tests/test_api.py -k "revoked or invalid_token"`.
- [ ] **Step 3: Implementar.** `require_jwt` exige `exp`, `sub` e `jti` e lê a lista a cada requisição. Arquivo inexistente significa nenhum token revogado. Qualquer outro erro de leitura impede o acesso. `create_token.py` mantém somente o token na saída padrão e escreve `jti`, operador e validade em `stderr`. `revoke_token.py` carrega o `.env` como `create_token.py`, cria a pasta se necessário e acrescenta a linha.
- [ ] **Step 4: README.** Explicar que o `jti` deve ser guardado na emissão e como revogar, também via `docker compose exec`. Remover a limitação "Revogação de tokens".
- [ ] **Step 5: Verificar e commitar:** `feat: permite revogar tokens individualmente`

### Task 8: Documentação fechada por padrão

**Files:**
- Modify: `app/config.py`, `app/main.py`, `.env.example`, `README.md`, `start_app.ps1`
- Test: `tests/test_api.py`

**Interfaces:**
- Produces: `Config.ENABLE_DOCS: bool`, verdadeiro somente quando a variável vale `true`, sem diferenciar maiúsculas.

- [ ] **Step 1: Escrever o teste que falha**

```python
@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_docs_are_closed_by_default(path):
    assert TestClient(app).get(path).status_code == 404
```

Definir `os.environ["ENABLE_DOCS"] = ""` em `tests/conftest.py`.

- [ ] **Step 2: Confirmar a falha.** `python -m pytest --no-cov tests/test_api.py -k docs`. Esperado: 3 falhas com `200`.
- [ ] **Step 3: Implementar.** Sem `ENABLE_DOCS`, passar `openapi_url=None` ao `FastAPI`, o que também desativa `/docs` e `/redoc`.
- [ ] **Step 4: Documentar** a variável no `.env.example` e no README, e remover de `start_app.ps1` a linha que anuncia `/docs`. Remover a limitação "Documentação aberta".
- [ ] **Step 5: Verificar e commitar:** `feat: fecha a documentação da API por padrão`

### Task 9: HTTPS no Docker

**Files:**
- Create: `Caddyfile`
- Modify: `docker-compose.yml`, `start_app.ps1`, `.env.example`, `README.md`

**Interfaces:**
- Consumes: serviço `ocr_extractor`, porta interna 8000.
- Produces: API em `https://{$API_DOMAIN}`, com padrão `localhost`.

- [ ] **Step 1: Criar o `Caddyfile`**

```
{$API_DOMAIN:localhost} {
	request_body {
		max_size 51MB
	}
	reverse_proxy ocr_extractor:8000
}
```

- [ ] **Step 2: Ajustar o `docker-compose.yml`.** Adicionar o serviço `caddy` (`caddy:2-alpine`), com portas 80 e 443, `API_DOMAIN=${API_DOMAIN:-localhost}`, o `Caddyfile` montado como somente leitura e volumes nomeados para `/data` e `/config`, que preservam os certificados. Em `ocr_extractor`, trocar a publicação da porta 8000 por `expose` e publicar a 5678 apenas em `127.0.0.1`.
- [ ] **Step 3: Ajustar o `start_app.ps1`.** No caminho do Docker, anunciar `https://localhost`. No caminho do Python, usar `--host 127.0.0.1`.
- [ ] **Step 4: Verificar.** Com um `.env` de teste contendo somente `JWT_SECRET`, em portas livres:

```bash
docker compose config -q
docker compose up -d --build
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt /tmp/caddy-root.crt
curl -s -o /dev/null -w '%{http_code}\n' --cacert /tmp/caddy-root.crt https://localhost/quality
curl -s -m 5 http://localhost:8000/quality || echo "porta 8000 fechada"
docker compose down
```

Esperado: `401` na chamada HTTPS e `porta 8000 fechada`. Não usar `down -v`, que apaga os certificados.

- [ ] **Step 5: README.** Explicar o uso em `localhost`, que exige confiar no certificado raiz do Caddy, e com domínio público, que recebe certificado automaticamente se as portas 80 e 443 estiverem acessíveis. Atualizar os exemplos de `curl`. A limitação "Transporte" passa a valer somente para a execução direta em Python.
- [ ] **Step 6: Commitar:** `feat: entrega a API por HTTPS no Docker`

---

## Validação final

- [ ] `python -m pytest`: todos os testes passam, com cobertura mínima de 60%.
- [ ] `python -m scripts.credential_scan`: `CLEAN`.
- [ ] Reler o README e confirmar que restam somente as limitações que continuam verdadeiras: dados enviados à OpenAI, transcrição sujeita a erro, detecção sujeita a revisão e HTTP na execução direta.
- [ ] Com uma chave real da OpenAI e um PDF sem dados reais, enviar um documento digital e um digitalizado e comparar com os originais. Esta etapa depende de você, pois consome créditos.
