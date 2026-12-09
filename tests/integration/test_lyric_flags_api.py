"""Copyright flags and traced rewording through the API, the MCP tools and the CLI.

Codex is a scripted app server (no live account); the public-domain witness is a
one-verse KJV, so the local overlap is the same on every machine.
"""

from __future__ import annotations

import json
from typing import Any

import anyio
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from typer.testing import CliRunner

from app.api import mcp_server
from app.api.main import app
from app.cli import app as cli_app
from app.services import codex_app_server_service as codex
from app.services import codex_translation_service as translation
from app.services import registry_service
from tests.unit.test_verse_notes import ScriptedTransport

client = TestClient(app)
runner = CliRunner()

PSALM_ID = "ps001"
UNIT_ID = "ps001.v001.a"
BASE = f"/psalms/{PSALM_ID}/arrangements"
CODEX = f"/codex/psalms/{PSALM_ID}/arrangements"
MESSAGE = "Your lyrics contain copyrighted material. Please change it and try again."
FIRST_LINE = "Blessed is the man that walks not"
NEW_LINE = "Glad is the one who will not go"
KJV_PS1 = {
    (1, 1): (
        "Blessed is the man that walketh not in the counsel of the ungodly, nor standeth "
        "in the way of sinners, nor sitteth in the seat of the scornful."
    ),
}


@pytest.fixture(autouse=True)
def _restore(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        registry_service,
        "_load_public_domain_witness_map",
        lambda source_id: KJV_PS1 if source_id == "kjv" else {},
    )
    translation._store_path().unlink(missing_ok=True)
    codex.set_active_client(None)
    meta = registry_service.load_psalm_meta(PSALM_ID)
    unit = registry_service.load_unit(UNIT_ID)
    yield
    registry_service.save_psalm_meta(PSALM_ID, meta)
    registry_service.save_unit(unit)
    codex.set_active_client(None)
    translation._store_path().unlink(missing_ok=True)


def _setting() -> str:
    """A setting of two written lines on the main translation; its arrangement id."""
    tokens = [token["token_id"] for token in registry_service.load_unit(UNIT_ID)["tokens"]]
    sections = [
        {
            "key": "V1",
            "kind": "verse",
            "label": "Verse 1",
            "lines": [{"text": FIRST_LINE, "token_ids": tokens[:1]}],
        },
        {
            "key": "C",
            "kind": "chorus",
            "label": "Chorus",
            "lines": [{"text": "who won't walk that way", "token_ids": tokens[1:2]}],
        },
    ]
    created = client.post(BASE, json={"title": "Song", "sections": sections})
    assert created.status_code == 200, created.text
    return created.json()["arrangement"]["arrangement_id"]


def _first_line(view: dict[str, Any]) -> dict[str, Any]:
    return view["arrangement"]["sections"][0]["lines"][0]


def _audits() -> list[dict[str, Any]]:
    return registry_service.load_unit(UNIT_ID).get("audit_records", [])


def _analysis_reply() -> dict[str, Any]:
    return {
        "summary": "The opening follows the KJV.",
        "findings": [
            {
                "line_id": "ln.0001",
                "risk": "high",
                "resembles": "King James Version",
                "basis": "supplied",
                "closeness": "reproduces",
                "evidence": "Blessed is the man that",
                "direction": "Open on happiness in words of your own.",
            }
        ],
    }


def _proposals_reply() -> dict[str, Any]:
    return {
        "proposals": [
            {"line_id": "ln.0001", "text": NEW_LINE, "rationale": "Away from the KJV's wording."}
        ]
    }


def _connect(payloads: list[dict[str, Any]]) -> str:
    """A scripted Codex answering each turn in order, and a session on the main translation."""
    codex.set_active_client(codex.CodexAppServerClient(transport=ScriptedTransport(payloads)))
    codex.active_client().initialized = True
    response = client.post("/codex/sessions", json={"psalm_id": PSALM_ID})
    assert response.status_code == 200, response.text
    return response.json()["session_id"]


# -- Routes ------------------------------------------------------------------------------


def test_the_reword_reasons_are_listed_in_order() -> None:
    response = client.get("/arrangements/reword-reasons")

    assert response.status_code == 200
    assert response.json()["reasons"] == [
        {"key": "too_close", "label": "Too close to existing text"},
        {"key": "singability", "label": "Singability / meter"},
        {"key": "fidelity", "label": "Fidelity / meaning"},
        {"key": "review_request", "label": "Briefing / reviewer request"},
    ]


