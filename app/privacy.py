import hashlib
import re
from collections.abc import Callable, Iterable

from app.config import Config

# Regex patterns for Brazilian PII
CPF_PATTERN = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")
PHONE_PATTERN = re.compile(r"\b\(?\d{2}\)?\s?\d{4,5}-?\d{4}\b")
CNS_PATTERN = re.compile(r"\b\d{3}[ .]?\d{4}[ .]?\d{4}[ .]?\d{4}\b")
RG_PATTERN = re.compile(
    r"\b(?:RG|registro\s+geral|identidade)\b[^\w\n]{0,6}(?:n[º°o.]*[^\w\n]{0,3})?"
    r"((?:[A-Z]{2}[-. ]?)?\d[\d.\-]{3,12}[\dX])\b",
    re.IGNORECASE,
)
# Only labelled dates: exam dates must remain
BIRTHDATE_PATTERN = re.compile(
    r"(?:nascimento(?:\s+em)?|nascid[oa]\s+em|\bnasc\.?|\bD\.?N\.?)[^\w\n]{0,6}"
    r"(\d{1,2} ?[/.\-] ?\d{1,2} ?[/.\-] ?\d{2,4}|\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}[º°]? de \w+ de \d{4})\b",
    re.IGNORECASE,
)
# Next "Label:" on the line, unless it is a part of the address
NEXT_LABEL = (
    r"(?<![ \t])[ \t]+[*_]*"
    r"(?!(?:bairro|cidade|munic[ií]pio|estado|uf|cep|complemento|n[úu]mero|n[º°o.]*)"
    r"[*_ \t]*:)"
    r"(?:(?-i:[A-ZÀ-Þ][\w/.\-]*(?: [a-zà-ÿ]+){0,3})|[^\W\d][\w/.\-]*)[*_ \t]*:"
)
ADDRESS_PATTERN = re.compile(
    r"\bendere[çc]o\b[*_ \t]*:[*_ \t]*(?=[^\s*_])(?!\[ADDRESS_REDACTED\])"
    rf"((?:(?!{NEXT_LABEL})[^\n|])+)",
    re.IGNORECASE,
)
LABELLED_CEP_PATTERN = re.compile(
    r"\bCEP\b[^\w\n]{0,6}(\d{2}\.?\d{3}-?\d{3})\b", re.IGNORECASE
)
CEP_PATTERN = re.compile(r"\b\d{5}-\d{3}\b")

# Standard name indicator in medical summaries
# e.g., "Nome do Paciente: João da Silva", "Paciente: Maria Souza"
PATIENT_NAME_PATTERN = re.compile(
    r"(?:nome\s+d[oa]\s+paciente|paciente|m[eé]dic[oa](?:\(a\))?"
    r"(?:\s+(?:solicitante|requisitante|respons[aá]vel|assistente))?|dr\.|dra\.)"
    r"[*_\s]*:[*_\s]*"
    # Name: words up to the first other character, never swallowing the next "Label:"
    r"([A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ.'\-]*(?:[ \t]+[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ.'\-]*)*)"
    r"(?![\w.'\-]|[*_ \t]*:)",
    re.IGNORECASE,
)


def generate_pseudonym(value: str) -> str:
    """
    LGPD compliant Pseudonymization.
    Generates a deterministic hash from PII using a secret Salt.
    """
    clean_value = "".join(c for c in value if c.isalnum()).lower().strip()
    salted = f"{clean_value}:{Config.ANONYMIZATION_SALT}"
    hashed = hashlib.sha256(salted.encode("utf-8")).hexdigest()
    # Return first 16 chars as a readable/usable pseudonym token
    return f"PSEUDO_{hashed[:16].upper()}"


def _replace(
    pattern: re.Pattern[str], replacement: Callable[[str], str], text: str
) -> tuple[str, int]:
    """Replaces the pattern's group 1, or the whole match if it has no group."""

    def swap(match: re.Match[str]) -> str:
        start, end = (i - match.start() for i in match.span(pattern.groups))
        found = match.group()
        return found[:start] + replacement(found[start:end]) + found[end:]

    return pattern.subn(swap, text)


