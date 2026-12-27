import re
import unicodedata
from collections import Counter

NUMBER_PATTERN = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*")
# A sign counts only where it changes the result: blood type "A-" or T-score "-2,5"
TOKEN_PATTERN = re.compile(
    r"pseudo_\w+|\d+(?:[.,]\d+)*|[^\W\d_]+|[%<>≤≥+]"
    r"|(?<=[^\W\d_])-(?!\w)|(?<![^\s|(])-(?=\d)"
)
# Inside a word, even when it is split at the end of a line
HYPHEN_PATTERN = re.compile(r"(?<=[^\W\d_]{2})-(?:[ \t]*\n[ \t]*)?(?=[^\W\d_])")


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


def _stream(text: str) -> str:
    """The words, units and numbers in order, between spaces, without line breaks."""
    normalized = unicodedata.normalize("NFKC", text).replace("−", "-").casefold()
    joined = HYPHEN_PATTERN.sub("", normalized)
    return f" {' '.join(map(_canonical, TOKEN_PATTERN.findall(joined)))} "


def find_unconfirmed_lines(text: str, reference: str) -> list[str]:
    """
    Lists the lines whose words, units and numbers the reference lacks in sequence.
    Line breaks are ignored, as a paragraph may be wrapped in only one of the texts.
    """
    stream = _stream(reference)
    lines = dict.fromkeys(line.strip() for line in text.splitlines())
    return [
        line for line in lines if _stream(line).strip() and _stream(line) not in stream
    ]


def has_omission(source: str, transcription: str) -> bool:
    """Checks each column apart, as the transcription may read one after the other."""
    return bool(find_unconfirmed_lines(source.replace("|", "\n"), transcription))
