"""Copyright flags on a song setting, and rewording a line only with a reason."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from app.core.errors import NotFoundError, ValidationError
from app.services import arrangement_service as arrangements
from app.services import lyric_flag_service as flags
from app.services import registry_service

PSALM_ID = "ps001"
UNIT_ID = "ps001.v001.a"
SCHEMA = Path(__file__).resolve().parents[2] / "schemas" / "psalm_meta.schema.json"

KJV_PS1 = {
    (1, 1): (
        "Blessed is the man that walketh not in the counsel of the ungodly, nor standeth "
        "in the way of sinners, nor sitteth in the seat of the scornful."
    ),
}
KJV_PS73 = {
    (73, 25): (
        "Whom have I in heaven but thee? and there is none upon earth that I desire beside thee."
    ),
    (73, 26): (
        "My flesh and my heart faileth: but God is the strength of my heart, and my portion "
        "for ever."
    ),
}


@pytest.fixture(autouse=True)
def _restore_psalm():
    meta = registry_service.load_psalm_meta(PSALM_ID)
    unit = registry_service.load_unit(UNIT_ID)
    yield
    registry_service.save_psalm_meta(PSALM_ID, meta)
    registry_service.save_unit(unit)


def _witness(monkeypatch: pytest.MonkeyPatch, kjv: dict[tuple[int, int], str]) -> None:
    """Only the KJV has text, and only what the test gives it."""
    monkeypatch.setattr(
        registry_service,
        "_load_public_domain_witness_map",
        lambda source_id: kjv if source_id == "kjv" else {},
    )


@pytest.fixture(autouse=True)
def _kjv_psalm_1(monkeypatch: pytest.MonkeyPatch) -> None:
    _witness(monkeypatch, KJV_PS1)


def _assert_meta_valid() -> None:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    meta = registry_service.load_psalm_meta(PSALM_ID)
    errors = [error.message for error in Draft202012Validator(schema).iter_errors(meta)]
    assert errors == []


def _audits() -> list[dict[str, Any]]:
    return registry_service.load_unit(UNIT_ID).get("audit_records", [])


def _setting() -> dict[str, Any]:
    """Three written lines: a verse, a chorus sung twice, and an added outro."""
    tokens = [t["token_id"] for t in registry_service.load_unit(UNIT_ID)["tokens"]]
    sections = [
        {
            "key": "V1",
            "kind": "verse",
            "label": "Verse 1",
            "lines": [{"text": "Blessed is the man that walks not", "token_ids": tokens[:1]}],
        },
        {
            "key": "C",
            "kind": "chorus",
            "label": "Chorus",
            "lines": [
                {
                    "text": "who won't walk that way",
                    "token_ids": tokens[:1],
                    "liberty": "compressed",
                    "rationale": "Two words folded into one image.",
                }
            ],
        },
        {"key": "C2", "kind": "chorus", "label": "Chorus", "repeat_of": "C", "lines": []},
        {"key": "O", "kind": "outro", "label": "Outro", "lines": [{"text": "Happy, happy"}]},
    ]
    return arrangements.create_arrangement(PSALM_ID, created_by="tester", sections=sections)


def _flagged() -> tuple[str, str]:
    """A setting with one open flag: (arrangement_id, flag_id)."""
    arrangement_id = _setting()["arrangement"]["arrangement_id"]
    result = flags.report_flag(
        PSALM_ID,
        arrangement_id,
        message="Your lyrics contain copyrighted material.",
        created_by="tester",
    )
    return arrangement_id, result["flag_id"]


def _line(view: dict[str, Any], line_id: str) -> dict[str, Any]:
    return arrangements._find_line(view["arrangement"], line_id)[1]


def _flag(view: dict[str, Any], flag_id: str) -> dict[str, Any]:
    return flags._find_flag(view["arrangement"], flag_id)


# -- Local overlap -------------------------------------------------------------------


def test_archaic_forms_are_read_as_modern_words() -> None:
    assert flags._words("Whom have I in heaven but thee? Thou art; ye hath") == [
        "whom",
        "have",
        "i",
        "in",
        "heaven",
        "but",
        "you",
        "you",
        "are",
        "you",
        "has",
    ]


def test_a_line_that_tracks_the_kjv_is_high_risk(monkeypatch: pytest.MonkeyPatch) -> None:
    _witness(monkeypatch, KJV_PS73)

    overlap = flags.public_domain_overlap("ps073", "Whom have I in heaven but you?")

    assert overlap == {
        "source": "King James Version",
        "verse": 25,
        "shared": "whom have i in heaven but you",
        "words": 7,
        "ratio": 1.0,
        "risk": "high",
    }


def test_overlap_risk_follows_the_shared_run(monkeypatch: pytest.MonkeyPatch) -> None:
    _witness(monkeypatch, KJV_PS73)

    medium = flags.public_domain_overlap("ps073", "my flesh and my heart may fail me now")
    short = flags.public_domain_overlap("ps073", "God is the strength")
    low = flags.public_domain_overlap("ps073", "the morning light returns")

    assert medium is not None and (medium["verse"], medium["words"]) == (26, 5)
    assert medium["risk"] == "medium"
    # Three words or more that make up most of the line are close enough.
    assert short is not None and (short["words"], short["risk"]) == (4, "high")
    assert low is not None and low["risk"] == "low"


def test_no_witness_text_means_no_overlap(monkeypatch: pytest.MonkeyPatch) -> None:
    _witness(monkeypatch, {})

    assert flags.public_domain_overlap("ps073", "Whom have I in heaven but you") is None
    # Psalm 1 text says nothing about Psalm 73.
    _witness(monkeypatch, KJV_PS1)
    assert flags.public_domain_overlap("ps073", "Whom have I in heaven but you") is None


# -- Reporting and resolving ------------------------------------------------------------


def test_a_flag_keeps_the_lines_as_sent_and_is_audited() -> None:
    arrangement_id = _setting()["arrangement"]["arrangement_id"]
    audits = len(_audits())

    result = flags.report_flag(
        PSALM_ID,
        arrangement_id,
        message="  Your lyrics contain copyrighted material.  ",
        created_by="tester",
    )

    assert result["flag_id"] == "flg.0001"
    flag = _flag(result["view"], "flg.0001")
    assert flag["service"] == "suno"
    assert flag["message"] == "Your lyrics contain copyrighted material."
    assert flag["status"] == "open"
    assert flag["previous_flag_id"] is None
    assert (flag["analysis"], flag["proposals"], flag["resolution"]) == (None, [], None)
    assert [(line["line_id"], line["section_label"], line["text"]) for line in flag["lines"]] == [
        ("ln.0001", "Verse 1", "Blessed is the man that walks not"),
        ("ln.0002", "Chorus", "who won't walk that way"),
        ("ln.0003", "Outro", "Happy, happy"),
    ]
    first = flag["lines"][0]["overlap"]
    assert (first["source"], first["verse"]) == ("King James Version", 1)
    assert (first["shared"], first["risk"]) == ("blessed is the man that", "medium")
    records = _audits()
    assert len(records) == audits + 1
    assert records[-1]["summary"] == "Report lyric flag flg.0001"
    assert records[-1]["rationale"] == "suno: Your lyrics contain copyrighted material."
    assert records[-1]["entity_id"] == arrangement_id
    _assert_meta_valid()


def test_a_flag_needs_the_message_and_a_known_earlier_flag() -> None:
    arrangement_id = _setting()["arrangement"]["arrangement_id"]

    with pytest.raises(ValidationError, match="Paste the message"):
        flags.report_flag(PSALM_ID, arrangement_id, message="  ", created_by="tester")
    with pytest.raises(NotFoundError):
        flags.report_flag(
            PSALM_ID,
            arrangement_id,
            message="Flagged",
            created_by="tester",
            previous_flag_id="flg.0009",
        )
    assert "lyric_flags" not in arrangements.get_arrangement(PSALM_ID, arrangement_id)


def test_an_accepted_flag_is_closed_once() -> None:
    arrangement_id, flag_id = _flagged()

    result = flags.resolve_flag(
        PSALM_ID, arrangement_id, flag_id, outcome="accepted", created_by="tester", note="Took it"
    )

    flag = _flag(result["view"], flag_id)
    assert result["flag_id"] == flag_id
    assert flag["status"] == "accepted"
    assert flag["resolution"]["outcome"] == "accepted"
    assert flag["resolution"]["note"] == "Took it"
    assert flag["resolution"]["next_flag_id"] is None
    assert _audits()[-1]["summary"] == f"Resolve lyric flag {flag_id}: accepted"
    _assert_meta_valid()
    with pytest.raises(ValidationError, match="already resolved"):
        flags.resolve_flag(
            PSALM_ID, arrangement_id, flag_id, outcome="accepted", created_by="tester"
        )


def test_flagged_again_opens_a_linked_flag_in_one_audit() -> None:
    arrangement_id, flag_id = _flagged()
    audits = len(_audits())

    with pytest.raises(ValidationError, match="Paste the message"):
        flags.resolve_flag(
            PSALM_ID, arrangement_id, flag_id, outcome="flagged_again", created_by="tester"
        )
    result = flags.resolve_flag(
        PSALM_ID,
        arrangement_id,
        flag_id,
        outcome="flagged_again",
        created_by="tester",
        message="Still copyrighted.",
    )

    assert result["flag_id"] == "flg.0002"
    old = _flag(result["view"], flag_id)
    new = _flag(result["view"], "flg.0002")
    assert old["status"] == "flagged_again"
    assert old["resolution"]["next_flag_id"] == "flg.0002"
    assert new["status"] == "open"
    assert new["previous_flag_id"] == flag_id
    assert new["service"] == "suno"
    assert new["message"] == "Still copyrighted."
    assert len(new["lines"]) == 3
    records = _audits()
    assert len(records) == audits + 1
    assert records[-1]["summary"] == f"Resolve lyric flag {flag_id}: flagged again"
    assert records[-1]["rationale"] == "Still copyrighted."
    _assert_meta_valid()


# -- Rewording ------------------------------------------------------------------------


def test_a_rewording_needs_a_known_reason_a_note_and_new_words() -> None:
    arrangement_id = _setting()["arrangement"]["arrangement_id"]

    def reword(**overrides: Any) -> dict[str, Any]:
        values = {"text": "who keeps off that road", "reason": "too_close", "note": "Too close."}
        return flags.reword_line(
            PSALM_ID, arrangement_id, "ln.0002", created_by="tester", **{**values, **overrides}
        )

    for reason in ("", "because"):
        with pytest.raises(ValidationError, match="too_close, singability"):
            reword(reason=reason)
    with pytest.raises(ValidationError, match="Say why"):
        reword(note="   ")
    with pytest.raises(ValidationError, match="same as the old"):
        reword(text=" who won't walk that way ")
    with pytest.raises(NotFoundError):
        reword(flag_id="flg.0001")
    line = _line(arrangements.arrangement_view(PSALM_ID, arrangement_id), "ln.0002")
    assert line["text"] == "who won't walk that way"
    assert "revisions" not in line


def test_a_rewording_keeps_the_old_words_and_drops_approvals() -> None:
    arrangement_id = _setting()["arrangement"]["arrangement_id"]
    arrangements.approve_line(
        PSALM_ID, arrangement_id, "ln.0002", reviewer="Ana", reviewer_role="lyric reviewer"
    )
    audits = len(_audits())

    view = flags.reword_line(
        PSALM_ID,
        arrangement_id,
        "ln.0002",
        text="  who keeps off that road  ",
        reason="singability",
        note="Scans better.",
        created_by="tester",
    )

    line = _line(view, "ln.0002")
    assert line["text"] == "who keeps off that road"
    assert line["approvals"] == []
    [revision] = line["revisions"]
    assert revision["revision_id"] == "rev.0001"
    assert revision["previous_text"] == "who won't walk that way"
    assert revision["text"] == "who keeps off that road"
    assert (revision["reason"], revision["note"]) == ("singability", "Scans better.")
    assert (revision["flag_id"], revision["proposal_id"], revision["run_id"]) == (None,) * 3
    assert revision["proposed_text"] is None
    assert revision["finding"] is None
    assert revision["created_by"] == "tester"
    records = _audits()
    assert len(records) == audits + 1
    assert records[-1]["summary"] == "Reword line ln.0002 (Chorus)"
    assert records[-1]["rationale"] == (
        "Scans better.\nWas: who won't walk that way\nNow: who keeps off that road"
    )
    _assert_meta_valid()

    view = flags.reword_line(
        PSALM_ID,
        arrangement_id,
        "ln.0001",
        text="Happy the one who will not go",
        reason="fidelity",
        note="Closer to the Hebrew.",
        created_by="tester",
    )
    assert _line(view, "ln.0001")["revisions"][0]["revision_id"] == "rev.0002"


def test_a_rewording_for_a_flag_keeps_its_finding() -> None:
    arrangement_id, flag_id = _flagged()
    flags.store_analysis(
        PSALM_ID,
        arrangement_id,
        flag_id,
        run_id="run-1",
        summary="The opening follows the KJV.",
        findings=[
            {
                "line_id": "ln.0001",
                "risk": "high",
                "resembles": "King James Version",
                "basis": "supplied",
                "closeness": "reproduces",
                "evidence": "Blessed is the man",
                "direction": "Say it in your own words.",
            },
            {
                "line_id": "ln.0099",
                "risk": "low",
                "resembles": "",
                "basis": "none",
                "closeness": "none",
                "evidence": "",
                "direction": "",
            },
        ],
        created_by="codex",
    )
    assert _audits()[-1]["summary"] == f"Analyse lyric flag {flag_id}"
    _assert_meta_valid()

    view = flags.reword_line(
        PSALM_ID,
        arrangement_id,
        "ln.0001",
        text="Happy the one who will not go",
        reason="too_close",
        note="Flagged by suno.",
        created_by="tester",
        flag_id=flag_id,
    )

    analysis = _flag(view, flag_id)["analysis"]
    assert [finding["line_id"] for finding in analysis["findings"]] == ["ln.0001"]
    revision = _line(view, "ln.0001")["revisions"][0]
    assert revision["flag_id"] == flag_id
    assert revision["finding"] == (
        "high: King James Version (reproduces) — Say it in your own words."
    )
    assert revision["overlap"]["risk"] == "low"
    assert _audits()[-1]["rationale"].endswith(f"\nFlag: {flag_id}")
    _assert_meta_valid()


# -- Codex's proposals ------------------------------------------------------------------


def _propose(arrangement_id: str, flag_id: str, run_id: str, *lines: tuple[str, str]) -> None:
    """Codex's proposals for lines it was shown as they are now."""
    shown = arrangements.get_arrangement(PSALM_ID, arrangement_id)
    words = {line["line_id"]: line["text"] for _section, line in flags._written_lines(shown)}
    flags.store_proposals(
        PSALM_ID,
        arrangement_id,
        flag_id,
        run_id=run_id,
        proposals=[
            {
                "line_id": line_id,
                "previous_text": words[line_id],
                "text": text,
                "rationale": "Away from the KJV.",
            }
            for line_id, text in lines
        ],
        created_by="codex",
    )


