"""Codex translation sessions, runs and evidence assembly (FR-3, FR-4, FR-5, FR-6).

A translation session maps one-to-one onto a Codex thread. Only opaque local
metadata is persisted -- never authentication payloads, tokens, or login URLs.

Codex output is validated against the generation contract before anything is
saved. A failed run is preserved as an auditable error and no rendering is
created; a successful run creates renderings as ``proposed`` only.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from jsonschema import Draft202012Validator

from app.core.config import get_settings
from app.core.errors import GenerationError, LicensePolicyError, NotFoundError, ValidationError
from app.llm.strict_schema import strict_output_schema
from app.services import (
    audit_service,
    generation_service,
    generation_source_policy_service,
    registry_service,
    rendering_service,
    source_basis_service,
)
from app.services import (
    codex_app_server_service as codex,
)
from app.services import (
    comparison_assessment_service as comparisons,
)
from app.services import (
    psalm_translations_service as translations,
)

PROMPT_TEMPLATE_VERSION = "codex-translation-v5"
#: Reasoning effort asked of Codex for AlephTav's turns, rather than whatever the user's
#: Codex config uses for coding. A six-verse passage at the highest setting never came
#: back; the same turn at "high" finished in about two minutes with every verse.
TURN_EFFORT = "high"
PASSAGE_TEMPLATE_VERSION = "codex-passage-v4"

RUN_RUNNING = "running"
RUN_COMPLETED = "completed"
RUN_FAILED = "failed"
RUN_CANCELLED = "cancelled"
RUN_INVALID_OUTPUT = "invalid_output"

#: Run kinds. A run is produced by exactly one pass.
KIND_TRANSLATION = "translation"
KIND_ANALYSIS = "analysis"

#: Fields never written to the session store, even if Codex returns them.
_CREDENTIAL_KEYS = frozenset(
    {"accessToken", "refreshToken", "access_token", "refresh_token", "authUrl", "loginUrl", "token"}
)


def _store_path():
    return get_settings().caches_dir / "codex_sessions.json"


def _read_store() -> dict[str, Any]:
    path = _store_path()
    if not path.exists():
        return {"sessions": {}, "runs": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:  # pragma: no cover - corrupt cache is rebuildable
        return {"sessions": {}, "runs": {}}
    data.setdefault("sessions", {})
    data.setdefault("runs", {})
    return data


def _write_store(store: dict[str, Any]) -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(store, indent=2, sort_keys=True), encoding="utf-8")


def _scrub(payload: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in payload.items() if k not in _CREDENTIAL_KEYS}


def _now() -> str:
    return datetime.now(UTC).isoformat()


# -- Sessions (FR-3) -------------------------------------------------------


def create_session(
    client: codex.CodexAppServerClient,
    psalm_id: str | None,
    unit_id: str | None = None,
    layer: str = "literal",
    model: str = "",
    purpose: str = "translation",
    base_instructions: str | None = None,
    translation_id: str | None = None,
) -> dict[str, Any]:
    """Open a Codex thread for one translation of a psalm.

    A thread carries its earlier turns as context, so it never works on two
    translations: the English of one would leak into the other.
    """
    if psalm_id is not None:
        translations.require(psalm_id, translation_id)
    thread_id = client.start_thread(base_instructions=base_instructions)
    session = {
        "session_id": f"cxs.{uuid.uuid4().hex[:12]}",
        "thread_id": thread_id,
        "current_turn_id": None,
        "model": model,
        "provider": codex.PROVIDER_NAME,
        "provider_version": codex.CLIENT_VERSION,
        "purpose": purpose,
        "psalm_id": psalm_id,
        "translation_id": translation_id,
        "unit_id": unit_id,
        "layer": layer,
        "prompt_template_version": PROMPT_TEMPLATE_VERSION,
        "started_at": _now(),
        "completed_at": None,
        "status": "open",
    }
    store = _read_store()
    store["sessions"][session["session_id"]] = session
    _write_store(store)
    return session


def get_session(session_id: str) -> dict[str, Any]:
    session = _read_store()["sessions"].get(session_id)
    if session is None:
        raise NotFoundError(f"Codex session not found: {session_id}")
    return session


def session_translation(session_id: str) -> str | None:
    """The translation a session works on; None for the psalm's main translation."""
    return get_session(session_id).get("translation_id")


def list_sessions(psalm_id: str | None = None) -> list[dict[str, Any]]:
    sessions = list(_read_store()["sessions"].values())
    if psalm_id:
        sessions = [s for s in sessions if s["psalm_id"] == psalm_id]
    return sorted(sessions, key=lambda s: s["started_at"])


def interrupt_session(client: codex.CodexAppServerClient, session_id: str) -> dict[str, Any]:
    """Stop the turn a session is running, if any. The request waiting on it then fails."""
    session = get_session(session_id)
    active = client.active_turn
    if active is None or active[0] != session["thread_id"]:
        return {"session_id": session_id, "interrupted": False}
    client.interrupt(*active)
    return {"session_id": session_id, "interrupted": True}


def resume_session(client: codex.CodexAppServerClient, session_id: str) -> dict[str, Any]:
    """Resume a psalm's translation thread without restating the policy."""
    session = get_session(session_id)
    client.resume_thread(session["thread_id"])
    session["status"] = "open"
    store = _read_store()
    store["sessions"][session_id] = session
    _write_store(store)
    return session


# -- Per-psalm translation guidance ---------------------------------------

GUIDANCE_KEY = "translation_guidance"


def get_guidance(psalm_id: str, translation_id: str | None = None) -> str:
    """The translator's standing direction for one translation of this psalm.

    Stored on the psalm meta file so it is committed content, versioned and
    reviewable alongside the text it governs.
    """
    return translations.get_guidance(psalm_id, translation_id)


def generation_guidance(psalm_id: str, translation_id: str | None = None) -> str:
    """Editable guidance plus the independently saved briefing decisions."""
    from app.services import translation_context_service

    return "\n\n".join(
        filter(
            None,
            [
                get_guidance(psalm_id, translation_id),
                translation_context_service.briefing_instructions(psalm_id, translation_id),
            ],
        )
    )


