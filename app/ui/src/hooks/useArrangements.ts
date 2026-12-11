import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import type {
  ArrangementDraft,
  ArrangementList,
  ArrangementSources,
  ArrangementView,
  LyricFlagChange,
  LyricFlagRun,
  RewordReason,
} from '../types';

async function sendJson<T>(url: string, method: string, payload?: unknown): Promise<T> {
  const response = await fetch(url, {
    method,
    headers: payload === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: payload === undefined ? undefined : JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await response.text());
  }
  return response.json() as Promise<T>;
}

const base = (psalmId: string) => `/psalms/${psalmId}/arrangements`;

/** The API answered with FastAPI's bare 404: it has no such route, so it predates it. */
export function isMissingRoute(error: unknown): boolean {
  return error instanceof Error && error.message.trim() === '{"detail":"Not Found"}';
}

/** Retrying cannot help an API that lacks the route. */
const retry = (failures: number, error: unknown) => !isMissingRoute(error) && failures < 2;

/** One translation's song settings, with the refrains the psalm's Hebrew repeats. */
export function useArrangements(psalmId: string | null, translationId: string | null) {
  const query = translationId ? `?translation_id=${encodeURIComponent(translationId)}` : '';
  return useQuery({
    queryKey: ['arrangements', psalmId, translationId],
    queryFn: () => sendJson<ArrangementList>(`${base(psalmId as string)}${query}`, 'GET'),
    enabled: Boolean(psalmId),
    retry,
  });
}

/** One setting as sung, with its coverage of the Hebrew and its liberties. */
export function useArrangementView(psalmId: string | null, arrangementId: string | null) {
  return useQuery({
    queryKey: ['arrangement', psalmId, arrangementId],
    queryFn: () =>
      sendJson<ArrangementView>(`${base(psalmId as string)}/${arrangementId}`, 'GET'),
    enabled: Boolean(psalmId && arrangementId),
    retry,
  });
}

/** The setting's Greek evidence and source choices: slower than the setting, so read apart. */
export function useArrangementSources(
  psalmId: string | null,
  arrangementId: string | null,
  enabled = true,
) {
  return useQuery({
    queryKey: ['arrangement-sources', psalmId, arrangementId],
    queryFn: () =>
      sendJson<ArrangementSources>(`${base(psalmId as string)}/${arrangementId}/sources`, 'GET'),
    enabled: enabled && Boolean(psalmId && arrangementId),
    retry,
  });
}

export interface ArrangementEdit {
  method: 'POST' | 'PATCH' | 'DELETE';
  /** Below the arrangement: '' for the setting itself, 'sections', 'lines/ln.0001', … */
  path: string;
  body?: unknown;
}

/** Every edit answers with the setting's new view, which replaces the cached one. */
export function useEditArrangement(psalmId: string | null, arrangementId: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ method, path, body }: ArrangementEdit) =>
      sendJson<ArrangementView>(
        `${base(psalmId as string)}/${arrangementId}${path ? `/${path}` : ''}`,
        method,
        body ?? (method === 'DELETE' ? undefined : {}),
      ),
    onSuccess: (view) => {
      void queryClient.invalidateQueries({ queryKey: ['translation-choices', psalmId] });
      queryClient.setQueryData(['arrangement', psalmId, arrangementId], view);
      // Source choices follow the lines; the Greek itself is unchanged and cached server-side.
      void queryClient.invalidateQueries({
        queryKey: ['arrangement-sources', psalmId, arrangementId],
      });
      void queryClient.invalidateQueries({ queryKey: ['arrangements', psalmId] });
    },
  });
}

export function useCreateArrangement(psalmId: string | null, translationId: string | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: { layer: string; title?: string }) =>
      sendJson<ArrangementView>(base(psalmId as string), 'POST', {
        ...payload,
        translation_id: translationId,
      }),
    onSuccess: (view) => {
      queryClient.setQueryData(['arrangement', psalmId, view.arrangement.arrangement_id], view);
      void queryClient.invalidateQueries({ queryKey: ['arrangements', psalmId] });
    },
  });
}

/** One Codex turn: a pasted translation read as a setting, its lines kept as pasted. */
export function useArrangeImport(psalmId: string | null) {
  return useSettingTurn(psalmId, 'import');
}

/** One Codex turn: a whole-psalm setting, stored as a proposal. */
export function useDraftArrangement(psalmId: string | null) {
  return useSettingTurn(psalmId, 'draft');
}

function useSettingTurn(psalmId: string | null, kind: 'draft' | 'import') {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: { session_id: string; layer: string; text?: string }) =>
      sendJson<ArrangementDraft>(
        `/codex/psalms/${psalmId as string}/arrangements/${kind}`,
        'POST',
        payload,
      ),
    onSuccess: (result) => {
      if (result.view) {
        queryClient.setQueryData(
          ['arrangement', psalmId, result.view.arrangement.arrangement_id],
          result.view,
        );
      }
      void queryClient.invalidateQueries({ queryKey: ['arrangements', psalmId] });
    },
  });
}

