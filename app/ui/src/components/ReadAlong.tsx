import { useEffect, useRef, useState } from 'react';

import { useReadAlongVerse, useReadAlongVoices } from '../hooks/useReadAlong';
import type { ReadAlongLang, ReadAlongMode, ReadAlongWord } from '../types';
import './ReadAlong.css';

/** Choices that carry from verse to verse: different study tasks want different voices. */
interface Prefs {
  lang: ReadAlongLang;
  voices: Record<ReadAlongLang, string | null>;
  mode: ReadAlongMode;
  speed: number;
  eq: boolean;
  pronunciation: boolean;
}

const PREFS_KEY = 'alephtav.readAlong';
const DEFAULT_PREFS: Prefs = {
  lang: 'he',
  voices: { he: null, grc: null },
  mode: 'flow',
  speed: 0.85,
  eq: true,
  pronunciation: true,
};

function loadPrefs(): Prefs {
  try {
    const stored = JSON.parse(localStorage.getItem(PREFS_KEY) ?? '{}') as Partial<Prefs>;
    return { ...DEFAULT_PREFS, ...stored, voices: { ...DEFAULT_PREFS.voices, ...stored.voices } };
  } catch {
    return DEFAULT_PREFS;
  }
}

/** Takes the boom out of the voices: high-pass 100 Hz, −5 dB at 250 Hz, +3 dB above 3 kHz. */
interface Eq {
  ctx: AudioContext;
  highpass: BiquadFilterNode;
  mud: BiquadFilterNode;
  air: BiquadFilterNode;
}

function buildEq(audio: HTMLAudioElement): Eq {
  const ctx = new AudioContext();
  const source = ctx.createMediaElementSource(audio);
  const highpass = ctx.createBiquadFilter();
  const mud = ctx.createBiquadFilter();
  const air = ctx.createBiquadFilter();
  highpass.type = 'highpass';
  highpass.Q.value = 0.7;
  mud.type = 'peaking';
  mud.frequency.value = 250;
  mud.Q.value = 1;
  air.type = 'highshelf';
  air.frequency.value = 3000;
  source.connect(highpass).connect(mud).connect(air).connect(ctx.destination);
  return { ctx, highpass, mud, air };
}

function setEq(eq: Eq, on: boolean) {
  eq.highpass.frequency.value = on ? 100 : 10;
  eq.mud.gain.value = on ? -5 : 0;
  eq.air.gain.value = on ? 3 : 0;
}

function pronunciation(word: ReadAlongWord, lang: ReadAlongLang): string {
  if (word.ipa) return `/${word.ipa}/`;
  if (lang === 'he' && !word.divine_name && word.transliteration) return word.transliteration;
  return word.roman;
}

