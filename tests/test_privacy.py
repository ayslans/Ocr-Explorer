"""
test_privacy.py — Testes unitários para app/privacy.py.

Valida:
  - Detecção e pseudonimização de CPFs
  - Redação de e-mails e telefones
  - Pseudonimização de nomes de pacientes/médicos
  - Determinismo da pseudonimização (mesmo input → mesmo hash)
  - Contagem correta de substituições
  - Texto sem PII permanece inalterado
"""

import re

import pytest

from app.privacy import (
    CPF_PATTERN,
    EMAIL_PATTERN,
    PATIENT_NAME_PATTERN,
    PHONE_PATTERN,
    generate_pseudonym,
    protect_misread,
    sanitize_extracted_data,
)


class TestRegexPatterns:
    """Testes dos padrões regex de detecção de PII."""

    def test_cpf_with_dots_and_dash(self):
        assert CPF_PATTERN.search("123.456.789-00") is not None

    def test_cpf_without_formatting(self):
        assert CPF_PATTERN.search("12345678900") is not None

    def test_email_standard(self):
        assert EMAIL_PATTERN.search("paciente@hospital.com.br") is not None

    def test_phone_with_parens_and_dash(self):
        assert PHONE_PATTERN.search("(11) 98765-4321") is not None

    def test_phone_without_formatting(self):
        assert PHONE_PATTERN.search("11987654321") is not None

    def test_patient_name_pattern(self):
        text = "Paciente: João da Silva"
        match = PATIENT_NAME_PATTERN.search(text)
        assert match is not None
        assert match.group(1).strip() == "João da Silva"

    def test_doctor_name_pattern(self):
        text = "Médico: Dr. Carlos Ferreira"
        match = PATIENT_NAME_PATTERN.search(text)
        assert match is not None


class TestPseudonymGeneration:
    """Testes da função de pseudonimização."""

    def test_deterministic_same_input(self):
        p1 = generate_pseudonym("João da Silva")
        p2 = generate_pseudonym("João da Silva")
        assert p1 == p2, "Pseudônimos devem ser determinísticos"

    def test_different_inputs_different_pseudonyms(self):
        p1 = generate_pseudonym("João da Silva")
        p2 = generate_pseudonym("Maria Souza")
        assert p1 != p2

    def test_pseudonym_format(self):
        p = generate_pseudonym("12345678900")
        assert p.startswith("PSEUDO_")
        assert len(p) == 7 + 16  # "PSEUDO_" + 16 hex chars

    def test_pseudonym_uppercase_hex(self):
        p = generate_pseudonym("test_value")
        hex_part = p.replace("PSEUDO_", "")
        assert hex_part == hex_part.upper()


