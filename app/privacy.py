import hashlib
import re
from collections.abc import Callable, Iterable

from app.config import Config

# Regex patterns for Brazilian PII
CPF_PATTERN = re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b")
EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")
PHONE_PATTERN = re.compile(r"(?:\(|\b)\d{2}\)?\s?\d{4,5}-?\d{4}\b")
CNS_PATTERN = re.compile(r"\b\d{3}[ .]?\d{4}[ .]?\d{4}[ .]?\d{4}\b")
LABELLED_CNS_PATTERN = re.compile(
    r"\b(?:CNS|cart[ãa]o\s+(?:do\s+)?SUS|cart[ãa]o\s+nacional\s+de\s+sa[úu]de)\b"
    r"[^\w\n]{0,6}(?:n[º°o.]*[^\w\n]{0,3})?(\d{3}[ .]?\d{4}[ .]?\d{4}[ .]?\d{4})\b",
    re.IGNORECASE,
)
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
RG_FORMAT_PATTERN = re.compile(r"(?<![\d.,])\b\d{1,2}\.\d{3}\.\d{3}-[\dXx]\b(?![.,]\d)")
VALUE = r"[ \t:*_]+\d+(?:[.,]\d+)*[ \t]*"
# Case matters, and a bare "G" or "U" is left out: "Quadra 5 G" is an address
UNIT = (
    r"(?-i:(?:[mµμnpf]?g|mcg|[mµμn]?UI?)/\w+|m?mol(?:/\w+)?|mEq(?:/\w+)?"
    r"|mg|mcg|[µμnp]g|fL)(?![\w/])|%|mm/h|mm³"
)
# Next "Label:" on the line, unless it is a part of the address
NEXT_LABEL = (
    r"(?<![ \t])[ \t]+[*_]*"
    r"(?!(?:bairro|cidade|munic[ií]pio|estado|uf|cep|complemento|n[úu]mero|n[º°o.]*)"
    r"[*_ \t]*:)"
    r"(?:(?-i:[A-ZÀ-Þ][\w/.\-]*(?: [a-zà-ÿ]+){0,3})|[^\W\d][\w/.\-]*)[*_ \t]*:"
)
NEXT_RESULT = rf"[ \t]+(?-i:[A-ZÀ-Þ][\w/.\-]*(?: [a-zà-ÿ]+){{0,3}}){VALUE}(?:{UNIT})"
ADDRESS_PATTERN = re.compile(
    r"\bendere[çc]o\b[*_ \t]*:[*_ \t]*(?=[^\s*_])(?!\[ADDRESS_REDACTED\])"
    rf"((?:(?!{NEXT_LABEL}|{NEXT_RESULT})[^\n|])+)",
    re.IGNORECASE,
)
LABELLED_CEP_PATTERN = re.compile(
    r"\bCEP\b[^\w\n]{0,6}(\d{2}\.?\d{3}-?\d{3})\b", re.IGNORECASE
)
CEP_PATTERN = re.compile(  # never part of a range such as 15.000-400.000
    r"(?<![\d.,])\b\d{2}\.?\d{3}-\d{3}\b(?![.,]\d)"
)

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


def _is_cns(number: str) -> bool:
    """Checks the CNS digits, so that adjacent lab results are not taken for one."""
    digits = re.sub(r"\D", "", number)
    weighted_sum = sum(int(d) * (15 - i) for i, d in enumerate(digits))
    valid_start = digits[0] in "789" or (
        digits[0] in "12" and digits[11:14] in ("000", "001")
    )
    return valid_start and weighted_sum % 11 == 0


def _replace(
    pattern: re.Pattern[str], replacement: Callable[[str], str], text: str
) -> tuple[str, int]:
    """
    Replaces the pattern's group 1, or the whole match if it has no group.
    Returns the text and the count of values that changed.
    """
    count = 0

    def swap(match: re.Match[str]) -> str:
        nonlocal count
        start, end = (i - match.start() for i in match.span(pattern.groups))
        found = match.group()
        new_value = replacement(found[start:end])
        count += new_value != found[start:end]
        return found[:start] + new_value + found[end:]

    return pattern.sub(swap, text), count


ACCENT_GROUPS = ("aáàâãä", "eéèêë", "iíìîï", "oóòôõö", "uúùûü", "cç", "nñ")
WORD_GAP = r"[\s*_]+"  # Markdown emphasis may split a name


