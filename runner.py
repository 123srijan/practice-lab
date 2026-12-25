"""Small local compiler launcher and shared SQL/Python runner for Practice Lab.

This is convenience tooling, not a security sandbox. Only run code you trust.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TIMEOUT_SECONDS = 8
DSA_TIMEOUT_SECONDS = 5
MAX_SOURCE_CHARS = 20_000
MAX_STDIN_CHARS = 10_000
MAX_OUTPUT_CHARS = 12_000
MAX_SQL_ROWS = 200
TEMP_ROOT = Path(__file__).resolve().parent / ".runtime_tmp"

SEED_EMPLOYEES = [
    (1, "Asha", "Engineering", 120000),
    (2, "Mina", "Engineering", 105000),
    (3, "Ravi", "Engineering", 95000),
    (4, "Noah", "Marketing", 88000),
    (5, "Ivy", "Marketing", 91000),
    (6, "Leo", "Sales", 82000),
    (7, "Zara", "Sales", 97000),
]

FORBIDDEN_SQL_KEYWORDS = frozenset({
    "INSERT", "UPDATE", "DELETE", "REPLACE", "DROP", "ALTER", "CREATE",
    "ATTACH", "DETACH", "PRAGMA", "VACUUM", "REINDEX", "BEGIN", "COMMIT",
    "ROLLBACK", "SAVEPOINT", "RELEASE", "ANALYZE", "TRIGGER", "EXPLAIN",
    "LOAD_EXTENSION",
})

LANGUAGES = {
    "python": ("Python", ".py", "script", [[sys.executable, "{file}"]]),
    "javascript": ("JavaScript", ".js", "script", [["node", "{file}"]]),
    "c": ("C", ".c", "compile_run", [["gcc", "{file}", "-o", "{bin}"], ["clang", "{file}", "-o", "{bin}"], ["{bin}"]]),
    "cpp": ("C++", ".cpp", "compile_run", [["g++", "{file}", "-o", "{bin}"], ["clang++", "{file}", "-o", "{bin}"], ["{bin}"]]),
    "java": ("Java", ".java", "compile_run", [["javac", "{file}"], ["java", "-cp", "{dir}", "Main"]]),
    "csharp": ("C#", ".cs", "script", [["dotnet-script", "{file}"]]),
    "typescript": ("TypeScript", ".ts", "script", [["tsx", "{file}"], ["ts-node", "{file}"]]),
    "go": ("Go", ".go", "script", [["go", "run", "{file}"]]),
    "rust": ("Rust", ".rs", "compile_run", [["rustc", "{file}", "-o", "{bin}"], ["{bin}"]]),
    "php": ("PHP", ".php", "script", [["php", "{file}"]]),
    "ruby": ("Ruby", ".rb", "script", [["ruby", "{file}"]]),
    "swift": ("Swift", ".swift", "script", [["swift", "{file}"]]),
    "kotlin": ("Kotlin", ".kt", "script", [["kotlinc", "-script", "{file}"]]),
    "dart": ("Dart", ".dart", "script", [["dart", "{file}"]]),
    "r": ("R", ".R", "script", [["Rscript", "{file}"]]),
    "matlab": ("MATLAB", ".m", "script", [["octave", "--quiet", "{file}"], ["matlab", "-batch", "run('{file}')"]]),
    "scala": ("Scala", ".scala", "script", [["scala", "{file}"]]),
    "perl": ("Perl", ".pl", "script", [["perl", "{file}"]]),
    "lua": ("Lua", ".lua", "script", [["lua", "{file}"]]),
    "sql": ("SQL", ".sql", "sql", []),
}

_RUNTIME_CACHE: list[dict] | None = None


def _tokenize_sql(query: str) -> tuple[list[tuple[str, str]], str | None]:
    tokens: list[tuple[str, str]] = []
    i = 0
    n = len(query)
    while i < n:
        ch = query[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "-" and i + 1 < n and query[i + 1] == "-":
            i += 2
            while i < n and query[i] != "\n":
                i += 1
            continue
        if ch == "/" and i + 1 < n and query[i + 1] == "*":
            end = query.find("*/", i + 2)
            if end == -1:
                return [], "SQL error: unclosed /* block comment."
            i = end + 2
            continue
        if ch == "'":
            i += 1
            buf = []
            closed = False
            while i < n:
                if query[i] == "'":
                    if i + 1 < n and query[i + 1] == "'":
                        buf.append("'")
                        i += 2
                    else:
                        i += 1
                        closed = True
                        break
                else:
                    buf.append(query[i])
                    i += 1
            if not closed:
                return [], "SQL error: unclosed single-quoted string literal."
            tokens.append(("string", "".join(buf)))
            continue
        if ch in ('"', "`", "["):
            closing = "]" if ch == "[" else ch
            i += 1
            buf = []
            closed = False
            while i < n:
                if query[i] == closing:
                    if closing != "]" and i + 1 < n and query[i + 1] == closing:
                        buf.append(closing)
                        i += 2
                    else:
                        i += 1
                        closed = True
                        break
                else:
                    buf.append(query[i])
                    i += 1
            if not closed:
                return [], "SQL error: unclosed quoted identifier."
            tokens.append(("ident", "".join(buf)))
            continue
        if ch.isalpha() or ch == "_":
            start = i
            i += 1
            while i < n and (query[i].isalnum() or query[i] in ("_", "$")):
                i += 1
            tokens.append(("word", query[start:i]))
            continue
        if ch == ";":
            tokens.append(("punct", ";"))
            i += 1
            continue
        tokens.append(("other", ch))
        i += 1
    return tokens, None


def validate_readonly_sql(query: str) -> tuple[bool, str]:
    if not isinstance(query, str) or not query.strip():
        return False, "Write a SELECT query before running it."
    if len(query) > MAX_SOURCE_CHARS:
        return False, f"Query is too long (maximum {MAX_SOURCE_CHARS} characters)."

    tokens, err = _tokenize_sql(query)
    if err:
        return False, err
    if not tokens:
        return False, "Write a SELECT query before running it."

    semicolon_positions = [idx for idx, (kind, val) in enumerate(tokens) if kind == "punct" and val == ";"]
    if len(semicolon_positions) > 1 or (semicolon_positions and semicolon_positions[0] != len(tokens) - 1):
        return False, "Submit one read-only SELECT statement at a time (multiple statements are not allowed)."

    body_tokens = tokens[:-1] if semicolon_positions else tokens
    if not body_tokens:
        return False, "Write a SELECT query before running it."

    first_kind, first_val = body_tokens[0]
    first_upper = first_val.upper() if first_kind == "word" else ""
    if first_upper not in {"SELECT", "WITH"}:
        return False, "Only a single read-only SELECT statement is allowed."

    words_upper = [val.upper() for kind, val in body_tokens if kind == "word"]
    for word in words_upper:
        if word in FORBIDDEN_SQL_KEYWORDS:
            return False, f"Only read-only SELECT queries are allowed ({word} statements are blocked)."

    if first_upper == "WITH" and "SELECT" not in words_upper:
        return False, "A WITH query must end in a read-only SELECT statement."

    return True, ""


def _sql_authorizer(action_code, arg1, arg2, db_name, trigger_name):
    if action_code == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action_code == sqlite3.SQLITE_READ:
        if arg1 in ("employees", "", None):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY
    if action_code == sqlite3.SQLITE_FUNCTION:
        if (arg2 or "").lower() == "load_extension":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    recursive_code = getattr(sqlite3, "SQLITE_RECURSIVE", None)
    if recursive_code is not None and action_code == recursive_code:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def run_readonly_sql(query: str, max_rows: int = MAX_SQL_ROWS) -> dict:
    started = time.monotonic()
    valid, error_msg = validate_readonly_sql(query)
    if not valid:
        return {
            "ok": False,
            "phase": "validation",
            "output": error_msg,
            "columns": [],
            "rows": [],
            "truncated": False,
            "duration_ms": int((time.monotonic() - started) * 1000),
        }

    db = sqlite3.connect(":memory:")
    try:
        db.execute(
            "CREATE TABLE employees (id INTEGER PRIMARY KEY, name TEXT NOT NULL, department TEXT NOT NULL, salary INTEGER NOT NULL)"
        )
        db.executemany(
            "INSERT INTO employees (id, name, department, salary) VALUES (?, ?, ?, ?)",
            SEED_EMPLOYEES,
        )
        db.set_authorizer(_sql_authorizer)
        cursor = db.execute(query)
        columns = [str(col[0]) for col in (cursor.description or [])]
        fetched = cursor.fetchmany(max_rows + 1)
        truncated = len(fetched) > max_rows
        rows = [tuple(row) for row in fetched[:max_rows]]

        if columns:
            lines = [" | ".join(columns)]
            lines.append("-" * len(lines[0]))
            lines.extend(" | ".join("NULL" if val is None else str(val) for val in row) for row in rows)
            if not rows:
                lines.append("(0 rows returned)")
            elif truncated:
                lines.append(f"... (showing first {max_rows} rows)")
            formatted = "\n".join(lines)
        else:
            formatted = "Query ran successfully (no rows)."

        return {
            "ok": True,
            "phase": "ok",
            "output": formatted[:MAX_OUTPUT_CHARS],
            "columns": columns,
            "rows": rows,
            "truncated": truncated,
            "duration_ms": int((time.monotonic() - started) * 1000),
        }
    except sqlite3.DatabaseError as exc:
        msg = str(exc)
        if "not authorized" in msg.lower():
            return {
                "ok": False,
                "phase": "validation",
                "output": "Only read-only SELECT queries against the employees table are allowed.",
                "columns": [],
                "rows": [],
                "truncated": False,
                "duration_ms": int((time.monotonic() - started) * 1000),
            }
        return {
            "ok": False,
            "phase": "run",
            "output": f"SQL error: {msg}",
            "columns": [],
            "rows": [],
            "truncated": False,
            "duration_ms": int((time.monotonic() - started) * 1000),
        }
    finally:
        db.close()


_DSA_WORKER_SCRIPT = r"""
import io, json, sys
from contextlib import redirect_stdout