def test_a_flag_is_reported_a_line_reworded_and_the_flag_resolved_through_the_api() -> None:
    arrangement_id = _setting()
    for body in ({"message": " "}, {"message": None}):
        assert client.post(f"{BASE}/{arrangement_id}/flags", json=body).status_code == 400

    reported = client.post(f"{BASE}/{arrangement_id}/flags", json={"message": MESSAGE})
    assert reported.status_code == 200, reported.text
    flag_id = reported.json()["flag_id"]
    [flag] = reported.json()["view"]["arrangement"]["lyric_flags"]
    assert (flag["flag_id"], flag["service"], flag["status"]) == (flag_id, "suno", "open")
    assert flag["reported_by"] == "reviewer"
    assert [line["line_id"] for line in flag["lines"]] == ["ln.0001", "ln.0002"]
    assert flag["lines"][0]["overlap"]["source"] == "King James Version"
    assert _audits()[-1]["summary"] == f"Report lyric flag {flag_id}"

    reword = f"{BASE}/{arrangement_id}/lines/ln.0001/reword"
    audits = len(_audits())
    for body, error in (
        ({"text": NEW_LINE, "note": "Too close."}, "Choose a reason"),
        ({"text": NEW_LINE, "reason": "taste", "note": "Too close."}, "Choose a reason"),
        ({"text": NEW_LINE, "reason": "too_close", "note": "  "}, "Say why"),
        # A JSON null is no note and no text, not the word "None".
        ({"text": NEW_LINE, "reason": "too_close", "note": None}, "Say why"),
        ({"text": None, "reason": "too_close", "note": "Too close."}, "A line needs text"),
        ({"text": FIRST_LINE, "reason": "too_close", "note": "Too close."}, "the same"),
    ):
        refused = client.post(reword, json=body)
        assert refused.status_code == 400
        assert error in refused.json()["detail"]
    assert len(_audits()) == audits

    reworded = client.post(
        reword,
        json={
            "text": NEW_LINE,
            "reason": "too_close",
            "note": "Suno flagged the KJV opening.",
            "flag_id": flag_id,
        },
    )
    assert reworded.status_code == 200, reworded.text
    line = _first_line(reworded.json())
    assert line["text"] == NEW_LINE
    [revision] = line["revisions"]
    assert revision["previous_text"] == FIRST_LINE
    assert (revision["reason"], revision["flag_id"]) == ("too_close", flag_id)
    assert revision["created_by"] == "reviewer"
    assert _audits()[-1]["summary"] == "Reword line ln.0001 (Verse 1)"
    assert FIRST_LINE in _audits()[-1]["rationale"]

    again = client.post(
        f"{BASE}/{arrangement_id}/flags/{flag_id}/resolution",
        json={"outcome": "flagged_again", "message": MESSAGE},
    )
    assert again.status_code == 200, again.text
    next_flag_id = again.json()["flag_id"]
    old, new = again.json()["view"]["arrangement"]["lyric_flags"]
    assert old["status"] == "flagged_again"
    assert old["resolution"]["next_flag_id"] == next_flag_id
    assert (new["flag_id"], new["previous_flag_id"]) == (next_flag_id, flag_id)
    assert new["lines"][0]["text"] == NEW_LINE

    resolution = f"{BASE}/{arrangement_id}/flags/{flag_id}/resolution"
    assert client.post(resolution, json={"outcome": "accepted"}).status_code == 400
    missing = f"{BASE}/{arrangement_id}/flags/flg.0099/resolution"
    assert client.post(missing, json={"outcome": "accepted"}).status_code == 404
    accepted = client.post(
        f"{BASE}/{arrangement_id}/flags/{next_flag_id}/resolution",
        json={"outcome": "accepted", "note": "Suno took it."},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["view"]["arrangement"]["lyric_flags"][1]["status"] == "accepted"


def test_codex_finds_the_causes_and_proposes_wording_a_reviewer_accepts() -> None:
    arrangement_id = _setting()
    flag_id = client.post(f"{BASE}/{arrangement_id}/flags", json={"message": MESSAGE}).json()[
        "flag_id"
    ]
    analyse = f"{CODEX}/{arrangement_id}/flags/{flag_id}/analyse"
    not_connected = client.post(analyse, json={"session_id": "cxs.nope"})
    assert not_connected.status_code == 400
    assert "not connected" in not_connected.json()["detail"].lower()
    session_id = _connect([_analysis_reply(), _proposals_reply()])
    proposals = f"{CODEX}/{arrangement_id}/flags/{flag_id}/proposals"
    for route in (analyse, proposals):
        no_session = client.post(route, json={})
        assert no_session.status_code == 404, no_session.text
        assert "Codex session not found" in no_session.json()["detail"]

    analysed = client.post(analyse, json={"session_id": session_id})
    assert analysed.status_code == 200, analysed.text
    assert analysed.json()["status"] == translation.RUN_COMPLETED
    analysis = analysed.json()["view"]["arrangement"]["lyric_flags"][0]["analysis"]
    assert analysis["analysed_by"] == "codex"
    assert [finding["line_id"] for finding in analysis["findings"]] == ["ln.0001"]

    proposed = client.post(proposals, json={"session_id": session_id})
    assert proposed.status_code == 200, proposed.text
    [proposal] = proposed.json()["view"]["arrangement"]["lyric_flags"][0]["proposals"]
    assert (proposal["line_id"], proposal["text"], proposal["status"]) == (
        "ln.0001",
        NEW_LINE,
        "open",
    )
    # Nothing is reworded until the reviewer accepts.
    assert _first_line(proposed.json()["view"])["text"] == FIRST_LINE

    accept = f"{BASE}/{arrangement_id}/flags/{flag_id}/proposals/{proposal['proposal_id']}/accept"
    for note in ("", None):
        assert client.post(accept, json={"note": note}).status_code == 400
    edited = "Glad is the one who won't go"
    accepted = client.post(accept, json={"note": "Away from the KJV opening.", "text": edited})
    assert accepted.status_code == 200, accepted.text
    line = _first_line(accepted.json())
    assert line["text"] == edited
    [revision] = line["revisions"]
    assert revision["proposal_id"] == proposal["proposal_id"]
    assert revision["run_id"] == proposed.json()["run_id"]
    assert revision["proposed_text"] == NEW_LINE
    assert revision["reason"] == "too_close"
    assert _audits()[-1]["summary"] == "Accept reworded line ln.0001 (Verse 1)"
    assert client.post(accept, json={"note": "Again."}).status_code == 400


# -- MCP tools ---------------------------------------------------------------------------


def _tool(name: str, **arguments: Any) -> Any:
    """Call one MCP tool in-process; its JSON, or ("error", text)."""

    async def invoke() -> Any:
        async with Client(mcp_server.server) as session:
            result = await session.call_tool(name, arguments)
            text = result.content[0].text
            return ("error", text) if result.is_error else json.loads(text)

    return anyio.run(invoke)


def test_mcp_rewording_is_stamped_and_refused_without_a_reason_or_a_note() -> None:
    arrangement_id = _setting()
    assert _tool("list_reword_reasons")["reasons"][0]["key"] == "too_close"
    reported = _tool(
        "report_lyric_flag",
        psalm_id=PSALM_ID,
        arrangement_id=arrangement_id,
        message=MESSAGE,
        created_by="claude",
    )
    flag_id = reported["flag_id"]
    assert reported["view"]["arrangement"]["lyric_flags"][0]["reported_by"] == "mcp:claude"
    assert _audits()[-1]["created_by"] == "mcp:claude"

    line = {
        "psalm_id": PSALM_ID,
        "arrangement_id": arrangement_id,
        "line_id": "ln.0001",
        "text": NEW_LINE,
    }
    audits = len(_audits())
    no_reason = _tool("reword_line", **line, note="Too close to the KJV.")
    unknown_reason = _tool("reword_line", **line, reason="taste", note="Too close to the KJV.")
    no_note = _tool("reword_line", **line, reason="too_close")
    empty_note = _tool("reword_line", **line, reason="too_close", note="  ")
    for refused, why in (
        (no_reason, "reason"),
        (unknown_reason, "'too_close', 'singability', 'fidelity' or 'review_request'"),
        (no_note, "note"),
        (empty_note, "Say why the line is reworded"),
    ):
        assert refused[0] == "error"
        assert why in refused[1]
    assert len(_audits()) == audits
    setting = _tool("get_song_setting", psalm_id=PSALM_ID, arrangement_id=arrangement_id)
    assert _first_line(setting)["text"] == FIRST_LINE

    reworded = _tool(
        "reword_line",
        **line,
        reason="too_close",
        note="Too close to the KJV.",
        flag_id=flag_id,
        created_by="claude",
    )
    [revision] = _first_line(reworded)["revisions"]
    assert revision["created_by"] == "mcp:claude"
    assert revision["flag_id"] == flag_id
    assert _audits()[-1]["created_by"] == "mcp:claude"

    resolved = _tool(
        "resolve_lyric_flag",
        psalm_id=PSALM_ID,
        arrangement_id=arrangement_id,
        flag_id=flag_id,
        outcome="accepted",
        note="Suno took it.",
        created_by="claude",
    )
    resolution = resolved["view"]["arrangement"]["lyric_flags"][0]["resolution"]
    assert (resolution["outcome"], resolution["resolved_by"]) == ("accepted", "mcp:claude")


def test_mcp_codex_tools_record_who_asked_and_the_run() -> None:
    arrangement_id = _setting()
    target = {"psalm_id": PSALM_ID, "arrangement_id": arrangement_id}
    flag_id = _tool("report_lyric_flag", **target, message=MESSAGE)["flag_id"]
    session_id = _connect([_analysis_reply(), _proposals_reply()])

    analysed = _tool(
        "codex_analyse_lyric_flag",
        session_id=session_id,
        **target,
        flag_id=flag_id,
        created_by="claude",
    )
    assert analysed["status"] == translation.RUN_COMPLETED
    analysis = analysed["view"]["arrangement"]["lyric_flags"][0]["analysis"]
    assert (analysis["run_id"], analysis["analysed_by"]) == (analysed["run_id"], "mcp:claude")

    proposed = _tool(
        "codex_propose_rewording",
        session_id=session_id,
        **target,
        flag_id=flag_id,
        line_ids=["ln.0001"],
        created_by="claude",
    )
    [proposal] = proposed["view"]["arrangement"]["lyric_flags"][0]["proposals"]
    assert proposal["created_by"] == "mcp:claude"

    accepted = _tool(
        "accept_rewording",
        **target,
        flag_id=flag_id,
        proposal_id=proposal["proposal_id"],
        note="Away from the KJV opening.",
        created_by="claude",
    )
    [revision] = _first_line(accepted)["revisions"]
    assert revision["text"] == NEW_LINE
    assert (revision["run_id"], revision["proposed_text"]) == (proposed["run_id"], None)
    assert revision["created_by"] == "mcp:claude"
    assert _audits()[-1]["created_by"] == "mcp:claude"


# -- CLI ---------------------------------------------------------------------------------


def test_cli_rewording_is_stamped_as_cli_and_refusals_exit_nonzero() -> None:
    arrangement_id = _setting()
    line = [
        f"psalm_id={PSALM_ID}",
        f"arrangement_id={arrangement_id}",
        "line_id=ln.0001",
        f"text={NEW_LINE}",
    ]
    audits = len(_audits())

    unknown_reason = runner.invoke(
        cli_app, ["tool", "call", "reword_line", *line, "reason=taste", "note=Too close."]
    )
    assert unknown_reason.exit_code == 1
    assert "too_close" in unknown_reason.output
    empty_note = runner.invoke(
        cli_app, ["tool", "call", "reword_line", *line, "reason=too_close", "note= "]
    )
    assert empty_note.exit_code == 1
    assert "Say why the line is reworded" in empty_note.output
    assert len(_audits()) == audits

    result = runner.invoke(
        cli_app,
        [
            "tool",
            "call",
            "reword_line",
            *line,
            "reason=singability",
            "note=Scans better.",
            "created_by=claude",
        ],
    )
    assert result.exit_code == 0, result.exception or result.output
    [revision] = _first_line(json.loads(result.output))["revisions"]
    assert (revision["reason"], revision["created_by"]) == ("singability", "cli:claude")
    assert _audits()[-1]["created_by"] == "cli:claude"
    # The CLI's stamp does not leak into later MCP calls in the same process.
    assert mcp_server._mcp("claude") == "mcp:claude"