def set_guidance(
    psalm_id: str,
    guidance: str,
    translation_id: str | None = None,
    *,
    briefing_annotations: list[dict[str, Any]] | None = None,
    created_by: str = "reviewer",
) -> dict[str, Any]:
    from app.services import translation_context_service

    cleaned = guidance.strip()
    notes = translation_context_service.validate_annotations(
        psalm_id,
        translation_id,
        briefing_annotations or [],
    )
    translations.set_guidance(
        psalm_id,
        translation_id,
        cleaned,
        annotations=notes,
        created_by=created_by,
    )
    return {"psalm_id": psalm_id, "translation_id": translation_id, GUIDANCE_KEY: cleaned}


# -- Generation inputs (FR-4) ---------------------------------------------


def build_translation_prompt(
    unit_id: str,
    layer: str,
    candidate_count: int = 2,
    style_profile: str | None = None,
    meter_target: str | None = None,
    constraints: list[str] | None = None,
    translation_id: str | None = None,
) -> str:
    """Assemble only the evidence the task needs, as required by FR-4."""
    unit = generation_source_policy_service.model_unit(registry_service.load_unit(unit_id))

    literal = next(
        (r for r in unit.get("renderings", []) if r.get("layer") == "literal"),
        None,
    )
    locked = [
        f"  {r['layer']}: {r['text']}"
        for r in unit.get("renderings", [])
        if r.get("status") == "canonical"
        and r.get("layer") != layer
        and translations.shows_in(r, translation_id)
    ]

    guidance = generation_guidance(unit["psalm_id"], translation_id)

    sections = [
        "# Translation task",
        f"Unit: {unit_id}",
        # MT numbering is kept distinct so a superscription is never mistaken
        # for verse one.
        f"MT reference: {unit['ref']}",
        f"Display reference: {unit['ref']}",
        f"Required output layer: {layer}",
        f"Candidate count: {candidate_count}",
    ]
    if guidance:
        # The translator's own direction outranks the generic layer prompt.
        sections += [
            "",
            "## Translator guidance for this psalm (follow this above general style rules)",
            guidance,
        ]
    sections += [
        "",
        source_basis_service.generation_prompt_rules(layer, unit["psalm_id"]),
        "",
        f"## Layer instructions ({layer})",
        _layer_rules(layer),
        "",
        "## Hebrew source meaning",
        unit["source_hebrew"],
        "",
        "## Hebrew tokens (ordered)",
        _token_lines(unit),
    ]
    from app.services import greek_generation_service

    sections.append(greek_generation_service.prompt_evidence(unit["psalm_id"], [unit_id]))
    if literal is not None and layer != "literal":
        sections += ["", "## Literal baseline", f"  {literal['text']}"]
    if locked:
        sections += ["", "## Locked upstream layers", "\n".join(locked)]
    if style_profile:
        sections += ["", "## Style profile", f"  {style_profile}"]
    if meter_target:
        sections += ["", "## Singability / metrical adaptation target", f"  {meter_target}"]

    all_constraints = list(constraints or [])
    all_constraints.append("Return accuracy commentary in accuracy_note.")
    all_constraints.append("Return creative liberties in creative_liberties_note.")
    all_constraints.append("Do not alter the Hebrew source.")
    sections += ["", "## Constraints", "\n".join(f"  - {c}" for c in all_constraints)]
    return "\n".join(sections)


def _token_lines(unit: dict[str, Any]) -> str:
    unit = generation_source_policy_service.model_unit(unit)
    lines = []
    for token in unit.get("tokens", []):
        bits = [f"{token.get('token_id')}: {token.get('surface', '')}"]
        for key in ("lemma", "morphology", "gloss", "notes"):
            value = token.get(key)
            if value:
                bits.append(f"{key}={value}")
        lines.append("  " + " | ".join(str(b) for b in bits))
    return "\n".join(lines) if lines else "  (none recorded)"


def _layer_rules(layer: str) -> str:
    """The project's own rules for a layer, the same ones the local-model passes use.

    Codex runs outside the repository, so it cannot read these unless they are sent.
    """
    _, text = generation_service._load_prompt(layer)
    return text


def build_passage_prompt(
    psalm_id: str,
    unit_ids: list[str],
    layer: str,
    style_profile: str | None = None,
    meter_target: str | None = None,
    constraints: list[str] | None = None,
    translation_id: str | None = None,
) -> str:
    """One prompt for several units of a psalm, with the whole psalm as context.

    Translated a verse per turn, the model cannot see what follows or keep meter,
    recurring terms and parallelism consistent across verse boundaries.
    """
    psalm = registry_service.load_psalm(psalm_id)
    psalm = {
        **psalm,
        "units": [generation_source_policy_service.model_unit(unit) for unit in psalm["units"]],
    }
    units = {unit["unit_id"]: unit for unit in psalm["units"]}
    guidance = generation_guidance(psalm_id, translation_id)

    sections = [
        "# Translation task -- psalm passage",
        f"Psalm: {psalm_id} ({psalm.get('title', '')})",
        f"Required output layer: {layer}",
        f"Units to translate, in order: {', '.join(unit_ids)}",
        "",
        "Translate these units as one continuous passage rather than as separate verses:",
        "keep word choices, meter and imagery consistent from verse to verse, and let",
        "parallel lines answer each other. Return exactly one entry per unit, in the order",
        "listed, with one candidate unless the source limits below require an empty list.",
    ]
    if guidance:
        sections += [
            "",
            "## Translator guidance for this psalm (follow this above general style rules)",
            guidance,
        ]
    sections += [
        "",
        source_basis_service.generation_prompt_rules(layer, psalm_id),
        "",
        f"## Layer instructions ({layer})",
        _layer_rules(layer),
    ]

    from app.services import greek_generation_service

    sections.append(greek_generation_service.prompt_evidence(psalm_id, unit_ids))
    sections += ["", "## The whole psalm (units to translate are marked)"]
    for unit in psalm["units"]:
        target = unit["unit_id"] in unit_ids
        sections.append(f"  {unit['ref']} [{unit['unit_id']}]{' <- translate' if target else ''}")
        sections.append(f"    Hebrew: {unit['source_hebrew']}")
        current = comparisons.select_rendering(unit, layer, translation_id)
        if current is not None and not target:
            # Keeps a passage continuous with the verses already translated around it.
            sections.append(f"    Current {layer}: {current['text']}")

    for unit_id in unit_ids:
        unit = units[unit_id]
        sections += [
            "",
            f"## Evidence for {unit_id} ({unit['ref']})",
            "Hebrew tokens (ordered):",
            _token_lines(unit),
        ]
        literal = comparisons.select_rendering(unit, "literal", translation_id)
        if literal is not None and layer != "literal":
            sections += ["Literal baseline:", f"  {literal['text']}"]
        locked = [
            f"  {r['layer']}: {r['text']}"
            for r in unit.get("renderings", [])
            if r.get("status") == "canonical"
            and r.get("layer") != layer
            and translations.shows_in(r, translation_id)
        ]
        if locked:
            sections += ["Locked upstream layers:", *locked]

    if style_profile:
        sections += ["", "## Style profile", f"  {style_profile}"]
    if meter_target:
        sections += ["", "## Singability / metrical adaptation target", f"  {meter_target}"]

    all_constraints = list(constraints or [])
    all_constraints.append("Return accuracy commentary in accuracy_note.")
    all_constraints.append("Return creative liberties in creative_liberties_note.")
    all_constraints.append("Do not alter the Hebrew source.")
    sections += ["", "## Constraints", "\n".join(f"  - {c}" for c in all_constraints)]
    return "\n".join(sections)


