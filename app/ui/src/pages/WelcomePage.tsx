import { useEffect } from 'react';

import './WelcomePage.css';

const repoUrl = 'https://github.com/wirelessdreamer/AlephTav';
const docsUrl = `${repoUrl}/blob/main/docs`;
const videoUrl = 'https://youtu.be/-vwQj9QbHfw';
const publicSite = import.meta.env.VITE_PUBLIC_SITE === 'true';

const setup = [
  { platform: 'macOS / Linux', script: './setup.sh', install: '--install' },
  { platform: 'Windows PowerShell', script: '.\\setup.ps1', install: '-Install' },
];

const examples = [
  {
    title: 'Judge me or vindicate me?',
    image: 'translator-briefing.jpg',
    alt: 'Psalm 26:1 beside two ways of reading the request for judgment. The broader reading is selected.',
    description: 'Compare the Hebrew and Greek before choosing how the song opens. The translator’s briefing saves your answer and uses it when drafting the lyric.',
  },
  {
    title: 'Make room for the music',
    image: 'song-arrangement.jpg',
    alt: 'Arrangement editor showing lines 8 and 9 marked Expanded, each with a note about the change.',
    description: 'Build verses and choruses, repeat a line, or add a break. Here the writer marks “Refine in the fire” as an expansion and explains the image beside the line.',
  },
  {
    title: 'Remember why you chose it',
    image: 'translation-history.jpg',
    alt: 'Briefing history for the final line with a decision to keep the promise to bless YHWH and guidance to aim for a 6/8 meter.',
    description: 'Should the ending promise to bless God or address God directly? Reopen the saved decision alongside the original request for a 6/8 meter.',
  },
];

const chapters = [
  [28, 'Inspect a Hebrew word'],
  [95, 'Trace a lyric back to its source'],
  [251, 'Review creative liberties and repeats'],
  [355, 'Organize projects and licenses'],
  [580, 'Start the Psalm 26 briefing'],
  [703, 'Follow an image across verses'],
  [854, 'Read the Hebrew and Greek highlights'],
] as const;

function Screenshot({ file, alt, phone = false, primary = false }: {
  file: string; alt: string; phone?: boolean; primary?: boolean;
}) {
  const src = `./screenshots/current/${file}`;
  return (
    <a className="tour-shot" href={src} target="_blank" rel="noopener noreferrer"
      aria-label={`Enlarge screenshot: ${alt}`}>
      <img src={src} alt={alt} width={phone ? 860 : 1265} height={phone ? 1826 : 712}
        loading={primary ? 'eager' : 'lazy'} fetchPriority={primary ? 'high' : 'auto'} />
      <svg aria-hidden="true" viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.6">
        <path d="M11 3h6v6m0-6-6 6M9 17H3v-6m0 6 6-6" />
      </svg>
    </a>
  );
}