payload = json.loads(sys.stdin.read())
source = payload["source"]
function_name = payload["function_name"]
tests = payload["tests"]

safe_builtins = {
    "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict,
    "enumerate": enumerate, "float": float, "int": int, "len": len,
    "list": list, "max": max, "min": min, "range": range, "reversed": reversed,
    "set": set, "sorted": sorted, "str": str, "sum": sum, "tuple": tuple,
    "zip": zip, "ValueError": ValueError, "TypeError": TypeError,
    "KeyError": KeyError, "IndexError": IndexError, "print": print,
    "chr": chr, "ord": ord, "divmod": divmod, "pow": pow, "round": round,
}
namespace = {"__builtins__": safe_builtins}
stdout_buf = io.StringIO()

try:
    compiled = compile(source, "<submission>", "exec")
except SyntaxError as exc:
    detail = f"Line {exc.lineno}: {exc.msg}" if exc.lineno else str(exc.msg)
    print(json.dumps({"ok": False, "phase": "syntax", "message": f"SyntaxError: {detail}", "stdout": "", "test_results": []}))
    sys.exit(0)

try:
    with redirect_stdout(stdout_buf):
        exec(compiled, namespace, namespace)
except Exception as exc:
    print(json.dumps({"ok": False, "phase": "runtime", "message": f"{type(exc).__name__}: {exc}", "stdout": stdout_buf.getvalue()[:4000], "test_results": []}))
    sys.exit(0)

