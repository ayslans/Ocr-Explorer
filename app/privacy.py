import hashlib
import re

from app.config import Config
from app.monitor import ISOMetricsTracker

# Regex patterns for Brazilian PII
CPF_PATTERN = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")
PHONE_PATTERN = re.compile(r"\b\(?\d{2}\)?\s?\d{4,5}-?\d{4}\b")

# Standard name indicator in medical summaries
# e.g., "Nome do Paciente: João da Silva", "Paciente: Maria Souza"
PATIENT_NAME_PATTERN = re.compile(
    r"(?i)(?:nome\s+do\s+paciente|paciente|medico|médico|dr\.|dra\.)\s*:\s*([A-Za-zÀ-ÖØ-öø-ÿ\s\.\-]+?)(?=\r|\n|$)",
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


def sanitize_extracted_data(raw_text: str) -> tuple[str, int]:
    """
    Applies data minimization and protection:
    1. Detects CPFs and pseudonymizes them.
    2. Detects Emails/Phones and redacts them.
    3. Detects Names and pseudonymizes them.

    Returns the sanitized text and the count of privacy replacements made.
    """
    sanitized_text = raw_text
    replacements_count = 0

    # 1. Pseudonymize CPFs
    cpfs = CPF_PATTERN.findall(sanitized_text)
    for cpf in set(cpfs):
        pseudo = generate_pseudonym(cpf)
        sanitized_text = sanitized_text.replace(cpf, pseudo)
        replacements_count += 1
        ISOMetricsTracker.record_leak_prevention()

    # 2. Redact Emails and Phones
    emails = EMAIL_PATTERN.findall(sanitized_text)
    for email in set(emails):
        sanitized_text = sanitized_text.replace(email, "[EMAIL_REDACTED]")
        replacements_count += 1
        ISOMetricsTracker.record_leak_prevention()

    phones = PHONE_PATTERN.findall(sanitized_text)
    for phone in set(phones):
        sanitized_text = sanitized_text.replace(phone, "[TELEPHONE_REDACTED]")
        replacements_count += 1
        ISOMetricsTracker.record_leak_prevention()

    # 3. Detect and Pseudonymize Names (by identifying patterns like "Paciente: Name")
    # We find names, but keep the structural label like "Paciente: "
    matches = list(PATIENT_NAME_PATTERN.finditer(sanitized_text))
    # Process from end to start to not mess up indices
    for match in reversed(matches):
        full_match_str = match.group(0)
        name_str = match.group(1).strip()

        # Avoid matching generic dictionary words or short text
        if len(name_str) > 2 and "\n" not in name_str:
            pseudo_name = generate_pseudonym(name_str)
            # Reconstruct the string with the pseudonymized name
            prefix = full_match_str.split(":")[0]
            new_match_str = f"{prefix}: {pseudo_name}"

            # Replace only the specific occurrence
            start, end = match.span()
            sanitized_text = (
                sanitized_text[:start] + new_match_str + sanitized_text[end:]
            )
            replacements_count += 1
            ISOMetricsTracker.record_leak_prevention()

    return sanitized_text, replacements_count
