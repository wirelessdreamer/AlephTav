import { useQuery } from '@tanstack/react-query';

import type { ReadAlongLang, ReadAlongVerse, ReadAlongVoices } from '../types';

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    const text = await response.text();
    let detail = text;
    try {
      detail = (JSON.parse(text) as { detail?: string }).detail ?? text;
    } catch {
      // not JSON: show the text as it is
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export function useReadAlongVoices(enabled: boolean) {
  return useQuery({
    queryKey: ['read-along', 'voices'],
    queryFn: () =>
      request<ReadAlongVoices>('/read-along/voices').catch((error: Error) => {
        // An API started before read-along existed answers 404 for every read-along route.
        if (error.message === 'Not Found') {
          throw new Error(
            'The API was started before read-along was added. Restart it to hear the voices.',
          );
        }
        throw error;
      }),
    enabled,
    staleTime: 60_000,
    retry: false,
  });
}

/** A verse's words and timings for one voice. The first request generates its audio (slow). */
export function useReadAlongVerse(unitId: string, lang: ReadAlongLang, voice: string | null) {
  return useQuery({
    queryKey: ['read-along', 'verse', unitId, lang, voice],
    queryFn: () =>
      request<ReadAlongVerse>(
        `/read-along/units/${encodeURIComponent(unitId)}?lang=${lang}&voice=${encodeURIComponent(voice ?? '')}`,
        { method: 'POST' },
      ),
    enabled: voice !== null,
    staleTime: Infinity,
    retry: false,
  });
}