def test_new_proposals_supersede_open_ones_for_the_same_line() -> None:
    arrangement_id, flag_id = _flagged()

    _propose(arrangement_id, flag_id, "run-1", ("ln.0001", "Happy who turns aside"))
    _propose(arrangement_id, flag_id, "run-2", ("ln.0001", "Glad is the one who will not go"))

    view = arrangements.arrangement_view(PSALM_ID, arrangement_id)
    proposals = _flag(view, flag_id)["proposals"]
    assert [(p["proposal_id"], p["run_id"], p["status"]) for p in proposals] == [
        ("prp.0001", "run-1", "superseded"),
        ("prp.0002", "run-2", "open"),
    ]
    assert proposals[1]["previous_text"] == "Blessed is the man that walks not"
    assert _audits()[-1]["summary"] == f"Propose rewording for {flag_id}"
    _assert_meta_valid()


def test_accepting_an_edited_proposal_records_codex_wording() -> None:
    arrangement_id, flag_id = _flagged()
    _propose(
        arrangement_id,
        flag_id,
        "run-1",
        ("ln.0001", "Glad is the one who will not go"),
        ("ln.0002", "who keeps off that road"),
    )
    audits = len(_audits())

    view = flags.accept_proposal(
        PSALM_ID,
        arrangement_id,
        flag_id,
        "prp.0001",
        note="Flagged by suno: close wording.",
        created_by="tester",
        text="Glad the one who will not go",
    )

    revision = _line(view, "ln.0001")["revisions"][0]
    assert revision["text"] == "Glad the one who will not go"
    assert revision["previous_text"] == "Blessed is the man that walks not"
    assert (revision["proposal_id"], revision["run_id"]) == ("prp.0001", "run-1")
    assert revision["proposed_text"] == "Glad is the one who will not go"
    assert revision["reason"] == "too_close"
    statuses = {p["proposal_id"]: p["status"] for p in _flag(view, flag_id)["proposals"]}
    assert statuses == {"prp.0001": "accepted", "prp.0002": "open"}
    records = _audits()
    assert len(records) == audits + 1
    assert records[-1]["summary"] == "Accept reworded line ln.0001 (Verse 1)"
    _assert_meta_valid()

    view = flags.accept_proposal(
        PSALM_ID,
        arrangement_id,
        flag_id,
        "prp.0002",
        note="As proposed.",
        reason="singability",
        created_by="tester",
    )
    revision = _line(view, "ln.0002")["revisions"][0]
    assert revision["text"] == "who keeps off that road"
    assert revision["proposed_text"] is None
    with pytest.raises(ValidationError, match="already accepted"):
        flags.accept_proposal(
            PSALM_ID, arrangement_id, flag_id, "prp.0002", note="Again.", created_by="tester"
        )