# -- Runs (FR-5, FR-6) -----------------------------------------------------


def _save_run(run: dict[str, Any]) -> dict[str, Any]:
    store = _read_store()
    store["runs"][run["run_id"]] = run
    if run.get("session_id") and run["session_id"] in store["sessions"]:
        store["sessions"][run["session_id"]]["current_turn_id"] = run.get("turn_id")
    _write_store(store)
    return run


def get_run(run_id: str) -> dict[str, Any]:
    run = _read_store()["runs"].get(run_id)
    if run is None:
        raise NotFoundError(f"Codex run not found: {run_id}")
    return run


def _septuagint_basis_errors(payload: dict[str, Any]) -> list[dict[str, str]]:
    """Check Greek basis labels and resolve their exact, currently approved source."""
    if "candidates" in payload:
        entries = [("", payload)]
    else:
        entries = [(f"units/{i}/", item) for i, item in enumerate(payload.get("units", []))]
    errors: list[dict[str, str]] = []
    for prefix, entry in entries:
        for index, candidate in enumerate(entry.get("candidates", [])):
            basis = candidate["translation_basis"]
            problems: list[str] = []
            code = "invalid_source_basis"
            if basis["basis_type"] == "septuagint_greek_to_english":
                problems.extend(
                    flag["message"]
                    for flag in generation_service._source_basis_drift_flags(
                        basis, candidate["source_anchor"]
                    )
                )
            try:
                source_basis_service.require_generation_basis_available(
                    candidate, entry.get("unit_id")
                )
            except source_basis_service.GreekGenerationUnavailableError as error:
                code = "greek_generation_unavailable"
                problems.append(str(error))
            except LicensePolicyError as error:
                problems.append(str(error))
            if problems:
                errors.append(
                    {
                        "path": f"{prefix}candidates/{index}",
                        "message": "; ".join(problems),
                        "code": code,
                        "unit_id": entry.get("unit_id", ""),
                    }
                )
    return errors


def run_contract_turn(
    client: codex.CodexAppServerClient,
    session_id: str,
    prompt: str,
    validator: Any,
    kind: str,
    unit_id: str | None = None,
    layer: str | None = None,
    psalm_id: str | None = None,
    prompt_template_version: str = PROMPT_TEMPLATE_VERSION,
) -> dict[str, Any]:
    """Run one Codex turn against an arbitrary output contract.

    Shared by the translation and analysis passes: both need the same run
    record, the same failure preservation, and the same "validate before
    anything is written" discipline. ``kind`` tags the run so a caller cannot
    feed an analysis run to the translation saver, or the reverse.
    """
    session = get_session(session_id)
    # Named explicitly: left to itself Codex runs the model in the user's config.toml,
    # which the account may not be entitled to use. The account's default always is.
    model = session.get("model") or client.default_model() or ""
    run: dict[str, Any] = {
        "run_id": f"cxr.{uuid.uuid4().hex[:12]}",
        "kind": kind,
        "session_id": session_id,
        "thread_id": session["thread_id"],
        "turn_id": None,
        "unit_id": unit_id,
        "psalm_id": psalm_id or session.get("psalm_id"),
        "translation_id": session.get("translation_id"),
        "layer": layer,
        "provider": codex.PROVIDER_NAME,
        "model": model,
        "prompt_template_version": prompt_template_version,
        "started_at": _now(),
        "completed_at": None,
        "status": RUN_RUNNING,
        "events": [],
        "denied_events": [],
        "validation": None,
        "payload": None,
        "error": None,
    }
    if run["psalm_id"] and kind in {KIND_TRANSLATION, "briefing", "rebuild", "rewording"}:
        from app.services import translation_context_service

        run["translation_context"] = translation_context_service.capture(
            run["psalm_id"],
            run["translation_id"],
        )
    if run["psalm_id"]:
        from app.services import greek_generation_service

        greek_context = greek_generation_service.context(run["psalm_id"])
        if greek_context:
            run["greek_generation_source"] = {
                key: value for key, value in greek_context.items() if key != "by_mt_unit"
            }
    _save_run(run)

    before = len(client.notifications)
    try:
        result = client.run_turn(
            thread_id=session["thread_id"],
            text=prompt,
            output_schema=strict_output_schema(validator.schema),
            model=model or None,
            effort=TURN_EFFORT,
        )
    except GenerationError as error:
        run["status"] = RUN_FAILED
        run["error"] = str(error)
        run["completed_at"] = _now()
        run["events"] = [_scrub(n) for n in client.notifications[before:]]
        run["denied_events"] = list(client.denied_events)
        return _save_run(run)

    run["turn_id"] = result.get("turn_id")
    run["events"] = [_scrub(n) for n in client.notifications[before:]]
    run["denied_events"] = list(client.denied_events)
    run["completed_at"] = _now()

    try:
        payload = json.loads(result.get("text") or "")
    except json.JSONDecodeError:
        run["status"] = RUN_INVALID_OUTPUT
        run["error"] = "Codex returned output that was not valid JSON."
        return _save_run(run)

    errors = sorted(validator.iter_errors(payload), key=lambda e: list(e.path))
    if errors:
        # Preserve the failed run as an auditable error; create nothing.
        run["status"] = RUN_INVALID_OUTPUT
        run["validation"] = [
            {"path": "/".join(str(p) for p in error.path), "message": error.message}
            for error in errors
        ]
        run["error"] = "Codex output failed the contract."
        return _save_run(run)

    blurred = _septuagint_basis_errors(payload) if kind in {KIND_TRANSLATION, "rebuild"} else []
    if blurred:
        run["validation"] = blurred
        unavailable = any(error["code"] == "greek_generation_unavailable" for error in blurred)
        message = (
            "The requested Greek source is not currently approved or available for generation. "
            "Your briefing answers remain saved."
            if unavailable
            else "Greek source verification failed: "
            + "; ".join(f"{error['unit_id']}: {error['message']}" for error in blurred[:2])
        )
        blocked = {error["unit_id"] for error in blurred}
        # A bad unit must not discard independent, fully validated Hebrew units.
        kept = [item for item in payload.get("units", []) if item["unit_id"] not in blocked]
        if kept and kind == KIND_TRANSLATION:
            run["source_failures"] = [
                {"unit_id": unit_id, "error": message}
                for unit_id in dict.fromkeys(error["unit_id"] for error in blurred)
            ]
            payload = {**payload, "units": kept}
        else:
            run["status"] = RUN_INVALID_OUTPUT
            run["error"] = message
            return _save_run(run)

    run["status"] = RUN_COMPLETED
    run["payload"] = payload
    return _save_run(run)


