"""Codex on a copyright flag: the likely causes and new wording, checked before stored."""

from __future__ import annotations

from typing import Any

import pytest

from app.core.config import get_settings
from app.core.errors import ValidationError
from app.services import arrangement_service as arrangements
from app.services import codex_app_server_service as codex
from app.services import codex_briefing_service as briefing
from app.services import codex_lyric_flag_service as codex_flags
from app.services import codex_translation_service as translation
from app.services import collections_service, registry_service
from app.services import lyric_flag_service as flags
from app.services import psalm_translations_service as translations
from app.services import translation_context_service as context
from tests.unit.test_codex_briefing_service import _reply as _briefing_reply
from tests.unit.test_verse_notes import ScriptedTransport

PSALM_ID = "ps001"
UNIT_ID = "ps001.v001.a"
KJV_PS1 = {
    (1, 1): (
        "Blessed is the man that walketh not in the counsel of the ungodly, nor standeth "
        "in the way of sinners, nor sitteth in the seat of the scornful."
    ),
}


@pytest.fixture(autouse=True)
def _restore():
    caches = (
        translation._store_path(),
        briefing._briefings_path(),
        get_settings().collections_file,
    )
    for path in caches:
        path.unlink(missing_ok=True)
    meta = registry_service.load_psalm_meta(PSALM_ID)
    units = [registry_service.load_unit(unit_id) for unit_id in meta["unit_ids"]]
    yield
    registry_service.save_psalm_meta(PSALM_ID, meta)
    for unit in units:
        registry_service.save_unit(unit)
    for path in caches:
        path.unlink(missing_ok=True)


