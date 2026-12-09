import { useEffect, useMemo, useState, useSyncExternalStore, type MouseEvent } from 'react';

import {
  useAcceptProposal,
  useAnalyseFlag,
  useProposeRewording,
  useReportFlag,
  useResolveFlag,
  useRewordLine,
} from '../hooks/useArrangements';
import type {
  ArrangementLine,
  ArrangementView,
  FlagRisk,
  LineRevision,
  LyricFlag,
  LyricFlagFinding,
  LyricFlagLine,
  LyricOverlap,
  RewordProposal,
  RewordReason,
} from '../types';
import { loadReviewer, syllables } from './arrangementShared';
import { RequestStatus } from './RequestStatus';

/** Why a line's words changed: the four reasons the API accepts. */
const REWORD_REASONS: Record<RewordReason, string> = {
  too_close: 'Too close to existing text',
  singability: 'Singability / meter',
  fidelity: 'Fidelity / meaning',
  review_request: 'Briefing / reviewer request',
};
const REASON_KEYS = Object.keys(REWORD_REASONS) as RewordReason[];

const RISK_ORDER: Record<FlagRisk, number> = { high: 0, medium: 1, low: 2 };
const RISK_CLASS: Record<FlagRisk, string> = {
  high: 'arr-review--two',
  medium: 'arr-review--one',
  low: 'arr-review--settled',
};
const STATUS_LABEL: Record<LyricFlag['status'], string> = {
  open: 'open',
  accepted: 'accepted',
  flagged_again: 'flagged again',
};
const STATUS_CLASS: Record<LyricFlag['status'], string> = {
  open: 'arr-review--one',
  accepted: 'arr-review--settled',
  flagged_again: 'arr-review--two',
};
const BASIS_NOTE: Record<LyricFlagFinding['basis'], string> = {
  supplied: 'in the translations supplied',
  recalled: 'recalled — not checkable here',
  none: '',
};

const LINK = /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g;

/** Codex cites the works it recalls as Markdown links; show them as links. */
function withLinks(text: string) {
  return text.split(LINK).map((part, index, parts) => {
    // With two groups, split() yields text, label, url, text, label, url, ...
    if (index % 3 === 1) {
      return (
        <a key={index} href={parts[index + 1]} target="_blank" rel="noreferrer">
          {part}
        </a>
      );
    }
    return index % 3 === 2 ? null : part;
  });
}

/** The work's name without its link, for a note. */
const plainName = (text: string) => text.replace(LINK, '$1');

/** The service as people write it: 'suno' reads 'Suno'. */
const serviceName = (service: string) => service.charAt(0).toUpperCase() + service.slice(1);

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });

/** 'King James Version' reads 'KJV'. */
const shortTitle = (title: string) =>
  title
    .split(/\s+/)
    .filter((word) => /^[A-Z]/.test(word))
    .map((word) => word[0])
    .join('') || title;

const overlapText = (overlap: LyricOverlap) =>
  `shares ${overlap.words} word${overlap.words === 1 ? '' : 's'} ` +
  `with ${shortTitle(overlap.source)} v.${overlap.verse}`;

/** Who is recorded for a change: the reviewer name saved in Liberties, else the API's default. */
const author = () => loadReviewer().name.trim() || undefined;

const anchorId = (arrangementId: string, flagId: string) => `lyric-flag-${arrangementId}-${flagId}`;

/** Go to another flag on the page, opening it if collapsed, without moving the hash router. */
function showFlag(event: MouseEvent<HTMLAnchorElement>, id: string) {
  event.preventDefault();
  const target = event.currentTarget.ownerDocument.getElementById(id);
  if (target instanceof HTMLDetailsElement) target.open = true;
  target?.focus();
  target?.scrollIntoView({ block: 'nearest' });
}

/** Where a flag lives, and how to word the API's refusal. */
interface Place {
  psalmId: string;
  arrangementId: string;
  readable: (error: unknown) => string;
}

type TurnKind = 'analyse' | 'propose';

/**
 * The Codex turn running on a flag, and how the last one failed. Kept outside the component:
 * switching pane unmounts it while Codex works, and a failure must still show, and a second
 * turn must not start, when it comes back.
 */
