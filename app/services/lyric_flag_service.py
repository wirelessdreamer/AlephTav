"""Copyright flags on a song setting's lyrics, and rewording a line with its reason.

A music service can refuse a setting's lyrics as copyrighted. The flag is recorded
with every written line as it was sent, the likely causes found for it, and the
rewordings proposed. A line's words then change only through a rewording that says
why: the old words, the new, the reason and the flag it answers stay on the line.

Every change goes through the song setting's audited mutation, so each one leaves
an audit record. Codex is not called here; its service stores what it found through
``store_analysis`` and ``store_proposals``.
"""

from __future__ import annotations

import re
from typing import Any

from app.core.errors import NotFoundError, ValidationError
from app.services import arrangement_service as arrangements
from app.services import registry_service

REWORD_REASONS: dict[str, str] = {
    "too_close": "Too close to existing text",
    "singability": "Singability / meter",
    "fidelity": "Fidelity / meaning",
    "review_request": "Briefing / reviewer request",
}
FLAG_STATUSES = ("open", "accepted", "flagged_again")

#: Archaic forms mapped to modern ones, so a modernised KJV line still matches.
_ARCHAIC = {
    "thee": "you",
    "thou": "you",
    "thy": "your",
    "thine": "your",
    "hath": "has",
    "hast": "have",
    "art": "are",
    "doth": "does",
    "shalt": "shall",
    "wilt": "will",
    "ye": "you",
}
#: A revision keeps the flag's finding for its line, cut to this many characters.
_FINDING_LENGTH = 300
_FINDING_KEYS = ("line_id", "risk", "resembles", "basis", "closeness", "evidence", "direction")


# -- Local overlap with the public-domain translations ---------------------------------


def _words(text: str) -> list[str]:
    """Lowercase words, archaic forms modernised."""
    return [_ARCHAIC.get(word, word) for word in re.findall(r"[a-z]+(?:'[a-z]+)?", text.lower())]


def _longest_run(line: list[str], verse: list[str]) -> tuple[int, int]:
    """Length of the longest word run the two share, and where it ends in ``line``."""
    best = (0, 0)
    previous = [0] * (len(verse) + 1)
    for i, word in enumerate(line, 1):
        current = [0] * (len(verse) + 1)
        for j, other in enumerate(verse, 1):
            if word == other:
                current[j] = previous[j - 1] + 1
                if current[j] > best[0]:
                    best = (current[j], i)
        previous = current
    return best


def _risk(run: int, ratio: float) -> str:
    if run >= 6 or (ratio >= 0.75 and run >= 3):
        return "high"
    if run >= 4:
        return "medium"
    return "low"


def public_domain_overlap(psalm_id: str, text: str) -> dict[str, Any] | None:
    """The verse of a public-domain translation the line shares the longest word run with.

    None when there is no witness text for the psalm, or the line has no words.
    """
    words = _words(text)
    if not words:
        return None
    psalm_number = int(psalm_id[2:])
    best: tuple[int, float, str, int, int] | None = None  # run, ratio, source, verse, end
    for source in registry_service.PUBLIC_DOMAIN_WITNESS_SOURCES:
        witness = registry_service._load_public_domain_witness_map(source["source_id"])
        for (number, verse), verse_text in witness.items():
            if number != psalm_number:
                continue
            run, end = _longest_run(words, _words(verse_text))
            ratio = run / len(words)
            if best is None or (run, ratio) > best[:2]:
                best = (run, ratio, source["versionTitle"], verse, end)
    if best is None:
        return None
    run, ratio, title, verse, end = best
    return {
        "source": title,
        "verse": verse,
        "shared": " ".join(words[end - run : end]),
        "words": run,
        "ratio": round(ratio, 2),
        "risk": _risk(run, ratio),
    }


# -- Lookups -------------------------------------------------------------------------


def _find_flag(arrangement: dict[str, Any], flag_id: str) -> dict[str, Any]:
    for flag in arrangement.get("lyric_flags", []):
        if flag["flag_id"] == flag_id:
            return flag
    raise NotFoundError(f"Lyric flag not found: {flag_id}")


def _find_proposal(flag: dict[str, Any], proposal_id: str) -> dict[str, Any]:
    for proposal in flag["proposals"]:
        if proposal["proposal_id"] == proposal_id:
            return proposal
    raise NotFoundError(f"Proposal not found: {proposal_id}")