class TestSanitizeExtractedData:
    """Testes de integração da sanitização completa."""

    def test_cpf_is_pseudonymized(self, sample_medical_text: str):
        sanitized, count = sanitize_extracted_data(sample_medical_text)
        assert "123.456.789-00" not in sanitized
        assert "PSEUDO_" in sanitized
        assert count > 0

    def test_email_is_redacted(self, sample_medical_text: str):
        sanitized, _ = sanitize_extracted_data(sample_medical_text)
        assert "joao.silva@email.com" not in sanitized
        assert "[EMAIL_REDACTED]" in sanitized

    def test_phone_is_redacted(self, sample_medical_text: str):
        sanitized, _ = sanitize_extracted_data(sample_medical_text)
        assert "(11) 98765-4321" not in sanitized
        assert "[TELEPHONE_REDACTED]" in sanitized

    def test_patient_name_is_pseudonymized(self, sample_medical_text: str):
        sanitized, _ = sanitize_extracted_data(sample_medical_text)
        assert "João da Silva" not in sanitized

    def test_clean_text_unchanged(self):
        clean = "Exame de sangue: hemoglobina dentro dos valores normais."
        sanitized, count = sanitize_extracted_data(clean)
        assert sanitized == clean
        assert count == 0

    def test_replacement_count_accuracy(self, sample_medical_text: str):
        _, count = sanitize_extracted_data(sample_medical_text)
        # Pelo menos: 1 CPF + 1 email + 1 telefone + nomes = mínimo 4
        assert count >= 4, f"Esperado >= 4 substituições, obteve {count}"

    @pytest.mark.parametrize(
        ("text", "name", "kept"),
        [
            (
                "Médico Solicitante: Dr. Carlos Ferreira",
                "Carlos",
                "Médico Solicitante:",
            ),
            ("**Paciente:** Maria Souza", "Maria", "**Paciente:** "),
            ("**Paciente**: Maria Souza", "Maria", "**Paciente**: "),
            ("Paciente: Ana Lima, 42 anos", "Ana", ", 42 anos"),
            ("Paciente: Ana Lima CPF: 123.456.789-00", "Ana", " CPF: PSEUDO_"),
            ("Paciente:\nAna Lima", "Ana", "Paciente:\n"),
        ],
    )
    def test_name_formats(self, text: str, name: str, kept: str):
        sanitized, _ = sanitize_extracted_data(text)
        assert name not in sanitized
        assert kept in sanitized

    def test_label_without_name_is_untouched(self):
        text = "Paciente:\nExames: hemograma"
        assert sanitize_extracted_data(text) == (text, 0)

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("CNS: 898 0012 3456 7890", r"CNS: PSEUDO_\w{16}"),
            ("Cartão SUS nº 898001234567890", r"Cartão SUS nº PSEUDO_\w{16}"),
            ("| 700 0000 0000 0005 |", r"\| PSEUDO_\w{16} \|"),
            ("**RG:** 2001002003004", r"\*\*RG:\*\* PSEUDO_\w{16}"),
            ("RG nº 1234567-X", r"RG nº PSEUDO_\w{16}"),
            (
                "Data de Nascimento: 01/02/1980",
                r"Data de Nascimento: \[BIRTHDATE_REDACTED\]",
            ),
            ("Nascida em 01/02/1980", r"Nascida em \[BIRTHDATE_REDACTED\]"),
            ("Endereço: Rua A, 10, Centro", r"Endereço: \[ADDRESS_REDACTED\]"),
            ("CEP 60160-230", r"CEP \[ADDRESS_REDACTED\]"),
            ("CEP: 60.160-230", r"CEP: \[ADDRESS_REDACTED\]"),
            ("| 60.160-230 |", r"\| \[ADDRESS_REDACTED\] \|"),
            ("Telefone: (85) 98888-7777", r"Telefone: \[TELEPHONE_REDACTED\]"),
            ("CEP: 60160230", r"CEP: \[ADDRESS_REDACTED\]"),
            ("RG: MG-12.345.678", r"RG: PSEUDO_\w{16}"),
            ("Registro Geral: 12.345.678-9", r"Registro Geral: PSEUDO_\w{16}"),
            ("Identidade: 12.345.678-9", r"Identidade: PSEUDO_\w{16}"),
            ("Data nasc.: 01 / 02 / 1980", r"Data nasc\.: \[BIRTHDATE_REDACTED\]"),
            ("Nasc 1980-02-01", r"Nasc \[BIRTHDATE_REDACTED\]"),
            (
                "Nascimento em 1º de janeiro de 1980",
                r"Nascimento em \[BIRTHDATE_REDACTED\]",
            ),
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
            "Plaquetas (15.000-400.000) e (15000-400.000)",
            "Leucócitos: 120 1300 1400 1500",
            "Plaquetas: 700 0000 0000 0006",
        ],
    )
    def test_clinical_data_is_kept(self, text):
        assert sanitize_extracted_data(text) == (text, 0)

    def test_unlabelled_names_and_addresses(self):
        text = "JOÃO DA SILVA mora na Rua A,\n10. João da Silva, Joãozinho."
        sanitized, _ = sanitize_extracted_data(text, ["João da Silva"], ["Rua A, 10"])
        pseudonym = generate_pseudonym("João da Silva")
        assert sanitized == (
            f"{pseudonym} mora na [ADDRESS_REDACTED]. {pseudonym}, Joãozinho."
        )

    def test_address_containing_name_and_cep_is_fully_redacted(self):
        text = "Endereço: Rua Ana Lima, 5, CEP 60160-230"
        result = sanitize_extracted_data(
            text, ["Ana Lima"], ["Rua Ana Lima, 5, CEP 60160-230"]
        )
        assert result == ("Endereço: [ADDRESS_REDACTED]", 1)

    @pytest.mark.parametrize("addresses", [[], ["Rua X, 10"]])
    @pytest.mark.parametrize(
        "results",
        [
            "  Glicose: 99 mg/dL  Data do exame: 12/03/2026",
            " Colesterol total: 200 mg/dL",
            " **HDL:** 45 mg/dL",
        ],
    )
    def test_results_on_the_address_line_are_kept(self, addresses, results):
        text = f"Endereço: Rua X, 10{results}"
        sanitized, _ = sanitize_extracted_data(text, addresses=addresses)
        assert sanitized == f"Endereço: [ADDRESS_REDACTED]{results}"

    def test_address_parts_with_labels_are_redacted(self):
        text = "Endereço: Rua X, nº: 10 Bairro: Centro Cidade: Sobral Hb: 13,5"
        sanitized, _ = sanitize_extracted_data(text)
        assert sanitized == "Endereço: [ADDRESS_REDACTED] Hb: 13,5"

    def test_model_ids_and_birth_dates_are_protected_in_tables(self):
        sanitized, count = sanitize_extracted_data(
            "| 12.345.678-9 | 01/02/1980 | 7.200 | 1980 |",
            id_numbers=["12.345.678-9", "7.200"],
            birth_dates=["01/02/1980", "1980"],
        )
        pseudonym = generate_pseudonym("12.345.678-9")
        assert sanitized == f"| {pseudonym} | [BIRTHDATE_REDACTED] | 7.200 | 1980 |"
        assert count == 2

    def test_title_is_not_pseudonymized_twice(self):
        sanitized, _ = sanitize_extracted_data(
            "Médico: Dr. Carlos Lima", ["Carlos Lima"]
        )
        assert sanitized == f"Médico: Dr. {generate_pseudonym('Carlos Lima')}"

    @pytest.mark.parametrize(
        "variant",
        ["JOAO DA SILVA", "**João** da Silva", "_João da Silva_", "João Silva"],
    )
    def test_name_variants_share_the_pseudonym(self, variant):
        sanitized, count = sanitize_extracted_data(variant, ["João da Silva"])
        assert sanitized.strip("*_") == generate_pseudonym("João da Silva")
        assert count == 1

    def test_abbreviated_middle_name_is_protected(self):
        sanitized, _ = sanitize_extracted_data(
            "Ana P. Lima e Ana Lima", ["Ana Paula Lima"]
        )
        pseudonym = generate_pseudonym("Ana Paula Lima")
        assert sanitized == f"{pseudonym} e {pseudonym}"

    @pytest.mark.parametrize("short", ["Marina Fonseca", "MARINA T. FONSECA"])
    def test_listed_short_name_shares_the_pseudonym(self, short):
        sanitized, _ = sanitize_extracted_data(
            f"Marina Teste Fonseca e {short}",
            [short, "Marina Teste Fonseca", "MARINA TESTE FONSECA"],
        )
        pseudonym = generate_pseudonym("Marina Teste Fonseca")
        assert sanitized == f"{pseudonym} e {pseudonym}"

    @pytest.mark.parametrize("listed", [["José Lima"], []])
    def test_short_name_of_two_people_keeps_its_own_pseudonym(self, listed):
        people = ["José Carlos Lima", "José Pedro Lima"]
        sanitized, _ = sanitize_extracted_data(
            "José Lima, José Carlos Lima, José Pedro Lima", people + listed
        )
        assert sanitized == ", ".join(map(generate_pseudonym, ["José Lima", *people]))

    def test_single_word_names_spare_clinical_words(self):
        sanitized, _ = sanitize_extracted_data(
            "Rosa: lesão rosa. ROSA tem doença de Parkinson. Dr. Parkinson.",
            ["Rosa", "Parkinson"],
        )
        rosa, parkinson = map(generate_pseudonym, ("Rosa", "Parkinson"))
        assert sanitized == (
            f"{rosa}: lesão rosa. {rosa} tem doença de Parkinson. Dr. {parkinson}."
        )

    def test_short_names_from_model_are_ignored(self):
        text = "Vitamina B e D"
        assert sanitize_extracted_data(text, ["B", ""]) == (text, 0)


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