export function WelcomePage() {
  useEffect(() => {
    // GitHub links can arrive before React has mounted the target section.
    const target = document.getElementById(window.location.hash.slice(1));
    if (target instanceof HTMLDetailsElement) target.open = true;
    target?.scrollIntoView();
  }, []);

  return (
    <main className="welcome-shell">
      <header className="tour-header">
        <a className="tour-brand" href="./">
          <img src="./brand/alephtav-mark.svg" width="42" height="42" alt="" />
          AlephTav
        </a>
        <nav aria-label="Project">
          <a href="#video">Video guide</a>
          <a href={`${docsUrl}/README.md`}>Docs</a>
          <a href={repoUrl}>GitHub <span aria-hidden="true">↗</span></a>
        </nav>
      </header>

      <section aria-labelledby="walkthrough-title">
        <div className="tour-hero">
          <div className="tour-intro">
            <h1 className="tour-label">Psalms Copyleft Workbench</h1>
            <h2 id="walkthrough-title">See a psalm<br />become <em>a song</em></h2>
            <p>Translate the Psalms into singable English. Follow each lyric back to the Hebrew or Greek and see how your choices shaped the song.</p>
            <div className="tour-actions">
              {!publicSite && <a className="tour-primary" href="#/workbench">Open Workbench <span aria-hidden="true">→</span></a>}
              <a className={publicSite ? 'tour-primary' : undefined} href={videoUrl}>
                <svg aria-hidden="true" viewBox="0 0 16 16" width="16" height="16"><path d="M3 1.5v13L14.5 8Z" fill="currentColor" /></svg>
                Watch walkthrough <small>15:28</small>
              </a>
              {publicSite && <a href="#run-it">Get started locally <span aria-hidden="true">↓</span></a>}
            </div>
          </div>
          <figure className="tour-map">
            <Screenshot file="source-flow.jpg" primary
              alt="Gold ribbons link Hebrew Psalm 26:3 to lines 10–12. A blue-green ribbon from Greek Psalm 25:3 joins the English lyric on line 12." />
            <figcaption>
              <strong>Psalm 26 · Sources</strong>
              <span>Hebrew</span><span>Greek</span>
            </figcaption>
          </figure>
        </div>

        <div className="tour-reading">
          <div>
            <p className="tour-label">Literal · Psalm 26:3</p>
            <p>“and I <em>walk</em> in your truth.”</p>
          </div>
          <div>
            <p className="tour-label">Song · Line 12</p>
            <p>“and I <em>please you</em> in your truth.”</p>
          </div>
          <div>
            Why the different verb? Follow the blue-green ribbon to the Greek reading of the same verse, numbered 25:3 in the Septuagint.
            <a href={`${videoUrl}?t=854`}>See the choice at 14:14 ↗</a>
          </div>
        </div>

        <div className="tour-gallery">
          <p className="tour-label">Behind the draft · Bone and Ash</p>
          <h2>Brief, decide, translate</h2>
          <div className="tour-examples">
            {examples.map(example => (
              <figure key={example.image}>
                <Screenshot file={example.image} alt={example.alt} />
                <figcaption>
                  <h3>{example.title}</h3>
                  <p>{example.description}</p>
                </figcaption>
              </figure>
            ))}
          </div>
        </div>

        <div className="tour-phone">
          <div className="tour-pair">
            <Screenshot file="phone-compare.png" phone alt="Psalm 26:3 in the phone comparison view, with the Hebrew verb for walking selected above two English readings." />
            <Screenshot file="phone-evidence.png" phone alt="Word evidence on a phone showing the selected verb’s form, meaning, Greek counterpart and analysis of the lyric." />
          </div>
          <div>
            <p className="tour-label">On your phone</p>
            <h2>What does the Hebrew say?</h2>
            <p>Tap the word glossed “and I walk about.” <strong>Word evidence</strong> shows its dictionary form and grammar. The analysis flags “please you” because the Hebrew verb describes walking or living. The source map shows where the Greek influenced the line.</p>
            <p>Compare the proposed wording with the literal reading, review it verse by verse, or switch to <strong>Full workbench</strong> to see the source map.</p>
          </div>
        </div>
        <details className="tour-credits" id="source-credits">
          <summary>About these examples and source credits</summary>
          <p>These screenshots show a local Psalm 26 draft and its saved study context. Drafts and proposed lexical matches remain subject to review.</p>
          <p>Hebrew: Tanach.us UXLC/WLC (public domain), with <a href="https://github.com/Clear-Bible/macula-hebrew">MACULA Hebrew</a> word data (CC BY 4.0) and <a href="https://github.com/openscriptures/morphhb">Open Scriptures Hebrew Bible</a> morphology (Open Scriptural Data).</p>
          <p>Greek: H. B. Swete, <i>The Old Testament in Greek according to the Septuagint</i>, vol. 2 (Cambridge, 1896), Psalms; transcribed from page images by the rahlfs1931-psalter project (CC BY-SA 4.0). Word meanings use <a href="https://www.STEPBible.org">STEP Bible</a>, based on work at Tyndale House Cambridge (TBESG brief Greek definitions and TIPNR names, CC BY 4.0), reformatted and matched to proposed lemmas; and <a href="https://github.com/QuantForgeSoftware/lxx">QuantForgeSoftware/lxx</a> Morpheus analyses of the First1KGreek Swete transcription (CC BY-SA 4.0), matched to local Swete spellings as unreviewed candidates.</p>
          <p>Additional Greek dictionary context: <i>A Greek-English Lexicon</i>, Liddell, Scott, Jones and McKenzie, Clarendon Press, provided by <a href="https://github.com/PerseusDL/lexica/">Perseus Digital Library</a> with National Endowment for the Humanities funding (CC BY-SA 4.0). Lookup keys convert Beta Code and omit quantity marks; brief English entries and explicit dictionary cross-references are retained as proposed matches. License terms: <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a> and <a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>.</p>
        </details>
      </section>

      <section className="tour-video" id="video" aria-labelledby="video-title">
        <div>
          <p className="tour-label">Video guide · 15:28</p>
          <h2 id="video-title">Inside the workbench</h2>
          <p>When a psalm repeats a word three times, should the song do the same? Watch WirelessDreamer check a draft for lost emphasis, then start a new translation of Psalm 26.</p>
          <a href={videoUrl}>Watch the full walkthrough on YouTube ↗</a>
        </div>
        <ol>
          {chapters.map(([seconds, label]) => (
            <li key={seconds}>
              <a href={`${videoUrl}?t=${seconds}`}>
                <span>{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</span>
                {label}
              </a>
            </li>
          ))}
        </ol>
      </section>

      <section className="tour-setup" id="run-it" aria-labelledby="setup-title">
        <p className="tour-label">Run AlephTav</p>
        <h2 id="setup-title">Quick local startup</h2>
        <p>Projects and the editor run on your machine. Start with Git, Python 3.11+, Node.js 20+ and npm. Choose one setup script for your platform.</p>
        <div className="tour-commands">
          {setup.map(({ platform, script, install }) => (
            <div key={platform}>
              <h3>{platform}</h3>
              <pre><code>{`git clone ${repoUrl}.git\ncd AlephTav\n${script} ${install}`}</code></pre>
              <p>Next time, run <code>{script}</code></p>
            </div>
          ))}
        </div>
        <p>Open <code>http://127.0.0.1:43173/#/workbench</code>. Choose <strong>Bone and Ash</strong> under Project, select <strong>Psalm 26</strong> and open <strong>Sources</strong>. Select line 12 to read the writer’s explanation.</p>
        <p>The Greek preview needs additional source data and approval. The saved explanation is available with the default setup. New Codex-assisted briefings and translations require a configured connection.</p>
        <details>
          <summary>Source coverage and review</summary>
          <p>The editor focuses on the Psalms. Lexical lookup resources cover Septuagint and Greek New Testament forms. Word meanings are reading aids. Preview sources, proposed matches and unresolved words remain labeled.</p>
          <p>Source permissions govern display, generation and export. Canonical changes and releases require <a href={`${docsUrl}/REVIEW_POLICY.md`}>reviewer approval</a>.</p>
        </details>
      </section>

      <footer className="tour-footer">
        <strong>AlephTav</strong>
        <a href={`${repoUrl}/blob/main/README.md#run-the-workbench`}>Setup guide</a>
        <a href={`${docsUrl}/TRANSLATION_POLICY.md`}>Translation policy</a>
        <a href={`${docsUrl}/DATA_SOURCES.md`}>Data sources</a>
      </footer>
    </main>
  );
}