func = namespace.get(function_name)
if not callable(func):
    print(json.dumps({"ok": False, "phase": "validation", "message": f"Define the required function: {function_name}.", "stdout": stdout_buf.getvalue()[:4000], "test_results": []}))
    sys.exit(0)

results = []
all_passed = True
first_failure = ""
for expr, expected in tests:
    try:
        with redirect_stdout(stdout_buf):
            actual = eval(expr, namespace, {function_name: func})
        passed = actual == expected
        if not passed and all_passed:
            first_failure = f"Test `{expr}` failed: expected {expected!r}, got {actual!r}."
        if not passed:
            all_passed = False
        results.append({
            "expression": expr,
            "expected": repr(expected),
            "actual": repr(actual),
            "passed": passed,
            "error": "",
        })
    except Exception as exc:
        all_passed = False
        err_text = f"{type(exc).__name__}: {exc}"
        if not first_failure:
            first_failure = f"Test `{expr}` raised {err_text}"
        results.append({
            "expression": expr,
            "expected": repr(expected),
            "actual": "",
            "passed": False,
            "error": err_text,
        })

msg = f"All {len(tests)} tests passed." if all_passed else first_failure
print(json.dumps({
    "ok": all_passed,
    "phase": "ok" if all_passed else "test_failure",
    "message": msg,
    "stdout": stdout_buf.getvalue()[:4000],
    "test_results": results,
}))
"""


def run_python_dsa(source: str, function_name: str, tests: list[tuple[str, object]]) -> dict:
    if not isinstance(source, str) or not source.strip():
        return {
            "ok": False,
            "phase": "validation",
            "message": "Write your Python solution before running it.",
            "stdout": "",
            "test_results": [],
        }
    if len(source) > MAX_SOURCE_CHARS:
        return {
            "ok": False,
            "phase": "validation",
            "message": f"Code is too long (maximum {MAX_SOURCE_CHARS} characters).",
            "stdout": "",
            "test_results": [],
        }
    payload = json.dumps({
        "source": source,
        "function_name": function_name,
        "tests": [[expr, expected] for expr, expected in tests],
    })
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", _DSA_WORKER_SCRIPT],
            input=payload,
            text=True,
            capture_output=True,
            timeout=DSA_TIMEOUT_SECONDS,
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "phase": "timeout",
            "message": f"Stopped: your solution exceeded the {DSA_TIMEOUT_SECONDS}-second time limit. Check for an infinite loop.",
            "stdout": "",
            "test_results": [],
        }
    except OSError:
        return {
            "ok": False,
            "phase": "runtime",
            "message": "Could not start the local Python runner.",
            "stdout": "",
            "test_results": [],
        }
    if proc.returncode != 0 or not proc.stdout.strip():
        return {
            "ok": False,
            "phase": "runtime",
            "message": "The Python runner exited unexpectedly. Check your code and try again.",
            "stdout": "",
            "test_results": [],
        }
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {
            "ok": False,
            "phase": "runtime",
            "message": "Could not read test results from the Python runner.",
            "stdout": "",
            "test_results": [],
        }


def _find_runtime(command):
    found = shutil.which(command)
    if found:
        return found
    if os.name == "nt" and command in {"clang", "clang++"}:
        program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
        candidate = program_files / "LLVM" / "bin" / f"{command}.exe"
        if candidate.is_file():
            return str(candidate)
    return None


def _has_standard_headers(compiler, header):
    try:
        probe = subprocess.run(
            [compiler, "-x", "c++" if header == "iostream" else "c", "-fsyntax-only", "-"],
            input=f"#include <{header}>\nint main(void) {{ return 0; }}\n",
            text=True, capture_output=True, timeout=3, shell=False, check=False,
        )
        return probe.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def available_runtimes(force_refresh: bool = False):
    global _RUNTIME_CACHE
    if _RUNTIME_CACHE is not None and not force_refresh:
        return [dict(item) for item in _RUNTIME_CACHE]
    result = []
    for key, (label, suffix, strategy, alternatives) in LANGUAGES.items():
        if strategy == "sql":
            result.append({"id": key, "name": label, "available": True,
                           "note": "SQLite is built into Python (read-only SELECT on employees)"})
            continue
        tools = {command[0] for alternative in alternatives for command in [alternative]
                 if not command[0].startswith("{")}
        found = [tool for tool in tools if _find_runtime(tool)]
        if os.name == "nt" and key in {"c", "cpp"} and found:
            compiler = next((tool for tool in ("gcc", "g++", "clang", "clang++") if tool in found), None)
            required_header = "stdio.h" if key == "c" else "iostream"
            if compiler and not _has_standard_headers(_find_runtime(compiler), required_header):
                result.append({
                    "id": key, "name": label, "available": False,
                    "note": f"{compiler} is installed, but its Windows C/C++ headers are missing. Install MSYS2 MinGW-w64 GCC or Visual Studio Build Tools, then restart Practice Lab.",
                })
                continue
        if key == "java" and not {"javac", "java"}.issubset(found):
            missing = sorted({"javac", "java"} - set(found))
            result.append({"id": key, "name": label, "available": False,
                           "note": f"Java JDK incomplete; not found: {', '.join(missing)}"})
            continue
        if found:
            note = f"Ready: {', '.join(sorted(found))}"
        else:
            install_notes = {
                "javascript": "Install Node.js, add node.exe to PATH, then restart the app",
                "c": "Install MSYS2 MinGW-w64 GCC or Visual Studio Build Tools, then restart the app",
                "cpp": "Install MSYS2 MinGW-w64 GCC or Visual Studio Build Tools, then restart the app",
                "java": "Install a JDK and add both javac.exe and java.exe to PATH, then restart the app",
            }
            note = install_notes.get(key, "Compiler/runtime not detected; install it and restart the app")
        result.append({"id": key, "name": label, "available": bool(found),
                       "note": note})
    _RUNTIME_CACHE = result
    return [dict(item) for item in result]


def _format(command, file_path, binary_path):
    return [part.format(file=str(file_path), dir=str(file_path.parent), bin=str(binary_path))
            for part in command]


def _sanitize_output(text: str, folder: Path | None = None) -> str:
    if not text:
        return ""
    if folder is not None:
        text = text.replace(str(folder), "<workspace>")
    return text


def _run(command, folder, stdin_text):
    return subprocess.run(command, cwd=folder, input=stdin_text, text=True,
                          capture_output=True, timeout=TIMEOUT_SECONDS,
                          shell=False, check=False)


def execute(language, source, stdin_text=""):
    if language not in LANGUAGES:
        return {"ok": False, "phase": "validation", "output": "Choose a supported language."}
    if not isinstance(source, str) or not source.strip():
        return {"ok": False, "phase": "validation", "output": "Write some code before you run it."}
    if len(source) > MAX_SOURCE_CHARS:
        return {"ok": False, "phase": "validation", "output": f"Code is too long (maximum {MAX_SOURCE_CHARS} characters)."}
    if not isinstance(stdin_text, str):
        stdin_text = ""
    if len(stdin_text) > MAX_STDIN_CHARS:
        return {"ok": False, "phase": "validation", "output": f"Program input is too long (maximum {MAX_STDIN_CHARS} characters)."}

    label, suffix, strategy, commands = LANGUAGES[language]
    if strategy == "sql":
        res = run_readonly_sql(source)
        return {
            "ok": res["ok"],
            "phase": res["phase"],
            "output": res["output"],
            "duration_ms": res["duration_ms"],
        }

    started = time.monotonic()
    try:
        TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    except OSError:
        return {"ok": False, "phase": "runtime", "output": "Could not prepare the runner's temporary workspace folder."}

    with tempfile.TemporaryDirectory(prefix="practice-lab-", dir=TEMP_ROOT) as temp:
        folder = Path(temp)
        file_path = folder / ("Main" + suffix if language == "java" else "main" + suffix)
        binary_path = folder / ("main.exe" if os.name == "nt" else "main")
        try:
            file_path.write_text(source, encoding="utf-8")
            runnable = []
            for command in commands:
                if command[0].startswith("{"):
                    runnable.append(command)
                elif _find_runtime(command[0]):
                    runnable.append(command)
            if not runnable:
                return {"ok": False, "phase": "unavailable", "output": f"No runtime found for {label}. Install its compiler or runtime and restart this app."}
            if strategy == "compile_run":
                compile_command = runnable[0]
                run_command = runnable[-1] if len(runnable) > 1 else None
                if compile_command[0].startswith("{"):
                    return {"ok": False, "phase": "unavailable", "output": f"No compiler found for {label}."}
                compiled = _run(_format(compile_command, file_path, binary_path), folder, "")
                if compiled.returncode:
                    details = "\n".join(part.strip() for part in (compiled.stdout, compiled.stderr) if part.strip())
                    details = _sanitize_output(details, folder)
                    if not details:
                        details = "The compiler exited without printing a diagnostic. Check the program syntax and required entry point."
                    return {
                        "ok": False,
                        "output": f"Compilation failed (exit code {compiled.returncode}).\n\n{details}"[-MAX_OUTPUT_CHARS:],
                        "exit_code": compiled.returncode,
                        "phase": "compile",
                        "duration_ms": int((time.monotonic() - started) * 1000),
                    }
                if run_command:
                    process = _run(_format(run_command, file_path, binary_path), folder, stdin_text)
                else:
                    return {
                        "ok": True,
                        "output": "Compiled successfully.",
                        "phase": "ok",
                        "duration_ms": int((time.monotonic() - started) * 1000),
                    }
            else:
                command = next((item for item in runnable if _find_runtime(item[0])), None)
                if command is None:
                    return {"ok": False, "phase": "unavailable", "output": f"No runtime found for {label}."}
                process = _run(_format(command, file_path, binary_path), folder, stdin_text)

            raw_output = process.stdout
            if process.stderr:
                raw_output += ("\n" if raw_output else "") + process.stderr
            raw_output = _sanitize_output(raw_output, folder)
            empty_output = not raw_output.strip()
            if empty_output:
                output = "Program finished with no output (exit code 0)." if process.returncode == 0 else "Program exited with an error and no output."
            else:
                output = raw_output
            if process.returncode:
                output = f"Program exited with code {process.returncode}.\n\n{output}"
            return {
                "ok": process.returncode == 0,
                "output": output[-MAX_OUTPUT_CHARS:],
                "duration_ms": int((time.monotonic() - started) * 1000),
                "exit_code": process.returncode,
                "phase": "ok" if process.returncode == 0 else "run",
                "empty_output": empty_output,
            }
        except subprocess.TimeoutExpired as exc:
            stdout = exc.stdout or ""
            stderr = exc.stderr or ""
            if isinstance(stdout, bytes):
                stdout = stdout.decode(errors="replace")
            if isinstance(stderr, bytes):
                stderr = stderr.decode(errors="replace")
            partial = _sanitize_output("\n".join(p.strip() for p in (stdout, stderr) if p.strip()), folder)
            msg = f"Stopped: program exceeded the {TIMEOUT_SECONDS}-second time limit."
            if partial:
                msg = f"{partial}\n\n{msg}"
            return {
                "ok": False,
                "phase": "timeout",
                "exit_code": 124,
                "output": msg[-MAX_OUTPUT_CHARS:],
                "duration_ms": int((time.monotonic() - started) * 1000),
            }
        except OSError as exc:
            return {"ok": False, "phase": "runtime", "output": f"Could not start runtime: {exc.strerror or exc}"}


def execute_terminal_command(command, cwd):
    if not isinstance(command, str) or not command.strip():
        return {"ok": False, "phase": "validation", "output": "Enter a command, for example: Get-Location or python --version."}
    if len(command) > 6000:
        return {"ok": False, "phase": "validation", "output": "Command is too long (maximum 6,000 characters)."}
    shell = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
    if not shell:
        return {"ok": False, "phase": "unavailable", "output": "PowerShell was not found on this computer."}
    cwd = Path(cwd).resolve()
    if not cwd.is_dir():
        return {"ok": False, "phase": "validation", "output": "Selected working folder does not exist."}
    marker = "__PRACTICE_LAB_CWD__"
    script = "$ErrorActionPreference = 'Stop'; try {\n" + command + f"\n}} catch {{ [Console]::Error.WriteLine(($_ | Out-String).Trim()); exit 1 }}; Write-Output ('{marker}' + (Get-Location).Path)"
    started = time.monotonic()
    try:
        process = subprocess.run(
            [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
            cwd=str(cwd), text=True, capture_output=True, timeout=12,
            shell=False, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode(errors="replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode(errors="replace")
        details = "\n".join(part.strip() for part in (stdout, stderr) if part.strip())
        return {
            "ok": False,
            "phase": "timeout",
            "output": (details + "\n\n" if details else "") + "Command stopped after the 12-second time limit.",
            "exit_code": 124,
            "duration_ms": int((time.monotonic() - started) * 1000),
        }
    except OSError as exc:
        return {"ok": False, "phase": "runtime", "output": f"Could not start PowerShell: {exc.strerror or exc}"}
    new_cwd = cwd
    stdout = process.stdout
    for line in stdout.splitlines():
        if line.startswith(marker):
            candidate = Path(line[len(marker):])
            if candidate.is_dir():
                new_cwd = candidate
            stdout = stdout.replace(line, "")
            break
    output = "\n".join(part.rstrip() for part in (stdout, process.stderr) if part.strip())
    empty_output = not output.strip()
    if empty_output:
        output = "Command completed successfully (no output)." if process.returncode == 0 else "Command failed without printing details."
    if process.returncode:
        output = f"Command exited with code {process.returncode}.\n\n{output}"
    return {
        "ok": process.returncode == 0,
        "phase": "ok" if process.returncode == 0 else "run",
        "output": output[-MAX_OUTPUT_CHARS:],
        "exit_code": process.returncode,
        "cwd": str(new_cwd),
        "empty_output": empty_output,
        "duration_ms": int((time.monotonic() - started) * 1000),
    }
