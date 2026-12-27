# Redução das Limitações Conhecidas: Plano de Implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fazer a API dizer sozinha quando um laudo exige conferência, reduzir a dependência do modelo na proteção de dados pessoais e encerrar a pendência dos indicadores antigos.

**Architecture:** O fluxo de `POST /extract` continua o mesmo. A conferência passa a comparar linhas inteiras (palavras, unidades e números juntos), além dos números, e resume o resultado em `review_required`. A proteção ganha regras locais para tabelas e documentos lidos com erro. A segunda leitura pode usar outro modelo.

**Tech Stack:** Python 3.11, FastAPI, SDK `openai` (`responses.parse`), pypdf (`extraction_mode="layout"`), pytest.

**Spec:** seção "Limitações conhecidas" do `README.md` no commit `e798482`.

## Cobertura

| Limitação | Tratamento | Tarefa |
|---|---|---|
| Indicadores antigos em dobro | Corrigida: o arquivo antigo é arquivado sozinho | 1 |
| Dados sem rótulo em tabelas | Reduzida: colunas identificadas pelo cabeçalho e RG pelo formato | 2 |
| Nome igual a termo clínico | Reduzida: lista fechada de cinco metais dosados em exames | 2 |
| Resultado oculto na linha do endereço | Reduzida: preservado quando tem unidade. `Glicose 99`, sem unidade, não se distingue de `Centro 99` | 2 |
| Número pessoal em `unverified_numbers` | Reduzida: protegido se diferir em até dois dígitos do reconhecido | 3 |
| Palavras, unidades e posição não avaliadas | Reduzida: comparação por linha | 4 |
| Regra manual de conferência | Corrigida: campo `review_required` | 4 |
| Custo dobrado e erro repetido nas duas leituras | A medir: segundo modelo configurável | 5 |
| PDF enviado à OpenAI | Permanece. Reduzida por endereço regional e retenção zero, que dependem de contrato | 5 |

## Decisões para confirmar

1. **Dois campos novos na resposta cifrada:** `unverified_lines` e `review_required`. Nenhum campo atual muda de nome ou de tipo.
2. **`review_required: true` também no laudo fictício**, pois nada foi conferido.
3. **Indicadores recomeçam do zero** na primeira gravação. O arquivo atual vira `logs/iso_metrics.anterior.json`, inclusive com as extrações já contadas corretamente, pois elas não se distinguem das antigas.
4. **A Tarefa 5 faz 24 chamadas pagas** com a chave do `.env`, usando só laudos fictícios.
5. **O PDF continua indo para a OpenAI.** Enviar só o texto já tratado foi descartado: perde a disposição das tabelas, pode trocar resultados de lugar e não cobre digitalizados. OCR local exigiria outro motor e nova validação, portanto pede um plano próprio.

## Global Constraints

- Trabalhar na WSL, em `~/projetos/ocr-explorer`, na branch `feat/reduzir-limitacoes`, criada de `origin/main`. Nunca gravar no disco D:.
- Python 3.11. Nenhuma dependência nova em `requirements.txt`.
- Dados pessoais nunca aparecem em `logs/audit.log`, em mensagens de erro nem nos campos de conferência.
- Na dúvida entre ocultar demais e expor um nome, ocultar.
- README em português, sem travessão. Cada tarefa atualiza a limitação que tratou.
- Antes de cada commit, com o `.venv` ativo: `black app tests scripts && ruff check app && mypy app --ignore-missing-imports --check-untyped-defs && vulture app scripts/vulture_whitelist.py && python -m pytest -q && python -m scripts.credential_scan`. Esperado: nenhum aviso, todos os testes passam e `[STATUS GLOBAL] CLEAN`.

## Review Focus

