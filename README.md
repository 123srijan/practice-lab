# Practice Lab — Coding Education Platform

**Live website:** [Open Practice Lab](https://pasta-dental-deer.abasthan.app/)

A Flask + SQLite coding education platform with a LeetCode-style learning experience and Practice Lab's original green-and-cream visual identity (`https://pasta-dental-deer.abasthan.app/`).

## Key Features

- **Restored Green-and-Cream Design System + Forest Dark Theme**:
  - Soft warm cream backgrounds (`#fbfbf8`), signature lime-green primary buttons (`#a8f06a`), dark forest-green accents (`#235a2f`), `Space Grotesk` headings, `DM Sans` body typography, `DM Mono` code typography, and a persistent forest-charcoal dark theme (`pl_theme`).
- **5-Star Difficulty System** across every card, workspace, profile, roadmap, daily challenge, and submission:
  - `★☆☆☆☆` Beginner (44) · `★★☆☆☆` Easy (63) · `★★★☆☆` Intermediate (58) · `★★★★☆` Hard (41) · `★★★★★` Expert (19)
- **Problem Library (`problems_catalog.py` + `data/problem_packs/*.json`)**:
  - **225 genuinely distinct problems** across all **15 languages** and **20 topics**:
    - Python (80), SQL (40), Java (26), C++ (26), JavaScript (8), C (6), C# (6), TypeScript (6), Go (6), Rust (6), PHP (3), Ruby (3), Kotlin (3), Swift (3), Dart (3).
  - **Modular expansion toward 1,000+ problems**: drop validated JSON packs into `data/problem_packs/*.json` and `load_all_problems()` merges them automatically.
- **Daily Coding Challenge (`/daily`)**:
  - Deterministic UTC date-based daily problem (same challenge for all students each day), daily streak counter, deduplicated daily rewards, and 14-day archive.
- **12 Structured Learning Roadmaps (`/paths`)**:
  - Python Beginner, Python DSA, SQL Fundamentals, Java Fundamentals, C++ Fundamentals, Arrays & Strings, Linked Lists, Stacks & Queues, Trees & Graphs, Dynamic Programming, Interview Preparation, and Advanced Algorithms—each with completion tracking and Continue Learning links.
- **Browser-Based Coding Workspace (`/problem/<id>`)**:
  - Desktop split layout + mobile 3-tab switcher (`Problem` | `Editor` | `Results`), syntax highlighting, line numbers, custom `stdin`, `Run Sample Tests`, `Submit Solution`, debounced draft autosave with timestamps, expand editor, copy/clear output, keyboard shortcuts (`Ctrl+Enter`, `Ctrl+Shift+Enter`, `Ctrl+S`), and progressive hints.
  - Built-in live execution for **Python** (isolated `-I` subprocess judge with `tracemalloc` KB & runtime ms) and **SQL** (read-only in-memory SQLite 4-table schema with shared SQL validator + `set_authorizer`).
  - Optional hosted execution for all 14 non-SQL languages via any Piston v2 endpoint (`PRACTICE_LAB_EXECUTOR_URL`).
- **Student Profile, Streaks, Badges & Shareable Cards (`/profile`)**:
  - Unique solved count, acceptance rate, current & longest streaks, 5-star SVG progress chart, 12-week daily activity calendar, 11 earned/locked achievement badges with progress bars, completed learning paths, bookmarks, and privacy-safe Shareable Achievement Cards (text copy + SVG download).
- **Optional Weekly & All-Time Leaderboard (`/leaderboard`)**:
  - Strictly opt-in rankings with custom public display name, star-weighted unique-problem scoring, and deterministic tie-breaking.
- **Submission History (`/submissions`)**:
  - Search by problem title, filter by verdict and language, pagination, and full code/verdict inspection.
- **Authentication & Privacy (`/login`, `/register`, `/auth/google`, `/privacy`)**:
  - Email/password accounts + **Sign in with Google** (OAuth 2.0 with CSRF state & `email_verified` check).
  - Fixed GA4 Consent Mode v2 (`G-3PDSP0NMM3`) banner with `[hidden] { display: none !important; }`, persistent `localStorage` choice, Cookie Preferences modal reopen, and save confirmation toast.

## Local Quick Start

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

Run the test suite:

```bash
python -m unittest discover -s tests -v
```

## Hosted Deployment (Abasthan / Gunicorn)

```bash
export PRACTICE_LAB_PUBLIC_MODE=1
export PRACTICE_LAB_SECRET_KEY="<generate-a-long-random-hex-key>"
export PRACTICE_LAB_DB_PATH="/data/practice.db"
gunicorn app:app --bind 0.0.0.0:8080
```

### Environment Variables

| Variable | Purpose |
| --- | --- |
| `PRACTICE_LAB_PUBLIC_MODE` | Set to `1` in production to disable local Studio and PowerShell routes. |
| `PRACTICE_LAB_SECRET_KEY` | Strong secret key for signed Flask sessions & CSRF tokens. |
| `PRACTICE_LAB_DB_PATH` | Path to SQLite DB on a persistent volume. |
| `PRACTICE_LAB_EXECUTOR_URL` | Optional Piston v2 endpoint for executing Java, C++, JS, C, C#, TS, Go, Rust, PHP, Ruby, Kotlin, Swift, and Dart. |
| `PRACTICE_LAB_EXECUTOR_KEY` | Optional Bearer token for your hosted executor service. |
| `GOOGLE_CLIENT_ID` | Google Cloud OAuth 2.0 Web Client ID for Sign in with Google. |
| `GOOGLE_CLIENT_SECRET` | Google Cloud OAuth 2.0 Web Client Secret. |
| `GOOGLE_REDIRECT_URI` | Optional explicit callback URL (`https://pasta-dental-deer.abasthan.app/auth/google/callback`). |
| `PRACTICE_LAB_GA4_ID` | Defaults to `G-3PDSP0NMM3`. |
