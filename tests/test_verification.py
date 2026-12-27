"""
test_verification.py — Conferência dos números da transcrição com o PDF.
"""

import pytest

from app.verification import find_missing_numbers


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