interface Turns {
  running: { kind: TurnKind; arrangementId: string; flagId: string } | null;
  error: { arrangementId: string; flagId: string; message: string } | null;
}
let turns: Turns = { running: null, error: null };
const turnListeners = new Set<() => void>();

function setTurns(next: Turns) {
  turns = next;
  turnListeners.forEach((listener) => listener());
}

function subscribeTurns(listener: () => void) {
  turnListeners.add(listener);
  return () => {
    turnListeners.delete(listener);
  };
}

interface FlagCodex {
  /** Why Codex cannot be asked now; undefined when it can. */
  blocked?: string;
  /** The Codex turn running for this flag, if any. */
  running: TurnKind | null;
  error: string | null;
  analyse: () => void;
  propose: (lineIds: string[]) => void;
}

interface Props {
  psalmId: string;
  view: ArrangementView;
  codex: { ready: boolean; hint?: string; busy: boolean; session: () => Promise<string> };
  /** The API's refusal in words. */
  readable: (error: unknown) => string;
}

/** A line's rewordings, newest first: what it was, what it became, and why. */
export function LineRevisions({ revisions }: { revisions: LineRevision[] }) {
  return (
    <details className="arr-line__revisions">
      <summary>Reworded ×{revisions.length}</summary>
      <ol>
        {[...revisions].reverse().map((revision) => (
          <li key={revision.revision_id}>
            <p>Was: {revision.previous_text}</p>
            <p>Now: {revision.text}</p>
            {revision.proposed_text ? (
              <p className="verse-notes__hint">Codex proposed: {revision.proposed_text}</p>
            ) : null}
            <p>
              <strong>{REWORD_REASONS[revision.reason]}</strong> — {revision.note}
            </p>
            <p className="verse-notes__hint">
              {[
                revision.created_by,
                when(revision.created_at),
                revision.flag_id ? `flag ${revision.flag_id}` : '',
                revision.run_id ? `proposed by Codex (run ${revision.run_id})` : '',
              ]
                .filter(Boolean)
                .join(' · ')}
            </p>
          </li>
        ))}
      </ol>
    </details>
  );
}

/** Copyright flags a music service raised on the setting's lyrics, and what was done about them. */
export function LyricFlags({ psalmId, view, codex, readable }: Props) {
  const arrangementId = view.arrangement.arrangement_id;
  const flags = view.arrangement.lyric_flags ?? [];
  const place = { psalmId, arrangementId, readable };
  const analyse = useAnalyseFlag(psalmId, arrangementId);
  const propose = useProposeRewording(psalmId, arrangementId);
  const [reporting, setReporting] = useState(false);
  const { running, error: turnError } = useSyncExternalStore(subscribeTurns, () => turns);

  /** One Codex turn on a flag. The endpoint answers 200 even when the run failed. */
  async function codexTurn(kind: TurnKind, flagId: string, lineIds: string[] = []) {
    setTurns({ running: { kind, arrangementId, flagId }, error: null });
    let message: string | null = null;
    try {
      const session_id = await codex.session();
      const result =
        kind === 'analyse'
          ? await analyse.mutateAsync({ flagId, session_id })
          : await propose.mutateAsync({ flagId, session_id, line_ids: lineIds });
      if (result.status !== 'completed') {
        const ended = `Codex run ended as ${result.status.replace(/_/g, ' ')}`;
        message = readable(result.error ?? ended);
      }
    } catch (error) {
      message = readable(error);
    }
    setTurns({ running: null, error: message ? { arrangementId, flagId, message } : null });
  }

  const isThis = (turn: { arrangementId: string; flagId: string }, flagId: string) =>
    turn.arrangementId === arrangementId && turn.flagId === flagId;
  const blocked = running
    ? 'Codex is still answering.'
    : codex.busy
      ? 'Codex is busy with another task.'
      : codex.ready
        ? undefined
        : (codex.hint ?? 'Codex is not connected.');
  const codexFor = (flagId: string): FlagCodex => ({
    blocked,
    running: running && isThis(running, flagId) ? running.kind : null,
    error: turnError && isThis(turnError, flagId) ? turnError.message : null,
    analyse: () => void codexTurn('analyse', flagId),
    propose: (lineIds) => void codexTurn('propose', flagId, lineIds),
  });

  return (
    <section className="lyric-flags" aria-label="Copyright flags">
      <div className="lyric-flags__head">
        {flags.length > 0 ? <h3 className="verse-label">Copyright flags</h3> : null}
        <button
          type="button"
          className="btn-sm"
          aria-expanded={reporting}
          onClick={() => setReporting((open) => !open)}
        >
          Report a copyright flag
        </button>
      </div>
      {reporting ? <ReportForm place={place} onDone={() => setReporting(false)} /> : null}
      {[...flags].reverse().map((flag) =>
        flag.status === 'open' ? (
          <article
            key={flag.flag_id}
            id={anchorId(arrangementId, flag.flag_id)}
            tabIndex={-1}
            className="lyric-flag is-open"
            aria-label={`Flag ${flag.flag_id}`}
          >
            <FlagHeader flag={flag} arrangementId={arrangementId} />
            <FlagBody place={place} view={view} flag={flag} codex={codexFor(flag.flag_id)} />
          </article>
        ) : (
          <details
            key={flag.flag_id}
            id={anchorId(arrangementId, flag.flag_id)}
            tabIndex={-1}
            className="lyric-flag"
          >
            <summary>
              <FlagHeader flag={flag} arrangementId={arrangementId} />
            </summary>
            <FlagBody place={place} view={view} flag={flag} codex={codexFor(flag.flag_id)} />
          </details>
        ),
      )}
    </section>
  );
}