def _any_accent(word: str) -> str:
    """Regex for the word with or without accents, keeping each letter's case."""
    regex = ""
    for char in word:
        group = next((g for g in ACCENT_GROUPS if char.lower() in g), "")
        group = group if char.islower() else group.upper()
        regex += f"[{group}]" if group else re.escape(char)
    return regex


def _whole(regex: str, flags: int = re.IGNORECASE) -> re.Pattern[str]:
    # "_" counts as a boundary because it is also Markdown emphasis
    return re.compile(rf"(?<![^\W_])(?:{regex})(?![^\W_])", flags)


def _split_phrases(phrases: Iterable[str], min_length: int = 3) -> list[list[str]]:
    """Words of each distinct phrase, longest first, preferring accented spellings."""
    distinct = {tuple(p.split()) for p in phrases if len(p.strip()) >= min_length}
    return [
        list(words)
        for words in sorted(
            distinct,
            key=lambda w: (-len(" ".join(w)), " ".join(w).isascii(), w),
        )
    ]


def _phrase_pattern(words: list[str]) -> re.Pattern[str]:
    if len(words) > 1:
        return _whole(WORD_GAP.join(map(_any_accent, words)))
    # A single word may also be a common one: "Rosa" is a name, "rosa" is a color
    word = words[0]
    forms = "|".join(map(_any_accent, sorted({word, word.upper(), word.title()})))
    eponym = "".join(
        f"(?<!(?i:{prefix} de ))"
        for prefix in ("doença", "doenca", "síndrome", "sindrome", "mal")
    )
    return _whole(f"{eponym}(?:{forms})", re.NOFLAG)


def _phrase_patterns(
    phrases: Iterable[str], min_length: int = 3
) -> list[re.Pattern[str]]:
    return [_phrase_pattern(words) for words in _split_phrases(phrases, min_length)]


def _short_form_pattern(words: list[str]) -> re.Pattern[str]:
    """Matches the name with its middle names complete, abbreviated or omitted."""
    first, *middle, last = map(_any_accent, words)
    optional = "".join(
        rf"(?:(?:{regex}|{_any_accent(word[0])}\.?){WORD_GAP})?"
        for regex, word in zip(middle, words[1:-1], strict=True)
    )
    return _whole(f"{first}{WORD_GAP}{optional}{last}")


METALS = ("ferro", "cobre", "chumbo", "zinco", "prata")


def _name_pattern(words: list[str]) -> re.Pattern[str]:
    """A surname such as Ferro is a metal in "Ferro 80 µg/dL", outside tables."""
    pattern = _phrase_pattern(words)
    if len(words) > 1 or words[0].lower() not in METALS:
        return pattern
    result = rf"{VALUE}(?:[µμ]g|mcg)/dL"
    return re.compile(rf"{pattern.pattern}(?!{result})", pattern.flags)


def _name_rules(
    names: Iterable[str],
) -> list[tuple[re.Pattern[str], Callable[[str], str]]]:
    """Variants of a name share its pseudonym, unless they fit more than one person."""
    listed = _split_phrases(names)
    people: list[tuple[re.Pattern[str], str]] = []
    for words in listed:  # longest first, so short forms find their full name
        name = " ".join(words)
        if len(words) > 2 and not any(p.fullmatch(name) for p, _ in people):
            people.append((_short_form_pattern(words), name))

    def pseudonym(found: str) -> str:
        owners = [name for pattern, name in people if pattern.fullmatch(found)]
        return generate_pseudonym(owners[0] if len(owners) == 1 else found)

    def listed_as(name: str) -> Callable[[str], str]:
        return lambda _: pseudonym(name)

    # Without a single owner, the listed spelling defines the pseudonym
    full = [(_name_pattern(words), listed_as(" ".join(words))) for words in listed]
    return full + [(pattern, pseudonym) for pattern, _ in people]


# Parameter of sanitize_extracted_data that receives the cells under each header.
# "Nome" alone is left out: it is usually the name of the exam.
TABLE_HEADERS = {
    "paciente": 0,
    "nome do paciente": 0,
    "médico": 0,
    "médico solicitante": 0,
    "endereço": 1,
    "rg": 2,
    "cpf": 2,
    "cns": 2,
    "cartão sus": 2,
    "nascimento": 3,
    "data de nascimento": 3,
    "dn": 3,
}
TABLE_RULE = re.compile(r"[\s|:]*-[\s|:\-]*")
TITLE = re.compile(r"(?:dra?|sra?)\.? ", re.IGNORECASE)
# Two or more capitalized words: a single one may be a label or a result
FULL_NAME = re.compile(
    r"[A-ZÀ-Þ][\w.'\-]*(?: (?:d[aeo]s?|e|[A-ZÀ-Þ][\w.'\-]*))* [A-ZÀ-Þ][\w.'\-]*"
)
NOT_A_NAME = _whole("não|sem|nenhum|reagente|positivo|negativo|normal|ausente|presente")