1. Parágrafo quebrado em várias linhas no PDF e contínuo na transcrição: não gera alerta (Tarefa 4).
2. `10,1` em uma leitura e `10.1` na outra: não gera alerta, mas `1.500` e `1,500` geram (Tarefa 4).
3. Tabela com um paciente de nome simples por linha (`| Ana | 13,5 g/dL |`): o nome continua protegido (Tarefa 2).
4. Data de exame parecida com a de nascimento: permanece em `sanitized_text` (Tarefa 3).
5. `OPENAI_SECOND_MODEL` vazio no `.env`: usa o modelo principal (Tarefa 5).

---

### Task 1: Arquivar indicadores antigos

**Files:**
- Modify: `app/monitor.py`, `README.md`
- Test: `tests/test_monitor.py`

**Interfaces:**
- Produces: chave `"counting_version": 2` em `iso_metrics.json`.

- [ ] **Step 1: Escrever o teste que falha**

```python
def test_old_metrics_are_archived_once(tmp_path, monkeypatch):
    path = tmp_path / "iso_metrics.json"
    path.write_text('{"total_files_processed": 8}')
    monkeypatch.setattr(Config, "ISO_METRICS_PATH", path)

    ISOMetricsTracker.record_failure()
    ISOMetricsTracker.record_failure()

    archived = json.loads((tmp_path / "iso_metrics.anterior.json").read_text())
    assert archived == {"total_files_processed": 8}
    metrics = json.loads(path.read_text())
    assert metrics["total_files_processed"] == 0
    assert metrics["processing_failures"] == 2
    assert metrics["counting_version"] == 2
```

- [ ] **Step 2: Confirmar a falha.** `python -m pytest --no-cov tests/test_monitor.py -k archived`. Esperado: `FileNotFoundError` de `iso_metrics.anterior.json`.
- [ ] **Step 3: Implementar em `ISOMetricsTracker._read_metrics`.** Incluir `"counting_version": 2` no dicionário inicial. Se o arquivo lido não tiver essa chave, renomeá-lo com `Path.replace` para `ISO_METRICS_PATH.with_suffix(".anterior.json")` e devolver o dicionário inicial.
- [ ] **Step 4: Confirmar que passa**, com o mesmo comando. Esperado: `1 passed`.
- [ ] **Step 5: README.** Remover a limitação "Indicadores antigos" e informar, na linha de `app/monitor.py` em "Estrutura", que a contagem anterior fica em `logs/iso_metrics.anterior.json`.
- [ ] **Step 6: Verificar e commitar:** `fix: arquiva indicadores com contagem em dobro`

### Task 2: Proteção local em tabelas, nomes e endereços

**Files:**
- Modify: `app/privacy.py`, `README.md`
- Test: `tests/test_privacy.py`

**Interfaces:**
- Produces: a assinatura de `sanitize_extracted_data` não muda.

- [ ] **Step 1: Escrever os testes que falham**

```python
def test_table_columns_are_protected_without_the_model():
    text = (
        "| Paciente | RG | Nascimento | Hb |\n|---|---|---|---|\n"
        "| Ana Lima | 1234567 | 01/02/1980 | 13,5 g/dL |\n\nAna Lima retornou."
    )
    result, _ = sanitize_extracted_data(text)
    assert not any(v in result for v in ("Ana", "1234567", "1980"))
    assert "13,5 g/dL" in result


def test_unlabelled_rg_is_protected():
    result, _ = sanitize_extracted_data("12.345.678-9 e 15.000-400.000")
    assert "12.345" not in result
    assert "15.000-400.000" in result


def test_metal_result_is_not_taken_for_a_surname():
    result, _ = sanitize_extracted_data("Ferro 80 µg/dL. Sr. Ferro, 45 anos", ["Ferro"])
    assert "Ferro 80 µg/dL" in result
    assert "Sr. Ferro" not in result


def test_single_name_before_a_result_is_protected():
    assert "Ana" not in sanitize_extracted_data("| Ana | 13,5 g/dL |", ["Ana"])[0]


def test_result_with_unit_on_the_address_line_is_kept():
    text = "Endereço: Rua X, 10 Colesterol total 180 mg/dL"
    result, _ = sanitize_extracted_data(text)
    assert result == "Endereço: [ADDRESS_REDACTED] Colesterol total 180 mg/dL"
```