function ReportForm({ place, onDone }: { place: Place; onDone: () => void }) {
  const report = useReportFlag(place.psalmId, place.arrangementId);
  const [service, setService] = useState('Suno');
  const [message, setMessage] = useState('');
  const ready = Boolean(service.trim() && message.trim());

  return (
    <form
      className="lyric-flags__report"
      aria-label="Report a copyright flag"
      onSubmit={(event) => {
        event.preventDefault();
        if (!ready) return;
        void report
          .mutateAsync({ service: service.trim(), message: message.trim(), created_by: author() })
          .then(onDone)
          .catch(() => undefined);
      }}
    >
      <label className="lyric-field lyric-field--short">
        <span className="verse-label">Service</span>
        <input value={service} onChange={(event) => setService(event.target.value)} />
      </label>
      <label className="lyric-field">
        <span className="verse-label">Message the service showed</span>
        <textarea
          rows={3}
          value={message}
          placeholder="Paste it as shown, e.g. Your lyrics contain copyrighted material."
          onChange={(event) => setMessage(event.target.value)}
        />
      </label>
      <p className="verse-notes__hint">
        Every line is kept as it is now, so you can see later exactly what was sent.
      </p>
      <div className="lyric-flags__buttons">
        <button type="button" onClick={onDone}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={!ready || report.isPending}>
          {report.isPending ? 'Reporting…' : 'Report'}
        </button>
      </div>
      {report.error ? (
        <p className="comparison-error" role="alert">
          {place.readable(report.error)}
        </p>
      ) : null}
    </form>
  );
}

function FlagHeader({ flag, arrangementId }: { flag: LyricFlag; arrangementId: string }) {
  const previous = flag.previous_flag_id;
  return (
    <span className="lyric-flag__head">
      <strong>{serviceName(flag.service)}</strong>
      <span className={`arr-review ${STATUS_CLASS[flag.status]}`}>{STATUS_LABEL[flag.status]}</span>
      <span className="verse-notes__hint">
        {flag.flag_id} · reported {when(flag.reported_at)}
        {flag.reported_by ? ` by ${flag.reported_by}` : ''}
      </span>
      {previous ? (
        <a
          href={`#${anchorId(arrangementId, previous)}`}
          onClick={(event) => showFlag(event, anchorId(arrangementId, previous))}
        >
          repeat of {previous}
        </a>
      ) : null}
    </span>
  );
}

interface Row {
  sent: LyricFlagLine;
  finding: LyricFlagFinding | null;
  risk: FlagRisk;
}

/** Lines Codex found at risk, then lines only the local check found close; riskiest first. */
function flagRows(flag: LyricFlag): Row[] {
  const sent = new Map(flag.lines.map((line) => [line.line_id, line]));
  const findings = flag.analysis?.findings ?? [];
  const found = new Set(findings.map((finding) => finding.line_id));
  const rows: Row[] = [
    ...findings.flatMap((finding) => {
      const line = sent.get(finding.line_id);
      return line ? [{ sent: line, finding, risk: finding.risk }] : [];
    }),
    ...flag.lines.flatMap((line) =>
      line.overlap && line.overlap.risk !== 'low' && !found.has(line.line_id)
        ? [{ sent: line, finding: null, risk: line.overlap.risk }]
        : [],
    ),
  ];
  return rows.sort((a, b) => RISK_ORDER[a.risk] - RISK_ORDER[b.risk]);
}