def _written_lines(arrangement: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """(section, line) for every written line, in the order written."""
    return [(section, line) for section in arrangement["sections"] for line in section["lines"]]


def _as_sent(flag: dict[str, Any], line_id: str, text: str | None) -> bool:
    """Whether the line still has the words the flag sent.

    What the analysis found is about those words. A reworded line no longer has them,
    and a removed line's id can be given to a new line.
    """
    return any(line["line_id"] == line_id and line["text"] == text for line in flag["lines"])


def _next_flag_id(arrangement: dict[str, Any]) -> str:
    return arrangements._next_id(
        "flg.", [flag["flag_id"] for flag in arrangement.get("lyric_flags", [])]
    )


def _next_proposal_id(arrangement: dict[str, Any]) -> str:
    return arrangements._next_id(
        "prp.",
        [
            proposal["proposal_id"]
            for flag in arrangement.get("lyric_flags", [])
            for proposal in flag["proposals"]
        ],
    )


def _next_revision_id(arrangement: dict[str, Any]) -> str:
    return arrangements._next_id(
        "rev.",
        [
            revision["revision_id"]
            for _section, line in _written_lines(arrangement)
            for revision in line.get("revisions", [])
        ],
    )


def _required(value: str, message: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError(message)
    return cleaned


# -- Reporting and resolving a flag ---------------------------------------------------


def _new_flag(
    psalm_id: str,
    arrangement: dict[str, Any],
    flag_id: str,
    *,
    service: str,
    message: str,
    created_by: str,
    previous_flag_id: str | None,
) -> dict[str, Any]:
    """An open flag with a snapshot of every written line and its local overlap."""
    return {
        "flag_id": flag_id,
        "service": service,
        "message": message,
        "status": "open",
        "previous_flag_id": previous_flag_id,
        "reported_by": created_by,
        "reported_at": arrangements._now(),
        "lines": [
            {
                "line_id": line["line_id"],
                "section_label": section["label"],
                "text": line["text"],
                "overlap": public_domain_overlap(psalm_id, line["text"]),
            }
            for section, line in _written_lines(arrangement)
        ],
        "analysis": None,
        "proposals": [],
        "resolution": None,
    }


def report_flag(
    psalm_id: str,
    arrangement_id: str,
    *,
    message: str,
    created_by: str,
    service: str = "suno",
    previous_flag_id: str | None = None,
) -> dict[str, Any]:
    """Record that a service refused the lyrics, with the lines as they were sent."""
    message = _required(message, "Paste the message the service showed")
    service = _required(service, "Name the service that flagged the lyrics")
    flag_id = _next_flag_id(arrangements.get_arrangement(psalm_id, arrangement_id))

    def apply(arrangement: dict[str, Any], _psalm: dict[str, Any]) -> None:
        if previous_flag_id is not None:
            _find_flag(arrangement, previous_flag_id)
        flag = _new_flag(
            psalm_id,
            arrangement,
            flag_id,
            service=service,
            message=message,
            created_by=created_by,
            previous_flag_id=previous_flag_id,
        )
        arrangement.setdefault("lyric_flags", []).append(flag)

    view = arrangements._mutate(
        psalm_id,
        arrangement_id,
        apply,
        f"Report lyric flag {flag_id}",
        f"{service}: {message}",
        created_by,
    )
    return {"flag_id": flag_id, "view": view}


def resolve_flag(
    psalm_id: str,
    arrangement_id: str,
    flag_id: str,
    *,
    outcome: str,
    created_by: str,
    note: str = "",
    message: str | None = None,
    service: str | None = None,
) -> dict[str, Any]:
    """Close an open flag: the service accepted the lyrics, or flagged them again.

    Flagged again opens a new flag linked to this one, in the same audited change.
    """
    if outcome not in FLAG_STATUSES[1:]:
        raise ValidationError("A flag is resolved as accepted or flagged_again")
    again = outcome == "flagged_again"
    new_message = _required(message or "", "Paste the message the service showed") if again else ""
    next_flag_id = (
        _next_flag_id(arrangements.get_arrangement(psalm_id, arrangement_id)) if again else None
    )

    def apply(arrangement: dict[str, Any], _psalm: dict[str, Any]) -> None:
        flag = _find_flag(arrangement, flag_id)
        if flag["status"] != "open":
            raise ValidationError("This flag is already resolved")
        if next_flag_id is not None:
            new_flag = _new_flag(
                psalm_id,
                arrangement,
                next_flag_id,
                service=(service or "").strip() or flag["service"],
                message=new_message,
                created_by=created_by,
                previous_flag_id=flag_id,
            )
            arrangement["lyric_flags"].append(new_flag)
        flag["status"] = outcome
        flag["resolution"] = {
            "outcome": outcome,
            "note": note.strip(),
            "next_flag_id": next_flag_id,
            "resolved_by": created_by,
            "resolved_at": arrangements._now(),
        }

    view = arrangements._mutate(
        psalm_id,
        arrangement_id,
        apply,
        f"Resolve lyric flag {flag_id}: {'flagged again' if again else 'accepted'}",
        note.strip() or new_message,
        created_by,
    )
    return {"flag_id": next_flag_id or flag_id, "view": view}


# -- Rewording a line -------------------------------------------------------------------


def _finding(flag: dict[str, Any], line_id: str, text: str) -> str | None:
    """The flag's analysis finding for the line, in one short sentence.

    None unless the line, worded ``text``, still has the words the flag sent.
    """
    if not _as_sent(flag, line_id, text):
        return None
    findings = (flag.get("analysis") or {}).get("findings", [])
    found = next((f for f in findings if f["line_id"] == line_id), None)
    if found is None:
        return None
    text = f"{found['risk']}: {found['resembles']} ({found['closeness']}) — {found['direction']}"
    return text[:_FINDING_LENGTH]


def _reword(
    psalm_id: str,
    arrangement: dict[str, Any],
    line_id: str,
    *,
    text: str,
    reason: str,
    note: str,
    created_by: str,
    flag_id: str | None,
    proposal: dict[str, Any] | None,
    summary: str,
) -> dict[str, Any]:
    """Change a line's words, keeping the old ones and the reason on the line.

    Shared by ``reword_line`` and ``accept_proposal`` so both leave the same record.
    """
    if reason not in REWORD_REASONS:
        raise ValidationError(f"Choose a reason: {', '.join(REWORD_REASONS)}")
    note = _required(note, "Say why the line is reworded")
    text = _required(text, "A line needs text")
    section, line = arrangements._find_line(arrangement, line_id)
    previous = line["text"]
    if text == previous:
        raise ValidationError("The new wording is the same as the old")
    finding = _finding(_find_flag(arrangement, flag_id), line_id, previous) if flag_id else None
    accepted_id = proposal["proposal_id"] if proposal else None
    revision = {
        "previous_text": previous,
        "text": text,
        "reason": reason,
        "note": note,
        "flag_id": flag_id,
        "proposal_id": accepted_id,
        "proposed_text": proposal["text"] if proposal and proposal["text"] != text else None,
        "run_id": proposal["run_id"] if proposal else None,
        "finding": finding,
        "overlap": public_domain_overlap(psalm_id, text),
        "created_by": created_by,
    }

    def apply(arrangement: dict[str, Any], _psalm: dict[str, Any]) -> None:
        _section, line = arrangements._find_line(arrangement, line_id)
        revision_id = _next_revision_id(arrangement)
        line.setdefault("revisions", []).append(
            {"revision_id": revision_id, **revision, "created_at": arrangements._now()}
        )
        line["text"] = text
        # What was approved changed, as in update_line.
        line["approvals"] = []
        for flag in arrangement.get("lyric_flags", []):
            for item in flag["proposals"]:
                if item["line_id"] == line_id and item["status"] == "open":
                    item["status"] = (
                        "accepted" if item["proposal_id"] == accepted_id else "superseded"
                    )

    rationale = f"{note}\nWas: {previous}\nNow: {text}" + (f"\nFlag: {flag_id}" if flag_id else "")
    return arrangements._mutate(
        psalm_id,
        arrangement["arrangement_id"],
        apply,
        f"{summary} {line_id} ({section['label']})",
        rationale,
        created_by,
    )


def reword_line(
    psalm_id: str,
    arrangement_id: str,
    line_id: str,
    *,
    text: str,
    reason: str,
    note: str,
    created_by: str,
    flag_id: str | None = None,
) -> dict[str, Any]:
    """Change a sung line's words, saying why. The old words stay on the line."""
    return _reword(
        psalm_id,
        arrangements.get_arrangement(psalm_id, arrangement_id),
        line_id,
        text=text,
        reason=reason,
        note=note,
        created_by=created_by,
        flag_id=flag_id,
        proposal=None,
        summary="Reword line",
    )


def accept_proposal(
    psalm_id: str,
    arrangement_id: str,
    flag_id: str,
    proposal_id: str,
    *,
    note: str,
    created_by: str,
    reason: str = "too_close",
    text: str | None = None,
) -> dict[str, Any]:
    """Reword a line as Codex proposed, or as the reviewer edited the proposal."""
    arrangement = arrangements.get_arrangement(psalm_id, arrangement_id)
    proposal = _find_proposal(_find_flag(arrangement, flag_id), proposal_id)
    if proposal["status"] != "open":
        raise ValidationError(f"This proposal is already {proposal['status']}")
    _section, line = arrangements._find_line(arrangement, proposal["line_id"])
    if line["text"] != proposal["previous_text"]:
        raise ValidationError("The line changed since Codex proposed this; propose again")
    return _reword(
        psalm_id,
        arrangement,
        proposal["line_id"],
        text=(text or "").strip() or proposal["text"],
        reason=reason,
        note=note,
        created_by=created_by,
        flag_id=flag_id,
        proposal=proposal,
        summary="Accept reworded line",
    )


# -- What Codex found ------------------------------------------------------------------


def store_analysis(
    psalm_id: str,
    arrangement_id: str,
    flag_id: str,
    *,
    run_id: str,
    summary: str,
    findings: list[dict[str, Any]],
    created_by: str,
) -> dict[str, Any]:
    """Keep the likely causes of a flag. Findings for lines not in the flag are dropped."""

    def apply(arrangement: dict[str, Any], _psalm: dict[str, Any]) -> None:
        flag = _find_flag(arrangement, flag_id)
        sent = {line["line_id"] for line in flag["lines"]}
        flag["analysis"] = {
            "run_id": run_id,
            "analysed_at": arrangements._now(),
            "analysed_by": created_by,
            "summary": summary,
            "findings": [
                {key: finding[key] for key in _FINDING_KEYS}
                for finding in findings
                if finding["line_id"] in sent
            ],
        }

    return arrangements._mutate(
        psalm_id,
        arrangement_id,
        apply,
        f"Analyse lyric flag {flag_id}",
        f"{summary}\nRun: {run_id}",
        created_by,
    )


def store_proposals(
    psalm_id: str,
    arrangement_id: str,
    flag_id: str,
    *,
    run_id: str,
    proposals: list[dict[str, Any]],
    created_by: str,
) -> dict[str, Any]:
    """Keep Codex's proposed rewordings. They replace earlier open ones for the same lines.

    Each proposal carries ``previous_text``, the words Codex was shown. A line edited while
    Codex worked then no longer matches it, and accepting the proposal is refused.
    """

    def apply(arrangement: dict[str, Any], _psalm: dict[str, Any]) -> None:
        flag = _find_flag(arrangement, flag_id)
        line_ids = {proposal["line_id"] for proposal in proposals}
        for other in arrangement.get("lyric_flags", []):
            for item in other["proposals"]:
                if item["line_id"] in line_ids and item["status"] == "open":
                    item["status"] = "superseded"
        for proposal in proposals:
            _section, line = arrangements._find_line(arrangement, proposal["line_id"])
            flag["proposals"].append(
                {
                    "proposal_id": _next_proposal_id(arrangement),
                    "line_id": line["line_id"],
                    "run_id": run_id,
                    "previous_text": proposal["previous_text"],
                    "text": _required(proposal["text"], "A proposed line needs text"),
                    "rationale": str(proposal.get("rationale", "")).strip(),
                    "status": "open",
                    "created_by": created_by,
                    "created_at": arrangements._now(),
                }
            )

    return arrangements._mutate(
        psalm_id,
        arrangement_id,
        apply,
        f"Propose rewording for {flag_id}",
        f"{len(proposals)} line(s) from run {run_id}",
        created_by,
    )
