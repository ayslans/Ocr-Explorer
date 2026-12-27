import re
from collections import Counter

NUMBER_PATTERN = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*")


def find_missing_numbers(source: str, transcription: str) -> list[str] | None:
    """
    Lists the numbers of the PDF text layer that the transcription lacks.
    Returns None for scanned documents, which have no text layer to compare.
    """
    if not source.strip():
        return None
    transcribed = set(NUMBER_PATTERN.findall(transcription))
    found = dict.fromkeys(NUMBER_PATTERN.findall(source))
    return [number for number in found if number not in transcribed]


def find_divergent_numbers(first: str, second: str) -> list[str]:
    """Lists the numbers that two readings of a document do not share."""
    counts = Counter(NUMBER_PATTERN.findall(first))
    other_counts = Counter(NUMBER_PATTERN.findall(second))
    return list((counts - other_counts) + (other_counts - counts))
