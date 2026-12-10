# 3D ASL Interpreter Studio

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Render-46E3B7?logo=render&logoColor=white)](https://threed-speech-to-sign.onrender.com/)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Three.js](https://img.shields.io/badge/Three.js-0.160.0-black)
![VRM](https://img.shields.io/badge/Avatar-VRM%201.0-indigo)
![Chrome Extension](https://img.shields.io/badge/Chrome-Manifest%20V3-green)

**3D ASL Interpreter Studio** is a real-time English-to-American Sign Language (ASL) translation platform that drives a waist-up 3D VRM 1.0 humanoid interpreter across **YouTube videos**, **uploaded MP4/WebM videos**, **typed text**, and **live microphone speech**, paired with a **Chrome Manifest V3 Extension** that docks the interpreter directly over YouTube.

> **Live Web Studio:** [threed-speech-to-sign.onrender.com](https://threed-speech-to-sign.onrender.com/)  
> Click **Download Extension** in the top bar to grab the pre-configured Chrome extension `.zip`—no local Python server required.

---

## Key Features

- **AI English-to-ASL Grammar & NMM Engine (`gemini-3.5-flash-lite`):**
  Translates English into Time-Topic-Comment ASL gloss with SQLite caching (`gloss_cache.db`) and deterministic offline rule-based fallback. Emits Non-Manual Marker (NMM) metadata for `wh_question`, `yes_no_question`, and `negated_indices`.
- **Context-Aware Dual Translation Modes:**
  - **`complete_asl` (Web Text & Live Mic):** Full ASL grammar using `signs.db` mocap clips plus complete letter-by-letter A–Z fingerspelling for names and out-of-vocabulary words.
  - **`realtime_video` (YouTube URL, Uploaded Video & Chrome Extension):** Time-budgeted Action Planner using non-intrusive on-screen **Entity Spotlight Pills** (`#entityDisplayPill`) plus short conceptual signs for long proper nouns/spells so fast video captions finish cleanly inside their timestamp windows.
- **3D Biomechanical Kinematics Engine (Three.js + VRM 1.0):**
  - Analytical Two-Bone Inverse Kinematics (Law of Cosines) with a 70/30 gravity-weighted elbow pole vector.
  - `QuatOneEuroFilter` smoothing, 5th-order minimum-jerk co-articulation between signs, and 60/40 forearm twist distribution.
  - Bone-driven facial NMMs (eyebrow furrow/raise, eye blinks, head nods/shakes, jaw cadence) and calibrated 3-point PBR studio lighting on a Light Glassmorphism UI.
- **Chrome Manifest V3 Extension (`chrome-extension/`):**
  Docks the waist-up 3D interpreter (`/?mode=extension`) onto `youtube.com/watch*` with live `currentTime`, play/pause, seek, and playback-rate synchronization.
- **Automated ASL Correctness Verifier (`window.__aslVerifier`):**
  Built-in kinematic, grounding, arm-spread, NMM brow, Entity Pill, and dual-mode verification suite.

---

## System Architecture & Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Frontend & 3D Rig** | HTML5, Light Glassmorphism CSS, Three.js (`0.160.0`), `@pixiv` VRM 1.0 (`avatar.vrm`), Web Speech API |
| **Backend Server** | Python 3 (`http.server`, `sqlite3`, `requests`, `youtube-transcript-api`) |
| **AI / NLP Glossing** | Google Gemini (`gemini-3.5-flash-lite`) + offline stemmer/reordering fallback |
| **Motion Database** | `signs.db` (44.6 MB SQLite sign mocap clips) + local `gloss_cache.db` |
| **Chrome Extension** | Manifest V3 (`popup.html`, `popup.js`, `content.js`, `overlay.css`) |

---

## Project Structure

```text
.
├── index.html                  # 3D Web Studio, Two-Bone IK engine, Light Glassmorphism UI & __aslVerifier
├── server.py                   # HTTP server, /api/gloss Action Planner, YouTube transcript & config APIs
├── avatar.vrm                  # 3D VRM 1.0 humanoid interpreter model (16.65 MB)
├── signs.db                    # SQLite ASL mocap clip database (44.59 MB)
├── api_key.example.json        # Template for local api_key.json (never commit real keys)
├── chrome-extension/           # Manifest V3 YouTube floating corner overlay extension
│   ├── manifest.json
│   ├── popup.html / popup.css / popup.js
│   ├── content.js / overlay.css
│   └── icons/
├── scripts/                    # Dataset & database utility scripts
├── adapters/                   # Pipeline adapters
├── docs/                       # Reference notes
├── convert_signavatars.py      # SignAvatars conversion helper
├── map_words_to_db.py          # Vocabulary-to-DB mapper
└── merge_db.py                 # SQLite clip merger
```

---

## Quick Start & Setup

1. **Clone the repository:**
   ```bash
   git clone https://github.com/AryanGadale/3D-Speech-to-sign.git
   cd 3D-Speech-to-sign
   ```

2. **Install Python dependencies:**
   ```bash
   pip install requests youtube-transcript-api
   ```

3. **Configure your Gemini API key (optional — offline fallback works without it):**
   ```bash
   cp api_key.example.json api_key.json
   ```
   Open `api_key.json` and replace `YOUR_GEMINI_API_KEY_HERE` with your Gemini API key. (`api_key.json` is excluded via `.gitignore`.)

4. **Start the server and open Web Studio:**
   ```bash
   python server.py
   ```
   Open `http://localhost:8000` in Chrome.

5. **Load the Chrome Extension for YouTube:**
   - Open `chrome://extensions` and enable **Developer mode**.
   - Click **Load unpacked** and select the `chrome-extension/` folder.
   - Open any captioned YouTube video (`https://www.youtube.com/watch?v=...`) to see the floating 3D ASL interpreter.

---

## Future Scope

- High-DOF SMPL-X hand and finger articulation rigs
- Indian Sign Language (ISL) and multi-region sign gloss adapters
- Local Whisper / ASR fallback for uncaptioned videos