def test_a_proposal_for_a_line_that_changed_is_refused() -> None:
    arrangement_id, flag_id = _flagged()
    _propose(arrangement_id, flag_id, "run-1", ("ln.0002", "who keeps off that road"))
    arrangements.update_line(
        PSALM_ID, arrangement_id, "ln.0002", created_by="tester", text="who won't go that way"
    )

    with pytest.raises(ValidationError, match="changed since Codex proposed"):
        flags.accept_proposal(
            PSALM_ID, arrangement_id, flag_id, "prp.0001", note="Fine.", created_by="tester"
        )


def test_a_proposal_keeps_the_words_codex_was_shown_not_those_saved_since() -> None:
    arrangement_id, flag_id = _flagged()
    # The reviewer edits the line while Codex works on the words it was shown.
    arrangements.update_line(
        PSALM_ID, arrangement_id, "ln.0002", created_by="tester", text="who won't go that way"
    )

    view = flags.store_proposals(
        PSALM_ID,
        arrangement_id,
        flag_id,
        run_id="run-1",
        proposals=[
            {
                "line_id": "ln.0002",
                "previous_text": "who won't walk that way",
                "text": "who keeps off that road",
                "rationale": "",
            }
        ],
        created_by="codex",
    )

    assert _flag(view, flag_id)["proposals"][0]["previous_text"] == "who won't walk that way"
    with pytest.raises(ValidationError, match="changed since Codex proposed"):
        flags.accept_proposal(
            PSALM_ID, arrangement_id, flag_id, "prp.0001", note="Fine.", created_by="tester"
        )
    assert _line(view, "ln.0002")["text"] == "who won't go that way"