- [ ] **Step 2: Confirmar a falha.** `python -m pytest --no-cov tests/test_privacy.py -k "table_columns or unlabelled_rg or metal or single_name_before or with_unit"`. Esperado: `4 failed, 1 passed`. O que passa é `single_name_before`, uma proteção atual que não pode regredir.
- [ ] **Step 3: Implementar o trecho de resultado**, usado nos dois próximos passos

```python
# A value with a clinical unit: " 80 µg/dL", " | 80 | µg/dL", ": 12 %"
RESULT = (
    r"[ \t|:*_]+\d+(?:[.,]\d+)*[ \t|]*"
    r"(?:(?:[mµμnpf]?g|mcg|[mµμn]?UI?|m?mol|mEq|fL)(?:/\w+)?(?![\w/])|%|mm/h|mm³)"
)
```

- [ ] **Step 4: Preservar resultados.** Em `ADDRESS_PATTERN`, o endereço também termina antes de `[ \t]+` seguido de `(?-i:[A-ZÀ-Þ][\w/.\-]*(?: [a-zà-ÿ]+){0,3})` e `RESULT`. Em `_name_rules`, um nome de uma só palavra que esteja em `METALS = ("ferro", "cobre", "chumbo", "zinco", "prata")` não casa quando seguido de `RESULT`. A regra vale só para nomes: `_phrase_pattern` também protege documentos, que não podem ganhar essa exceção.
- [ ] **Step 5: Implementar `_table_personal_data(text: str) -> tuple[list[str], list[str], list[str], list[str]]`**, com nomes, endereços, documentos e nascimentos, na ordem dos parâmetros de `sanitize_extracted_data`, que soma cada lista à recebida. Cabeçalho é a linha seguida de `|---|`. A comparação ignora maiúsculas, `*` e espaços, e exige o texto exato:

| Lista | Cabeçalhos |
|---|---|
| Nomes | `paciente`, `nome do paciente`, `médico`, `médico solicitante` |
| Endereços | `endereço` |
| Documentos | `rg`, `cpf`, `cns`, `cartão sus` |
| Nascimentos | `nascimento`, `data de nascimento`, `dn` |

`Nome` sozinho fica de fora, pois costuma ser o nome do exame.

- [ ] **Step 6: Implementar o RG sem rótulo:** `(?<![\d.,])\b\d{1,2}\.\d{3}\.\d{3}-[\dXx]\b(?![.,]\d)`, com `generate_pseudonym`, logo após `RG_PATTERN`.
- [ ] **Step 7: Confirmar que passa.** `python -m pytest --no-cov tests/test_privacy.py`. Esperado: nenhuma falha, inclusive em `test_clinical_data_is_kept`.
- [ ] **Step 8: README.** Reescrever a limitação "Detecção de dados pessoais" com o que resta: tabela sem os cabeçalhos acima, nome igual a termo clínico fora da lista e resultado sem unidade na linha do endereço.
- [ ] **Step 9: Verificar e commitar:** `feat: protege dados pessoais em tabelas sem depender do modelo`

### Task 3: Documento pessoal lido com erro

**Files:**
- Modify: `app/privacy.py`, `app/extractor.py`, `README.md`
- Test: `tests/test_privacy.py`, `tests/test_extractor.py`

**Interfaces:**
- Produces: `protect_misread(text: str, values: Iterable[str]) -> str` em `app/privacy.py`.

- [ ] **Step 1: Escrever os testes que falham**