def run_translation_turn(
    client: codex.CodexAppServerClient,
    session_id: str,
    unit_id: str,
    layer: str,
    candidate_count: int = 2,
    style_profile: str | None = None,
    meter_target: str | None = None,
    constraints: list[str] | None = None,
) -> dict[str, Any]:
    prompt = build_translation_prompt(
        unit_id,
        layer,
        candidate_count=candidate_count,
        style_profile=style_profile,
        meter_target=meter_target,
        constraints=constraints,
        translation_id=session_translation(session_id),
    )
    return run_contract_turn(
        client,
        session_id=session_id,
        prompt=prompt,
        validator=generation_service.OUTPUT_VALIDATOR,
        kind=KIND_TRANSLATION,
        unit_id=unit_id,
        layer=layer,
    )


def fill_comparison_row(
    client: codex.CodexAppServerClient,
    session_id: str,
    unit_id: str,
    english_layer: str = "lyric",
    created_by: str = "codex",
    style_profile: str | None = None,
    meter_target: str | None = None,
    constraints: list[str] | None = None,
) -> dict[str, Any]:
    """Generate the renderings for one comparison row.

    Produces a literal baseline when the unit lacks one, then the chosen English
    layer. It deliberately does NOT write a ComparisonAssessment: the accuracy
    verdict is the analysis pass's job, and letting a translating model stamp its
    own ``literalness`` onto the Accuracy column is the model grading its own
    work. Everything lands as ``proposed``.
    """
    unit = registry_service.load_unit(unit_id)
    result: dict[str, Any] = {
        "unit_id": unit_id,
        "status": RUN_COMPLETED,
        "run_ids": [],
        "rendering_ids": [],
        "assessment": None,
        "error": None,
    }

    layers: list[str] = []
    if not any(r.get("layer") == "literal" for r in unit.get("renderings", [])):
        layers.append("literal")
    layers.append(english_layer)

    for layer in layers:
        run = run_translation_turn(
            client,
            session_id=session_id,
            unit_id=unit_id,
            layer=layer,
            candidate_count=1,
            style_profile=style_profile,
            meter_target=meter_target,
            constraints=constraints,
        )
        result["run_ids"].append(run["run_id"])
        if run["status"] != RUN_COMPLETED:
            result["status"] = run["status"]
            result["error"] = run.get("error")
            return result
        created = save_run_candidates(run["run_id"], created_by=created_by)
        result["rendering_ids"].extend(item["rendering_id"] for item in created)

    return result


#: A passage turn returns the generation contract once per unit.
PASSAGE_VALIDATOR = Draft202012Validator(
    {
        "type": "object",
        "required": ["psalm_id", "layer", "units"],
        "additionalProperties": False,
        "properties": {
            "psalm_id": {"type": "string"},
            "layer": {"type": "string"},
            "units": {
                "type": "array",
                "minItems": 1,
                "items": {
                    key: value
                    for key, value in generation_service.OUTPUT_VALIDATOR.schema.items()
                    if key != "$schema"
                },
            },
        },
    }
)


