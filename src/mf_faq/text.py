"""Puts a question into one plain form, so small spelling tricks cannot avoid the checks."""

import re
import unicodedata

# Cyrillic and Greek letters that look the same as Latin ones.
_LOOKALIKES = str.maketrans("аеорсухіјѕһԁвкмнтαοριυνκτ", "aeopcyxijshdbkmhtaopiuvkt")
_ACCENTS = re.compile(r"[\u0300-\u036f]")
_WORD_CHARACTERS = r"\w\u0900-\u097f"  # \w alone would drop Hindi vowel signs


def normalise(question: str) -> str:
    text = _ACCENTS.sub("", unicodedata.normalize("NFKD", question))
    text = unicodedata.normalize("NFKC", text).casefold().translate(_LOOKALIKES)
    characters = []
    for character in text:
        category = unicodedata.category(character)
        if category == "Nd":
            character = str(unicodedata.decimal(character))
        elif category == "Pd":
            character = "-"
        elif category == "Cf":  # invisible
            continue
        characters.append(character)
    return " ".join("".join(characters).split())


def to_words(normalised: str) -> str:
    """Reduce normalised text to words, numbers and question marks, single-spaced."""
    text = re.sub(r"['’‘`]", "", normalised).replace("&", " and ").replace("?", " ? ")
    return " ".join(re.sub(rf"[^{_WORD_CHARACTERS}?]|_", " ", text).split())