/* ---- Copyright flags on the lyrics, and rewording a line with its reason ---- */

/**
 * Show the setting's new view at once, then reread the setting and the list. A reworded
 * line also changes what translation choices and source choices point at, as an edit does.
 */
function useFlagChanged(psalmId: string | null, arrangementId: string | null) {
  const queryClient = useQueryClient();
  return (view: ArrangementView | null) => {
    if (view) queryClient.setQueryData(['arrangement', psalmId, arrangementId], view);
    void queryClient.invalidateQueries({ queryKey: ['arrangement', psalmId, arrangementId] });
    void queryClient.invalidateQueries({ queryKey: ['arrangements', psalmId] });
    void queryClient.invalidateQueries({ queryKey: ['translation-choices', psalmId] });
    void queryClient.invalidateQueries({
      queryKey: ['arrangement-sources', psalmId, arrangementId],
    });
  };
}

const flagsPath = (psalmId: string | null, arrangementId: string | null) =>
  `${base(psalmId as string)}/${arrangementId}/flags`;

/** Record that a music service refused the lyrics, with the lines as they were sent. */
export function useReportFlag(psalmId: string | null, arrangementId: string | null) {
  const changed = useFlagChanged(psalmId, arrangementId);
  return useMutation({
    mutationFn: (payload: {
      message: string;
      service?: string;
      previous_flag_id?: string | null;
      created_by?: string;
    }) => sendJson<LyricFlagChange>(flagsPath(psalmId, arrangementId), 'POST', payload),
    onSuccess: (result) => changed(result.view),
  });
}

/** Close an open flag: the service accepted the lyrics, or flagged them again. */
export function useResolveFlag(psalmId: string | null, arrangementId: string | null) {
  const changed = useFlagChanged(psalmId, arrangementId);
  return useMutation({
    mutationFn: ({
      flagId,
      ...payload
    }: {
      flagId: string;
      outcome: 'accepted' | 'flagged_again';
      note?: string;
      message?: string;
      service?: string;
      created_by?: string;
    }) =>
      sendJson<LyricFlagChange>(
        `${flagsPath(psalmId, arrangementId)}/${flagId}/resolution`,
        'POST',
        payload,
      ),
    onSuccess: (result) => changed(result.view),
  });
}

/** Change a sung line's words, saying why. The old words stay on the line. */
export function useRewordLine(psalmId: string | null, arrangementId: string | null) {
  const changed = useFlagChanged(psalmId, arrangementId);
  return useMutation({
    mutationFn: ({
      lineId,
      ...payload
    }: {
      lineId: string;
      text: string;
      reason: RewordReason;
      note: string;
      flag_id?: string | null;
      created_by?: string;
    }) =>
      sendJson<ArrangementView>(
        `${base(psalmId as string)}/${arrangementId}/lines/${lineId}/reword`,
        'POST',
        payload,
      ),
    onSuccess: (view) => changed(view),
  });
}

/** Reword a line as Codex proposed, or as the reviewer edited the proposal. */
export function useAcceptProposal(psalmId: string | null, arrangementId: string | null) {
  const changed = useFlagChanged(psalmId, arrangementId);
  return useMutation({
    mutationFn: ({
      flagId,
      proposalId,
      ...payload
    }: {
      flagId: string;
      proposalId: string;
      note: string;
      reason?: RewordReason;
      text?: string;
      created_by?: string;
    }) =>
      sendJson<ArrangementView>(
        `${flagsPath(psalmId, arrangementId)}/${flagId}/proposals/${proposalId}/accept`,
        'POST',
        payload,
      ),
    onSuccess: (view) => changed(view),
  });
}

const codexFlagPath = (psalmId: string | null, arrangementId: string | null, flagId: string) =>
  `/codex/psalms/${psalmId as string}/arrangements/${arrangementId}/flags/${flagId}`;

/** One Codex turn: which lines likely triggered the flag, and what they resemble. */
export function useAnalyseFlag(psalmId: string | null, arrangementId: string | null) {
  const changed = useFlagChanged(psalmId, arrangementId);
  return useMutation({
    mutationFn: ({ flagId, ...payload }: { flagId: string; session_id: string }) =>
      sendJson<LyricFlagRun>(
        `${codexFlagPath(psalmId, arrangementId, flagId)}/analyse`,
        'POST',
        payload,
      ),
    onSuccess: (result) => changed(result.view),
  });
}

/** One Codex turn: new wording for the chosen lines, stored as proposals to review. */
export function useProposeRewording(psalmId: string | null, arrangementId: string | null) {
  const changed = useFlagChanged(psalmId, arrangementId);
  return useMutation({
    mutationFn: ({
      flagId,
      ...payload
    }: {
      flagId: string;
      session_id: string;
      line_ids?: string[];
    }) =>
      sendJson<LyricFlagRun>(
        `${codexFlagPath(psalmId, arrangementId, flagId)}/proposals`,
        'POST',
        payload,
      ),
    onSuccess: (result) => changed(result.view),
  });
}
