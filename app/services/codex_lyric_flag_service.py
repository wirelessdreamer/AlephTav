"""Codex on a copyright flag: the likely causes, and new wording for the lines at risk.

Two turns, each checked before anything is stored. The analysis names the lines most
likely to have tripped the service's filter and what they resemble; the rewording
proposes new words for the lines chosen, keeping what each renders from the Hebrew.
Neither changes a line: a reviewer accepts a proposal, with a reason, through
``lyric_flag_service``.
"""

from __future__ import annotations

import re
from typing import Any

from app.core.errors import ValidationError
from app.services import arrangement_service as arrangements
from app.services import codex_analysis_service as analysis
from app.services import codex_app_server_service as codex
from app.services import codex_translation_service as translation
from app.services import lyric_flag_service as flags
from app.services import registry_service

ANALYSIS_TEMPLATE_VERSION = "codex-lyric-flag-analysis-v1"
REWORDING_TEMPLATE_VERSION = "codex-rewording-v1"
KIND_FLAG_ANALYSIS = "lyric_flag_analysis"
KIND_REWORDING = "rewording"

ANALYSIS_VALIDATOR = analysis._contract("lyric_flag_analysis_output.schema.json")
REWORDING_VALIDATOR = analysis._contract("rewording_output.schema.json")

#: A recalled work may be copyrighted: what Codex quotes from it is kept this short.
MAX_EVIDENCE_WORDS = 12
#: A rewording takes the lines the analysis found at these risks, unless lines are named.
REWORD_RISKS = ("high", "medium")


# -- Checks ----------------------------------------------------------------------------


def _check_session(session_id: str, arrangement: dict[str, Any]) -> None:
    """A session works on one translation; the setting must be that translation's."""
    if translation.session_translation(session_id) != arrangement.get("translation_id"):
        raise ValidationError(
            "This Codex session works on another translation; "
            "start one for this song setting's translation"
        )


def _result(run: dict[str, Any]) -> dict[str, Any]:
    """What a caller gets back; ``view`` stays None unless something is stored."""
    return {
        "status": run["status"],
        "error": run.get("error"),
        "run_id": run["run_id"],
        "view": None,
    }


def _invalid(result: dict[str, Any], error: str) -> dict[str, Any]:
    """A completed run whose answer does not hold: nothing is stored."""
    result["status"] = translation.RUN_INVALID_OUTPUT
    result["error"] = error
    return result


def _analysis_error(flag: dict[str, Any], findings: list[dict[str, Any]]) -> str | None:
    """Findings name only lines the flag sent, each once, and quote a few words at most."""
    sent = {line["line_id"] for line in flag["lines"]}
    named = [finding["line_id"] for finding in findings]
    unknown = [line_id for line_id in named if line_id not in sent]
    if unknown:
        return "Codex named lines the flag does not have: " + ", ".join(unknown)
    repeated = sorted({line_id for line_id in named if named.count(line_id) > 1})
    if repeated:
        return f"Codex named {', '.join(repeated)} more than once"
    quoted = [
        finding["line_id"]
        for finding in findings
        if len(finding["evidence"].split()) > MAX_EVIDENCE_WORDS
    ]
    if quoted:
        words = MAX_EVIDENCE_WORDS
        return f"Codex quoted more than {words} words as evidence for {', '.join(quoted)}"
    return None


def _rewording_error(
    requested: list[str], current: dict[str, str], proposals: list[dict[str, Any]]
) -> str | None:
    """One proposal for each requested line, each with new words."""
    named = [proposal["line_id"] for proposal in proposals]
    if sorted(named) != sorted(requested):
        return (
            f"Codex was asked for one proposal each for {', '.join(requested)} "
            f"and proposed {', '.join(named) or 'none'}"
        )
    blank = [proposal["line_id"] for proposal in proposals if not proposal["text"].strip()]
    if blank:
        return "Codex gave no wording for " + ", ".join(blank)
    unchanged = [
        proposal["line_id"]
        for proposal in proposals
        if proposal["text"].strip() == current[proposal["line_id"]]
    ]
    if unchanged:
        return "Codex kept the wording of " + ", ".join(unchanged)
    return None


