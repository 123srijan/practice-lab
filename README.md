# Practice Lab

A local-first coding practice app for Python fundamentals, data structures, algorithms, SQL, and language exploration. It uses Python 3.10+, Flask, and SQLite.

## Run locally

1. Use Python 3.10 or newer.
2. Create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Install dependencies and start the app:

   ```powershell
   pip install -r requirements.txt
   python app.py
   ```

4. Open `http://127.0.0.1:5001` in your browser. The app prints the source path and language count when it starts.

The SQLite database is created as `practice.db` on first start and automatically migrates existing tables when new columns are added.

## Run tests

Run the regression test suite with Python's built-in `unittest` module:

```powershell
python -m unittest discover -s tests -v
```

## What's included

- **Student accounts & recovery**: Registration and login by login ID or email, salted password hashes, CSRF protection on forms and JSON endpoints, per-account progress/bookmarks/credits, and configurable SMTP password recovery.
- **Auto-graded Python DSA (7 exercises)**: Examples, constraints, edge cases, progressive hints, complexity notes, clearly labeled reference solutions, saved draft code with reset, and per-test expected-vs-actual feedback with a 5-second timeout.
- **Auto-graded SQL (5 exercises)**: Seeded `employees` table schema and sample rows shown inline, progressive hints, returned-row previews, and a shared read-only `SELECT` validator backed by an isolated in-memory SQLite database.
- **Dashboard discovery**: Contextual continue/next-up action, recently practiced strip, bookmarks, and search/difficulty/status/topic filters (functional with or without JavaScript).
- **19 Language tracks**: Prompt-only study tracks (3 fundamentals problems each with reference solutions and learning tips) that show live local runtime availability and link directly to the Coding Studio.
- **Local Coding Studio (`/studio`)**: Code editor with stdin, SQL read-only schema view, PowerShell terminal tab, runtime detection, distinct compile/runtime/timeout/validation statuses, draft persistence in `localStorage`, and one-click output copy.

## Accounts, credits, and email recovery

Students create their own login ID, email address, and password (minimum 8 characters) at `/register`. Progress, saved code, bookmarks, and credits are private to each account. Credits are awarded once per solved exercise (+10) and once per language successfully run in the Studio (+2) to prevent repeated-run credit farming.

Password recovery sends a one-time link valid for 30 minutes. Configure these environment variables before launching the app: `PRACTICE_LAB_SMTP_HOST`, `PRACTICE_LAB_SMTP_PORT` (default `587`), `PRACTICE_LAB_SMTP_FROM`, `PRACTICE_LAB_SMTP_USER`, and `PRACTICE_LAB_SMTP_PASSWORD`. TLS is enabled by default (`PRACTICE_LAB_SMTP_STARTTLS=0` disables it). Optionally set `PRACTICE_LAB_BASE_URL` if running on a custom local port, and set a stable random `PRACTICE_LAB_SECRET` if login sessions should survive restarts.

## Important safety boundary

In local mode, the Coding Studio executes programs and PowerShell commands directly under your Windows user account. Python DSA submissions also execute as a subprocess under that same account; restricted built-ins and timeouts are not a sandbox. These programs can read or modify files your account can access. Timeouts (8 seconds for Studio code, 12 seconds for PowerShell, 5 seconds for Python DSA) and temporary working directories are **convenience limits, not a security sandbox**.

- Run only code and commands you trust.
- Keep Flask bound to `127.0.0.1` (`localhost`) and **do not expose this app to your LAN or the internet**.
- Both `/api/run` and `/api/terminal` require an authenticated session, a valid CSRF token, and a loopback client address (`127.0.0.1` / `::1`).
- Both SQL exercises and Studio SQL enforce a shared read-only single-`SELECT` policy (blocking mutations, `ATTACH`, `PRAGMA`, multiple statements, and comment tricks) and execute against an isolated in-memory `employees` database with a SQLite authorizer—never against `practice.db`.

## Runtime detection

Available Studio languages depend on compilers and interpreters detected on `PATH` (plus common Windows LLVM paths for `clang`/`clang++`, verified with standard C/C++ header probes). Python and SQLite work out of the box. Install a language's runtime/compiler and restart Practice Lab to enable execution in the Studio.

## Hosted public demo

For a hosted demo, use the `wsgi:app` entry point (or the included `Procfile`). This entry point sets public-demo mode, initializes the SQLite schema, disables arbitrary Python execution and the PowerShell terminal, and leaves read-only SQL practice available. Add `PRACTICE_LAB_SECRET` as a strong random environment variable in the host so sessions survive worker restarts. The demo SQLite database may be ephemeral on free hosting; do not rely on it for durable student records. Never deploy `app:app` directly to a public host because that is local mode and permits code execution.
