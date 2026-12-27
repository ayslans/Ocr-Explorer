"""
test_extractor.py — Transcrição pelo SDK real da OpenAI, com a rede simulada.
"""

import base64
import json

import httpx2 as httpx
import pytest
from openai import AsyncOpenAI
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.config import Config
from app.extractor import OpenAIOCRExtractor


@pytest.fixture
def two_page_pdf(tmp_path):
    writer = PdfWriter()
    for _ in range(2):
        writer.add_blank_page(width=200, height=200)
    writer.write(tmp_path / "laudo.pdf")
    return tmp_path / "laudo.pdf"


@pytest.fixture
def fake_openai(monkeypatch):
    """Devolve (requisição enviada, resposta simulada), ambas editáveis pelo teste."""
    sent: dict = {}
    reply = {"status": "completed", "text": "texto do laudo", "names": []}

    def fake_api(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content), path=request.url.path)
        sent["calls"] = sent.get("calls", 0) + 1
        sent.setdefault("models", []).append(sent["model"])
        second = reply.get("second", {}) if sent["calls"] == 2 else {}
        answer = reply | second
        if "error" in reply:
            return httpx.Response(401, json={"error": reply["error"]})
        body = json.dumps(
            {
                "markdown": answer["text"],
                "person_names": answer["names"],
                "addresses": [],
                "id_numbers": answer.get("ids", []),
                "birth_dates": answer.get("births", []),
            }
        )
        if reply["status"] == "incomplete":
            body = body[:30]
        content = [{"type": "output_text", "text": body, "annotations": []}]
        if reply.get("refusal"):
            content = [{"type": "refusal", "refusal": "não posso ajudar"}]
        message = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "status": reply["status"],
            "content": content,
        }
        return httpx.Response(
            200,
            json={
                "id": "resp_1",
                "object": "response",
                "status": reply["status"],
                "output": [message],
            },
        )

    def client_without_network(api_key: str) -> AsyncOpenAI:
        transport = httpx.MockTransport(fake_api)
        return AsyncOpenAI(
            api_key=api_key, http_client=httpx.AsyncClient(transport=transport)
        )

    monkeypatch.setattr(Config, "OPENAI_API_KEY", "chave")
    monkeypatch.setattr("app.extractor.AsyncOpenAI", client_without_network)
    return sent, reply


async def test_pdf_is_transcribed(fake_openai, two_page_pdf, monkeypatch):
    sent, _ = fake_openai
    pages = []
    monkeypatch.setattr(
        "app.extractor.ISOMetricsTracker.record_success",
        lambda **metrics: pages.append(metrics["pages"]),
    )

    readings, _ = await OpenAIOCRExtractor().extract_text_from_pdf(two_page_pdf)

    assert readings[0].markdown == "texto do laudo"
    assert pages == [2]
    assert sent["path"].endswith("/responses")
    assert sent["store"] is False
    prefix, content = sent["input"][0]["content"][0]["file_data"].split(",")
    assert prefix == "data:application/pdf;base64"
    assert base64.b64decode(content) == two_page_pdf.read_bytes()


@pytest.mark.parametrize(
    "reply_change",
    [{"status": "incomplete"}, {"text": ""}, {"refusal": True}],
    ids=["truncado", "vazio", "recusa"],
)
async def test_partial_transcription_is_rejected(
    fake_openai, two_page_pdf, reply_change
):
    fake_openai[1].update(reply_change)
    with pytest.raises(RuntimeError, match="incompleta"):
        await OpenAIOCRExtractor().extract_text_from_pdf(two_page_pdf)


async def test_one_extraction_counts_once(
    fake_openai, two_page_pdf, tmp_path, monkeypatch
):
    fake_openai[1]["text"] = "CPF: 123.456.789-00"
    monkeypatch.setattr(Config, "ISO_METRICS_PATH", tmp_path / "metrics.json")

    await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)

    metrics = json.loads(Config.ISO_METRICS_PATH.read_text())
    assert metrics["total_files_processed"] == 1
    assert metrics["total_pages_ocr"] == 2
    assert metrics["total_pii_redacted"] == 1