function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: Array<{ value: T; label: string; title?: string }>;
  onChange: (value: T) => void;
}) {
  return (
    <div className="read-along__seg" role="group" aria-label={label}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          title={option.title}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

function Player({ unitId, hasGreek }: { unitId: string; hasGreek: boolean }) {
  const [prefs, setPrefs] = useState(loadPrefs);
  const update = (patch: Partial<Prefs>) => setPrefs((current) => ({ ...current, ...patch }));
  useEffect(() => localStorage.setItem(PREFS_KEY, JSON.stringify(prefs)), [prefs]);

  const lang: ReadAlongLang = hasGreek ? prefs.lang : 'he';
  const voices = useReadAlongVoices(true);
  const langVoices = (voices.data?.voices ?? []).filter((voice) => voice.lang === lang);
  const voice =
    langVoices.find((v) => v.voice_id === prefs.voices[lang]) ?? langVoices[0] ?? null;
  const verse = useReadAlongVerse(unitId, lang, voice?.voice_id ?? null);
  const data = verse.data;
  const mode = prefs.mode;
  const spans = data?.modes[mode].spans ?? [];

  const audioRef = useRef<HTMLAudioElement>(null);
  const wordRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const eqRef = useRef<Eq | null>(null);
  const stopAt = useRef<number | null>(null);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    audio.defaultPlaybackRate = prefs.speed;
    audio.playbackRate = prefs.speed;
    audio.preservesPitch = true;
  }, [prefs.speed, data, mode]);

  useEffect(() => {
    if (eqRef.current) setEq(eqRef.current, prefs.eq);
  }, [prefs.eq]);

  useEffect(() => () => void eqRef.current?.ctx.close(), []);

  const clearMarks = () => {
    wordRefs.current.forEach((el) => {
      el?.classList.remove('is-now', 'is-done');
      el?.style.setProperty('--p', '0%');
    });
  };

  // Highlight the word being spoken, wiping across it in reading direction.
  useEffect(() => {
    const audio = audioRef.current;
    if (!playing || !audio) return;
    let frame = 0;
    const tick = () => {
      const t = audio.currentTime;
      spans.forEach(([start, end], k) => {
        const el = wordRefs.current[k];
        if (!el) return;
        const now = t >= start && t < end;
        el.classList.toggle('is-now', now);
        el.classList.toggle('is-done', t >= end && stopAt.current === null);
        const progress = now ? (100 * (t - start)) / (end - start) : t >= end ? 100 : 0;
        el.style.setProperty('--p', `${progress}%`);
      });
      if (stopAt.current !== null && t >= stopAt.current) audio.pause();
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, spans]);

  const play = (from: number, until: number | null) => {
    const audio = audioRef.current;
    if (!audio) return;
    if (!eqRef.current) {
      eqRef.current = buildEq(audio);
      setEq(eqRef.current, prefs.eq);
    }
    void eqRef.current.ctx.resume();
    clearMarks();
    stopAt.current = until;
    audio.currentTime = from;
    void audio.play();
  };

  const playVerse = () => play(0, null);
  const playWord = (k: number) => {
    const [start, end] = spans[k];
    play(Math.max(0, start - 0.04), end + 0.04);
  };
  const toggle = () => {
    const audio = audioRef.current;
    if (!audio) return;
    if (playing) audio.pause();
    else playVerse();
  };

  const stop = () => {
    audioRef.current?.pause();
    clearMarks();
  };

  const runtimeMissing = voices.data && !voices.data.runtime.available;

  return (
    <>
      <div className="read-along__controls">
        <button
          type="button"
          className="read-along__play"
          onClick={toggle}
          disabled={!data}
          aria-label={playing ? 'Pause' : 'Play verse'}
        >
          {playing ? '❚❚' : '▶'}
        </button>
        {hasGreek ? (
          <Segmented
            label="Language"
            value={lang}
            options={[
              { value: 'he', label: 'Hebrew' },
              { value: 'grc', label: 'Greek (LXX)' },
            ]}
            onChange={(value) => {
              stop();
              update({ lang: value });
            }}
          />
        ) : null}
        {voice ? (
          <Segmented
            label="Voice"
            value={voice.voice_id}
            options={langVoices.map((v) => ({ value: v.voice_id, label: v.label, title: v.note }))}
            onChange={(value) => {
              stop();
              update({ voices: { ...prefs.voices, [lang]: value } });
            }}
          />
        ) : null}
        <Segmented
          label="Timing"
          value={mode}
          options={[
            { value: 'flow', label: 'Flowing', title: 'The verse read through' },
            { value: 'words', label: 'Word by word', title: 'Each word alone, with a pause' },
          ]}
          onChange={(value) => {
            stop();
            update({ mode: value });
          }}
        />
        <label className="read-along__speed">
          Speed
          <input
            type="range"
            min={0.5}
            max={1.25}
            step={0.05}
            value={prefs.speed}
            onChange={(event) => update({ speed: Number(event.target.value) })}
          />
          <output>{prefs.speed.toFixed(2)}×</output>
        </label>
        <label title="High-pass 100 Hz, −5 dB at 250 Hz, +3 dB above 3 kHz">
          <input
            type="checkbox"
            checked={prefs.eq}
            onChange={(event) => update({ eq: event.target.checked })}
          />
          Clean up low end
        </label>
        <label>
          <input
            type="checkbox"
            checked={prefs.pronunciation}
            onChange={(event) => update({ pronunciation: event.target.checked })}
          />
          Pronunciation
        </label>
      </div>

      {voices.error ? <p className="read-along__status">{String(voices.error.message)}</p> : null}
      {verse.isFetching && !data ? (
        <p className="read-along__status" role="status">
          {runtimeMissing
            ? 'Checking for saved audio…'
            : `Generating ${voice?.label ?? ''} audio… the first time a voice speaks a verse can take a minute.`}
        </p>
      ) : null}
      {verse.error ? (
        <p className="read-along__status read-along__status--error">{verse.error.message}</p>
      ) : null}

      {data ? (
        <div className="read-along__words" dir={data.dir} lang={lang === 'he' ? 'he' : 'grc'}>
          {data.words.map((word, k) => (
            <button
              key={`${word.token_id}-${k}`}
              ref={(el) => {
                wordRefs.current[k] = el;
              }}
              type="button"
              className="read-along__word"
              onClick={() => playWord(k)}
              aria-label={`Play ${word.display}`}
            >
              <span className="read-along__text">{word.display}</span>
              {prefs.pronunciation ? (
                <span className="read-along__pron" dir="ltr">
                  {pronunciation(word, lang)}
                </span>
              ) : null}
              <span className="read-along__gloss" dir="ltr">
                {word.gloss ?? word.lemma ?? ' '}
              </span>
            </button>
          ))}
        </div>
      ) : null}

      {voice ? (
        <p className="read-along__note">
          {voice.note}
          {lang === 'he' ? ' יהוה is voiced as Adonai.' : null}
        </p>
      ) : null}

      <audio
        ref={audioRef}
        src={data?.modes[mode].audio_url}
        preload="auto"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
      />
    </>
  );
}

/** Hear the verse spoken by a local voice, each word lighting up as it is said. */
export function ReadAlong({ unitId, hasGreek }: { unitId: string; hasGreek: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <section className="read-along" aria-label="Read along">
      <button
        type="button"
        className="read-along__toggle"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {open ? 'Hide read-along' : 'Read along'}
      </button>
      {open ? <Player key={unitId} unitId={unitId} hasGreek={hasGreek} /> : null}
    </section>
  );
}
