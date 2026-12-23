# AlephTav · Psalms Translation Workbench

Translate the Psalms into English lyrics you can sing. Follow a line back to the Hebrew or Greek, see what changed to fit the music, and keep a record of why you chose those words.

**[▶ Watch the walkthrough on YouTube (15:28)](https://youtu.be/-vwQj9QbHfw)** · [Visual tour](https://wirelessdreamer.github.io/AlephTav/) · [Run locally](#run-the-workbench) · [Docs](docs/README.md)

[![Psalm 26 in Sources. Gold ribbons connect Hebrew verse 3 to lines 10–12 of the English song. A blue-green ribbon from Greek Psalm 25:3 joins line 12.](app/ui/public/screenshots/current/source-flow.jpg)](app/ui/public/screenshots/current/source-flow.jpg)

**Why does line 12 say “I please you in your truth”?** The literal reading of Psalm 26:3 says “I walk in your truth.” Follow the blue-green ribbon to the Greek verb for “please” in Psalm 25:3 of the Septuagint. The two editions number this psalm differently. [See the choice in the video at 14:14](https://youtu.be/-vwQj9QbHfw?t=854).

## Inside the Psalm 26 draft

In the *Bone and Ash* project, the writer asked for a song in 6/8 time. [Watch the draft begin at 9:40](https://youtu.be/-vwQj9QbHfw?t=580) or select a screenshot to enlarge it.

| Choose the opening words | Shape the song |
| --- | --- |
| [![Translator’s briefing with the Hebrew, Greek and two readings of the opening request](app/ui/public/screenshots/current/translator-briefing.jpg)](app/ui/public/screenshots/current/translator-briefing.jpg) | [![Arrangement with source verses, repeated sections, and notes on two expanded lines](app/ui/public/screenshots/current/song-arrangement.jpg)](app/ui/public/screenshots/current/song-arrangement.jpg) |
| **“Judge me” or “vindicate me”?** Compare the readings in the briefing. Saved answers and notes guide the translation. | **“Refine in the fire”** makes an image explicit. Mark the line as expanded, explain the choice, and arrange stanzas and repeats around it. |

### Check a word on your phone

<p align="center">
  <a href="app/ui/public/screenshots/current/phone-compare.png"><img src="app/ui/public/screenshots/current/phone-compare.png" width="36%" alt="Psalm 26:3 on a phone with the Hebrew verb highlighted above the literal and lyrical English readings"></a>
  &nbsp;
  <a href="app/ui/public/screenshots/current/phone-evidence.png"><img src="app/ui/public/screenshots/current/phone-evidence.png" width="36%" alt="Word evidence for the verb meaning to walk, including morphology, the Greek reading and a note questioning the English choice"></a>
</p>

Tap the Hebrew word glossed **“and I walk about”**. **Word evidence** flags “please you” because the Hebrew verb describes walking or living. Switch to **Full workbench** to see where the writer drew on the Greek.

### Revisit a decision

Why does the closing line promise to bless the LORD instead of addressing God directly? Open **Briefing & guidance history** to read the question, the decision, and the musical instructions saved with it.

[![The saved briefing history shows the choice to keep a promise to bless YHWH alongside the instruction to aim for a 6/8 meter](app/ui/public/screenshots/current/translation-history.jpg)](app/ui/public/screenshots/current/translation-history.jpg)

Keep separate translations in projects and import existing lyrics. **Liberties** identifies expansions, omissions, and additions for review. Take the **Raw text** into rehearsal, export the verse comparison as Markdown or CSV, or print it to PDF.

These examples show a proposed translation with optional Greek resources. Word glosses and preview matches are study aids. [Screenshot credits and licenses](https://wirelessdreamer.github.io/AlephTav/#source-credits) · [Source policy](docs/DATA_SOURCES.md)

## Video walkthrough

[Watch the full walkthrough by WirelessDreamer](https://youtu.be/-vwQj9QbHfw) or jump to a topic below.

| Time | In the workbench |
| --- | --- |
| [0:28](https://youtu.be/-vwQj9QbHfw?t=28) | Open a verse and inspect a word’s lemma and morphology. |
| [1:35](https://youtu.be/-vwQj9QbHfw?t=95) | Trace a line to its source and check whether the lyric preserves repetition. |
| [4:11](https://youtu.be/-vwQj9QbHfw?t=251) | Review creative liberties, musical directions and song structure. |
| [5:55](https://youtu.be/-vwQj9QbHfw?t=355) | Explore projects, licensing and *Bone and Ash*. |
| [9:40](https://youtu.be/-vwQj9QbHfw?t=580) | Start Psalm 26 and work through the translator’s briefing. |
| [11:43](https://youtu.be/-vwQj9QbHfw?t=703) | Compare images of walking, sitting and standing across the psalm. |
| [14:14](https://youtu.be/-vwQj9QbHfw?t=854) | Read the Hebrew and Greek highlights in the finished arrangement. |

## Run the workbench

The [public tour](https://wirelessdreamer.github.io/AlephTav/) needs no installation. The editor, saved projects and API run on your machine. Start with Git, Python 3.11+, Node.js 20+ and npm.

```sh
git clone https://github.com/wirelessdreamer/AlephTav.git
cd AlephTav
```

Choose the script for your platform. The install flag sets up or updates dependencies. Later launches reuse them.

### macOS / Linux

```bash
# First run or dependency update
./setup.sh --install

# Subsequent launches
./setup.sh
```

### Windows PowerShell

```powershell
# First run or dependency update
.\setup.ps1 -Install

# Subsequent launches
.\setup.ps1
```

### First visit

Open the [local workbench](http://127.0.0.1:43173/#/workbench). Choose **Bone and Ash** under **Project**, select **Psalm 26**, then open **Sources** and select line **12** to see its evidence. To try the phone view on the same computer, narrow the browser to 720 pixels or less and open verse 3 in **Compare**.

A fresh setup may show Hebrew alone. The Greek preview requires separately installed and approved source data. You can inspect saved work without running an assistant. New Codex-assisted briefings, translations and analyses require a configured Codex connection.

### Startup options

Both setup scripts follow the same defaults.

- require Python `>=3.11`, Node.js, and npm
- reuse the `.venv` created during installation
- install the read-along voices into `.venv-tts` and download their models, if missing or out of date (see below)
- start the API on `http://127.0.0.1:43174`
- start the UI on `http://127.0.0.1:43173`

Use these options to rebuild indexes, prepare data without starting the servers, or change ports.

```bash
./setup.sh --rebuild
./setup.sh --skip-start
./setup.sh --api-port 8010 --ui-port 5174
```

```powershell
.\setup.ps1 -Rebuild
.\setup.ps1 -SkipStart
.\setup.ps1 -ApiPort 8010 -UiPort 5174
```

### Read-along voices

Every verse has a **Read along** panel (open a verse on the comparison page) that speaks the Hebrew or the LXX Greek with the words highlighted as they are read. The voices run in their own Python environment, `.venv-tts`, so the app's `.venv` stays light. The setup scripts build it for you:

- The first run downloads about 4 GB of packages and 4 GB of voice models, which takes a while. Later runs check one file and move on.
- It is redone automatically when `requirements-tts.txt` changes.
- An NVIDIA GPU makes new verses generate in seconds. Without one the voices still work on the CPU, more slowly. Generated audio is cached under `data/derived/read_along/`, so each verse is generated once per voice.
- If the install fails (no network, for example), setup warns and the app still starts without voices. Re-run setup to try again.
- To skip it, pass `--skip-voices` / `-SkipVoices`. To build it on its own, run `python scripts/setup_tts.py` (add `--force` to rebuild).
- To use a different Python that already has the voice packages, set `tts.python` in the assistant settings.

## Rebuild And Validate Content

Use `./setup.sh --rebuild` or `.\setup.ps1 -Rebuild` to refresh existing data and indexes. To run each step yourself, use this sequence.

```bash
source .venv/bin/activate
python scripts/seed_project.py
python scripts/import_psalms.py
python scripts/build_indexes.py
python scripts/validate_content.py
python -m uvicorn app.api.main:app --host 127.0.0.1 --port 43174 --reload
```

With the virtual environment active, you can validate content, check licenses, export an approved release, or run tests.

```bash
psalms-workbench validate-content
psalms-workbench audit-licenses
psalms-workbench export-release v0.1.0
npm run build
npm test
npx playwright install chromium
ALEPHTAV_ROOT_DIR="$(mktemp -d)" npm run test:e2e
npx playwright test -c playwright.pages.config.ts
```

The browser tests use a disposable workspace. The separate Pages test builds the public site and checks desktop and phone layouts without the API.

## Documentation

AlephTav stores canonical text as Git-tracked JSON under [`content/`](content/). The FastAPI server and CLI share services and rebuildable SQLite indexes. The [React and TypeScript UI](app/ui/) connects to the local server. For scripted work, run `psalms-workbench tool list` to see the available MCP tools.

- [Documentation index](docs/README.md) and [contributor workflow](docs/CONTRIBUTING.md)
- [How translation choices are recorded](docs/TRANSLATION_CHOICES.md) and [how evidence is reviewed](docs/REVIEW_EVIDENCE_CONTRACT.md)
- [Translation policy](docs/TRANSLATION_POLICY.md), [review approvals](docs/REVIEW_POLICY.md) and [audit requirements](docs/AUDIT_POLICY.md)
- [Source permissions](docs/DATA_SOURCES.md) and [release process and branch protections](docs/RELEASE_PROCESS.md)
