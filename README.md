# Practice Lab

A local-first coding practice app for Python fundamentals, data structures, algorithms, SQL, and language exploration. It uses Flask and SQLite.

## Run locally

1. Use Python 3.10 or newer.
2. Create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Install Flask and start the app:

   ```powershell
   pip install -r requirements.txt
   python app.py
   ```

4. Open http://127.0.0.1:5001 in your regular browser. The app prints the source path and language count when it starts.

The SQLite database is created as `practice.db` the first time the app starts.

## What's included

- Student registration and login by login ID or email
- Passwords stored as salted hashes and account-scoped challenge progress and credits
- Forgot-password links with configurable SMTP delivery
- Seven Python DSA exercises with sample test cases
- Five SQL exercises backed by a seeded `employees` table
- Rule-based hints
- Local attempt and solved tracking
- Responsive interface
- Local coding studio with a code runner and a separate PowerShell terminal tab
- Runtime discovery for common local compilers and interpreters
- Three practice problems per language track, with reference solutions and tips

## Accounts and email recovery

Students create their own login ID, email address, and password at `/register`. Use at least 8 characters for a password. Every account has its own challenge progress and credit score. Existing anonymous progress is assigned to the first account created after this upgrade.

Password recovery sends a one-time link valid for 30 minutes. Configure these environment variables before launching the app: `PRACTICE_LAB_SMTP_HOST`, `PRACTICE_LAB_SMTP_PORT` (default `587`), `PRACTICE_LAB_SMTP_FROM`, `PRACTICE_LAB_SMTP_USER`, and `PRACTICE_LAB_SMTP_PASSWORD`. TLS is enabled by default; set `PRACTICE_LAB_SMTP_STARTTLS=0` only when your mail provider requires it. Without SMTP settings, students must ask the app owner to configure email recovery.

Set a stable random `PRACTICE_LAB_SECRET` environment variable if login sessions should survive app restarts.

## Important safety note

The Studio runs programs and PowerShell commands as your Windows account. They can read or change files that your account can access. The runner applies a short time limit and uses a temporary working folder, but it is **not a security sandbox**. Run only code and commands you trust. Keep Flask bound to localhost and do not expose this app to your LAN or the internet.

The available language menu depends on what runtimes are installed and available on `PATH`. Python and SQLite are ready with the current setup. Other terminal choices include JavaScript, C, C++, Java, C#, TypeScript, Go, Rust, PHP, Ruby, Swift, Kotlin, Dart, R, MATLAB/Octave, Scala, Perl, and Lua. Install the compiler/interpreter for a language and restart the app to detect it.

## Next improvements

- Add custom test cases and explanations for complexity
- Add more exercises and topic filters
- Add a small dataset-backed ML feature only after collecting suitable practice data

## Language tracks

The dashboard currently lists 19 language tracks: Python, JavaScript, Java, C++, C, C#, TypeScript, Go, Rust, PHP, Ruby, Swift, Kotlin, Dart, R, MATLAB, Scala, Perl, and Lua. The practice tracks provide three questions each with solutions and tips. The terminal can run only languages whose runtime is installed locally.