def test_table_placeholders_are_not_personal_data():
    text = "| Paciente | RG | Obs |\n|---|---|---|\n| N/A | - | [ILEGÍVEL] |\n"
    text += "| [ILEGÍVEL] | [ILEGÍVEL] | N/A |"
    assert sanitize_extracted_data(text) == (text, 0)


def test_misread_document_is_protected():
    text = "23.456.789-1 e 99.999.999-9, coleta 05/03/2026"
    result = protect_misread(text, ["28.456.789-1", "01/02/1980"])
    assert "23.456" not in result
    assert "PSEUDO_" in result
    assert "99.999.999-9" in result
    assert "05/03/2026" in result


@pytest.mark.parametrize(
    ("text", "names", "kept"),
    [
        (
            "| Paciente | Ana Lima |\n|---|---|\n| RG | 1234567 |\n"
            "| Nascimento | 01/02/1980 |\n| Hemoglobina Glicada | 5,7 % |",
            ["Ana Lima"],
            ["Nascimento", "Hemoglobina Glicada", "5,7 %"],
        ),
        (
            "| Exame | Paciente | Controle |\n|---|---|---|\n"
            "| HIV | Não Reagente | Reagente |\n\nHIV Não Reagente",
            [],
            ["| HIV | Não Reagente | Reagente |", "\nHIV Não Reagente"],
        ),
        (
            "| Médico | CPF |\n|---|---|\n| Não Informado | - |\n\n"
            "Alergias: Não Informado",
            [],
            ["Alergias: Não Informado"],
        ),
    ],
    ids=["vertical", "resultado", "sem valor"],
)
def test_tables_keep_labels_and_results(text, names, kept):
    result, _ = sanitize_extracted_data(text, names)
    assert [part for part in kept if part not in result] == []
    assert "1980" not in result


