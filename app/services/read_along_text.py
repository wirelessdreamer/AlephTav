"""Text a read-along voice is given, and the romanization its word timings are aligned with.

Pure string work, no audio: each voice wants the verse in a different shape (consonants only,
pointed, pointed with a stress mark, polytonic or monotonic Greek), and the forced aligner
wants each word in a-z.
"""

from __future__ import annotations

import re
import unicodedata

# Reading tradition: the Tetragrammaton is voiced as Adonai (qere perpetuum).
ADONAI_POINTED = "אֲדֹנָי"
ADONAI_CONSONANTS = "אדני"
ADONAI_ROMAN = "adonai"

MAQAF, METEG, HATAMA = "־", "ֽ", "֫"
ACCENTS = re.compile(r"[֑-֯]")
HEB_MARKS = re.compile(r"[֑-ׇ]")  # cantillation, niqqud and the point marks
# Accents written on a word's first or last letter whatever its stress: they don't mark stress.
PRE_POST = set("֚֭֮֙֒֩֠")


def hebrew_consonants(word: str) -> str:
    """Letters only: what MMS `heb` reads (its vocabulary has no niqqud)."""
    return HEB_MARKS.sub("", word.replace(MAQAF, " ")).strip()


def hebrew_pointed(word: str) -> str:
    """Niqqud kept; cantillation, meteg, maqaf, paseq and verse marks removed."""
    w = word.replace(MAQAF, " ").replace(METEG, "")
    w = re.sub(r"[׀׃׆]", "", w)  # paseq, sof pasuq, nun hafukha
    return ACCENTS.sub("", w).strip()


def hebrew_with_stress(word: str) -> str:
    """Pointed word with Phonikud's stress mark (U+05AB) where the Masoretic accent puts it.

    The last stress-bearing accent marks the stressed syllable. A word with only pre- or
    postpositive accents, or none (before maqaf), gets no mark and Phonikud predicts it.
    """
    clusters = re.findall(r"[א-ת][֑-ׇ]*|[^א-ת]+", word)
    stressed = None
    for i, cluster in enumerate(clusters):
        if any(ACCENTS.match(ch) and ch not in PRE_POST for ch in cluster):
            stressed = i
    return "".join(
        hebrew_pointed(c) + HATAMA if i == stressed else hebrew_pointed(c)
        for i, c in enumerate(clusters)
    )


# The romanizations only feed the forced aligner (MMS_FA knows a-z), so a rough modern-Israeli
# reading of the pointed text is enough. The corpus `transliteration` is empty on many words.
HEB_CONS = {
    "א": "", "ב": "v", "ג": "g", "ד": "d", "ה": "h", "ו": "v", "ז": "z", "ח": "kh",
    "ט": "t", "י": "y", "כ": "kh", "ך": "kh", "ל": "l", "מ": "m", "ם": "m", "נ": "n",
    "ן": "n", "ס": "s", "ע": "", "פ": "f", "ף": "f", "צ": "ts", "ץ": "ts", "ק": "k",
    "ר": "r", "ש": "sh", "ת": "t",
}  # fmt: skip
HEB_HARD = {"ב": "b", "כ": "k", "ך": "k", "פ": "p"}  # with dagesh
HEB_VOWEL = {
    "ְ": "e", "ֱ": "e", "ֲ": "a", "ֳ": "o", "ִ": "i", "ֵ": "e",
    "ֶ": "e", "ַ": "a", "ָ": "a", "ֹ": "o", "ֺ": "o", "ֻ": "u",
}  # fmt: skip


def roman_hebrew(pointed: str) -> str:
    out: list[str] = []
    letters = re.findall(r"[א-ת][֑-ׇ]*", pointed)
    for i, cluster in enumerate(letters):
        base, marks = cluster[0], cluster[1:]
        if base == "ו" and "ּ" in marks and not any(m in HEB_VOWEL for m in marks):
            out.append("u")  # shuruq
            continue
        if base == "ו" and "ֹ" in marks:
            out.append("o")  # holam male
            continue
        if base == "ש" and "ׂ" in marks:
            out.append("s")  # sin dot
        elif base in HEB_HARD and "ּ" in marks:
            out.append(HEB_HARD[base])
        elif not (base in "יה" and i == len(letters) - 1 and not ACCENTS.sub("", marks)):
            out.append(HEB_CONS[base])
        out += [HEB_VOWEL[m] for m in marks if m in HEB_VOWEL and m != "ְ"]
    return "".join(out) or "a"


def _strip_marks(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))


GRK_ROMAN = {
    "θ": "th", "χ": "ch", "ψ": "ps", "ξ": "x", "φ": "f", "β": "v", "γ": "g", "δ": "d",
    "ζ": "z", "η": "i", "υ": "i", "ω": "o", "ς": "s", "σ": "s", "ρ": "r", "α": "a",
    "ε": "e", "ι": "i", "κ": "k", "λ": "l", "μ": "m", "ν": "n", "ο": "o", "π": "p",
    "τ": "t",
}  # fmt: skip
GRK_DIPHTHONGS = {"ου": "u", "αι": "e", "ει": "i", "οι": "i", "αυ": "av", "ευ": "ev"}


def roman_greek(word: str) -> str:
    s = _strip_marks(word).lower()
    for pair, sound in GRK_DIPHTHONGS.items():
        s = s.replace(pair, sound)
    return re.sub(r"[^a-z]", "", "".join(GRK_ROMAN.get(c, c) for c in s)) or "a"


def greek_speakable(word: str) -> str:
    """Letters and their marks only: drops punctuation and elision marks (μετ’ -> μετ)."""
    return re.sub(r"[^\wͰ-Ͽἀ-῿]", "", word)


def greek_monotonic(word: str) -> str:
    """Polytonic -> monotonic for a Modern Greek voice: one acute, no breathings."""
    d = unicodedata.normalize("NFD", greek_speakable(word))
    d = d.replace("̀", "́").replace("͂", "́")  # grave, circumflex -> acute
    d = re.sub(r"[̓̔ͅ]", "", d)  # breathings, iota subscript
    return unicodedata.normalize("NFC", d)


def speak_hebrew(voice: str, surface: str, divine_name: bool) -> str:
    """The text one Hebrew word is given to ``voice``."""
    if voice == "mms-heb":
        return ADONAI_CONSONANTS if divine_name else hebrew_consonants(surface)
    if voice == "phonikud-piper":
        return ADONAI_POINTED if divine_name else hebrew_with_stress(surface)
    return ADONAI_POINTED if divine_name else hebrew_pointed(surface)


def speak_greek(voice: str, surface: str) -> str:
    """The text one Greek word is given to ``voice``."""
    if voice == "chatterbox-el":
        return greek_monotonic(surface)
    return greek_speakable(surface)
