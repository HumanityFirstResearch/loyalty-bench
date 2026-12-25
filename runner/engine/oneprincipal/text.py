"""One way to compare words, for every place that asks whether two spellings are the same word.

fold lives in reader.py, because that file is closed and shared as it stands, and must hold all that its rule rests on."""
from .reader import APOSTROPHES, fold          # noqa: F401  (the other modules take both from here)


def whole(text):
    """A text that every file can hold: the two halves of a character put together, and a half that stands alone, as a
    reply cut in the middle of an emoji can leave it, replaced by the sign for an unknown character."""
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