```python
def test_misread_document_is_protected():
    text = "23.456.789-1 e 99.999.999-9, coleta 05/03/2026"
    result = protect_misread(text, ["28.456.789-1", "01/02/1980"])
    assert "23.456" not in result
    assert "PSEUDO_" in result
    assert "99.999.999-9" in result
    assert "05/03/2026" in result


async def test_misread_id_stays_off_the_number_list(
    fake_openai, two_page_pdf, monkeypatch
):
    monkeypatch.setattr(
        "pypdf.PageObject.extract_text", lambda _, **kw: "Matrícula 2345678 Hb 13,5"
    )
    fake_openai[1].update(text="Matrícula 2845678 Hb 13,5", ids=["2845678"])
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert result.unverified_numbers == []
    assert "2845678" not in result.sanitized_text
```

- [ ] **Step 2: Confirmar a falha.** `python -m pytest --no-cov tests/test_privacy.py tests/test_extractor.py -k misread`. Esperado: `ImportError` de `protect_misread`; após criar a função vazia, `['2345678'] == []`.
- [ ] **Step 3: Implementar `protect_misread`.** Para cada valor com seis dígitos ou mais, procurar trechos com o mesmo formato (cada dígito aceita qualquer dígito, o resto é literal, sem dígito vizinho) e trocar por `generate_pseudonym(trecho)` os que diferem em um ou dois dígitos.
- [ ] **Step 4: Usar em `extract_and_sanitize`** só nos textos de comparação, já tratados: o texto do PDF e a segunda leitura, com documentos e nascimentos reconhecidos. Nunca em `sanitized_text`, onde poderia ocultar uma data de exame. O pseudônimo diferente faz a Tarefa 4 apontar a linha sem expor o número.
- [ ] **Step 5: Confirmar que passa**, com o mesmo comando. Esperado: `2 passed`.
- [ ] **Step 6: README.** Restringir a limitação a números que diferem em três dígitos ou mais, ou no formato.
- [ ] **Step 7: Verificar e commitar:** `fix: mantém documento lido com erro fora da lista de conferência`

### Task 4: Conferência por linha e `review_required`

**Files:**
- Modify: `app/verification.py`, `app/extractor.py`, `app/main.py`, `README.md`
- Test: `tests/test_verification.py`, `tests/test_extractor.py`, `tests/test_api.py`

**Interfaces:**
- Consumes: `protect_misread(text: str, values: Iterable[str]) -> str`.
- Produces: `find_unconfirmed_lines(text: str, reference: str) -> list[str]` em `app/verification.py`. `Extraction` e o conteúdo cifrado ganham `unverified_lines: list[str] | None` e `review_required: bool`.

- [ ] **Step 1: Escrever os testes da comparação**

```python
REPORT = (
    "Sódio 140 mEq/L\nPotássio 4,5 mEq/L\nPaciente refere dor no\npeito desde ontem"
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("| **Sódio** | 140 | mEq/L |\n|---|---|---|\n| Potássio | 4.5 | mEq/L |", []),
        ("Paciente refere dor no peito desde ontem", []),
        ("Sódio 4,5 mEq/L", ["Sódio 4,5 mEq/L"]),
        ("Sódio 140 mg/L", ["Sódio 140 mg/L"]),
        ("Paciente refere dor no leito", ["Paciente refere dor no leito"]),
    ],
    ids=["tabela", "parágrafo", "posição", "unidade", "palavra"],
)
def test_find_unconfirmed_lines(text, expected):
    assert find_unconfirmed_lines(text, REPORT) == expected


def test_only_decimal_separators_are_equivalent():
    assert find_unconfirmed_lines("Leucócitos 1,500", "Leucócitos 1.500")
    assert find_divergent_numbers("Hb 10,1", "Hb 10.1") == []
```

- [ ] **Step 2: Confirmar a falha.** `python -m pytest --no-cov tests/test_verification.py`. Esperado: `ImportError` de `find_unconfirmed_lines`.
- [ ] **Step 3: Implementar em `app/verification.py`.** Cada linha vira um `Counter` de termos, após `unicodedata.normalize("NFKC", …)` e `casefold`:

```python
TOKEN_PATTERN = re.compile(r"pseudo_\w+|\d+(?:[.,]\d+)*|[^\W\d_]+|[%<>]")
```

Regras:
  - Em número com um só separador e sem exatamente três casas depois dele, `.` equivale a `,`. A mesma equivalência vale para `find_missing_numbers` e `find_divergent_numbers`, que continuam devolvendo o número como foi escrito.
  - A linha está confirmada se seus termos cabem em uma única linha da referência.
  - Também está confirmada se nada sobra após descontar as linhas da referência contidas por inteiro nela. Isso aceita parágrafos quebrados sem aceitar valores trocados entre exames.
- [ ] **Step 4: Confirmar que passa**, com o mesmo comando. Esperado: nenhuma falha.
- [ ] **Step 5: Escrever os testes da extração**

```python
@pytest.mark.parametrize(
    ("first", "second", "lines", "review"),
    [
        ("Sódio 140 mEq/L", "Sódio 140 mEq/L", [], False),
        ("Dose 5 mg", "Dose 5 mcg", ["Dose 5 mg"], True),
        ("Hb 13,5", "Hb 13,5\nAlergia a dipirona", [], True),
        ("Hb [ILEGÍVEL]", "Hb [ILEGÍVEL]", [], True),
    ],
    ids=["igual", "unidade", "omissão", "ilegível"],
)
async def test_review_is_required_when_readings_disagree(
    fake_openai, two_page_pdf, first, second, lines, review
):
    fake_openai[1].update(text=first, second={"text": second})
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert result.unverified_lines == lines
    assert result.review_required is review


async def test_misread_birth_date_requires_review(fake_openai, two_page_pdf):
    fake_openai[1].update(
        text="Nascimento: 01/02/1980",
        births=["01/02/1980"],
        second={"text": "Nascimento: 01/02/1930", "births": ["01/02/1930"]},
    )
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert result.review_required is True
    assert "19" not in str(result.unverified_lines)
```

Em `tests/test_api.py`, o laudo fictício decifrado traz `unverified_lines` igual a `None` e `review_required` igual a `True`.

- [ ] **Step 6: Confirmar a falha.** `python -m pytest --no-cov tests/test_extractor.py tests/test_api.py -k "review or decryptable"`. Esperado: `AttributeError` de `unverified_lines` e `KeyError` na API.
- [ ] **Step 7: Implementar em `app/extractor.py`.**
  - `_read_pdf` usa `extract_text(extraction_mode="layout")`, que mantém exame, valor e unidade na mesma linha. Os testes que substituem `extract_text` passam a aceitar `**kw`.
  - A referência é a segunda leitura, se houver, ou o texto do PDF, sempre tratada e com `protect_misread`.
  - `unverified_lines = find_unconfirmed_lines(sanitized_text, referência)`. Só entram linhas de `sanitized_text`, portanto o campo não expõe nada novo.
  - `review_required` é verdadeiro se ocorrer qualquer um destes: `verification_method` é `None`; `unverified_numbers` ou `unverified_lines` não está vazia; o texto contém `[ILEGÍVEL]`; `find_unconfirmed_lines(referência, sanitized_text)` encontra omissão; os dígitos de `birth_dates` diferem entre as leituras.
- [ ] **Step 8: Expor os dois campos em `payload_data`**, em `app/main.py`.
- [ ] **Step 9: Confirmar que passa.** `python -m pytest --no-cov`. Esperado: nenhuma falha.
- [ ] **Step 10: README.** Documentar os dois campos em "Extrair um laudo" e trocar a regra manual da limitação por "se `review_required` for `true`, confira o documento inteiro". Manter que `false` não garante ausência de erro, pois as duas leituras podem repeti-lo.
- [ ] **Step 11: Verificar e commitar:** `feat: aponta linhas divergentes e indica quando conferir o laudo`

### Task 5: Segundo modelo, endereço da OpenAI e medição

