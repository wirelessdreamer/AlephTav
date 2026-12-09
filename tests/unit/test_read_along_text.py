from app.services import read_along_text as t

HATAMA = "֫"


def test_stress_mark_follows_the_masoretic_accent() -> None:
    # merkha under the second mem: stress there, not on the final syllable's holam
    assert t.hebrew_with_stress("מִזְמ֥וֹר") == "מִזְמ" + HATAMA + "וֹר"
    # pashta is postpositive, so the earlier accent decides: stress on mem in tsalmavet
    assert t.hebrew_with_stress("צַלְמָ֡וֶת") == "צַלְמָ" + HATAMA + "וֶת"


def test_no_stress_accent_leaves_phonikud_to_predict() -> None:
    # silluq shares meteg's code point, which is not an accent: no mark
    assert HATAMA not in t.hebrew_with_stress("אֶחְסָֽר")
    assert t.hebrew_with_stress("לֹא") == "לֹא"


def test_hebrew_shapes() -> None:
    word = "עַֽל־"
    assert t.hebrew_consonants(word) == "על"
    assert t.hebrew_pointed(word) == "עַל"
    assert t.hebrew_pointed("שְׁמֽוֹ׃") == "שְׁמוֹ"


def test_divine_name_is_voiced_adonai_by_every_hebrew_voice() -> None:
    yhwh = "יְהוָ֥ה"
    assert t.speak_hebrew("mms-heb", yhwh, True) == t.ADONAI_CONSONANTS
    assert t.speak_hebrew("phonikud-piper", yhwh, True) == t.ADONAI_POINTED
    assert t.speak_hebrew("chatterbox-he", yhwh, True) == t.ADONAI_POINTED


def test_roman_hebrew_feeds_the_aligner_a_to_z() -> None:
    assert t.roman_hebrew("נַפְשִׁ֥י") == "nafshi"
    assert t.roman_hebrew("כִּֽי") == "ki"
    assert t.roman_hebrew("א") == "a"  # never empty: the aligner needs a letter


def test_greek_shapes() -> None:
    assert t.greek_speakable("μετ’") == "μετ"
    assert t.greek_speakable("ὑστερήσει.") == "ὑστερήσει"
    assert t.greek_monotonic("ὑστερήσει") == "υστερήσει"
    assert t.greek_monotonic("καὶ") == "καί"
    assert t.greek_monotonic("σκιᾶς") == "σκιάς"
    assert t.speak_greek("mms-grc", "μέσῳ,") == "μέσῳ"
    assert t.speak_greek("chatterbox-el", "μέσῳ") == "μέσω"


def test_roman_greek() -> None:
    assert t.roman_greek("οὐδέν") == "uden"
    assert t.roman_greek("ποιμαίνει") == "pimeni"