@pytest.fixture(autouse=True)
def _kjv_psalm_1(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the KJV has text, and only Psalm 1:1."""
    monkeypatch.setattr(
        registry_service,
        "_load_public_domain_witness_map",
        lambda source_id: KJV_PS1 if source_id == "kjv" else {},
    )


def _tokens() -> list[dict[str, Any]]:
    return registry_service.load_unit(UNIT_ID)["tokens"]


def _flagged() -> tuple[str, str]:
    """A setting of three written lines with one open flag: (arrangement_id, flag_id)."""
    tokens = [token["token_id"] for token in _tokens()]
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
                    "token_ids": tokens[1:2],
                    "liberty": "compressed",
                    "rationale": "Two words folded into one image.",
                }
            ],
        },
        {"key": "O", "kind": "outro", "label": "Outro", "lines": [{"text": "Happy, happy"}]},
    ]
    view = arrangements.create_arrangement(PSALM_ID, created_by="tester", sections=sections)
    arrangement_id = view["arrangement"]["arrangement_id"]
    result = flags.report_flag(
        PSALM_ID,
        arrangement_id,
        message="Your lyrics contain copyrighted material.",
        created_by="tester",
    )
    return arrangement_id, result["flag_id"]


def _session(
    payloads: list[Any], translation_id: str | None = None
) -> tuple[codex.CodexAppServerClient, str]:
    client = codex.CodexAppServerClient(transport=ScriptedTransport(payloads))
    session = translation.create_session(client, psalm_id=PSALM_ID, translation_id=translation_id)
    return client, session["session_id"]


def _finding(line_id: str = "ln.0001", **overrides: Any) -> dict[str, Any]:
    finding = {
        "line_id": line_id,
        "risk": "high",
        "resembles": "King James Version",
        "basis": "supplied",
        "closeness": "reproduces",
        "evidence": "Blessed is the man that",
        "direction": "Open on happiness in words of your own.",
    }
    return {**finding, **overrides}


def _analysis_reply(*findings: dict[str, Any]) -> dict[str, Any]:
    return {"summary": "The opening follows the KJV.", "findings": list(findings)}


def _proposal(line_id: str, text: str) -> dict[str, Any]:
    return {"line_id": line_id, "text": text, "rationale": "Away from the KJV's wording."}


def _flag(arrangement_id: str, flag_id: str) -> dict[str, Any]:
    return flags._find_flag(arrangements.get_arrangement(PSALM_ID, arrangement_id), flag_id)


def _audits() -> list[dict[str, Any]]:
    return registry_service.load_unit(UNIT_ID).get("audit_records", [])


# -- Analysis ----------------------------------------------------------------------------


def test_the_likely_causes_are_stored_on_the_flag() -> None:
    arrangement_id, flag_id = _flagged()
    quiet = _finding(
        "ln.0003", risk="low", resembles="", basis="none", closeness="none", evidence=""
    )
    client, session_id = _session([_analysis_reply(_finding(), quiet)])

    result = codex_flags.analyse_flag(
        client, session_id, PSALM_ID, arrangement_id, flag_id, created_by="mcp:tester"
    )

    prompt = client.transport.prompts()[0]
    assert "Your lyrics contain copyrighted material." in prompt
    assert (
        "  ln.0001: Blessed is the man that walks not  [medium: shares “blessed is the man "
        "that” (5 words) with the King James Version, v.1]"
    ) in prompt
    # A low local overlap is not worth showing.
    assert "  ln.0002: who won't walk that way\nOutro\n" in prompt
    assert "## Public-domain translations (basis supplied)" in prompt
    assert "  1 Blessed is the man that walketh not" in prompt
    assert "Quote a recalled work by a few" in prompt
    assert result["status"] == translation.RUN_COMPLETED
    assert result["error"] is None
    analysis = flags._find_flag(result["view"]["arrangement"], flag_id)["analysis"]
    assert analysis["run_id"] == result["run_id"]
    assert analysis["analysed_by"] == "mcp:tester"
    assert analysis["summary"] == "The opening follows the KJV."
    assert [finding["line_id"] for finding in analysis["findings"]] == ["ln.0001", "ln.0003"]
    assert _audits()[-1]["summary"] == f"Analyse lyric flag {flag_id}"
    assert _audits()[-1]["created_by"] == "mcp:tester"
    run = translation.get_run(result["run_id"])
    assert run["kind"] == codex_flags.KIND_FLAG_ANALYSIS
    assert run["prompt_template_version"] == codex_flags.ANALYSIS_TEMPLATE_VERSION


def test_evidence_longer_than_a_few_words_stores_nothing() -> None:
    arrangement_id, flag_id = _flagged()
    audits = len(_audits())
    client, session_id = _session(
        [
            _analysis_reply(_finding(evidence=" ".join(["word"] * 13))),
            _analysis_reply(_finding(evidence=" ".join(["word"] * 12))),
        ]
    )

    result = codex_flags.analyse_flag(client, session_id, PSALM_ID, arrangement_id, flag_id)

    assert result["status"] == translation.RUN_INVALID_OUTPUT
    assert result["error"] == "Codex quoted more than 12 words as evidence for ln.0001"
    assert result["view"] is None
    assert _flag(arrangement_id, flag_id)["analysis"] is None
    assert len(_audits()) == audits
    # Twelve words are still a short quote.
    again = codex_flags.analyse_flag(client, session_id, PSALM_ID, arrangement_id, flag_id)
    assert again["status"] == translation.RUN_COMPLETED


def test_a_finding_for_a_line_the_flag_does_not_have_stores_nothing() -> None:
    arrangement_id, flag_id = _flagged()
    audits = len(_audits())
    client, session_id = _session([_analysis_reply(_finding(), _finding("ln.0099"))])

    result = codex_flags.analyse_flag(client, session_id, PSALM_ID, arrangement_id, flag_id)

    assert result["status"] == translation.RUN_INVALID_OUTPUT
    assert result["error"] == "Codex named lines the flag does not have: ln.0099"
    assert result["view"] is None
    assert _flag(arrangement_id, flag_id)["analysis"] is None
    assert len(_audits()) == audits


def test_a_line_named_twice_in_the_analysis_stores_nothing() -> None:
    arrangement_id, flag_id = _flagged()
    audits = len(_audits())
    hymn = _finding(resembles="Some Hymn", basis="recalled", closeness="echoes")
    client, session_id = _session([_analysis_reply(_finding(), hymn)])

    result = codex_flags.analyse_flag(client, session_id, PSALM_ID, arrangement_id, flag_id)

    assert "List only lines at some risk, each line once" in client.transport.prompts()[0]
    assert result["status"] == translation.RUN_INVALID_OUTPUT
    assert result["error"] == "Codex named ln.0001 more than once"
    assert result["view"] is None
    assert _flag(arrangement_id, flag_id)["analysis"] is None
    assert len(_audits()) == audits


# -- Rewording ---------------------------------------------------------------------------


def test_proposals_are_stored_for_the_lines_found_at_risk() -> None:
    arrangement_id, flag_id = _flagged()
    flags.store_analysis(
        PSALM_ID,
        arrangement_id,
        flag_id,
        run_id="cxr.analysis",
        summary="The opening follows the KJV.",
        findings=[_finding(), _finding("ln.0002", risk="low")],
        created_by="codex",
    )
    client, session_id = _session(
        [{"proposals": [_proposal("ln.0001", "Glad is the one who will not go")]}]
    )

    result = codex_flags.propose_rewording(
        client, session_id, PSALM_ID, arrangement_id, flag_id, created_by="mcp:tester"
    )

    prompt = client.transport.prompts()[0]
    token = _tokens()[0]
    assert "### ln.0001 (Verse 1)" in prompt
    assert "### ln.0002" not in prompt
    assert "  Now: Blessed is the man that walks not  (7 syllables)" in prompt
    assert "  Line before: (the song starts here)" in prompt
    assert "  Line after: who won't walk that way" in prompt
    assert f"    {token['token_id']} {token['surface']}" in prompt
    assert (
        "  Finding: high risk; resembles King James Version (reproduces, supplied); shares "
        "“Blessed is the man that”; change: Open on happiness in words of your own."
    ) in prompt
    assert "Likely cause: The opening follows the KJV." in prompt
    assert result["status"] == translation.RUN_COMPLETED
    [proposal] = flags._find_flag(result["view"]["arrangement"], flag_id)["proposals"]
    assert {key: value for key, value in proposal.items() if key != "created_at"} == {
        "proposal_id": "prp.0001",
        "line_id": "ln.0001",
        "run_id": result["run_id"],
        "previous_text": "Blessed is the man that walks not",
        "text": "Glad is the one who will not go",
        "rationale": "Away from the KJV's wording.",
        "status": "open",
        "created_by": "mcp:tester",
    }
    # Nothing is reworded until a reviewer accepts it.
    line = arrangements._find_line(result["view"]["arrangement"], "ln.0001")[1]
    assert line["text"] == "Blessed is the man that walks not"
    assert _audits()[-1]["summary"] == f"Propose rewording for {flag_id}"
    run = translation.get_run(result["run_id"])
    assert run["kind"] == codex_flags.KIND_REWORDING
    assert run["prompt_template_version"] == codex_flags.REWORDING_TEMPLATE_VERSION


def test_proposals_for_other_lines_or_the_same_words_store_nothing() -> None:
    arrangement_id, flag_id = _flagged()
    audits = len(_audits())
    client, session_id = _session(
        [
            {"proposals": [_proposal("ln.0002", "who keeps off that road")]},
            {
                "proposals": [
                    _proposal("ln.0001", "Glad is the one who will not go"),
                    _proposal("ln.0001", "Happy the one who turns aside"),
                ]
            },
            {"proposals": [_proposal("ln.0001", " Blessed is the man that walks not ")]},
            {"proposals": [_proposal("ln.0001", "   ")]},
        ]
    )

    for error in (
        "Codex was asked for one proposal each for ln.0001 and proposed ln.0002",
        "Codex was asked for one proposal each for ln.0001 and proposed ln.0001, ln.0001",
        "Codex kept the wording of ln.0001",
        "Codex gave no wording for ln.0001",
    ):
        result = codex_flags.propose_rewording(
            client, session_id, PSALM_ID, arrangement_id, flag_id, line_ids=["ln.0001"]
        )
        assert result["status"] == translation.RUN_INVALID_OUTPUT
        assert result["error"] == error
        assert result["view"] is None

    assert _flag(arrangement_id, flag_id)["proposals"] == []
    assert len(_audits()) == audits


def test_a_line_changed_while_codex_works_stores_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    arrangement_id, flag_id = _flagged()
    client, session_id = _session(
        [
            {"proposals": [_proposal("ln.0001", "Glad is the one who will not go")]},
            {"proposals": [_proposal("ln.0002", "who keeps off that road")]},
        ]
    )
    # The reviewer edits one line, then removes another, while Codex answers.
    meanwhile = [
        lambda: arrangements.update_line(
            PSALM_ID, arrangement_id, "ln.0001", created_by="tester", text="My own new line"
        ),
        lambda: arrangements.remove_line(PSALM_ID, arrangement_id, "ln.0002", created_by="tester"),
    ]
    turn = translation.run_contract_turn

    def edited_meanwhile(*args: Any, **kwargs: Any) -> dict[str, Any]:
        run = turn(*args, **kwargs)
        meanwhile.pop(0)()
        return run

    monkeypatch.setattr(translation, "run_contract_turn", edited_meanwhile)
    audits = len(_audits())

    edited = codex_flags.propose_rewording(
        client, session_id, PSALM_ID, arrangement_id, flag_id, line_ids=["ln.0001"]
    )
    removed = codex_flags.propose_rewording(
        client, session_id, PSALM_ID, arrangement_id, flag_id, line_ids=["ln.0002"]
    )

    assert "  Now: Blessed is the man that walks not" in client.transport.prompts()[0]
    for result, line_id in ((edited, "ln.0001"), (removed, "ln.0002")):
        assert result["status"] == translation.RUN_INVALID_OUTPUT
        assert result["error"] == f"{line_id} changed while Codex was working; propose again"
        assert result["view"] is None
    assert _flag(arrangement_id, flag_id)["proposals"] == []
    # Only the reviewer's own two changes were written.
    assert len(_audits()) == audits + 2
    setting = arrangements.get_arrangement(PSALM_ID, arrangement_id)
    assert arrangements._find_line(setting, "ln.0001")[1]["text"] == "My own new line"


def test_the_rewording_prompt_names_the_overlap_and_only_findings_still_true() -> None:
    arrangement_id, flag_id = _flagged()
    client, session_id = _session(
        [
            {"proposals": [_proposal("ln.0001", "Glad is the one who will not go")]},
            {"proposals": [_proposal("ln.0001", "Glad the one who will not go")]},
            {"proposals": [_proposal("ln.0002", "who keeps off that road")]},
        ]
    )

    # Before any analysis, a line picked for its overlap says what it shares.
    first = codex_flags.propose_rewording(
        client, session_id, PSALM_ID, arrangement_id, flag_id, line_ids=["ln.0001"]
    )
    assert first["status"] == translation.RUN_COMPLETED
    assert (
        "  Now: Blessed is the man that walks not  (7 syllables)  [medium: shares “blessed is "
        "the man that” (5 words) with the King James Version, v.1]"
    ) in client.transport.prompts()[0]

    flags.store_analysis(
        PSALM_ID,
        arrangement_id,
        flag_id,
        run_id="cxr.analysis",
        summary="The opening follows the KJV.",
        findings=[_finding(), _finding("ln.0002", risk="medium")],
        created_by="codex",
    )
    flags.accept_proposal(
        PSALM_ID, arrangement_id, flag_id, "prp.0001", note="Away from the KJV.", created_by="t"
    )

    # The finding was about the words sent; the reworded line no longer has them.
    again = codex_flags.propose_rewording(
        client, session_id, PSALM_ID, arrangement_id, flag_id, line_ids=["ln.0001"]
    )
    assert again["status"] == translation.RUN_COMPLETED
    prompt = client.transport.prompts()[1]
    assert "  Now: Glad is the one who will not go  (" in prompt
    assert "Finding:" not in prompt
    # Nor is it picked again by default.
    rest = codex_flags.propose_rewording(client, session_id, PSALM_ID, arrangement_id, flag_id)
    assert rest["status"] == translation.RUN_COMPLETED
    prompt = client.transport.prompts()[2]
    assert "### ln.0001" not in prompt
    assert "### ln.0002 (Chorus)" in prompt


def test_a_rewording_needs_an_analysis_or_lines_of_the_setting() -> None:
    arrangement_id, flag_id = _flagged()
    client, session_id = _session([])

    with pytest.raises(ValidationError, match="Analyse the flag first"):
        codex_flags.propose_rewording(client, session_id, PSALM_ID, arrangement_id, flag_id)
    with pytest.raises(ValidationError, match="Lines not in this song setting: ln.0099"):
        codex_flags.propose_rewording(
            client, session_id, PSALM_ID, arrangement_id, flag_id, line_ids=["ln.0099"]
        )
    flags.store_analysis(
        PSALM_ID,
        arrangement_id,
        flag_id,
        run_id="cxr.analysis",
        summary="Nothing stands out.",
        findings=[_finding(risk="low")],
        created_by="codex",
    )
    with pytest.raises(ValidationError, match="no line at high or medium risk"):
        codex_flags.propose_rewording(client, session_id, PSALM_ID, arrangement_id, flag_id)
    assert client.transport.prompts() == []


def test_a_session_on_another_translation_is_refused() -> None:
    arrangement_id, flag_id = _flagged()
    project = collections_service.create_collection("Hymnal")["collection_id"]
    other = translations.create_translation(PSALM_ID, "Hymnal", project)["translation_id"]
    client, session_id = _session([], translation_id=other)

    with pytest.raises(ValidationError, match="works on another translation"):
        codex_flags.analyse_flag(client, session_id, PSALM_ID, arrangement_id, flag_id)
    with pytest.raises(ValidationError, match="works on another translation"):
        codex_flags.propose_rewording(
            client, session_id, PSALM_ID, arrangement_id, flag_id, line_ids=["ln.0001"]
        )
    assert client.transport.prompts() == []


def test_the_rewording_prompt_carries_guidance_briefing_decisions_and_the_hebrew() -> None:
    arrangement_id, flag_id = _flagged()
    translation.set_guidance(PSALM_ID, "Keep to common meter.")
    client, session_id = _session(
        [_briefing_reply(), {"proposals": [_proposal("ln.0002", "who keeps off that road")]}]
    )
    prepared = briefing.prepare_briefing(client, session_id, PSALM_ID)["briefing"]
    note = context.save_decision(
        PSALM_ID,
        None,
        {
            "briefing_run_id": prepared["run_id"],
            "question_index": 0,
            "answer": "Use Yahweh.",
            "notes": "Keep the personal name.",
        },
    )

    result = codex_flags.propose_rewording(
        client, session_id, PSALM_ID, arrangement_id, flag_id, line_ids=["ln.0002"]
    )

    prompt = client.transport.prompts()[1]
    token = _tokens()[1]
    assert "(it outranks the general rules below)\nKeep to common meter." in prompt
    assert "Decision: Use Yahweh." in prompt
    assert "Translator note: Keep the personal name." in prompt
    assert prompt.index("Decision: Use Yahweh.") < prompt.index("## The lines to reword")
    assert "  Renders the Hebrew:\n" in prompt
    assert f"    {token['token_id']} {token['surface']}" in prompt
    assert "  Liberty: compressed: Two words folded into one image." in prompt
    assert "  Line before: Blessed is the man that walks not" in prompt
    assert "  Line after: Happy, happy" in prompt
    assert "never copy the flagged phrase" in prompt
    assert result["status"] == translation.RUN_COMPLETED
    # The run keeps the briefing decisions it was given.
    assert translation.get_run(result["run_id"])["translation_context"]["annotations"] == [note]