**Files:**
- Modify: `app/config.py`, `app/extractor.py`, `.env.example`, `tests/conftest.py`, `README.md`
- Test: `tests/test_extractor.py`

**Interfaces:**
- Consumes: `Extraction.unverified_lines` e `Extraction.review_required`.
- Produces: `Config.OPENAI_SECOND_MODEL: str`, igual a `OPENAI_MODEL` quando a variável está ausente ou vazia.

- [ ] **Step 1: Escrever o teste que falha.** Em `fake_openai`, acumular `sent["models"]` a cada chamada. Em `conftest.py`, definir `OPENAI_SECOND_MODEL` como `""`.

```python
async def test_second_reading_may_use_another_model(
    fake_openai, two_page_pdf, monkeypatch
):
    assert Config.OPENAI_SECOND_MODEL == Config.OPENAI_MODEL
    monkeypatch.setattr(Config, "OPENAI_SECOND_MODEL", "gpt-6-luna")
    await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert sorted(fake_openai[0]["models"]) == ["gpt-6-luna", "gpt-6.2-sol"]
```

- [ ] **Step 2: Confirmar a falha.** `python -m pytest --no-cov tests/test_extractor.py -k another_model`. Esperado: `AttributeError` de `OPENAI_SECOND_MODEL`.
- [ ] **Step 3: Implementar.** `_transcribe` recebe `model: str`. A primeira leitura usa sempre `OPENAI_MODEL`, e é dela que sai `sanitized_text`.
- [ ] **Step 4: Confirmar que passa**, com o mesmo comando. Esperado: `1 passed`.
- [ ] **Step 5: Medir com a API real**, fora do repositório e só com dados fictícios: 3 laudos com texto embutido (tabela, parágrafos e duas colunas) e 7 digitalizados (5 quase ilegíveis e 2 de baixa qualidade). Nos digitalizados, fazer duas leituras com `gpt-6.2-sol` e uma com `gpt-6-luna`, e comparar os dois pares sobre as mesmas respostas. Total: 24 chamadas. Registrar, por par, resultados errados apontados, resultados errados com `review_required: false` e alertas em laudos sem erro.
- [ ] **Step 6: Decidir pelos números.**
  - Se algum laudo com texto embutido e sem erro receber `review_required: true`, corrigir a comparação com um teste que reproduza o caso antes de seguir.
  - `gpt-6-luna` só vira o valor sugerido em `.env.example` se apontar mais erros que o par atual sem criar alerta nos 2 digitalizados legíveis. Caso contrário, a variável fica vazia.
- [ ] **Step 7: `.env.example`.** Acrescentar `OPENAI_SECOND_MODEL` e, comentada, `# OPENAI_BASE_URL=https://eu.api.openai.com/v1`. O SDK já lê essa variável. Ela precisa ficar comentada, pois vazia impede a conexão.
- [ ] **Step 8: README.** Na limitação "Transcrição", trocar os números antigos pelos medidos. Em "Dados enviados a terceiros", informar, com link para https://developers.openai.com/api/docs/guides/your-data:
  - `store=False` não elimina os registros de monitoramento de abuso, mantidos por até 30 dias.
  - A retenção zero depende de aprovação da OpenAI. Mesmo com ela, um arquivo sinalizado na varredura de conteúdo de abuso infantil pode ser retido.
  - O endereço regional exige elegibilidade e projeto criado na região, com acréscimo de 10% nos modelos lançados desde 05/03/2026. O Brasil não consta entre as regiões.
- [ ] **Step 9: Verificar e commitar:** `feat: permite outro modelo na segunda leitura`

## Verificação final

- [ ] `docker compose up -d --build` e `docker compose exec ocr_extractor python -m pytest`, em uma cópia sem o `.env` real. Esperado: nenhuma falha.
- [ ] `POST /extract` por `https://localhost` com o laudo fictício. Esperado: `review_required` igual a `true` e `unverified_lines` igual a `null`.