def _phrase_patterns(
    phrases: Iterable[str], min_length: int = 3
) -> list[re.Pattern[str]]:
    """Whole-phrase patterns, longest first, tolerant to case and line breaks."""
    words = {tuple(p.split()) for p in phrases if len(p.strip()) >= min_length}
    return [
        re.compile(
            r"(?<!\w)" + r"\s+".join(map(re.escape, w)) + r"(?!\w)", re.IGNORECASE
        )
        for w in sorted(words, key=lambda w: (-len(" ".join(w)), w))
    ]


def sanitize_extracted_data(
    raw_text: str,
    names: Iterable[str] = (),
    addresses: Iterable[str] = (),
    id_numbers: Iterable[str] = (),
    birth_dates: Iterable[str] = (),
) -> tuple[str, int]:
    """
    Applies data minimization and protection:
    1. Detects CNS, RG and CPF numbers and pseudonymizes them.
    2. Detects birth dates, addresses, emails and phones and redacts them.
    3. Detects names and pseudonymizes them.

    The personal data given by the caller is protected wherever it appears.

    Returns the sanitized text and the count of privacy replacements made.
    """
    sanitized_text = raw_text
    replacements_count = 0

    # Six characters or more: a year or a lab result must never be taken for an ID
    ids = _phrase_patterns(id_numbers, min_length=6)
    dates = _phrase_patterns(birth_dates, min_length=6)

    # Addresses first: they may contain a name or a CEP
    for pattern, replacement in (
        *((p, lambda _: "[ADDRESS_REDACTED]") for p in _phrase_patterns(addresses)),
        *((p, generate_pseudonym) for p in _phrase_patterns(names)),
        *((p, generate_pseudonym) for p in ids),
        *((p, lambda _: "[BIRTHDATE_REDACTED]") for p in dates),
        (CNS_PATTERN, generate_pseudonym),
        (RG_PATTERN, generate_pseudonym),
        (BIRTHDATE_PATTERN, lambda _: "[BIRTHDATE_REDACTED]"),
        (ADDRESS_PATTERN, lambda _: "[ADDRESS_REDACTED]"),
        (LABELLED_CEP_PATTERN, lambda _: "[ADDRESS_REDACTED]"),
        (CEP_PATTERN, lambda _: "[ADDRESS_REDACTED]"),
    ):
        sanitized_text, count = _replace(pattern, replacement, sanitized_text)
        replacements_count += count

    # 1. Pseudonymize CPFs
    cpfs = CPF_PATTERN.findall(sanitized_text)
    for cpf in set(cpfs):
        pseudo = generate_pseudonym(cpf)
        sanitized_text = sanitized_text.replace(cpf, pseudo)
        replacements_count += 1

    # 2. Redact Emails and Phones
    emails = EMAIL_PATTERN.findall(sanitized_text)
    for email in set(emails):
        sanitized_text = sanitized_text.replace(email, "[EMAIL_REDACTED]")
        replacements_count += 1

    phones = PHONE_PATTERN.findall(sanitized_text)
    for phone in set(phones):
        sanitized_text = sanitized_text.replace(phone, "[TELEPHONE_REDACTED]")
        replacements_count += 1

    # 3. Detect and Pseudonymize Names (by identifying patterns like "Paciente: Name")
    # We find names, but keep the structural label like "Paciente: "
    matches = list(PATIENT_NAME_PATTERN.finditer(sanitized_text))
    # Process from end to start to not mess up indices
    for match in reversed(matches):
        name_str = match.group(1)

        # Avoid matching short text or a title whose name is already protected
        if len(name_str) > 2 and name_str.lower() not in ("dr.", "dra", "dra."):
            pseudo_name = generate_pseudonym(name_str)

            # Replace only the name, keeping its label
            start, end = match.span(1)
            sanitized_text = sanitized_text[:start] + pseudo_name + sanitized_text[end:]
            replacements_count += 1

    return sanitized_text, replacements_count
