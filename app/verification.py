import re
import unicodedata
from collections import Counter

NUMBER_PATTERN = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*")
# A sign counts only where it changes the result, as in blood type "A-"
TOKEN_PATTERN = re.compile(
    r"pseudo_\w+|\d+(?:[.,]\d+)*|[^\W\d_]+|[%<>≤≥+]|(?<=[^\W\d_])-(?!\w)"
)


def _canonical(number: str) -> str:
    """Reads 10.1 as 10,1, but keeps 1.500 and 1,500 apart."""
    decimal = re.fullmatch(r"\d+[.,](?:\d{1,2}|\d{4,})", number)
    return number.replace(".", ",") if decimal else number


def find_missing_numbers(source: str, transcription: str) -> list[str] | None:
    """
    Lists the numbers of the PDF text layer that the transcription lacks.
    Returns None for scanned documents, which have no text layer to compare.
    """
    if not source.strip():
        return None
    transcribed = set(map(_canonical, NUMBER_PATTERN.findall(transcription)))
    found = dict.fromkeys(NUMBER_PATTERN.findall(source))
    return [number for number in found if _canonical(number) not in transcribed]


def find_divergent_numbers(first: str, second: str) -> list[str]:
    """Lists the numbers that two readings of a document do not share."""

    def surplus(text: str, other: str) -> list[str]:
        available = Counter(map(_canonical, NUMBER_PATTERN.findall(other)))
        extra = []
        for number in NUMBER_PATTERN.findall(text):
            available[_canonical(number)] -= 1
            if available[_canonical(number)] < 0:
                extra.append(number)
        return extra

    return list(dict.fromkeys(surplus(first, second) + surplus(second, first)))


def _tokens(line: str) -> Counter[str]:
    normalized = unicodedata.normalize("NFKC", line).casefold()
    return Counter(map(_canonical, TOKEN_PATTERN.findall(normalized)))


def find_unconfirmed_lines(text: str, reference: str) -> list[str]:
    """
    Lists the lines whose words, units and numbers no reference line has together.
    A paragraph may span several whole reference lines.
    """
    references = [tokens for tokens in map(_tokens, reference.splitlines()) if tokens]
    unconfirmed = []
    for line in text.splitlines():
        tokens = _tokens(line)
        if any(tokens <= other for other in references):
            continue
        rest = tokens
        for other in references:
            if other <= rest:
                rest = rest - other
        if rest:
            unconfirmed.append(line.strip())
    return unconfirmed
