"""
test_extractor.py — Chamada de OCR pelo SDK real da Mistral, com a rede simulada.
"""

import base64
import json

import httpx
from mistralai.client import Mistral

from app.config import Config
from app.extractor import MistralOCRExtractor


async def test_pdf_is_sent_as_base64_document(monkeypatch, temp_pdf):
    sent = {}

    def fake_api(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        page = {
            "index": 0,
            "markdown": "texto do laudo",
            "images": [],
            "dimensions": None,
        }
        return httpx.Response(
            200,
            json={"pages": [page], "model": "m", "usage_info": {"pages_processed": 1}},
        )

    def mistral_without_network(api_key: str) -> Mistral:
        transport = httpx.MockTransport(fake_api)
        return Mistral(
            api_key=api_key, async_client=httpx.AsyncClient(transport=transport)
        )

    monkeypatch.setattr(Config, "MISTRAL_API_KEY", "chave")
    monkeypatch.setattr("app.extractor.Mistral", mistral_without_network)

    text = await MistralOCRExtractor().extract_text_from_pdf(temp_pdf)

    assert text == "texto do laudo"
    prefix, content = sent["document"]["document_url"].split(",")
    assert prefix == "data:application/pdf;base64"
    assert base64.b64decode(content) == temp_pdf.read_bytes()
