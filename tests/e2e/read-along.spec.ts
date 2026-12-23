import { expect, test, type Page } from '@playwright/test';

import type { ReadAlongVerse, ReadAlongVoices } from '../../app/ui/src/types';

/** A silent mono WAV, so the player has something real to play and time. */
function silentWav(seconds: number): Buffer {
  const rate = 8000;
  const data = Buffer.alloc(Math.round(seconds * rate) * 2);
  const header = Buffer.alloc(44);
  header.write('RIFF', 0);
  header.writeUInt32LE(36 + data.length, 4);
  header.write('WAVEfmt ', 8);
  header.writeUInt32LE(16, 16);
  header.writeUInt16LE(1, 20);
  header.writeUInt16LE(1, 22);
  header.writeUInt32LE(rate, 24);
  header.writeUInt32LE(rate * 2, 28);
  header.writeUInt16LE(2, 32);
  header.writeUInt16LE(16, 34);
  header.write('data', 36);
  header.writeUInt32LE(data.length, 40);
  return Buffer.concat([header, data]);
}

const VOICES: ReadAlongVoices = {
  voices: [
    { voice_id: 'mms-heb', lang: 'he', label: 'MMS', note: 'Consonants only.' },
    { voice_id: 'phonikud-piper', lang: 'he', label: 'Phonikud + Piper', note: 'Our niqqud.' },
    { voice_id: 'chatterbox-he', lang: 'he', label: 'Chatterbox', note: 'Natural.' },
    { voice_id: 'mms-grc', lang: 'grc', label: 'MMS (Ancient)', note: 'Polytonic.' },
    { voice_id: 'chatterbox-el', lang: 'grc', label: 'Chatterbox (Modern)', note: 'Modern.' },
  ],
  runtime: { available: true, python: 'fixture', message: null },
  divine_name: 'Voiced as Adonai',
};

function verse(lang: 'he' | 'grc', voice: string): ReadAlongVerse {
  const words = lang === 'he'
    ? [
      { token_id: 'ps023.v001.t001', display: 'מִזְמ֥וֹר', roman: 'mizmor', transliteration: 'mizmôr', gloss: 'a psalm' },
      { token_id: 'ps023.v001.t002', display: 'יְהוָ֥ה', roman: 'adonai', transliteration: 'YHWH', gloss: 'Yahweh', divine_name: true },
    ]
    : [
      { token_id: 'lxx.t001', display: 'Κύριος', roman: 'kirios', lemma: 'κύριος' },
      { token_id: 'lxx.t002', display: 'ποιμαίνει', roman: 'pimeni', lemma: 'ποιμαίνω' },
    ];
  const ipa = voice === 'phonikud-piper' ? ['mizmˈoʁ', 'ʔadonˈaj'] : [null, null];
  const base = `/read-along/audio/${voice}/ps023.v001.a/0123456789abcdef`;
  return {
    unit_id: 'ps023.v001.a', lang, voice_id: voice, ref: lang === 'he' ? 'Psalm 23:1' : 'Greek Psalm 22:1',
    dir: lang === 'he' ? 'rtl' : 'ltr', cached: false,
    words: words.map((word, k) => ({ ...word, ipa: ipa[k] })),
    modes: {
      flow: { audio_url: `${base}/flow.wav`, spans: [[0, 0.9], [0.9, 1.8]] },
      words: { audio_url: `${base}/words.wav`, spans: [[0, 0.8], [1.1, 1.9]] },
    },
  };
}