def test_a_finding_stays_with_the_words_it_was_about() -> None:
    arrangement_id, flag_id = _flagged()
    finding = {
        "risk": "high",
        "resembles": "Some Hymn",
        "basis": "recalled",
        "closeness": "adapts",
        "evidence": "happy, happy",
        "direction": "Drop the doubled happy.",
    }
    flags.store_analysis(
        PSALM_ID,
        arrangement_id,
        flag_id,
        run_id="run-1",
        summary="The outro follows a hymn.",
        findings=[{"line_id": "ln.0003", **finding}],
        created_by="codex",
    )
    # The outro line is removed and a new one written, which is given its id.
    view = arrangements.remove_line(PSALM_ID, arrangement_id, "ln.0003", created_by="tester")
    outro = view["arrangement"]["sections"][-1]["section_id"]
    view = arrangements.add_line(
        PSALM_ID, arrangement_id, outro, text="A brand new closing line", created_by="tester"
    )
    assert _line(view, "ln.0003")["text"] == "A brand new closing line"

    view = flags.reword_line(
        PSALM_ID,
        arrangement_id,
        "ln.0003",
        text="A closing line of our own",
        reason="singability",
        note="Scans better.",
        created_by="tester",
        flag_id=flag_id,
    )

    assert _line(view, "ln.0003")["revisions"][0]["finding"] is None


def test_rewording_a_line_yourself_supersedes_its_open_proposals() -> None:
    arrangement_id, flag_id = _flagged()
    _propose(arrangement_id, flag_id, "run-1", ("ln.0002", "who keeps off that road"))

    view = flags.reword_line(
        PSALM_ID,
        arrangement_id,
        "ln.0002",
        text="who will not take that road",
        reason="review_request",
        note="The reviewer asked for this.",
        created_by="tester",
        flag_id=flag_id,
    )

    assert _flag(view, flag_id)["proposals"][0]["status"] == "superseded"
    with pytest.raises(ValidationError, match="already superseded"):
        flags.accept_proposal(
            PSALM_ID, arrangement_id, flag_id, "prp.0001", note="Fine.", created_by="tester"
        )
    _assert_meta_valid()