function FlagBody({
  place,
  view,
  flag,
  codex,
}: {
  place: Place;
  view: ArrangementView;
  flag: LyricFlag;
  codex: FlagCodex;
}) {
  const open = flag.status === 'open';
  const current = useMemo(
    () =>
      new Map(
        view.arrangement.sections.flatMap((section) =>
          section.lines.map((line): [string, ArrangementLine] => [line.line_id, line]),
        ),
      ),
    [view.arrangement.sections],
  );
  const rows = useMemo(() => flagRows(flag), [flag]);
  // Ticked lines; null keeps the default, every line at high or medium risk that still has
  // the words the flag sent (a reworded line, or a new line given a removed line's id, does not).
  const [picked, setPicked] = useState<Set<string> | null>(null);
  useEffect(() => setPicked(null), [flag.analysis?.run_id]);
  const chosen =
    picked ??
    new Set(
      rows
        .filter((row) => row.risk !== 'low' && current.get(row.sent.line_id)?.text === row.sent.text)
        .map((row) => row.sent.line_id),
    );
  const toPropose = rows
    .map((row) => row.sent.line_id)
    .filter((lineId) => chosen.has(lineId) && current.has(lineId));
  const openProposals = flag.proposals.filter((proposal) => proposal.status === 'open');
  const closedProposals = flag.proposals.filter((proposal) => proposal.status !== 'open');
  const resolution = flag.resolution;

  function toggle(lineId: string, on: boolean) {
    const next = new Set(chosen);
    if (on) next.add(lineId);
    else next.delete(lineId);
    setPicked(next);
  }

  return (
    <div className="lyric-flag__body">
      <blockquote className="lyric-flag__message">{flag.message}</blockquote>

      {open ? (
        <div className="lyric-flag__actions">
          <button
            type="button"
            disabled={Boolean(codex.blocked)}
            title={
              codex.blocked ?? 'One Codex turn ranks lines by how likely they set off the filter'
            }
            onClick={codex.analyse}
          >
            {flag.analysis ? 'Find likely causes again' : 'Find likely causes'}
          </button>
          {codex.blocked && !codex.running ? (
            <span className="codex-blocked" role="note">
              {codex.blocked}
            </span>
          ) : null}
        </div>
      ) : null}
      {codex.running ? (
        <RequestStatus
          loading
          label={
            codex.running === 'analyse'
              ? 'Codex is looking for likely causes…'
              : 'Codex is proposing new wording…'
          }
        />
      ) : null}
      {codex.error ? (
        <p className="comparison-error" role="alert">
          {codex.error}
        </p>
      ) : null}

      {flag.analysis ? (
        <p className="lyric-flag__summary">
          {flag.analysis.summary}{' '}
          <span className="verse-notes__hint">
            Codex run {flag.analysis.run_id} · {when(flag.analysis.analysed_at)}
          </span>
        </p>
      ) : null}

      {rows.length > 0 ? (
        <table className="arr-lib lyric-findings">
          <thead>
            <tr>
              <th scope="col">{open ? 'Reword · line' : 'Line'}</th>
              <th scope="col">Risk</th>
              <th scope="col">Resembles</th>
              <th scope="col">What to change</th>
              <th scope="col">Public domain</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const lineId = row.sent.line_id;
              const now = current.get(lineId);
              const { finding } = row;
              return (
                <tr key={lineId}>
                  <td>
                    {open ? (
                      <label className="lyric-findings__pick">
                        <input
                          type="checkbox"
                          checked={chosen.has(lineId) && Boolean(now)}
                          disabled={!now}
                          onChange={(event) => toggle(lineId, event.target.checked)}
                        />
                        <span className="arr-lib__text">{row.sent.text}</span>
                      </label>
                    ) : (
                      <span className="arr-lib__text">{row.sent.text}</span>
                    )}
                    <span className="verse-notes__hint">{row.sent.section_label}</span>
                    {now && now.text !== row.sent.text ? (
                      <span className="verse-notes__hint">Now: {now.text}</span>
                    ) : null}
                    {!now ? <span className="verse-notes__hint">Line since removed</span> : null}
                  </td>
                  <td>
                    <span className={`arr-review ${RISK_CLASS[row.risk]}`}>{row.risk}</span>
                  </td>
                  <td>
                    {finding ? (
                      <div className="lyric-findings__cell">
                        <span>
                          {finding.resembles ? withLinks(finding.resembles) : 'Nothing named'}
                          {finding.closeness !== 'none' ? ` · ${finding.closeness}` : ''}
                        </span>
                        {BASIS_NOTE[finding.basis] ? (
                          <span className="verse-notes__hint">
                            {finding.basis === 'recalled' && finding.resembles.match(LINK)
                              ? 'recalled — check it at the link'
                              : BASIS_NOTE[finding.basis]}
                          </span>
                        ) : null}
                        {finding.evidence ? <q>{finding.evidence}</q> : null}
                      </div>
                    ) : (
                      <span className="verse-notes__hint">Not analysed by Codex</span>
                    )}
                  </td>
                  <td className="arr-lib__why">{finding?.direction ?? ''}</td>
                  <td>
                    {row.sent.overlap ? (
                      <div className="lyric-findings__cell">
                        <span>{overlapText(row.sent.overlap)}</span>
                        <q>{row.sent.overlap.shared}</q>
                      </div>
                    ) : (
                      <span className="verse-notes__hint">none found</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : (
        <p className="verse-notes__hint">
          {flag.analysis
            ? 'Codex found no line at risk.'
            : 'No line shares a long run of words with the public-domain translations. ' +
              'Find likely causes asks Codex about other translations, hymns and songs.'}
        </p>
      )}

      {open && rows.length > 0 ? (
        <div className="lyric-flag__actions">
          <button
            type="button"
            disabled={Boolean(codex.blocked) || toPropose.length === 0}
            title={
              codex.blocked ??
              (toPropose.length === 0
                ? 'Tick the lines to reword'
                : 'One Codex turn proposes new wording for the ticked lines')
            }
            onClick={() => codex.propose(toPropose)}
          >
            Propose new wording
          </button>
          <span className="verse-notes__hint">
            {toPropose.length} line{toPropose.length === 1 ? '' : 's'} ticked. Nothing changes until
            you accept a proposal.
          </span>
        </div>
      ) : null}

      {openProposals.length > 0 ? (
        <div className="lyric-proposals">
          <h4 className="verse-label">Proposed wording</h4>
          {openProposals.map((proposal) => (
            <ProposalForm
              key={proposal.proposal_id}
              place={place}
              flag={flag}
              proposal={proposal}
              current={current.get(proposal.line_id)}
            />
          ))}
        </div>
      ) : null}
      {closedProposals.length > 0 ? (
        <details className="lyric-flag__more">
          <summary>Earlier proposals ({closedProposals.length})</summary>
          <ul className="lyric-proposals__closed">
            {closedProposals.map((proposal) => (
              <li key={proposal.proposal_id}>
                <span
                  className={
                    proposal.status === 'accepted' ? 'arr-review arr-review--settled' : 'arr-review'
                  }
                >
                  {proposal.status}
                </span>{' '}
                {proposal.previous_text} → {proposal.text}
              </li>
            ))}
          </ul>
        </details>
      ) : null}

      {open ? <RewordForm place={place} view={view} flagId={flag.flag_id} /> : null}
      {open ? <ResolveRow place={place} flag={flag} /> : null}
      {resolution ? (
        <p className="verse-notes__hint">
          {resolution.outcome === 'accepted'
            ? `${serviceName(flag.service)} accepted it`
            : 'Flagged again'}
          {resolution.next_flag_id ? (
            <>
              {' as '}
              <a
                href={`#${anchorId(place.arrangementId, resolution.next_flag_id)}`}
                onClick={(event) =>
                  showFlag(event, anchorId(place.arrangementId, resolution.next_flag_id ?? ''))
                }
              >
                {resolution.next_flag_id}
              </a>
            </>
          ) : null}
          {' · '}
          {resolution.resolved_by} · {when(resolution.resolved_at)}
          {resolution.note ? ` — ${resolution.note}` : ''}
        </p>
      ) : null}
    </div>
  );
}

function ProposalForm({
  place,
  flag,
  proposal,
  current,
}: {
  place: Place;
  flag: LyricFlag;
  proposal: RewordProposal;
  current: ArrangementLine | undefined;
}) {
  const accept = useAcceptProposal(place.psalmId, place.arrangementId);
  const finding = flag.analysis?.findings.find((item) => item.line_id === proposal.line_id);
  const [text, setText] = useState(proposal.text);
  const [reason, setReason] = useState<RewordReason>('too_close');
  const [note, setNote] = useState(
    () =>
      `Flagged by ${serviceName(flag.service)}: ${plainName(finding?.resembles ?? '') || 'close wording'}` +
      (finding?.direction ? ` — ${finding.direction}` : ''),
  );
  const stale = !current || current.text !== proposal.previous_text;
  const ready = Boolean(text.trim() && note.trim()) && !stale;

  return (
    <form
      className="lyric-proposal"
      aria-label={`Proposed wording for “${proposal.previous_text}”`}
      onSubmit={(event) => {
        event.preventDefault();
        if (!ready) return;
        void accept
          .mutateAsync({
            flagId: flag.flag_id,
            proposalId: proposal.proposal_id,
            note: note.trim(),
            reason,
            text: text.trim() !== proposal.text ? text.trim() : undefined,
            created_by: author(),
          })
          .catch(() => undefined);
      }}
    >
      <div className="lyric-proposal__change">
        <span className="lyric-proposal__before">{proposal.previous_text}</span>
        <span className="arrow" aria-hidden="true">
          →
        </span>
        <input
          className="lyric-proposal__after"
          aria-label="New wording"
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <span className="arr-line__syl" title="Syllables, roughly: before → after">
          {syllables(proposal.previous_text)} → {syllables(text)}
        </span>
      </div>
      {proposal.rationale ? <p className="verse-notes__hint">Codex: {proposal.rationale}</p> : null}
      <div className="lyric-proposal__why">
        <label className="lyric-field">
          <span className="verse-label">Reason</span>
          <select
            value={reason}
            onChange={(event) => setReason(event.target.value as RewordReason)}
          >
            {REASON_KEYS.map((key) => (
              <option key={key} value={key}>
                {REWORD_REASONS[key]}
              </option>
            ))}
          </select>
        </label>
        <label className="lyric-field">
          <span className="verse-label">Note</span>
          <textarea rows={2} value={note} onChange={(event) => setNote(event.target.value)} />
        </label>
      </div>
      {stale ? (
        <p className="comparison-error" role="alert">
          {current
            ? 'The line changed since Codex proposed this; propose again.'
            : 'This line was removed.'}
        </p>
      ) : null}
      <div className="lyric-flags__buttons">
        <button
          type="submit"
          className="btn-primary"
          disabled={!ready || accept.isPending}
          title={note.trim() ? undefined : 'Say why the line is reworded'}
        >
          {accept.isPending ? 'Accepting…' : 'Accept'}
        </button>
      </div>
      {accept.error ? (
        <p className="comparison-error" role="alert">
          {place.readable(accept.error)}
        </p>
      ) : null}
    </form>
  );
}

function RewordForm({
  place,
  view,
  flagId,
}: {
  place: Place;
  view: ArrangementView;
  flagId: string;
}) {
  const reword = useRewordLine(place.psalmId, place.arrangementId);
  const written = view.arrangement.sections.flatMap((section) =>
    section.lines.map((line) => ({ line, label: section.label })),
  );
  const [lineId, setLineId] = useState('');
  const [text, setText] = useState('');
  const [reason, setReason] = useState<RewordReason | ''>('');
  const [note, setNote] = useState('');
  const line = written.find((item) => item.line.line_id === lineId)?.line;
  const ready = Boolean(line && text.trim() && text.trim() !== line.text && reason && note.trim());

  return (
    <details className="lyric-flag__more">
      <summary>Reword a line yourself</summary>
      <form
        className="lyric-reword"
        aria-label="Reword a line yourself"
        onSubmit={(event) => {
          event.preventDefault();
          if (!ready || !reason) return;
          void reword
            .mutateAsync({
              lineId,
              text: text.trim(),
              reason,
              note: note.trim(),
              flag_id: flagId,
              created_by: author(),
            })
            .then(() => {
              setLineId('');
              setText('');
              setReason('');
              setNote('');
            })
            .catch(() => undefined);
        }}
      >
        <label className="lyric-field">
          <span className="verse-label">Line</span>
          <select
            value={lineId}
            onChange={(event) => {
              const picked = written.find((item) => item.line.line_id === event.target.value);
              setLineId(event.target.value);
              setText(picked?.line.text ?? '');
            }}
          >
            <option value="">Choose a line</option>
            {written.map((item) => (
              <option key={item.line.line_id} value={item.line.line_id}>
                {item.label}: {item.line.text}
              </option>
            ))}
          </select>
        </label>
        <label className="lyric-field">
          <span className="verse-label">New wording</span>
          <input value={text} disabled={!line} onChange={(event) => setText(event.target.value)} />
        </label>
        <div className="lyric-proposal__why">
          <label className="lyric-field">
            <span className="verse-label">Reason</span>
            <select
              value={reason}
              onChange={(event) => setReason(event.target.value as RewordReason | '')}
            >
              <option value="" disabled>
                Choose a reason
              </option>
              {REASON_KEYS.map((key) => (
                <option key={key} value={key}>
                  {REWORD_REASONS[key]}
                </option>
              ))}
            </select>
          </label>
          <label className="lyric-field">
            <span className="verse-label">Note</span>
            <textarea
              rows={2}
              value={note}
              placeholder="Why the line is reworded. Reviewers read this."
              onChange={(event) => setNote(event.target.value)}
            />
          </label>
        </div>
        <div className="lyric-flags__buttons">
          <button type="submit" className="btn-primary" disabled={!ready || reword.isPending}>
            {reword.isPending ? 'Rewording…' : 'Reword line'}
          </button>
        </div>
        {reword.error ? (
          <p className="comparison-error" role="alert">
            {place.readable(reword.error)}
          </p>
        ) : null}
      </form>
    </details>
  );
}

/** How the flag ended once the lyrics were sent again. */
function ResolveRow({ place, flag }: { place: Place; flag: LyricFlag }) {
  const resolve = useResolveFlag(place.psalmId, place.arrangementId);
  const [note, setNote] = useState('');
  const [again, setAgain] = useState(false);
  const [message, setMessage] = useState('');
  const name = serviceName(flag.service);

  return (
    <div className="lyric-resolve">
      <h4 className="verse-label">After sending it again</h4>
      <div className="lyric-flag__actions">
        <input
          className="lyric-resolve__note"
          aria-label="Note on the outcome (optional)"
          placeholder="Note (optional)"
          value={note}
          onChange={(event) => setNote(event.target.value)}
        />
        <button
          type="button"
          disabled={resolve.isPending}
          onClick={() =>
            void resolve
              .mutateAsync({
                flagId: flag.flag_id,
                outcome: 'accepted',
                note: note.trim(),
                created_by: author(),
              })
              .catch(() => undefined)
          }
        >
          {name} accepted it
        </button>
        <button type="button" aria-expanded={again} onClick={() => setAgain((shown) => !shown)}>
          Flagged again
        </button>
      </div>
      {again ? (
        <form
          className="lyric-reword"
          aria-label="Flagged again"
          onSubmit={(event) => {
            event.preventDefault();
            if (!message.trim()) return;
            void resolve
              .mutateAsync({
                flagId: flag.flag_id,
                outcome: 'flagged_again',
                note: note.trim(),
                message: message.trim(),
                created_by: author(),
              })
              .catch(() => undefined);
          }}
        >
          <label className="lyric-field">
            <span className="verse-label">Message {name} showed this time</span>
            <textarea
              rows={2}
              value={message}
              onChange={(event) => setMessage(event.target.value)}
            />
          </label>
          <div className="lyric-flags__buttons">
            <button
              type="submit"
              className="btn-primary"
              disabled={!message.trim() || resolve.isPending}
            >
              {resolve.isPending ? 'Recording…' : 'Record the new flag'}
            </button>
          </div>
        </form>
      ) : null}
      {resolve.error ? (
        <p className="comparison-error" role="alert">
          {place.readable(resolve.error)}
        </p>
      ) : null}
    </div>
  );
}

export default LyricFlags;