async function fixture(page: Page, { runtime = true } = {}) {
  await page.addInitScript(() => localStorage.setItem('aleph-tav.full-workbench', 'true'));
  await page.addInitScript(() => localStorage.setItem('aleph-tav.assistant-ui', JSON.stringify({ visibility: 'closed', placement: 'footer' })));
  // Every API request is intercepted; these tests never use a live content service or voice.
  await page.route('**/*', route => ['fetch', 'xhr'].includes(route.request().resourceType())
    ? route.fulfill({ status: 503, json: { detail: 'No live API in this fixture.' } }) : route.continue());
  const row = {
    mt_reference: 'Psalm 23:1', display_reference: 'Psalm 23:1', unit_ids: ['ps023.v001.a'],
    hebrew_text: 'מִזְמ֥וֹר יְהוָ֥ה', tokens: [
      { token_id: 'ps023.v001.t001', surface: 'מִזְמ֥וֹר', display_gloss: 'a psalm', occurrence_count: 1, occurrence_refs: [] },
      { token_id: 'ps023.v001.t002', surface: 'יְהוָ֥ה', display_gloss: 'Yahweh', occurrence_count: 1, occurrence_refs: [] },
    ],
    literal_text: null, literal_rendering_ids: [], literal_status: null,
    english_text: 'The LORD is my shepherd', english_rendering_ids: [], english_status: 'proposed',
    english_guidance: null, accuracy_rating: null, accuracy_note: '', creative_liberties_note: '',
    assessment_status: null, created_via: null, generator_provider: null, comparison_id: null,
    incomplete: false, literal_backbone: [], non_source_material: [], stale: false, verse_notes: [],
    word_choices: [], pending_rebuild: null,
  };
  const greek = { available: true, preview: true, by_mt_unit: { 'ps023.v001.a': { relations: ['equivalent'], units: [{
    unit_id: 'lxx.fixture.ps022.v001.a', ref: 'Greek Psalm 22:1', source_greek: 'Κύριος ποιμαίνει', partial: false,
    literal_text: '', tokens: [{ token_id: 'lxx.t001', surface: 'Κύριος', gloss: null }, { token_id: 'lxx.t002', surface: 'ποιμαίνει', gloss: null }],
  }] } } };
  await page.route('**/lxx/editions', route => route.fulfill({ json: { editions: [] } }));
  await page.route('**/collections', route => route.fulfill({ json: [{ collection_id: 'col.default',
    title: 'Read-along fixture', built_in: true, members: [{ psalm_id: 'ps023', translation_id: 'tr.fixture' }] }] }));
  await page.route('**/psalms', route => route.fulfill({ json: [{ psalm_id: 'ps023', title: 'Psalm 23' }] }));
  await page.route('**/psalms/ps023/comparison-table?*', route => route.fulfill({ json: {
    psalm_id: 'ps023', title: 'Psalm 23', rows: [row], analysis: null, canonical_numbering: null,
  } }));
  await page.route('**/psalms/ps023/briefing?*', route => route.fulfill({ json: {
    briefing: null, history: [], greek_sources: greek,
  } }));
  await page.route('**/psalms/ps023/translation-guidance?*', route => route.fulfill({ json: { translation_guidance: '' } }));

  const requests: string[] = [];
  await page.route('**/read-along/voices', route => route.fulfill({ json: runtime ? VOICES
    : { ...VOICES, runtime: { available: false, python: null, message: 'Run scripts/setup_tts.py' } } }));
  await page.route('**/read-along/units/**', route => {
    const url = new URL(route.request().url());
    expect(route.request().method()).toBe('POST');
    const lang = url.searchParams.get('lang') as 'he' | 'grc';
    const voice = url.searchParams.get('voice')!;
    requests.push(`${lang}:${voice}`);
    if (!runtime) {
      return route.fulfill({ status: 400, json: { detail: 'Read-along voices need their own Python environment: run python scripts/setup_tts.py' } });
    }
    return route.fulfill({ json: verse(lang, voice) });
  });
  await page.route('**/read-along/audio/**', route => route.fulfill({
    status: 200, contentType: 'audio/wav', body: silentWav(2),
  }));

  await page.goto('/#/workbench');
  await page.locator('.verse-row').first().click();
  const panel = page.getByRole('region', { name: 'Read along' });
  await panel.getByRole('button', { name: 'Read along' }).click();
  return { panel, requests };
}

test('every voice, both timings and the speed are offered, and choices carry over', async ({ page }) => {
  const { panel, requests } = await fixture(page);
  const voice = panel.getByRole('group', { name: 'Voice' });
  await expect(voice.getByRole('button')).toHaveText(['MMS', 'Phonikud + Piper', 'Chatterbox']);
  await expect(panel.locator('.read-along__word')).toHaveCount(2);
  await expect(panel.locator('.read-along__words')).toHaveAttribute('dir', 'rtl');
  await expect(panel).toContainText('יהוה is voiced as Adonai');

  await voice.getByRole('button', { name: 'Phonikud + Piper' }).click();
  await expect(panel.locator('.read-along__pron').first()).toHaveText('/mizmˈoʁ/');

  await panel.getByRole('group', { name: 'Timing' }).getByRole('button', { name: 'Word by word' }).click();
  await expect(panel.getByRole('button', { name: 'Word by word' })).toHaveAttribute('aria-pressed', 'true');
  await panel.getByRole('slider').fill('0.6');
  await expect(panel.locator('output')).toHaveText('0.60×');

  await panel.getByRole('group', { name: 'Language' }).getByRole('button', { name: 'Greek (LXX)' }).click();
  await expect(voice.getByRole('button')).toHaveText(['MMS (Ancient)', 'Chatterbox (Modern)']);
  await voice.getByRole('button', { name: 'Chatterbox (Modern)' }).click();
  await expect(panel.locator('.read-along__words')).toHaveAttribute('dir', 'ltr');
  await expect(panel.locator('.read-along__text').first()).toHaveText('Κύριος');
  expect(requests).toEqual(['he:mms-heb', 'he:phonikud-piper', 'grc:mms-grc', 'grc:chatterbox-el']);

  await page.reload();
  await page.locator('.verse-row').first().click();
  await page.getByRole('region', { name: 'Read along' }).getByRole('button', { name: 'Read along' }).click();
  const again = page.getByRole('region', { name: 'Read along' });
  await expect(again.getByRole('button', { name: 'Chatterbox (Modern)' })).toHaveAttribute('aria-pressed', 'true');
  await expect(again.getByRole('button', { name: 'Word by word' })).toHaveAttribute('aria-pressed', 'true');
  await expect(again.locator('output')).toHaveText('0.60×');
});

test('playing lights up the word being spoken', async ({ page }) => {
  const { panel } = await fixture(page);
  await panel.getByRole('button', { name: 'Play verse' }).click();
  await expect(panel.locator('.read-along__word.is-now')).toHaveCount(1);
  await expect(panel.getByRole('button', { name: 'Pause' })).toBeVisible();
  await panel.getByRole('button', { name: 'Play יְהוָ֥ה' }).click();
  await expect(panel.locator('.read-along__word').nth(1)).toHaveClass(/is-now/);
});

test('without the voice runtime the panel says how to set it up', async ({ page }) => {
  const { panel } = await fixture(page, { runtime: false });
  await expect(panel.locator('.read-along__status--error')).toContainText('setup_tts.py');
  await expect(panel.getByRole('button', { name: 'Play verse' })).toBeDisabled();
});