def test_placeholder_row_does_not_end_the_table_protection():
    text = "| Paciente | RG |\n|---|---|\n| - | - |\n| Ana Lima | 1234567 |"
    result, _ = sanitize_extracted_data(text)
    assert "Ana" not in result
    assert "1234567" not in result


def test_title_in_a_table_cell_keeps_the_pseudonym():
    text = "| Médico | Paciente |\n|---|---|\n| Dr. Carlos Lima | Ana Sá |"
    result, _ = sanitize_extracted_data(text)
    assert generate_pseudonym("Carlos Lima") in result


def test_patient_with_a_metal_surname_is_protected_in_tables():
    text = "| Prata | 80 µg/dL |"
    assert "Prata" not in sanitize_extracted_data(text, ["Prata"])[0]


@pytest.mark.parametrize(
    "address",
    [
        "Av. Contorno, Quadra 5 G Lote 10, Goiânia",
        "Rua das Flores, 120 Bloco 2 U Centro",
        "Rua X, Contagem 100 MG",
    ],
)
def test_address_parts_are_not_taken_for_units(address):
    result, _ = sanitize_extracted_data(f"Endereço: {address}")
    assert result == "Endereço: [ADDRESS_REDACTED]"


def test_misread_protection_spares_visible_dates_and_odd_digits():
    text = "Coleta: 06/03/2026"
    assert protect_misread(text, ["05/03/2026"], visible=text) == text
    assert protect_misread("1234567 x", ["123456²"]) == "1234567 x"
