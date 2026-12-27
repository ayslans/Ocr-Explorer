"""
test_verification.py — Conferência dos números da transcrição com o PDF.
"""

import time

import pytest

from app.verification import (
    find_divergent_numbers,
    find_missing_numbers,
    find_unconfirmed_lines,
    has_omission,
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


@pytest.mark.parametrize(
    ("text", "reference"),
    [
        (
            "HIV não reagente, HCV reagente 1",
            "HIV reagente, HCV não reagente 1",
        ),
        ("Sódio 4,5 mEq/L", "Sódio 140 mEq/L | Potássio 4,5 mEq/L"),
        ("Glicose 70 (99-110)", "Glicose 99 (70-110)"),
        ("Sódio 4,5", "Sódio\n140\nPotássio\n4,5"),
        ("T-score coluna -2,5", "T-score coluna 2,5"),
        ("T-score coluna 2,5", "T-score coluna −2,5"),
    ],
)
def test_swapped_values_and_signs_are_unconfirmed(text, reference):
    assert find_unconfirmed_lines(text, reference) == [text]


@pytest.mark.parametrize(
    ("text", "reference"),
    [
        (
            "Realizado hemograma completo em jejum de 12 horas",
            "Hemograma\n\nRealizado hemograma completo em jejum de\n12 horas",
        ),
        ("Refere cefaleia intensa", "Refere cefa-\nleia intensa"),
        ("Dor pós-operatória", "Dor pós-\noperatória"),
        ("Potássio 4,5 mEq/L", "Sódio 140 mEq/L | Potássio 4,5 mEq/L"),
    ],
)
def test_layout_differences_are_confirmed(text, reference):
    assert find_unconfirmed_lines(text, reference) == []


def test_columns_read_one_after_the_other_are_not_omissions():
    source = "Sódio 140 | Ureia 30\nPotássio 4,5 | TSH 2"
    transcription = "Sódio 140\nPotássio 4,5\nUreia 30\nTSH 2"
    assert find_unconfirmed_lines(transcription, source) == []
    assert not has_omission(source, transcription)
    assert has_omission(source, "Sódio 140\nPotássio 4,5\nTSH 2")


def test_long_reports_are_compared_quickly():
    pages = [f"Exame {i} resultado {i * 7} mg/dL alterado" for i in range(8000)]
    start = time.perf_counter()
    assert (
        len(find_unconfirmed_lines("\n".join(pages) + "\nfim", "\n".join(pages))) == 1
    )
    assert time.perf_counter() - start < 3