def fill_psalm_passage(
    client: codex.CodexAppServerClient,
    session_id: str,
    psalm_id: str,
    unit_ids: list[str],
    english_layer: str = "lyric",
    created_by: str = "codex",
    style_profile: str | None = None,
    meter_target: str | None = None,
    constraints: list[str] | None = None,
) -> dict[str, Any]:
    """Generate the renderings for several comparison rows in one turn per layer.

    As in :func:`fill_comparison_row`, units without a literal baseline get one
    first, nothing is assessed, and everything lands as ``proposed``. Units the
    reply leaves out are listed in ``failed_units``; the others are still saved.
    """
    psalm_unit_ids = registry_service.load_psalm_meta(psalm_id).get("unit_ids", [])
    outside = [unit_id for unit_id in unit_ids if unit_id not in psalm_unit_ids]
    if not unit_ids or outside:
        raise ValidationError(
            f"A passage needs units from {psalm_id}; got {', '.join(outside) or 'none'}"
        )

    result: dict[str, Any] = {
        "psalm_id": psalm_id,
        "status": RUN_COMPLETED,
        "run_ids": [],
        "rendering_ids": [],
        "failed_units": [],
        "error": None,
    }
    lacking_literal = [
        unit_id
        for unit_id in unit_ids
        if not any(
            r.get("layer") == "literal"
            for r in registry_service.load_unit(unit_id).get("renderings", [])
        )
    ]
    failures: dict[str, str] = {}

    for layer, targets in (("literal", lacking_literal), (english_layer, unit_ids)):
        targets = [unit_id for unit_id in targets if unit_id not in failures]
        if not targets:
            continue
        run = run_contract_turn(
            client,
            session_id=session_id,
            prompt=build_passage_prompt(
                psalm_id,
                targets,
                layer,
                style_profile,
                meter_target,
                constraints,
                translation_id=session_translation(session_id),
            ),
            validator=PASSAGE_VALIDATOR,
            kind=KIND_TRANSLATION,
            layer=layer,
            psalm_id=psalm_id,
            prompt_template_version=PASSAGE_TEMPLATE_VERSION,
        )
        result["run_ids"].append(run["run_id"])
        if run["status"] != RUN_COMPLETED:
            result["status"] = run["status"]
            result["error"] = run.get("error")
            return result

        for failure in run.get("source_failures", []):
            failures[failure["unit_id"]] = failure["error"]

        answered: dict[str, dict[str, Any]] = {}
        for item in run["payload"]["units"]:
            answered.setdefault(item["unit_id"], item)
        for unit_id in targets:
            item = answered.get(unit_id)
            if item is None or not item["candidates"]:
                failures.setdefault(
                    unit_id,
                    f"Codex returned no {layer} rendering for this unit. If a saved choice "
                    "requires Greek, the exact approved Greek source anchor is required. "
                    "Your saved answer has not been changed.",
                )
                continue
            for candidate in item["candidates"]:
                rendering = _create_rendering(run, unit_id, candidate, created_by)
                result["rendering_ids"].append(rendering["rendering_id"])

    result["failed_units"] = [
        {"unit_id": unit_id, "error": error} for unit_id, error in failures.items()
    ]
    return result


def cancel_run(client: codex.CodexAppServerClient, run_id: str) -> dict[str, Any]:
    run = get_run(run_id)
    if run["status"] == RUN_RUNNING and run.get("turn_id"):
        client.interrupt(run["thread_id"], str(run["turn_id"]))
    run["status"] = RUN_CANCELLED
    run["completed_at"] = _now()
    return _save_run(run)


def save_run_candidates(run_id: str, created_by: str = "codex") -> list[dict[str, Any]]:
    """Create renderings from a completed run.

    FR-6: Codex output always enters as ``proposed``. It can never be canonical,
    promote itself, or write content files directly -- creation still goes
    through rendering_service so an audit record is written.
    """
    run = get_run(run_id)
    if run.get("kind", KIND_TRANSLATION) != KIND_TRANSLATION:
        raise ValidationError(f"Run {run_id} is a {run.get('kind')} run; it produces no renderings")
    if run["status"] != RUN_COMPLETED or not run.get("payload"):
        raise ValidationError(f"Run {run_id} has no validated payload to save")
    if not run.get("unit_id"):
        raise ValidationError(f"Run {run_id} is a passage; its renderings were saved when it ran")
    for candidate in run["payload"].get("candidates", []):
        source_basis_service.require_generation_basis_available(candidate, run["unit_id"])

    return [
        _create_rendering(run, run["unit_id"], candidate, created_by)
        for candidate in run["payload"].get("candidates", [])
    ]


def _alignment_hints(candidate: dict[str, Any]) -> dict[str, list[str]]:
    """The candidate's hints, as provenance: which Hebrew tokens each part renders."""
    hints = [str(hint) for hint in candidate.get("alignment_hints") or [] if str(hint).strip()]
    return {"alignment_hints": hints} if hints else {}


def _create_rendering(
    run: dict[str, Any], unit_id: str, candidate: dict[str, Any], created_by: str
) -> dict[str, Any]:
    greek_source = source_basis_service.require_generation_basis_available(candidate, unit_id)
    return rendering_service.create_rendering(
        unit_id=unit_id,
        layer=run["layer"],
        text=candidate["text"],
        # Hard-coded, not taken from the payload: Codex cannot choose its
        # own status.
        status="proposed",
        rationale=candidate.get("rationale", "codex suggestion"),
        created_by=created_by,
        alignment_ids=None,
        drift_flags=candidate.get("drift_flags"),
        metrics=candidate.get("metrics"),
        grounding_confidence=candidate.get("grounding_confidence"),
        translation_basis=candidate.get("translation_basis"),
        source_anchor=candidate.get("source_anchor"),
        delivery_profile=candidate.get("delivery_profile"),
        variation_basis=candidate.get("variation_basis"),
        preserved_source_images=candidate.get("preserved_source_images"),
        differentiator=candidate.get("differentiator"),
        translation_id=run.get("translation_id"),
        provenance={
            "provider": codex.PROVIDER_NAME,
            "model": run.get("model", ""),
            "thread_id": run["thread_id"],
            "turn_id": run.get("turn_id"),
            "run_id": run["run_id"],
            "prompt_template_version": run["prompt_template_version"],
            # The guidance the prompt carried, so the table can tell when it has since changed.
            "guidance": (run.get("translation_context") or {}).get(
                "guidance",
                get_guidance(unit_id.split(".")[0], run.get("translation_id")),
            ),
            "translation_context": run.get("translation_context"),
            "generated_at": run.get("completed_at"),
            "contract_validated": True,
            **({"greek_generation_source": greek_source} if greek_source else {}),
            **_alignment_hints(candidate),
        },
    )


REVIEWED = ("canonical", "accepted_as_alternate")


