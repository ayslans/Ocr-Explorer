"""
test_extractor.py — Transcrição pelo SDK real da OpenAI, com a rede simulada.
"""

import base64
import json

import httpx2 as httpx
import pytest
from openai import AsyncOpenAI
from pypdf import PdfWriter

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
        if "error" in reply:
            return httpx.Response(401, json={"error": reply["error"]})
        body = json.dumps(
            {
                "markdown": reply["text"],
                "person_names": reply["names"],
                "addresses": [],
                "id_numbers": reply.get("ids", []),
                "birth_dates": reply.get("births", []),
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

    transcription, _ = await OpenAIOCRExtractor().extract_text_from_pdf(two_page_pdf)

    assert transcription.markdown == "texto do laudo"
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
        "pypdf.PageObject.extract_text", lambda _: "Hb 13,5 CPF 123.456.789-00"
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
        lambda _: "RG\nData de nascimento\nHb\n12.345.678-9\n01/02/1980\n13,5",
    )
    fake_openai[1][
        "text"
    ] = "RG: 12.345.678-9\nData de nascimento: 01/02/1980\nHb: 18,5"
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert result.unverified_numbers == ["13,5"]


async def test_unreadable_text_layer_does_not_block_transcription(
    fake_openai, two_page_pdf, monkeypatch
):
    def broken(_):
        raise ValueError("fonte inválida")

    monkeypatch.setattr("pypdf.PageObject.extract_text", broken)
    result = await OpenAIOCRExtractor().extract_and_sanitize(two_page_pdf)
    assert result.raw_text == "texto do laudo"
    assert result.unverified_numbers is None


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