def _changed_error(psalm_id: str, arrangement_id: str, shown: dict[str, str]) -> str | None:
    """Lines edited or removed while Codex worked: its words answer the old ones."""
    setting = arrangements.get_arrangement(psalm_id, arrangement_id)
    now = {line["line_id"]: line["text"] for _s, line in flags._written_lines(setting)}
    changed = [line_id for line_id, text in shown.items() if now.get(line_id) != text]
    if changed:
        return f"{', '.join(changed)} changed while Codex was working; propose again"
    return None


# -- Analysis ----------------------------------------------------------------------------


def _overlap_note(overlap: dict[str, Any] | None) -> str:
    """The local overlap with a public-domain translation, shown at medium or high risk."""
    if not overlap or overlap["risk"] == "low":
        return ""
    return (
        f"  [{overlap['risk']}: shares “{overlap['shared']}” ({overlap['words']} words) "
        f"with the {overlap['source']}, v.{overlap['verse']}]"
    )


def build_flag_analysis_prompt(
    psalm_id: str, arrangement: dict[str, Any], flag: dict[str, Any]
) -> str:
    psalm = registry_service.load_psalm(psalm_id)
    sections = [
        "# A music service refused a song setting's lyrics",
        f"Psalm: {psalm.get('title', psalm_id)} ({psalm_id})",
        f"Song setting: {arrangement['title']}",
        "",
        f"## What {flag['service']} said",
        flag["message"],
        "",
        "## The lines as sent, in order, under their sections",
    ]
    label = None
    for line in flag["lines"]:
        if line["section_label"] != label:
            label = line["section_label"]
            sections.append(label or "(untitled section)")
        sections.append(f"  {line['line_id']}: {line['text']}{_overlap_note(line['overlap'])}")
    compared = analysis._compared_translations(psalm_id)
    sections += [
        "",
        "## Task",
        "Find the lines most likely to have caused the flag, most likely first. Consider",
        "wording that tracks a published Bible translation (modern ones too, not only those",
        "below), a hymn, a metrical psalter, or a song's lyrics. Wording every translation",
        "shares, and short common phrases, are low risk: look for the choices that set a",
        "work apart. A line marked [high: ...] or [medium: ...] shares a run of words with",
        "a public-domain translation below.",
        "List only lines at some risk, each line once; a line you leave out is low risk.",
        "For each:",
        "  line_id: exactly as given above;",
        "  risk: high, medium or low, how likely the line caused the flag;",
        "  resembles: the work by name (the closest, when it resembles several), or empty",
        "    when none;",
        "  basis: supplied (a translation below), recalled (a work you know, which the",
        "    reviewer cannot check here), or none;",
        "  closeness: reproduces, adapts, echoes, or none;",
        "  evidence: the wording the line shares with it. Quote a recalled work by a few",
        f"    words at most, never more than {MAX_EVIDENCE_WORDS};",
        "  direction: what to change, in a sentence, keeping the Hebrew's sense.",
        "summary: what most likely caused the flag, in a sentence or two.",
        "",
        "## Public-domain translations (basis supplied)",
        *(compared or ["(none available)"]),
    ]
    return "\n".join(sections)


def analyse_flag(
    client: codex.CodexAppServerClient,
    session_id: str,
    psalm_id: str,
    arrangement_id: str,
    flag_id: str,
    created_by: str = "codex",
) -> dict[str, Any]:
    """Find the lines that likely caused a flag, and keep what was found on the flag."""
    arrangement = arrangements.get_arrangement(psalm_id, arrangement_id)
    _check_session(session_id, arrangement)
    flag = flags._find_flag(arrangement, flag_id)
    run = translation.run_contract_turn(
        client,
        session_id=session_id,
        prompt=build_flag_analysis_prompt(psalm_id, arrangement, flag),
        validator=ANALYSIS_VALIDATOR,
        kind=KIND_FLAG_ANALYSIS,
        psalm_id=psalm_id,
        layer=arrangement["layer"],
        prompt_template_version=ANALYSIS_TEMPLATE_VERSION,
    )
    result = _result(run)
    if run["status"] != translation.RUN_COMPLETED:
        return result
    payload = run["payload"]
    error = _analysis_error(flag, payload["findings"])
    if error:
        return _invalid(result, error)
    result["view"] = flags.store_analysis(
        psalm_id,
        arrangement_id,
        flag_id,
        run_id=run["run_id"],
        summary=payload["summary"],
        findings=payload["findings"],
        created_by=created_by,
    )
    return result