def recover_alignment_hints(created_by: str = "codex-backfill") -> dict[str, int]:
    """Store on each literal Codex wrote the alignment hints its run returned with it.

    Literals saved before the hints were kept lost them, but the local run log can still
    hold the run: its candidate for the same unit with the same text carries them. Each
    recovery is audited on the unit. Reviewed renderings are left as they are.
    """
    runs = _read_store()["runs"]
    counts = {"recovered": 0, "already_kept": 0, "reviewed": 0, "not_in_log": 0}
    for summary in registry_service.list_psalm_summaries():
        for unit_id in registry_service.load_psalm_meta(summary["psalm_id"]).get("unit_ids", []):
            unit = registry_service.load_unit(unit_id)
            changed = False
            for rendering in unit.get("renderings", []):
                provenance = rendering.get("provenance") or {}
                if rendering.get("layer") != "literal" or not provenance.get("run_id"):
                    continue
                if provenance.get("alignment_hints"):
                    counts["already_kept"] += 1
                    continue
                if rendering.get("status") in REVIEWED:
                    counts["reviewed"] += 1
                    continue
                run = runs.get(provenance["run_id"]) or {}
                payload = run.get("payload") or {}
                candidates = [
                    candidate
                    for item in payload.get("units", [])
                    if item.get("unit_id") == unit_id
                    for candidate in item.get("candidates", [])
                ]
                if run.get("unit_id") == unit_id:
                    candidates += payload.get("candidates", [])
                hints = next(
                    (
                        _alignment_hints(candidate)
                        for candidate in candidates
                        if candidate.get("text") == rendering["text"]
                        and _alignment_hints(candidate)
                    ),
                    None,
                )
                if hints is None:
                    counts["not_in_log"] += 1
                    continue
                before = registry_service.file_hash(unit)
                provenance.update(hints)
                rendering["provenance"] = provenance
                audit_service.create_audit_record(
                    unit,
                    before_hash=before,
                    after_hash=registry_service.file_hash(unit),
                    summary="Record alignment hints",
                    rationale=f"Recovered from Codex run {provenance['run_id']}",
                    created_by=created_by,
                    entity_type="rendering",
                    entity_id=rendering["rendering_id"],
                )
                counts["recovered"] += 1
                changed = True
            if changed:
                registry_service.save_unit(unit)
    return counts


# -- Rebuilding a verse with its notes -----------------------------------------

REBUILD_TEMPLATE_VERSION = "codex-rebuild-v1"

#: The passage contract for one unit, plus the translator's account of each note.
REBUILD_VALIDATOR = Draft202012Validator(
    {
        "type": "object",
        "required": ["psalm_id", "layer", "units", "note_responses"],
        "additionalProperties": False,
        "properties": {
            **PASSAGE_VALIDATOR.schema["properties"],
            "note_responses": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["note_id", "response"],
                    "additionalProperties": False,
                    "properties": {
                        "note_id": {"type": "string"},
                        "response": {"type": "string", "minLength": 1},
                    },
                },
            },
        },
    }
)


def build_rebuild_prompt(
    unit_id: str,
    layer: str,
    notes: list[dict[str, Any]],
    translation_id: str | None = None,
) -> str:
    """The passage prompt for one verse, plus its current text and the reviewer's notes."""
    unit = registry_service.load_unit(unit_id)
    current = comparisons.select_rendering(unit, layer, translation_id)
    sections = [
        build_passage_prompt(unit["psalm_id"], [unit_id], layer, translation_id=translation_id),
        "",
        f"## The current {layer} for {unit_id} (you are revising this)",
        f"  {current['text']}" if current else "  (none yet: write it from the Hebrew)",
    ]
    if notes:
        sections += [
            "",
            "## Reviewer notes on this verse (follow these; they outrank the general style",
            "## rules, but never the Hebrew itself)",
            "Keep to the translator guidance for this psalm above (its meter, for one) unless",
            "a note explicitly asks otherwise.",
        ]
        for note in notes:
            sections.append(f"  [{note['note_id']}] {note['text']}")
            if note.get("quote"):
                sections.append(f'    (the reviewer is quoting: "{note["quote"]}")')
        sections += [
            "",
            "Revise the current rendering so it satisfies every note, and change as little",
            "else as the notes allow. In note_responses, give one entry per note id above,",
            "saying in one sentence what you changed for it, or why you could not.",
        ]
    else:
        sections += ["", "There are no reviewer notes for this layer; return note_responses: []."]
    return "\n".join(sections)


def rebuild_verse(
    client: codex.CodexAppServerClient,
    session_id: str,
    unit_id: str,
    english_layer: str = "lyric",
    layers: list[str] | None = None,
    created_by: str = "codex",
) -> dict[str, Any]:
    """Retranslate one verse with its open instruction notes, held for the reviewer.

    ``layers`` holds "literal" and/or "english". Every turn must succeed before
    anything is saved, so a failed rebuild leaves the verse exactly as it was.
    The new renderings are proposed and recorded as a *pending* rebuild, which
    keeps them out of the table until the reviewer accepts them.
    """
    from app.services import verse_notes_service

    unit = registry_service.load_unit(unit_id)
    translation_id = session_translation(session_id)
    if verse_notes_service.pending_rebuild(unit, translation_id) is not None:
        raise ValidationError("This verse already has a rebuild waiting for a decision")
    keys = [key for key in ("literal", "english") if key in (layers or ["english"])]
    if not keys:
        raise ValidationError('layers must include "literal" and/or "english"')

    result: dict[str, Any] = {
        "unit_id": unit_id,
        "status": RUN_COMPLETED,
        "run_ids": [],
        "rebuild": None,
        "error": None,
    }
    staged: list[tuple[dict[str, Any], dict[str, Any], str]] = []
    previous: dict[str, str | None] = {}
    note_ids: list[str] = []
    responses: dict[str, str] = {}

    for key in keys:
        layer = "literal" if key == "literal" else english_layer
        notes = verse_notes_service.open_instructions(unit, key, translation_id)
        current = comparisons.select_rendering(unit, layer, translation_id)
        previous[layer] = current["rendering_id"] if current else None
        run = run_contract_turn(
            client,
            session_id=session_id,
            prompt=build_rebuild_prompt(unit_id, layer, notes, translation_id),
            validator=REBUILD_VALIDATOR,
            kind=KIND_TRANSLATION,
            layer=layer,
            psalm_id=unit["psalm_id"],
            prompt_template_version=REBUILD_TEMPLATE_VERSION,
        )
        result["run_ids"].append(run["run_id"])
        if run["status"] != RUN_COMPLETED:
            result["status"] = run["status"]
            result["error"] = run.get("error")
            return result
        entry = next((item for item in run["payload"]["units"] if item["unit_id"] == unit_id), None)
        if entry is None or not entry["candidates"]:
            result["status"] = RUN_INVALID_OUTPUT
            result["error"] = f"Codex returned no {layer} rendering for {unit_id}"
            return result
        staged.append((run, entry["candidates"][0], layer))
        sent = {note["note_id"] for note in notes}
        for note in notes:
            if note["note_id"] not in note_ids:
                note_ids.append(note["note_id"])
        for item in run["payload"]["note_responses"]:
            if item["note_id"] in sent:
                responses.setdefault(item["note_id"], item["response"])

    rendering_ids = {
        layer: _create_rendering(run, unit_id, candidate, created_by)["rendering_id"]
        for run, candidate, layer in staged
    }
    result["rebuild"] = verse_notes_service.record_rebuild(
        unit_id,
        english_layer=english_layer,
        note_ids=note_ids,
        rendering_ids=rendering_ids,
        previous_rendering_ids=previous,
        note_responses=[{"note_id": k, "response": v} for k, v in responses.items()],
        run_ids=result["run_ids"],
        created_by=created_by,
        translation_id=translation_id,
    )
    return result