async def test_model_names_reach_sanitization(fake_openai, two_page_pdf):
    fake_openai[1].update(text="Atendi Ana Lima hoje.", names=["Ana Lima"])
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert "Ana Lima" not in result.sanitized_text


async def test_model_ids_and_birth_dates_reach_sanitization(fake_openai, two_page_pdf):
    fake_openai[1].update(
        text="| 12.345.678-9 | 01/02/1980 |",
        ids=["12.345.678-9"],
        births=["01/02/1980"],
    )
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert "12.345" not in result.sanitized_text
    assert "1980" not in result.sanitized_text


async def test_truncated_reply_does_not_leak_text(fake_openai, two_page_pdf, caplog):
    fake_openai[1].update(status="incomplete", text="Ana Lima, HIV positivo")
    with pytest.raises(RuntimeError, match="incompleta") as error:
        await OpenAIOCRExtractor().extract_text_from_pdf(two_page_pdf)
    assert "Ana" not in str(error.value) + caplog.text


async def test_changed_number_is_reported_without_personal_data(
    fake_openai, two_page_pdf, tmp_path, monkeypatch
):
    monkeypatch.setattr(Config, "ISO_METRICS_PATH", tmp_path / "metrics.json")
    monkeypatch.setattr(
        "pypdf.PageObject.extract_text", lambda _, **kw: "Hb 13,5 CPF 123.456.789-00"
    )
    fake_openai[1]["text"] = "Hb 18,5 CPF 123.456.789-00"

    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)

    assert result.unverified_numbers == ["13,5"]
    assert result.replaced_pii == 1
    metrics = json.loads(Config.ISO_METRICS_PATH.read_text())
    assert metrics["data_leaks_prevented"] == 1


async def test_column_layout_does_not_expose_personal_numbers(
    fake_openai, two_page_pdf, monkeypatch
):
    monkeypatch.setattr(
        "pypdf.PageObject.extract_text",
        lambda _, **kw: "RG\nData de nascimento\nHb\n12.345.678-9\n01/02/1980\n13,5",
    )
    fake_openai[1][
        "text"
    ] = "RG: 12.345.678-9\nData de nascimento: 01/02/1980\nHb: 18,5"
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert result.unverified_numbers == ["13,5"]


async def test_unreadable_text_layer_does_not_block_transcription(
    fake_openai, two_page_pdf, monkeypatch
):
    def broken(_, **kw):
        raise ValueError("fonte inválida")

    monkeypatch.setattr("pypdf.PageObject.extract_text", broken)
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert result.raw_text == "texto do laudo"
    assert result.verification_method == "second_reading"


async def test_openai_error_does_not_expose_the_key(fake_openai, two_page_pdf, caplog):
    fake_openai[1]["error"] = {
        "message": "Incorrect API key provided: chave-mascarada",
        "code": "invalid_api_key",
    }
    with (
        caplog.at_level("INFO", logger="audit_logger"),
        pytest.raises(RuntimeError, match="401, invalid_api_key") as error,
    ):
        await OpenAIOCRExtractor().extract_text_from_pdf(two_page_pdf)
    assert "chave-mascarada" not in str(error.value) + caplog.text
    assert "invalid_api_key" in caplog.text


async def test_scanned_report_lists_numbers_that_differ_between_readings(
    fake_openai, two_page_pdf
):
    fake_openai[1].update(text="Hb 11,8 TSH 4,05", second={"text": "Hb 11,8 TSH 6,05"})
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert fake_openai[0]["calls"] == 2
    assert result.raw_text == "Hb 11,8 TSH 4,05"
    assert result.unverified_numbers == ["4,05", "6,05"]
    assert result.verification_method == "second_reading"