# -- Rewording ---------------------------------------------------------------------------


def _syllables(text: str) -> int:
    """English syllables, roughly, as the editor counts them: vowel groups, less a silent
    final e or -ed. A hint only."""
    count = 0
    for word in re.findall(r"[a-z]+", text.lower()):
        if len(word) <= 3:
            count += 1
            continue
        trimmed = re.sub(r"(?:[^laeiouytd]ed|[^laeiouy]es|[^laeiouy]e)$", "", word)
        count += max(1, len(re.findall(r"[aeiouy]{1,2}", re.sub(r"^y", "", trimmed))))
    return count


def _requested_lines(
    arrangement: dict[str, Any], flag: dict[str, Any], line_ids: list[str] | None
) -> list[str]:
    """The lines named, or else those the analysis found at high or medium risk that still
    have the words the flag sent."""
    written = {line["line_id"]: line["text"] for _s, line in flags._written_lines(arrangement)}
    if not line_ids:
        if flag.get("analysis") is None:
            raise ValidationError("Analyse the flag first, or name the lines to reword")
        line_ids = [
            finding["line_id"]
            for finding in flag["analysis"]["findings"]
            if finding["risk"] in REWORD_RISKS
            and flags._as_sent(flag, finding["line_id"], written.get(finding["line_id"]))
        ]
        if not line_ids:
            raise ValidationError(
                "The analysis found no line at high or medium risk still worded as sent; "
                "name the lines to reword"
            )
    requested = list(dict.fromkeys(line_ids))
    unknown = [line_id for line_id in requested if line_id not in written]
    if unknown:
        raise ValidationError("Lines not in this song setting: " + ", ".join(unknown))
    return requested


def _finding_line(flag: dict[str, Any], line: dict[str, Any]) -> list[str]:
    """The analysis finding for the line, while the line still has the words it was about."""
    if not flags._as_sent(flag, line["line_id"], line["text"]):
        return []
    findings = (flag.get("analysis") or {}).get("findings", [])
    found = next((finding for finding in findings if finding["line_id"] == line["line_id"]), None)
    if found is None:
        return []
    resembles = found["resembles"] or "no work named"
    shares = f"; shares “{found['evidence']}”" if found["evidence"] else ""
    return [
        f"  Finding: {found['risk']} risk; resembles {resembles} "
        f"({found['closeness']}, {found['basis']}){shares}; change: {found['direction']}"
    ]


def _line_block(
    psalm_id: str,
    index: dict[str, tuple[str, dict[str, Any]]],
    written: list[tuple[dict[str, Any], dict[str, Any]]],
    position: int,
    flag: dict[str, Any],
) -> list[str]:
    """One line to reword: its words and what they share with a public-domain translation,
    its neighbours, and the Hebrew it renders."""
    section, line = written[position]
    overlap = flags.public_domain_overlap(psalm_id, line["text"])
    before = written[position - 1][1]["text"] if position > 0 else "(the song starts here)"
    after = written[position + 1][1]["text"] if position + 1 < len(written) else "(the end)"
    liberty = line["liberty"] + (f": {line['rationale']}" if line["rationale"] else "")
    tokens = [index[token_id][1] for anchor in line["anchors"] for token_id in anchor["token_ids"]]
    hebrew = [
        f"    {token['token_id']} {token['surface']}  "
        f"{token.get('display_gloss') or token.get('gloss') or ''}".rstrip()
        for token in tokens
    ]
    return [
        f"### {line['line_id']} ({section['label']})",
        f"  Now: {line['text']}  ({_syllables(line['text'])} syllables){_overlap_note(overlap)}",
        f"  Line before: {before}",
        f"  Line after: {after}",
        f"  Liberty: {liberty}",
        "  Renders the Hebrew:",
        *(hebrew or ["    (none: the line is added)"]),
        *_finding_line(flag, line),
    ]