# -- Suggested renderings for a word ---------------------------------------------

SUGGEST_TEMPLATE_VERSION = "codex-word-suggestions-v4"
KIND_SUGGESTION = "word_suggestion"
MIN_SUGGESTIONS = 3
#: Room for the whole range of a word, so a reviewer can choose without asking again.
MAX_SUGGESTIONS = 20

SUGGEST_VALIDATOR = Draft202012Validator(
    {
        "type": "object",
        "required": ["suggestions"],
        "additionalProperties": False,
        "properties": {
            "suggestions": {
                "type": "array",
                "minItems": MIN_SUGGESTIONS,
                "maxItems": MAX_SUGGESTIONS,
                "items": {
                    "type": "object",
                    "required": ["text", "sense", "rationale", "fit", "line"],
                    "additionalProperties": False,
                    "properties": {
                        "text": {"type": "string", "minLength": 1},
                        "sense": {"type": "string"},
                        "rationale": {"type": "string"},
                        # How the choice sits under the psalm's guidance (its meter, say).
                        "fit": {"type": "string"},
                        # The verse line as it would read with the choice, for context.
                        "line": {"type": "string", "minLength": 1},
                    },
                },
            }
        },
    }
)


def _suggestions_path():
    return get_settings().caches_dir / "word_suggestions.json"


def _suggestion_key(
    unit_id: str, token_ids: list[str], layer: str, translation_id: str | None = None
) -> str:
    key = f"{unit_id}|{','.join(token_ids)}|{layer}"
    return f"{key}|{translation_id}" if translation_id else key


def _read_suggestions() -> dict[str, Any]:
    path = _suggestions_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:  # pragma: no cover - a cache, rebuildable
        return {}


def _with_freshness(entry: dict[str, Any], guidance: str) -> dict[str, Any]:
    """Choices made under different psalm guidance (another meter, say), or by an older
    prompt that offered a narrower range, are outdated."""
    reason = None
    if entry.get("guidance", "") != guidance:
        reason = "guidance"
    elif entry.get("template_version") != SUGGEST_TEMPLATE_VERSION:
        reason = "prompt"
    return {**entry, "outdated": reason is not None, "outdated_reason": reason}


def cached_suggestions(
    unit_id: str, token_ids: list[str], layer: str, translation_id: str | None = None
) -> dict[str, Any] | None:
    entry = _read_suggestions().get(_suggestion_key(unit_id, token_ids, layer, translation_id))
    if entry is None:
        return None
    return _with_freshness(entry, generation_guidance(unit_id.split(".")[0], translation_id))


def cached_suggestions_for_unit(
    unit_id: str, layer: str, translation_id: str | None = None
) -> list[dict[str, Any]]:
    """Every word of a unit that has choices for ``layer``, for the psalm-wide summary."""
    guidance = generation_guidance(unit_id.split(".")[0], translation_id)
    return [
        _with_freshness(entry, guidance)
        for entry in _read_suggestions().values()
        if entry.get("unit_id") == unit_id
        and entry.get("layer") == layer
        and entry.get("translation_id") == translation_id
    ]


def _readings_elsewhere(unit: dict[str, Any], token_ids: list[str], layer: str) -> list[str]:
    """How the corpus glosses each word in focus, here and wherever its lemma recurs in
    the Psalms, with the LXX, and this translation's own rendering of those verses."""
    unit = generation_source_policy_service.model_unit(unit)
    tokens = {token["token_id"]: token for token in unit.get("tokens", [])}
    lines: list[str] = []
    seen: set[str] = set()
    for token_id in token_ids:
        token = tokens[token_id]
        lemma = token.get("lemma") or token["surface"]
        if lemma in seen:
            continue
        seen.add(lemma)
        # (gloss, LXX) -> where the corpus reads the word that way
        readings: dict[tuple[str, str], list[str]] = {
            (token.get("display_gloss") or "?", token.get("greek") or ""): ["here"]
        }
        ours: list[str] = []
        refs = [
            *token.get("same_psalm_occurrence_refs", []),
            *token.get("corpus_occurrence_refs", []),
        ]
        for ref in dict.fromkeys(refs):
            try:
                context = comparisons.occurrence_context(token_id, ref, layer)
            except (NotFoundError, ValidationError):
                continue  # outside the Psalms, or a psalm this workspace does not hold
            for original in context["matches"]:
                match = generation_source_policy_service.model_token(original)
                key = (match.get("display_gloss") or "?", match.get("greek") or "")
                readings.setdefault(key, []).append(ref)
            if context["english_text"]:
                ours.append(f"    {ref}: {' / '.join(context['english_text'].splitlines())}")
        strong = f" ({token['strong']})" if token.get("strong") else ""
        lines.append(f"  {lemma}{strong}")
        for (gloss, greek), where in readings.items():
            lxx = f" (LXX {greek})" if greek else ""
            lines.append(f'    "{gloss}"{lxx}: {", ".join(where)}')
        if ours:
            lines += [f"  Our {layer} where it recurs:", *ours]
    return lines


