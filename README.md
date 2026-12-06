# 🌿 HDSFD — HD Student Focus Dashboard

[![Live App](https://img.shields.io/badge/Live%20App-hdsfd.pythonanywhere.com-8b5cf6?style=for-the-badge&logo=google-chrome&logoColor=white)](https://hdsfd.pythonanywhere.com/)
[![GitHub](https://img.shields.io/badge/GitHub-HyperHrishi--HD%2FHDSFD-10b981?style=for-the-badge&logo=github&logoColor=white)](https://github.com/HyperHrishi-HD/HDSFD)
[![YouTube](https://img.shields.io/badge/Creator-HyperHrishi%20HD-ff0000?style=for-the-badge&logo=youtube&logoColor=white)](https://www.youtube.com/@HyperHrishiHD?sub_confirmation=1)

**HDSFD** is a local-first student workspace built around focus, planning and revision. It combines a Pomodoro timer, tasks and exams, a physics-style sticky-note board, a study assistant, school-calendar imports, ambient audio and a living tree that grows from the work you finish.

It is a single-page app with a small Flask API, designed to feel calm and stay fast on a phone. You can explore it as a guest; signing in keeps your work in sync.

---

## ✨ What it does

### Focus and ambience
- Pomodoro timer with presets, a custom duration stepper and a logarithmic slider.
- Zen Mode: a distraction-free full-screen focus view with floating controls.
- Procedural rain and brown-noise soundscapes built with the Web Audio API.
- A music player with search, radio, queue, volume, next/previous and background playback.

### Tasks, calendar and exams
- Folder-based tasks with subtasks, priorities and deadlines.
- A monthly calendar with deadline and event markers.
- Weekly class timetable with live “in class / next class” status.
- Exam scheduling that creates a dedicated revision folder and rewards completion.
- Optional Google Calendar and Google Tasks sync for Google-linked accounts.

### Notes
- Skeuomorphic sticky notes with drag physics, five paper colours, resizing and vector pen drawing.
- Notes stay available across tabs and can be pinned to the board.
- A dedicated notes scroller keeps a touch gesture that starts on a note scrolling the board, not dragging the note.

### Study assistant
- A server-side assistant with a privacy-first workspace context.
- “Share workspace context” and “Allow app actions” are explicit toggles; when context is off, the assistant cannot read or change workspace data.
- If the server is unavailable, the browser can fall back to an on-device WebLLM model, and an optional Pro Cloud Mode can be enabled deliberately.
- The assistant can propose app actions such as creating a task, note, timer or exam; actions run through the same client executor as typed commands.

### School Connect
- Import assignments and calendar events from **CSV**, **ICS**, **PDF**, **TXT** and **DOCX**.
- A real PDF schedule is converted into the same internal CSV shape the existing importer already consumes; CSV and ICS pass through unchanged.
- Corrupt or unsupported files return a clear error instead of a silent empty import.
- Imports are owner-scoped, deduplicated by content hash, and never stored as raw uploads.

### Living tree and shop
- A procedural tree that grows from lifetime XP earned through study.
- More than 100 visual stages, from a sprout to a cosmic world tree.
- Vitality and healing: inactivity dulls the tree; focus sessions, tasks and exams restore it.
- Coins and upgrades, including growth boosts, streak protection and theme unlocks. Spending coins never shrinks the tree.

### Accounts and themes
- Google sign-in **or** a username/password account.
- Both account types unlock the same non-Google features: themes, shop, stats, notes, music and AI.
- Only features that literally call a Google API (Drive backup, Google Calendar, Google Tasks) require Google.
- Eight fluid gradient themes, with a midnight default.

### Music without a visible video
- Signed-in playback uses the project’s Cloudflare Worker relay for ad-free audio.
- Guests use the official YouTube player in a dedicated invisible host, so playback still works without exposing a video frame.
- The embed is never shown — during loading, playback, or fallback — and dead tracks fall back to a clear message or the next track.

---

## 🧱 Tech stack

| Layer | Technology |
| --- | --- |
| Frontend | Vanilla HTML, CSS and JavaScript; Tailwind utility classes; Lucide icons; Canvas, SVG and Liquid Glass v3 WebGL |
| App shell | Progressive Web App manifest and a network-first service worker |
| Backend | Python 3.10+, Flask 3, SQLite |
| Auth | Google OAuth 2.0 and hashed username/password sessions |
| AI | Google Gemini server proxy with a key pool; browser WebLLM fallback; optional Puter Pro Cloud Mode |
| Documents | Vendored `pypdf` zip bundle for PDF text extraction; built-in CSV/ICS/TXT/DOCX parsing |
| Music | Optional Cloudflare Worker relay (`relay/`) plus the official YouTube player fallback |
| Math | Locally vendored KaTeX, so formulas render without a CDN |

---

## 🔍 How it works

- **One page, many views.** Flask serves `index.html`; `app.js` owns the workspace state, `hdsfd-ui.js` handles shared UI helpers, and `liquid-glass.js` renders the shared Liquid Glass v3 material. One WebGL canvas refracts every main panel from its real DOM rectangle; overlays use the matching static CSS material. Low Power Mode falls back to that CSS material automatically on weak or reduced-motion devices, and the tree stays visible through the glass. Browsers do not expose an OS battery-saver flag, so Auto uses the Battery API's low/unplugged signal alongside sustained low frame rate, long tasks and WebGL loss.
- **Local-first data.** Workspace data is kept in `localStorage` for instant loads and mirrored to SQLite through the Flask API for signed-in accounts. Server queries are scoped to the session owner.
- **AI stays server-side.** The browser calls `/api/chat`; API keys live only in the server environment. The endpoint applies a persisted sliding-hour rate limit, a prompt cap and a 60 KB workspace-context cap. If no server model can answer, it returns `use_local_fallback` and the browser may load WebLLM.
- **Imports have one seam.** `school_import_input()` accepts an uploaded file and hands it to an isolated converter. PDF/TXT/DOCX become CSV; CSV and ICS are returned byte-for-byte. The existing parser, deduplication and persistence code is unchanged.
- **Music is tiered.** A signed-in session receives the relay origin; a guest never does. Both paths feed the same transport UI, and the YouTube iframe lives in a zero-opacity, pointer-transparent host so it is never visible.
- **Themes are account-aware.** A signed-in password account unlocks themes exactly like a Google account; only the signed-out state is restricted.

---

## 🚀 Run it locally

Requirements: Python 3.10 or newer.

```bash
git clone https://github.com/HyperHrishi-HD/HDSFD.git
cd HDSFD

python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

Open **http://localhost:5050/**.

The app runs without any credentials. Google sync, the hosted AI pool and the music relay stay disabled until you provide their configuration.

### Optional configuration

Copy the example files before adding real values:

- `google_credentials.json.example` → `google_credentials.json` for Google OAuth, Drive backup, Tasks and Calendar.
- `secrets_config.json.example` → `secrets_config.json` for a local Gemini key pool.
- `music_relay.json.example` → `music_relay.json` for your own relay origin.

Environment variables are also supported:

- `FLASK_SECRET_KEY` — required when `FLASK_ENV=production`; use a long random value.
- `GEMINI_API_KEY` or `GEMINI_API_KEYS` — one key, or a comma-separated pool.
- `HDSFD_MUSIC_RELAY` — relay base URL, as an alternative to `music_relay.json`.
- `PUBLIC_BASE_URL` — pin the public origin used to build the Google OAuth callback.

Real credentials, the SQLite database, the relay config and local logs are gitignored. Never commit them.

### Deployment and live checks

Repository workflows are manual unless noted:

- **CI** (`.github/workflows/ci.yml`) runs on every push and pull request: compile check plus the School Connect regression tests.
- **Deploy to PythonAnywhere** (`deploy-pa.yml`) uploads the runtime files through `scripts/deploy_pa.py` and reloads the webapp. It needs the `PA_API_TOKEN` repository secret; `PA_USERNAME` is optional when the account is not `HDSFD`.
- **Live API test** (`live-api-test.yml`) exercises the deployed API, including a backend reload to prove the rate limit is persistent. It needs the `PA_API_TOKEN` repository secret; `PA_USERNAME` is optional and defaults to `HDSFD`.
- **Live browser test** (`live-browser-test.yml`) runs the desktop/mobile, Liquid Glass v3 and music suites in Chromium against the live site, then the product regression pass (timer, tasks, notes, import, shop, settings, AI privacy, OAuth entry), 1440px/390px glass readability sampling and a CPU-throttled phone performance sample. It needs no credentials and has no baseline fixture: the v3 checks assert the current material directly.

Run the deploy workflow first, then both live suites. The API suite compares the hashes returned by `/api/build` with the checked-out files, so a stale upload fails loudly instead of passing silently.

### Deploying your own relay

The `relay/` directory contains a Cloudflare Worker that resolves audio and proxies streams. See `relay/wrangler.toml`, deploy it to your own Cloudflare account, then point `music_relay.json` at it. The relay is optional; without it, guest playback and the official embed fallback still work.

---

## 📁 Project layout

```text
.
├── app.py                  # Flask app, API routes, SQLite, AI proxy
├── index.html              # App shell and styles
├── app.js                  # Workspace state, views, music, AI client
├── hdsfd-ui.js             # Shared UI helpers
├── liquid-glass.js         # Shared WebGL Liquid Glass v3 renderer + Low Power Mode
├── liquid-glass-shader.js  # Extracted MIT glass vertex/fragment shader
├── sw.js / manifest.json   # PWA shell
├── backend/                # School Connect parser, importer and PDF framework
├── vendor/                 # Vendored pypdf, ytmusicapi and KaTeX
├── relay/                  # Optional Cloudflare Worker music relay
├── scripts/                # Local checks and deployment utilities
├── tests/                  # Parser, privacy and AI regression tests
└── requirements.txt
```

---

## 🔒 Privacy and security

- No API keys, OAuth secrets or personal credentials are committed; the repository ships placeholders only.
- Session tokens are random and stored as hashes; workspace rows are scoped by the authenticated owner.
- AI requests are rate-limited per IP and per username, and the limit is persisted in SQLite across restarts.
- With workspace context off, the assistant receives no tasks, notes, classes, exams, stats or history, and app actions are rejected.
- Uploaded files are converted in memory. Raw uploads are not written to disk or kept after the request.
- School imports are deduplicated by content hash and can be deleted per source.
- The public build contains no admin endpoints or private deployment code.

---

## 🧭 Next mission

The queued winter-break work lives in [`docs/NEXT_MISSION.md`](docs/NEXT_MISSION.md): the theme
system overhaul (re-colour the whole UI, not just the background), the tree growth/visual
upgrade, the coin-economy balance pass, and the full everything-audit. It is written as an
executable plan with scope, acceptance checks and open questions, and it is intentionally
**not** started yet.

---

## 👨‍💻 Creator

Built by [HyperHrishi HD](https://www.youtube.com/@HyperHrishiHD?sub_confirmation=1).

- Live app: [hdsfd.pythonanywhere.com](https://hdsfd.pythonanywhere.com/)
- Repository: [github.com/HyperHrishi-HD/HDSFD](https://github.com/HyperHrishi-HD/HDSFD)
