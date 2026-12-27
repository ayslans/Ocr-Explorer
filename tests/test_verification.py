"""
test_verification.py — Conferência dos números da transcrição com o PDF.
"""

import pytest

from app.verification import (
    find_divergent_numbers,
    find_missing_numbers,
    find_unconfirmed_lines,
)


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


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        ("TSH 6,05 Hb 11,8", "Hb: 11,8 TSH: 6,05", []),
        ("TSH 4,05", "TSH 6,05", ["4,05", "6,05"]),
        ("TSH 4,05", "TSH [ILEGÍVEL]", ["4,05"]),
        ("TSH 4,05 T4 4,05", "TSH 6,05 T4 4,05", ["4,05", "6,05"]),
        ("sem números", "", []),
    ],
)
def test_find_divergent_numbers(first, second, expected):
    assert find_divergent_numbers(first, second) == expected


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


def test_blood_type_sign_is_compared():
    assert find_unconfirmed_lines("Tipo A-", "Tipo A+") == ["Tipo A-"]
    assert find_unconfirmed_lines("- Referência 70-99", "Referência 70 - 99") == []