def build_suggestion_prompt(
    unit_id: str, token_ids: list[str], layer: str, translation_id: str | None = None
) -> str:
    unit = generation_source_policy_service.model_unit(registry_service.load_unit(unit_id))
    tokens = {token["token_id"]: token for token in unit.get("tokens", [])}
    unknown = [token_id for token_id in token_ids if token_id not in tokens]
    if not token_ids or unknown:
        raise ValidationError(f"Tokens not in {unit_id}: {unknown or 'none given'}")

    focus = []
    for token_id in token_ids:
        token = tokens[token_id]
        bits = [f"{token_id}: {token['surface']}"]
        for key in ("transliteration", "lemma", "strong", "morph_readable", "display_gloss"):
            if token.get(key):
                bits.append(f"{key}={token[key]}")
        focus.append("  " + " | ".join(bits))

    guidance = generation_guidance(unit["psalm_id"], translation_id)
    sections = [
        "# Word choice task",
        f"Unit: {unit_id} ({unit['ref']})",
        f"Layer the choice is for: {layer}",
        "",
        "## Translator guidance for this psalm (every choice must work within it)",
        guidance or "(none set)",
        "",
        "## Hebrew",
        unit["source_hebrew"],
        "",
        "## The word(s) in focus",
        *focus,
    ]
    from app.services import greek_generation_service

    sections.append(greek_generation_service.prompt_evidence(unit["psalm_id"], [unit_id]))
    for shown in ("literal", layer):
        rendering = comparisons.select_rendering(unit, shown, translation_id)
        if rendering is not None:
            sections += ["", f"## Current {shown}", f"  {rendering['text']}"]
    word_notes = [
        note
        for assessment in unit.get("comparison_assessments", [])
        if assessment["status"] != "superseded"
        and translations.in_translation(assessment, translation_id)
        for note in assessment.get("word_notes", [])
        if set(note.get("token_ids", [])) & set(token_ids)
    ]
    if word_notes:
        note = word_notes[-1]
        sections += [
            "",
            "## What the latest analysis said about this word",
            f"  Lexical range: {note['lexical_gloss']}",
            f"  Rendered as: {note['rendered_as']} ({note['verdict']})",
            f"  {note['note']}",
        ]
    sections += [
        "",
        "## How the corpus reads the word(s), here and where they recur in the Psalms",
        *_readings_elsewhere(unit, token_ids, layer),
    ]
    earlier = cached_suggestions(unit_id, token_ids, layer, translation_id)
    if earlier and earlier["suggestions"]:
        sections += [
            "",
            "## Choices offered for this word before (each belongs in your list again)",
            *(f"  - {item['text']}" for item in earlier["suggestions"]),
        ]
    sections += [
        "",
        "Give every English rendering of the word(s) in focus a reviewer should weigh, as",
        f"they would stand in this verse's {layer}: between {MIN_SUGGESTIONS} and",
        f"{MAX_SUGGESTIONS}, best first. Cover the whole range, so the reviewer can choose",
        "without asking again:",
        "  - every distinct sense in the corpus readings and the lexical range above gets at",
        "    least one choice, even a sense that ranks low in this verse (say why in its",
        "    rationale);",
        "  - the current rendering and every earlier choice listed above appear again;",
        "  - near-synonyms that differ in tone or sound (murmurs, mutters) each have a place;",
        "    only exact repeats do not.",
        "Every choice must still work within the psalm guidance above: find a phrasing of",
        "each sense that keeps to it. Rank by fidelity to the Hebrew and by fit with the",
        "guidance. For each give:",
        "  text: the word or short phrase itself;",
        "  sense: which part of the lexical range it selects;",
        "  rationale: one sentence on what it gains or loses;",
        "  fit: one sentence on how it sits in the line under the guidance. When the guidance",
        "    sets a meter, count its syllables and say where the stress falls in the line.",
        f"  line: the line of the current {layer} that holds the word, rewritten with this",
        "    choice in place, changing nothing else but what grammar then requires.",
    ]
    return "\n".join(sections)


def suggest_word_renderings(
    client: codex.CodexAppServerClient,
    session_id: str,
    unit_id: str,
    token_ids: list[str],
    layer: str = "lyric",
) -> dict[str, Any]:
    """Ranked renderings for a word, cached as derived data (they are aids, not content)."""
    translation_id = session_translation(session_id)
    earlier = cached_suggestions(unit_id, token_ids, layer, translation_id)
    prompt = build_suggestion_prompt(unit_id, token_ids, layer, translation_id)
    run = run_contract_turn(
        client,
        session_id=session_id,
        prompt=prompt,
        validator=SUGGEST_VALIDATOR,
        kind=KIND_SUGGESTION,
        unit_id=unit_id,
        layer=layer,
        prompt_template_version=SUGGEST_TEMPLATE_VERSION,
    )
    result: dict[str, Any] = {
        "unit_id": unit_id,
        "token_ids": token_ids,
        "layer": layer,
        "translation_id": translation_id,
        "status": run["status"],
        "error": run.get("error"),
        "run_id": run["run_id"],
        "suggestions": [],
        "created_at": run.get("completed_at"),
        # Kept so choices from older guidance, or an older prompt, are flagged outdated.
        "guidance": generation_guidance(unit_id.split(".")[0], translation_id),
        "template_version": SUGGEST_TEMPLATE_VERSION,
    }
    if run["status"] != RUN_COMPLETED:
        return result
    suggestions = run["payload"]["suggestions"]
    # Asking again never loses a choice: any earlier one the new list leaves out follows it.
    offered = {item["text"].casefold() for item in suggestions}
    kept = [
        {**item, "earlier": True}
        for item in (earlier["suggestions"] if earlier else [])
        if item["text"].casefold() not in offered
    ]
    result["suggestions"] = [*suggestions, *kept]
    cache = _read_suggestions()
    cache[_suggestion_key(unit_id, token_ids, layer, translation_id)] = result
    path = _suggestions_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")
    return result
