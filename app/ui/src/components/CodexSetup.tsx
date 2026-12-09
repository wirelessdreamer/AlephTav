import { useEffect, useState } from 'react';

import {
  useCodexLogin,
  useCodexStatus,
  useConnectCodex,
  useSetCodexExecutable,
} from '../hooks/useCodex';
import type { CodexStatus, CodexStatusValue } from '../types';

const HEADLINE: Partial<Record<CodexStatusValue, string>> = {
  not_installed: 'Codex is not set up',
  available: 'Codex is not connected',
  not_signed_in: 'Codex needs you to sign in',
  error: 'Codex stopped working',
};

const WHAT_NEEDS_IT =
  'Briefings, song arrangements, translation, analysis and word suggestions all run through Codex.';

const FOUND_BY: Record<NonNullable<CodexStatus['executable_source']>, string> = {
  configured: 'the path set here',
  path: "this server's PATH",
  system_path: 'the system PATH',
  known_location: 'its install folder',
};

/** A server error body is JSON with a `detail`; show just that. */
function readable(error: Error | null): string | null {
  if (!error) return null;
  try {
    const parsed: unknown = JSON.parse(error.message);
    if (parsed && typeof parsed === 'object' && 'detail' in parsed) {
      const { detail } = parsed as { detail: unknown };
      return typeof detail === 'string' ? detail : JSON.stringify(detail);
    }
  } catch {
    // Not JSON: already readable.
  }
  return error.message;
}

interface Props {
  /** Show the troubleshooting details even when Codex is ready (the settings panel). */
  always?: boolean;
}

/**
 * What is wrong with Codex and how to fix it, in one place: the problem in plain words,
 * the one button that fixes it, and where the codex program was looked for.
 * Renders nothing while Codex is ready or busy, unless `always`.
 */
export function CodexSetup({ always = false }: Props) {
  const statusQuery = useCodexStatus();
  const status = statusQuery.data;
  const connect = useConnectCodex();
  const login = useCodexLogin();
  const setPath = useSetCodexExecutable();
  const [pathDraft, setPathDraft] = useState('');

  useEffect(() => {
    setPathDraft(status?.configured_executable ?? '');
  }, [status?.configured_executable]);

  if (statusQuery.isError) {
    return (
      <section className="codex-setup codex-setup--error" role="alert" aria-label="Codex setup">
        <p className="codex-setup__headline">Could not ask the workbench API about Codex</p>
        <p>{readable(statusQuery.error)}</p>
        <button type="button" onClick={() => void statusQuery.refetch()}>
          Check again
        </button>
      </section>
    );
  }
  if (!status) return null;
  const ok = status.status === 'ready' || status.status === 'busy';
  if (ok && !always) return null;

  const notFound = !status.executable;
  const failure = readable(connect.error ?? login.error ?? setPath.error);
  const busy = connect.isPending || login.isPending || setPath.isPending;

  return (
    <section
      className={`codex-setup codex-setup--${status.status}`}
      role={ok ? undefined : 'alert'}
      aria-label="Codex setup"
    >
      {ok ? null : (
        <>
          <p className="codex-setup__headline">{HEADLINE[status.status] ?? 'Codex is not ready'}</p>
          <p className="codex-setup__needs">{WHAT_NEEDS_IT}</p>
        </>
      )}
      <p className="codex-setup__detail">{status.detail}</p>

      <div className="codex-setup__actions">
        {status.status === 'available' ? (
          <button type="button" className="btn-primary" disabled={busy} onClick={() => connect.mutate(false)}>
            {connect.isPending ? 'Connecting…' : 'Connect Codex'}
          </button>
        ) : null}
        {status.status === 'error' ? (
          <button type="button" className="btn-primary" disabled={busy} onClick={() => connect.mutate(true)}>
            {connect.isPending ? 'Restarting…' : 'Restart Codex'}
          </button>
        ) : null}
        {status.status === 'not_signed_in' ? (
          <button type="button" className="btn-primary" disabled={busy} onClick={() => login.mutate()}>
            {login.isPending ? 'Waiting for sign-in…' : 'Sign in with ChatGPT through Codex'}
          </button>
        ) : null}
        <button
          type="button"
          disabled={statusQuery.isFetching}
          onClick={() => void statusQuery.refetch()}
        >
          {statusQuery.isFetching ? 'Checking…' : 'Check again'}
        </button>
      </div>
      {failure ? <p className="codex-setup__failure" role="alert">{failure}</p> : null}

      <details className="codex-setup__details" open={notFound}>
        <summary>Troubleshoot Codex</summary>
        <dl>
          <dt>Codex program</dt>
          <dd>{status.executable ? <code>{status.executable}</code> : 'Not found'}</dd>
          {status.executable_source ? (
            <>
              <dt>Found through</dt>
              <dd>{FOUND_BY[status.executable_source]}</dd>
            </>
          ) : null}
        </dl>
        {status.configured_problem ? <p className="codex-setup__failure">{status.configured_problem}</p> : null}
        {notFound && status.searched?.length ? (
          <>
            <p>Looked for codex in, in order:</p>
            <ol className="codex-setup__searched">
              {status.searched.map((place) => (
                <li key={place}>{place}</li>
              ))}
            </ol>
            <p>
              Install it with <code>npm install -g @openai/codex</code> and press Check again, or
              give the full path to the codex program below.
            </p>
          </>
        ) : null}
        <form
          className="codex-setup__path"
          onSubmit={(event) => {
            event.preventDefault();
            setPath.mutate(pathDraft);
          }}
        >
          <label htmlFor="codex-path">Path to codex</label>
          <input
            id="codex-path"
            value={pathDraft}
            spellCheck={false}
            placeholder="Found automatically. Or e.g. C:\Users\you\AppData\Roaming\npm\codex.cmd"
            onChange={(event) => setPathDraft(event.target.value)}
          />
          <button type="submit" disabled={busy || !pathDraft.trim()}>
            {setPath.isPending ? 'Checking…' : 'Use this path'}
          </button>
          {status.configured_executable ? (
            <button type="button" disabled={busy} onClick={() => setPath.mutate('')}>
              Find automatically
            </button>
          ) : null}
        </form>
        {setPath.data?.version ? (
          <p className="codex-setup__ok" role="status">
            Using {setPath.data.configured_executable} ({setPath.data.version}).
          </p>
        ) : null}
      </details>
    </section>
  );
}

export default CodexSetup;
