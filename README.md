# Practice Lab — Coding Education Platform

A Flask + SQLite coding education platform designed for both local study and hosted web deployment (`https://pasta-dental-deer.abasthan.app/`).

## Key Features

- **5-Star Difficulty System** across every problem card, workspace, profile, and submission:
  - `★☆☆☆☆` Beginner (44) · `★★☆☆☆` Easy (63) · `★★★☆☆` Intermediate (58) · `★★★★☆` Hard (41) · `★★★★★` Expert (19)
- **Problem Library (`problems_catalog.py` + `data/problem_packs/*.json`)**:
  - **225 genuinely distinct problems** across all **15 languages** and **20 topics**:
    - Python (80), SQL (40), Java (26), C++ (26), JavaScript (8), C (6), C# (6), TypeScript (6), Go (6), Rust (6), PHP (3), Ruby (3), Kotlin (3), Swift (3), Dart (3).
  - Every problem includes a unique ID and title, problem statement, I/O format, constraints, examples with explanations, edge cases, progressive hints, reference solution, time/space complexity, and sample + hidden test cases.
  - **Modular scaling to 1,000+ problems**: drop additional validated JSON packs into `data/problem_packs/*.json` and `load_all_problems()` merges them automatically with zero code changes.
- **Browser-Based Coding Workspace (`/problem/<id>`)**:
  - Syntax-highlighted editor with line numbers, custom `stdin` runner, `Run Sample Tests`, `Submit Solution` (sample + hidden auto-grading), reset starter code, persistent drafts, bookmarks, and clear verdict badges (`Accepted`, `Wrong Answer`, `Compilation Error`, `Runtime Error`, `Time Limit Exceeded`).
  - Built-in cross-platform execution for **Python** (isolated `-I` subprocess judge with `tracemalloc` memory KB & runtime ms) and **SQL** (isolated in-memory SQLite 4-table dataset: `departments`, `employees`, `customers`, `orders`, enforced by shared read-only SQL validation + SQLite `set_authorizer`).
  - Optional hosted execution for all 14 non-SQL languages via any Piston v2 compatible service (`PRACTICE_LAB_EXECUTOR_URL`).
- **Student Profiles & Submission History (`/profile`, `/submissions`)**:
  - Total solved (counted once per problem even on repeat submissions), attempted count, acceptance rate, current & longest coding streaks, 5-star difficulty breakdown, visual SVG progress chart, 12-week daily activity calendar, topic-wise progress, languages practiced, badges, bookmarks, and revisit-able submission history.
- **Authentication (`/login`, `/register`, `/auth/google`)**:
  - Email/password accounts plus **Continue with Google** (OAuth 2.0) integrated with student profiles and progress.
- **Google Analytics 4 (`G-3PDSP0NMM3`) & Privacy (`/privacy`)**:
  - Google Consent Mode v2 (`analytics_storage: denied` until accepted), strips query parameters and private IDs, and never sends student code, credentials, or private profile details.
- **Local-Only Studio Separation (`/studio`)**:
  - Local Studio runs code and PowerShell commands directly as the OS user (**not a security sandbox**). It is strictly limited to loopback requests and automatically disabled when `PRACTICE_LAB_PUBLIC_MODE=1`.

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

Open `http://127.0.0.1:5000` in your browser.

Run the test suite:

```bash
python -m unittest discover -s tests -v
```

## Production / Hosted Deployment

Start with Gunicorn (Linux/container hosting):

```bash
export PRACTICE_LAB_PUBLIC_MODE=1
export PRACTICE_LAB_SECRET_KEY="<generate-a-long-random-hex-key>"
export PRACTICE_LAB_DB_PATH="/data/practice.db"
gunicorn -w 2 -b 0.0.0.0:${PORT:-5000} app:app
```

### Environment Variables

| Variable | Purpose |
| --- | --- |
| `PRACTICE_LAB_PUBLIC_MODE` | Set to `1` in production to disable local Studio and PowerShell routes. |
| `PRACTICE_LAB_SECRET_KEY` | Strong secret key for signed Flask sessions & CSRF tokens. |
| `PRACTICE_LAB_DB_PATH` | Path to SQLite DB on a **persistent volume** (containers wipe ephemeral disks on redeploy). |
| `PRACTICE_LAB_EXECUTOR_URL` | Optional Piston v2 endpoint (e.g. `https://your-piston-host/api/v2/execute`) to execute Java, C++, JS, C, C#, TS, Go, Rust, PHP, Ruby, Kotlin, Swift, and Dart in isolated containers. |
| `PRACTICE_LAB_EXECUTOR_KEY` | Optional Bearer token for your hosted executor service. |
| `GOOGLE_CLIENT_ID` | Google Cloud OAuth 2.0 Web Client ID for **Continue with Google**. |
| `GOOGLE_CLIENT_SECRET` | Google Cloud OAuth 2.0 Web Client Secret. |
| `GOOGLE_REDIRECT_URI` | Optional explicit callback URL (`https://pasta-dental-deer.abasthan.app/auth/google/callback`). |
| `PRACTICE_LAB_GA4_ID` | Defaults to `G-3PDSP0NMM3`. |

### Setting Up "Continue with Google"

1. Open **Google Cloud Console → APIs & Services → Credentials**.
2. Configure the **OAuth consent screen** (External, add scopes `openid`, `email`, `profile`).
3. Create an **OAuth client ID** of type **Web application**.
4. Add Authorized Redirect URIs:
   - `https://pasta-dental-deer.abasthan.app/auth/google/callback`
   - `http://127.0.0.1:5000/auth/google/callback` (for local testing)
5. Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in your hosting environment and restart the app.