def build_rewording_prompt(
    psalm_id: str, arrangement: dict[str, Any], flag: dict[str, Any], line_ids: list[str]
) -> str:
    psalm = registry_service.load_psalm(psalm_id)
    index = arrangements._token_index(psalm)
    written = flags._written_lines(arrangement)
    positions = {line["line_id"]: position for position, (_s, line) in enumerate(written)}
    guidance = translation.generation_guidance(psalm_id, arrangement.get("translation_id"))
    sections = [
        "# Rewording lines of a song setting",
        f"Psalm: {psalm.get('title', psalm_id)} ({psalm_id})",
        f"Song setting: {arrangement['title']}",
        "",
        "## Translator guidance for this psalm (it outranks the general rules below)",
        guidance or "(none set)",
        "",
        f"## Why: {flag['service']} refused the lyrics",
        flag["message"],
    ]
    if flag.get("analysis"):
        sections.append(f"Likely cause: {flag['analysis']['summary']}")
    sections += ["", "## The lines to reword"]
    for line_id in line_ids:
        sections += ["", *_line_block(psalm_id, index, written, positions[line_id], flag)]
    sections += [
        "",
        "## Rules",
        "Propose new words for each line above: one proposal per line, its line_id exactly",
        "as given.",
        "  - Keep what the line renders from the Hebrew: the same tokens, with no meaning",
        "    added or dropped.",
        "  - Keep within two syllables of the line now, and keep its rhyme with the lines",
        "    around it where there is one.",
        "  - Move clearly away from the wording the line resembles: its finding, and any run",
        "    of words marked [high: ...] or [medium: ...] that it shares with a public-domain",
        "    translation. Do not borrow from another published translation, hymn or song, and",
        "    never copy the flagged phrase.",
        "  text: the new line as sung; rationale: one sentence on what changed and why.",
    ]
    return "\n".join(sections)


def propose_rewording(
    client: codex.CodexAppServerClient,
    session_id: str,
    psalm_id: str,
    arrangement_id: str,
    flag_id: str,
    line_ids: list[str] | None = None,
    created_by: str = "codex",
) -> dict[str, Any]:
    """Propose new words for a flag's lines at risk, or the lines named, and keep them."""
    arrangement = arrangements.get_arrangement(psalm_id, arrangement_id)
    _check_session(session_id, arrangement)
    flag = flags._find_flag(arrangement, flag_id)
    requested = _requested_lines(arrangement, flag, line_ids)
    run = translation.run_contract_turn(
        client,
        session_id=session_id,
        prompt=build_rewording_prompt(psalm_id, arrangement, flag, requested),
        validator=REWORDING_VALIDATOR,
        kind=KIND_REWORDING,
        psalm_id=psalm_id,
        layer=arrangement["layer"],
        prompt_template_version=REWORDING_TEMPLATE_VERSION,
    )
    result = _result(run)
    if run["status"] != translation.RUN_COMPLETED:
        return result
    proposals = run["payload"]["proposals"]
    # The words Codex was shown: the setting as it was when the prompt was built.
    shown = {line["line_id"]: line["text"] for _s, line in flags._written_lines(arrangement)}
    error = _rewording_error(requested, shown, proposals) or _changed_error(
        psalm_id, arrangement_id, {line_id: shown[line_id] for line_id in requested}
    )
    if error:
        return _invalid(result, error)
    result["view"] = flags.store_proposals(
        psalm_id,
        arrangement_id,
        flag_id,
        run_id=run["run_id"],
        proposals=[
            {**proposal, "previous_text": shown[proposal["line_id"]]} for proposal in proposals
        ],
        created_by=created_by,
    )
    return result