async def test_personal_data_found_in_one_reading_is_protected_in_both(
    fake_openai, two_page_pdf
):
    fake_openai[1].update(
        text="Ana Lima 28.456.789-1 e 23.456.789-1",
        ids=["28.456.789-1"],
        second={
            "text": "Ana Lima 23.456.789-1",
            "names": ["Ana Lima"],
            "ids": ["23.456.789-1"],
        },
    )
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert "Ana" not in result.sanitized_text
    assert "456" not in result.sanitized_text
    assert result.unverified_numbers == []


@pytest.mark.parametrize(
    ("page_texts", "calls", "method"),
    [
        (["Hb 13,5", "TSH 2"], 1, "pdf_text"),
        (["Hb 13,5", "Digitalizado com aplicativo"], 2, "second_reading"),
    ],
)
async def test_every_page_needs_numbers_to_skip_the_second_reading(
    fake_openai, two_page_pdf, monkeypatch, page_texts, calls, method
):
    pages = iter(page_texts)
    monkeypatch.setattr("pypdf.PageObject.extract_text", lambda _, **kw: next(pages))
    fake_openai[1]["text"] = "Hb 13,5 TSH 2"
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert fake_openai[0]["calls"] == calls
    assert result.verification_method == method
    assert result.unverified_numbers == []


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


async def test_columns_of_the_pdf_do_not_join_the_name(
    fake_openai, two_page_pdf, monkeypatch
):
    monkeypatch.setattr(
        "pypdf.PageObject.extract_text",
        lambda _, **kw: "Paciente:    Ana Lima      Convênio Unimed      Leito 7",
    )
    fake_openai[1].update(text="Paciente: Ana Lima\nConvênio Unimed\nLeito 7")
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert result.verification_method == "pdf_text"
    assert result.unverified_lines == []
    assert result.review_required is False


async def test_second_reading_may_use_another_model(
    fake_openai, two_page_pdf, monkeypatch
):
    assert Config.OPENAI_SECOND_MODEL == Config.OPENAI_MODEL
    monkeypatch.setattr(Config, "OPENAI_SECOND_MODEL", "gpt-6-luna")
    await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert sorted(fake_openai[0]["models"]) == ["gpt-6-luna", "gpt-6.2-sol"]


async def test_newborn_exam_date_does_not_require_review(fake_openai, two_page_pdf):
    fake_openai[1].update(
        text="Nascimento: 05/03/2026\nColeta: 06/03/2026", births=["05/03/2026"]
    )
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert "Coleta: 06/03/2026" in result.sanitized_text
    assert result.review_required is False


async def test_birth_date_absent_from_the_pdf_requires_review(
    fake_openai, two_page_pdf, monkeypatch
):
    monkeypatch.setattr(
        "pypdf.PageObject.extract_text", lambda _, **kw: "Nascimento: 01/02/1930"
    )
    fake_openai[1].update(text="Nascimento: 01/02/1980", births=["01/02/1980"])
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert result.review_required is True


async def test_rotated_text_of_the_pdf_is_compared(fake_openai, tmp_path):
    writer = PdfWriter()
    page = writer.add_blank_page(width=400, height=400)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    content = DecodedStreamObject()
    content.set_data(
        b"BT /F1 12 Tf 40 300 Td (Hb 13,5 g/dL) Tj ET "
        b"BT /F1 12 Tf 0 1 -1 0 300 100 Tm (Glicose 310 mg/dL) Tj ET"
    )
    page[NameObject("/Contents")] = writer._add_object(content)
    writer.write(tmp_path / "girado.pdf")
    fake_openai[1]["text"] = "Hb 13,5 g/dL"

    result = await OpenAIOCRExtractor().extract_and_sanitize(tmp_path / "girado.pdf")

    assert result.unverified_numbers == ["310"]
    assert result.review_required is True