def _cells(line: str) -> list[str]:
    row = line.strip().removeprefix("|").removesuffix("|")
    return [cell.strip(" \t*_") for cell in row.split("|")]


def _column_kinds(header: list[str]) -> list[int | None]:
    """Personal data of each column, none if the header is itself a row of data."""
    kinds = [TABLE_HEADERS.get(cell.lower()) for cell in header]
    known = [kind is not None for kind in kinds]
    label_and_value = known == [True, False] * (len(known) // 2)
    if label_and_value or any(re.search(r"\d{5}", cell) for cell in header):
        return []
    # "Paciente" alone may head the column of results, opposed to the control
    return [None if kind == 0 and sum(known) < 2 else kind for kind in kinds]


def _is_personal(kind: int, cell: str) -> bool:
    if "[" in cell:  # [ILEGÍVEL]
        return False
    if kind == 0:
        return bool(FULL_NAME.fullmatch(cell)) and not NOT_A_NAME.search(cell)
    return bool(re.search(r"\d", cell)) or (kind == 1 and len(cell) > 15)


def _table_personal_data(
    text: str,
) -> tuple[list[str], list[str], list[str], list[str]]:
    """Names, addresses, IDs and birth dates of the Markdown table columns."""
    found: tuple[list[str], list[str], list[str], list[str]] = ([], [], [], [])
    kinds: list[int | None] | None = None  # outside a table
    previous = ""
    for line in text.splitlines():
        if "|" not in line:
            kinds = None
        elif kinds is None and TABLE_RULE.fullmatch(line):
            kinds = _column_kinds(_cells(previous))
        else:
            for kind, cell in zip(kinds or [], _cells(line), strict=False):
                cell = TITLE.sub("", cell, count=1) if kind == 0 else cell
                if kind is not None and _is_personal(kind, cell):
                    found[kind].append(cell)
        previous = line
    return found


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
    table = _table_personal_data(raw_text)
    names, addresses, id_numbers, birth_dates = (
        [*given, *cells]
        for given, cells in zip(
            (names, addresses, id_numbers, birth_dates), table, strict=True
        )
    )
    sanitized_text = raw_text
    replacements_count = 0

    # Six characters or more: a year or a lab result must never be taken for an ID
    ids = _phrase_patterns(id_numbers, min_length=6)
    dates = _phrase_patterns(birth_dates, min_length=6)

    # Addresses first: they may contain a name or a CEP
    for pattern, replacement in (
        *((p, lambda _: "[ADDRESS_REDACTED]") for p in _phrase_patterns(addresses)),
        *_name_rules(names),
        *((p, generate_pseudonym) for p in ids),
        *((p, lambda _: "[BIRTHDATE_REDACTED]") for p in dates),
        (LABELLED_CNS_PATTERN, generate_pseudonym),
        (CNS_PATTERN, lambda n: generate_pseudonym(n) if _is_cns(n) else n),
        (RG_PATTERN, generate_pseudonym),
        (RG_FORMAT_PATTERN, generate_pseudonym),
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


def protect_misread(text: str, values: Iterable[str], visible: str = "") -> str:
    """
    Pseudonymizes numbers one or two digits away from a personal one.
    Only for texts under comparison: an exam date may resemble a birth date.
    What the visible text already shows is kept, or it would seem to differ.
    """
    for value in values:
        digits = "".join(filter(str.isdecimal, value))
        if len(digits) < 6:
            continue
        shape = "".join(r"\d" if c.isdecimal() else re.escape(c) for c in value.strip())

        def protect(match: re.Match[str], digits: str = digits) -> str:
            found = "".join(filter(str.isdecimal, match.group()))
            errors = sum(a != b for a, b in zip(found, digits, strict=True))
            misread = errors in (1, 2) and match.group() not in visible
            return generate_pseudonym(found) if misread else match.group()

        text = re.sub(rf"(?<!\d){shape}(?!\d)", protect, text)
    return text
