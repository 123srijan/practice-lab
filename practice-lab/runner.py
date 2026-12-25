"""Cross-platform code runner, shared read-only SQL engine, and hosted executor adapter for Practice Lab.

Local execution runs directly as the OS user (not a security sandbox). Public deployments
should disable local Studio (PRACTICE_LAB_PUBLIC_MODE=1) and configure an isolated remote
execution service via PRACTICE_LAB_EXECUTOR_URL for multi-language grading.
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
import urllib.error
import urllib.request
from pathlib import Path

from problems_catalog import (
    LANGUAGE_META,
    SQL_ALLOWED_TABLES,
    SQL_SCHEMA_SQL,
    SQL_SEED_DATA,
)

TIMEOUT_SECONDS = 8
DSA_TIMEOUT_SECONDS = 5
MAX_SOURCE_CHARS = 25_000
MAX_STDIN_CHARS = 10_000
MAX_OUTPUT_CHARS = 12_000
MAX_SQL_ROWS = 200
TEMP_ROOT = Path(__file__).resolve().parent / ".runtime_tmp"

FORBIDDEN_SQL_KEYWORDS = frozenset({
    "INSERT", "UPDATE", "DELETE", "REPLACE", "DROP", "ALTER", "CREATE",
    "ATTACH", "DETACH", "PRAGMA", "VACUUM", "REINDEX", "BEGIN", "COMMIT",
    "ROLLBACK", "SAVEPOINT", "RELEASE", "ANALYZE", "TRIGGER", "EXPLAIN",
    "LOAD_EXTENSION",
})

REMOTE_LANGUAGE_MAP = {
    "python": ("python", "main.py"),
    "javascript": ("javascript", "main.js"),
    "typescript": ("typescript", "main.ts"),
    "java": ("java", "Main.java"),
    "cpp": ("c++", "main.cpp"),
    "c": ("c", "main.c"),
    "csharp": ("csharp", "Main.cs"),
    "go": ("go", "main.go"),
    "rust": ("rust", "main.rs"),
    "php": ("php", "main.php"),
    "ruby": ("ruby", "main.rb"),
    "kotlin": ("kotlin", "Main.kt"),
    "swift": ("swift", "main.swift"),
    "dart": ("dart", "main.dart"),
}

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
    """Validate that query is a single read-only SELECT (or WITH ... SELECT) statement."""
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
    """Defense-in-depth SQLite authorizer restricting execution to read-only queries on practice tables."""
    if action_code == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action_code == sqlite3.SQLITE_READ:
        if arg1 in SQL_ALLOWED_TABLES or arg1 in ("", None):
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


def _create_practice_sql_db() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.executescript(SQL_SCHEMA_SQL)
    db.executemany(
        "INSERT INTO departments (id, dept_name, location) VALUES (?, ?, ?)",
        SQL_SEED_DATA["departments"],
    )
    db.executemany(
        "INSERT INTO employees (id, name, department, department_id, salary, hire_year, manager_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
        SQL_SEED_DATA["employees"],
    )
    db.executemany(
        "INSERT INTO customers (id, name, city, tier) VALUES (?, ?, ?, ?)",
        SQL_SEED_DATA["customers"],
    )
    db.executemany(
        "INSERT INTO orders (id, customer_id, order_date, amount, status) VALUES (?, ?, ?, ?, ?)",
        SQL_SEED_DATA["orders"],
    )
    return db


def run_readonly_sql(query: str, max_rows: int = MAX_SQL_ROWS) -> dict:
    """Validate and execute one read-only SELECT against an isolated in-memory practice DB."""
    started = time.monotonic()
    valid, error_msg = validate_readonly_sql(query)
    if not valid:
        elapsed = int((time.monotonic() - started) * 1000)
        return {
            "ok": False,
            "status": "Compilation Error",
            "phase": "validation",
            "output": error_msg,
            "columns": [],
            "rows": [],
            "truncated": False,
            "duration_ms": elapsed,
            "runtime_ms": elapsed,
            "memory_kb": 0,
        }

    db = _create_practice_sql_db()
    try:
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

        elapsed = int((time.monotonic() - started) * 1000)
        return {
            "ok": True,
            "status": "Accepted",
            "phase": "ok",
            "output": formatted[:MAX_OUTPUT_CHARS],
            "columns": columns,
            "rows": rows,
            "truncated": truncated,
            "duration_ms": elapsed,
            "runtime_ms": elapsed,
            "memory_kb": 0,
        }
    except sqlite3.DatabaseError as exc:
        elapsed = int((time.monotonic() - started) * 1000)
        msg = str(exc)
        if "not authorized" in msg.lower():
            return {
                "ok": False,
                "status": "Compilation Error",
                "phase": "validation",
                "output": "Only read-only SELECT queries against the practice tables (departments, employees, customers, orders) are allowed.",
                "columns": [],
                "rows": [],
                "truncated": False,
                "duration_ms": elapsed,
                "runtime_ms": elapsed,
                "memory_kb": 0,
            }
        return {
            "ok": False,
            "status": "Runtime Error",
            "phase": "run",
            "output": f"SQL error: {msg}",
            "columns": [],
            "rows": [],
            "truncated": False,
            "duration_ms": elapsed,
            "runtime_ms": elapsed,
            "memory_kb": 0,
        }
    finally:
        db.close()


def _normalize_sql_row(row) -> tuple:
    return tuple(round(v, 2) if isinstance(v, float) else v for v in row)


def grade_sql_problem(query: str, problem: dict) -> dict:
    """Execute and grade a SQL problem against expected result rows."""
    res = run_readonly_sql(query)
    if not res["ok"]:
        return {
            "ok": False,
            "status": res["status"],
            "phase": res["phase"],
            "message": res["output"],
            "output": res["output"],
            "columns": [],
            "rows": [],
            "runtime_ms": res["runtime_ms"],
            "memory_kb": 0,
            "test_results": [
                {
                    "name": "SQL Query Execution",
                    "expression": "SELECT query",
                    "expected": f"{len(problem.get('expected', []))} expected row(s)",
                    "actual": res["output"],
                    "passed": False,
                    "hidden": False,
                    "error": res["output"],
                }
            ],
            "passed_count": 0,
            "total_count": 1,
        }

    expected_rows = [_normalize_sql_row(r) for r in problem.get("expected", [])]
    actual_rows = [_normalize_sql_row(r) for r in res["rows"]]
    passed = actual_rows == expected_rows
    status = "Accepted" if passed else "Wrong Answer"
    msg = (
        f"Accepted: returned all {len(actual_rows)} expected row(s)."
        if passed
        else f"Wrong Answer: expected {len(expected_rows)} row(s) matching the specification, got {len(actual_rows)} row(s)."
    )
    return {
        "ok": passed,
        "status": status,
        "phase": "ok" if passed else "test_failure",
        "message": msg,
        "output": res["output"],
        "columns": res["columns"],
        "rows": [list(r) for r in res["rows"]],
        "runtime_ms": res["runtime_ms"],
        "memory_kb": 0,
        "test_results": [
            {
                "name": "Result Set Match",
                "expression": "Query output rows",
                "expected": repr(expected_rows[:5]) + (" ..." if len(expected_rows) > 5 else ""),
                "actual": repr(actual_rows[:5]) + (" ..." if len(actual_rows) > 5 else ""),
                "passed": passed,
                "hidden": False,
                "error": "" if passed else msg,
            }
        ],
        "passed_count": 1 if passed else 0,
        "total_count": 1,
    }


_DSA_WORKER_SCRIPT = r"""
import io, json, sys, time, tracemalloc
from contextlib import redirect_stdout

payload = json.loads(sys.stdin.read())
source = payload["source"]
function_name = payload["function_name"]
tests = payload["tests"]

ALLOWED_IMPORTS = {
    "bisect", "collections", "functools", "heapq",
    "itertools", "math", "re", "string", "typing",
}

def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = name.split(".")[0]
    if root not in ALLOWED_IMPORTS:
        raise ImportError(f"Import of '{name}' is not allowed in the coding judge.")
    return __import__(name, globals, locals, fromlist, level)

safe_builtins = {
    "__import__": _safe_import,
    "__build_class__": __build_class__,
    "abs": abs, "all": all, "any": any, "bin": bin, "bool": bool,
    "chr": chr, "dict": dict, "divmod": divmod, "enumerate": enumerate,
    "filter": filter, "float": float, "frozenset": frozenset, "hex": hex,
    "int": int, "isinstance": isinstance, "len": len, "list": list,
    "map": map, "max": max, "min": min, "next": next, "oct": oct,
    "ord": ord, "pow": pow, "print": print, "range": range,
    "reversed": reversed, "round": round, "set": set, "slice": slice,
    "sorted": sorted, "str": str, "sum": sum, "tuple": tuple, "zip": zip,
    "object": object, "property": property, "staticmethod": staticmethod,
    "classmethod": classmethod, "super": super, "type": type,
    "Exception": Exception, "ValueError": ValueError, "TypeError": TypeError,
    "KeyError": KeyError, "IndexError": IndexError, "ZeroDivisionError": ZeroDivisionError,
    "RuntimeError": RuntimeError, "StopIteration": StopIteration,
}
namespace = {"__builtins__": safe_builtins, "__name__": "__main__"}
stdout_buf = io.StringIO()

tracemalloc.start()
started = time.perf_counter()

try:
    compiled = compile(source, "<submission>", "exec")
except SyntaxError as exc:
    detail = f"Line {exc.lineno}: {exc.msg}" if exc.lineno else str(exc.msg)
    print(json.dumps({
        "ok": False, "status": "Compilation Error", "phase": "syntax",
        "message": f"SyntaxError: {detail}", "stdout": "",
        "test_results": [], "passed_count": 0, "total_count": len(tests),
        "runtime_ms": 0, "memory_kb": 0,
    }))
    sys.exit(0)

try:
    with redirect_stdout(stdout_buf):
        exec(compiled, namespace, namespace)
except Exception as exc:
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    _, peak = tracemalloc.get_traced_memory()
    print(json.dumps({
        "ok": False, "status": "Runtime Error", "phase": "runtime",
        "message": f"{type(exc).__name__}: {exc}",
        "stdout": stdout_buf.getvalue()[:4000],
        "test_results": [], "passed_count": 0, "total_count": len(tests),
        "runtime_ms": elapsed_ms, "memory_kb": int(peak // 1024),
    }))
    sys.exit(0)

func = namespace.get(function_name)
if not callable(func):
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    _, peak = tracemalloc.get_traced_memory()
    print(json.dumps({
        "ok": False, "status": "Compilation Error", "phase": "validation",
        "message": f"Define the required function: {function_name}.",
        "stdout": stdout_buf.getvalue()[:4000],
        "test_results": [], "passed_count": 0, "total_count": len(tests),
        "runtime_ms": elapsed_ms, "memory_kb": int(peak // 1024),
    }))
    sys.exit(0)

results = []
passed_count = 0
had_runtime_error = False
first_failure = ""

for idx, test in enumerate(tests, start=1):
    expr = test["expr"]
    expected = test["expected"]
    hidden = bool(test.get("hidden", False))
    label = f"Hidden Test #{idx}" if hidden else f"Sample Test #{idx}"
    try:
        with redirect_stdout(stdout_buf):
            actual = eval(expr, namespace, {function_name: func})
        passed = (actual == expected) or (isinstance(actual, tuple) and list(actual) == expected)
        if passed:
            passed_count += 1
        elif not first_failure:
            first_failure = f"{label} failed." if hidden else f"Test `{expr}` failed: expected {expected!r}, got {actual!r}."
        results.append({
            "name": label,
            "expression": "(hidden)" if hidden else expr,
            "expected": "(hidden)" if hidden else repr(expected),
            "actual": "(hidden)" if hidden else repr(actual),
            "passed": passed,
            "hidden": hidden,
            "error": "",
        })
    except Exception as exc:
        had_runtime_error = True
        err_text = f"{type(exc).__name__}: {exc}"
        if not first_failure:
            first_failure = f"{label} raised {err_text}"
        results.append({
            "name": label,
            "expression": "(hidden)" if hidden else expr,
            "expected": "(hidden)" if hidden else repr(expected),
            "actual": "",
            "passed": False,
            "hidden": hidden,
            "error": err_text,
        })

elapsed_ms = int((time.perf_counter() - started) * 1000)
_, peak = tracemalloc.get_traced_memory()
tracemalloc.stop()

all_passed = passed_count == len(tests)
if all_passed:
    status, phase, msg = "Accepted", "ok", f"All {len(tests)} tests passed."
elif had_runtime_error:
    status, phase, msg = "Runtime Error", "runtime", first_failure
else:
    status, phase, msg = "Wrong Answer", "test_failure", first_failure

print(json.dumps({
    "ok": all_passed,
    "status": status,
    "phase": phase,
    "message": msg,
    "stdout": stdout_buf.getvalue()[:4000],
    "test_results": results,
    "passed_count": passed_count,
    "total_count": len(tests),
    "runtime_ms": elapsed_ms,
    "memory_kb": int(peak // 1024),
}))
"""


def run_python_dsa(
    source: str,
    function_name: str,
    tests: list[tuple[str, object]] | list[dict],
) -> dict:
    """Run a Python DSA submission in a short-timeout child process with structured test results."""
    if not isinstance(source, str) or not source.strip():
        return {
            "ok": False, "status": "Compilation Error", "phase": "validation",
            "message": "Write your Python solution before running it.", "stdout": "",
            "test_results": [], "passed_count": 0, "total_count": len(tests),
            "runtime_ms": 0, "memory_kb": 0,
        }
    if len(source) > MAX_SOURCE_CHARS:
        return {
            "ok": False, "status": "Compilation Error", "phase": "validation",
            "message": f"Code is too long (maximum {MAX_SOURCE_CHARS} characters).", "stdout": "",
            "test_results": [], "passed_count": 0, "total_count": len(tests),
            "runtime_ms": 0, "memory_kb": 0,
        }

    normalized_tests = []
    for item in tests:
        if isinstance(item, dict):
            normalized_tests.append({
                "expr": item["expr"],
                "expected": item["expected"],
                "hidden": bool(item.get("hidden", False)),
            })
        else:
            expr, expected = item
            normalized_tests.append({"expr": expr, "expected": expected, "hidden": False})

    payload = json.dumps({
        "source": source,
        "function_name": function_name,
        "tests": normalized_tests,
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
            "ok": False, "status": "Time Limit Exceeded", "phase": "timeout",
            "message": f"Time Limit Exceeded: your solution exceeded the {DSA_TIMEOUT_SECONDS}-second limit.",
            "stdout": "", "test_results": [], "passed_count": 0,
            "total_count": len(normalized_tests), "runtime_ms": DSA_TIMEOUT_SECONDS * 1000, "memory_kb": 0,
        }
    except OSError:
        return {
            "ok": False, "status": "Runtime Error", "phase": "runtime",
            "message": "Could not start the Python runner.", "stdout": "",
            "test_results": [], "passed_count": 0, "total_count": len(normalized_tests),
            "runtime_ms": 0, "memory_kb": 0,
        }
    if proc.returncode != 0 or not proc.stdout.strip():
        return {
            "ok": False, "status": "Runtime Error", "phase": "runtime",
            "message": "The Python runner exited unexpectedly. Check your code and try again.",
            "stdout": "", "test_results": [], "passed_count": 0,
            "total_count": len(normalized_tests), "runtime_ms": 0, "memory_kb": 0,
        }
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {
            "ok": False, "status": "Runtime Error", "phase": "runtime",
            "message": "Could not read test results from the Python runner.", "stdout": "",
            "test_results": [], "passed_count": 0, "total_count": len(normalized_tests),
            "runtime_ms": 0, "memory_kb": 0,
        }


def grade_python_problem(source: str, problem: dict, mode: str = "submit") -> dict:
    """Run sample tests (mode='sample') or sample + hidden tests (mode='submit') for a Python problem."""
    tests = [{"expr": expr, "expected": expected, "hidden": False} for expr, expected in problem.get("sample_tests", [])]
    if mode == "submit":
        tests.extend({"expr": expr, "expected": expected, "hidden": True} for expr, expected in problem.get("hidden_tests", []))
    return run_python_dsa(source, problem["function"], tests)


def _executor_url() -> str:
    return os.environ.get("PRACTICE_LAB_EXECUTOR_URL", "").strip()


def run_remote_code(language: str, source: str, stdin_text: str = "") -> dict:
    """Execute code via a hosted Piston v2 compatible execution service."""
    url = _executor_url()
    if not url:
        return {
            "ok": False, "status": "Runtime Error", "phase": "unavailable",
            "output": "No hosted compiler service is configured (set PRACTICE_LAB_EXECUTOR_URL).",
            "runtime_ms": 0, "memory_kb": 0,
        }
    if language not in REMOTE_LANGUAGE_MAP:
        return {
            "ok": False, "status": "Compilation Error", "phase": "unavailable",
            "output": f"Language '{language}' is not mapped for hosted execution.",
            "runtime_ms": 0, "memory_kb": 0,
        }

    remote_lang, filename = REMOTE_LANGUAGE_MAP[language]
    body = json.dumps({
        "language": remote_lang,
        "version": "*",
        "files": [{"name": filename, "content": source}],
        "stdin": stdin_text or "",
        "run_timeout": TIMEOUT_SECONDS * 1000,
        "compile_timeout": 10_000,
    }).encode("utf-8")

    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    api_key = os.environ.get("PRACTICE_LAB_EXECUTOR_KEY", "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    started = time.monotonic()
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS + 5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        return {
            "ok": False, "status": "Runtime Error", "phase": "runtime",
            "output": f"Hosted compiler returned HTTP {exc.code}.",
            "runtime_ms": int((time.monotonic() - started) * 1000), "memory_kb": 0,
        }
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return {
            "ok": False, "status": "Runtime Error", "phase": "runtime",
            "output": f"Could not reach hosted compiler service: {exc}",
            "runtime_ms": int((time.monotonic() - started) * 1000), "memory_kb": 0,
        }

    elapsed = int((time.monotonic() - started) * 1000)
    compile_stage = data.get("compile") or {}
    if compile_stage.get("code", 0) != 0:
        err_out = (compile_stage.get("stderr") or compile_stage.get("stdout") or "Compilation failed.").strip()
        return {
            "ok": False, "status": "Compilation Error", "phase": "compile",
            "output": err_out[:MAX_OUTPUT_CHARS], "runtime_ms": elapsed, "memory_kb": 0,
        }

    run_stage = data.get("run") or {}
    signal_name = (run_stage.get("signal") or "").upper()
    code = int(run_stage.get("code", 0) or 0)
    stdout = run_stage.get("stdout") or ""
    stderr = run_stage.get("stderr") or ""
    combined = (stdout + ("\n" + stderr if stderr and stdout else stderr)).strip()

    if signal_name == "SIGKILL" or "timed out" in combined.lower():
        return {
            "ok": False, "status": "Time Limit Exceeded", "phase": "timeout",
            "output": combined[:MAX_OUTPUT_CHARS] or "Time Limit Exceeded.",
            "runtime_ms": elapsed, "memory_kb": 0,
        }
    if code != 0:
        return {
            "ok": False, "status": "Runtime Error", "phase": "run",
            "output": combined[:MAX_OUTPUT_CHARS] or f"Program exited with code {code}.",
            "runtime_ms": elapsed, "memory_kb": 0,
        }
    return {
        "ok": True, "status": "Accepted", "phase": "ok",
        "output": combined[:MAX_OUTPUT_CHARS] or "Program finished with no output (exit code 0).",
        "stdout": stdout[:MAX_OUTPUT_CHARS], "runtime_ms": elapsed, "memory_kb": 0,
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
            result.append({
                "id": key, "name": label, "available": True,
                "note": "SQLite built-in (read-only SELECT on departments, employees, customers, orders)",
            })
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
                    "note": f"{compiler} is installed, but its Windows C/C++ headers are missing.",
                })
                continue
        if key == "java" and not {"javac", "java"}.issubset(found):
            missing = sorted({"javac", "java"} - set(found))
            result.append({
                "id": key, "name": label, "available": False,
                "note": f"Java JDK incomplete; not found: {', '.join(missing)}",
            })
            continue
        note = f"Ready: {', '.join(sorted(found))}" if found else "Not installed locally; set PRACTICE_LAB_EXECUTOR_URL for hosted execution"
        result.append({"id": key, "name": label, "available": bool(found), "note": note})
    _RUNTIME_CACHE = result
    return [dict(item) for item in result]


def get_execution_capabilities(allow_local_runtimes: bool = True) -> dict[str, dict]:
    """Return execution availability for all 15 platform languages."""
    remote_enabled = bool(_executor_url())
    local_map = {item["id"]: item for item in available_runtimes()} if allow_local_runtimes else {}
    capabilities: dict[str, dict] = {}
    for lang_id, meta in LANGUAGE_META.items():
        if lang_id == "sql":
            capabilities[lang_id] = {
                "id": lang_id, "name": meta["name"], "executable": True,
                "mode": "built-in", "note": "Built-in isolated SQLite read-only engine",
            }
        elif remote_enabled and lang_id in REMOTE_LANGUAGE_MAP:
            capabilities[lang_id] = {
                "id": lang_id, "name": meta["name"], "executable": True,
                "mode": "hosted", "note": "Hosted execution service configured",
            }
        elif lang_id == "python":
            capabilities[lang_id] = {
                "id": lang_id, "name": meta["name"], "executable": True,
                "mode": "built-in", "note": "Built-in Python judge and runner",
            }
        elif allow_local_runtimes and local_map.get(lang_id, {}).get("available"):
            capabilities[lang_id] = {
                "id": lang_id, "name": meta["name"], "executable": True,
                "mode": "local", "note": local_map[lang_id]["note"],
            }
        else:
            capabilities[lang_id] = {
                "id": lang_id, "name": meta["name"], "executable": False,
                "mode": "unavailable",
                "note": "Editor & study mode ready; configure PRACTICE_LAB_EXECUTOR_URL (or install locally) to execute",
            }
    return capabilities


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
    """Run code using local runtimes or built-in SQLite (used by Studio and local fallback)."""
    if language not in LANGUAGES:
        return {"ok": False, "status": "Compilation Error", "phase": "validation", "output": "Choose a supported language.", "runtime_ms": 0, "memory_kb": 0}
    if not isinstance(source, str) or not source.strip():
        return {"ok": False, "status": "Compilation Error", "phase": "validation", "output": "Write some code before you run it.", "runtime_ms": 0, "memory_kb": 0}
    if len(source) > MAX_SOURCE_CHARS:
        return {"ok": False, "status": "Compilation Error", "phase": "validation", "output": f"Code is too long (maximum {MAX_SOURCE_CHARS} characters).", "runtime_ms": 0, "memory_kb": 0}
    if not isinstance(stdin_text, str):
        stdin_text = ""
    if len(stdin_text) > MAX_STDIN_CHARS:
        return {"ok": False, "status": "Compilation Error", "phase": "validation", "output": f"Program input is too long (maximum {MAX_STDIN_CHARS} characters).", "runtime_ms": 0, "memory_kb": 0}

    label, suffix, strategy, commands = LANGUAGES[language]
    if strategy == "sql":
        res = run_readonly_sql(source)
        return {
            "ok": res["ok"], "status": res["status"], "phase": res["phase"],
            "output": res["output"], "duration_ms": res["duration_ms"],
            "runtime_ms": res["runtime_ms"], "memory_kb": 0,
        }

    started = time.monotonic()
    try:
        TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    except OSError:
        return {"ok": False, "status": "Runtime Error", "phase": "runtime", "output": "Could not prepare the runner's temporary workspace folder.", "runtime_ms": 0, "memory_kb": 0}

    with tempfile.TemporaryDirectory(prefix="practice-lab-", dir=TEMP_ROOT) as temp:
        folder = Path(temp)
        file_path = folder / ("Main" + suffix if language == "java" else "main" + suffix)
        binary_path = folder / ("main.exe" if os.name == "nt" else "main")
        try:
            file_path.write_text(source, encoding="utf-8")
            runnable = [c for c in commands if c[0].startswith("{") or _find_runtime(c[0])]
            if not runnable:
                return {"ok": False, "status": "Runtime Error", "phase": "unavailable", "output": f"No runtime found for {label}. Configure PRACTICE_LAB_EXECUTOR_URL or install {label} locally.", "runtime_ms": 0, "memory_kb": 0}
            if strategy == "compile_run":
                compile_command = runnable[0]
                run_command = runnable[-1] if len(runnable) > 1 else None
                if compile_command[0].startswith("{"):
                    return {"ok": False, "status": "Runtime Error", "phase": "unavailable", "output": f"No compiler found for {label}.", "runtime_ms": 0, "memory_kb": 0}
                compiled = _run(_format(compile_command, file_path, binary_path), folder, "")
                if compiled.returncode:
                    details = _sanitize_output("\n".join(p.strip() for p in (compiled.stdout, compiled.stderr) if p.strip()), folder)
                    elapsed = int((time.monotonic() - started) * 1000)
                    return {
                        "ok": False, "status": "Compilation Error",
                        "output": f"Compilation failed (exit code {compiled.returncode}).\n\n{details or 'Check syntax.'}"[-MAX_OUTPUT_CHARS:],
                        "exit_code": compiled.returncode, "phase": "compile",
                        "duration_ms": elapsed, "runtime_ms": elapsed, "memory_kb": 0,
                    }
                if run_command:
                    process = _run(_format(run_command, file_path, binary_path), folder, stdin_text)
                else:
                    elapsed = int((time.monotonic() - started) * 1000)
                    return {"ok": True, "status": "Accepted", "output": "Compiled successfully.", "phase": "ok", "duration_ms": elapsed, "runtime_ms": elapsed, "memory_kb": 0}
            else:
                command = next((item for item in runnable if _find_runtime(item[0])), None)
                if command is None:
                    return {"ok": False, "status": "Runtime Error", "phase": "unavailable", "output": f"No runtime found for {label}.", "runtime_ms": 0, "memory_kb": 0}
                process = _run(_format(command, file_path, binary_path), folder, stdin_text)

            raw_output = process.stdout + (("\n" if process.stdout and process.stderr else "") + process.stderr)
            raw_output = _sanitize_output(raw_output, folder)
            empty_output = not raw_output.strip()
            output = ("Program finished with no output (exit code 0)." if process.returncode == 0 else "Program exited with an error and no output.") if empty_output else raw_output
            if process.returncode:
                output = f"Program exited with code {process.returncode}.\n\n{output}"
            elapsed = int((time.monotonic() - started) * 1000)
            return {
                "ok": process.returncode == 0,
                "status": "Accepted" if process.returncode == 0 else "Runtime Error",
                "output": output[-MAX_OUTPUT_CHARS:],
                "stdout": _sanitize_output(process.stdout, folder)[-MAX_OUTPUT_CHARS:],
                "duration_ms": elapsed, "runtime_ms": elapsed, "memory_kb": 0,
                "exit_code": process.returncode,
                "phase": "ok" if process.returncode == 0 else "run",
                "empty_output": empty_output,
            }
        except subprocess.TimeoutExpired as exc:
            stdout = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            partial = _sanitize_output("\n".join(p.strip() for p in (stdout, stderr) if p.strip()), folder)
            msg = f"Stopped: program exceeded the {TIMEOUT_SECONDS}-second time limit."
            if partial:
                msg = f"{partial}\n\n{msg}"
            elapsed = int((time.monotonic() - started) * 1000)
            return {
                "ok": False, "status": "Time Limit Exceeded", "phase": "timeout",
                "exit_code": 124, "output": msg[-MAX_OUTPUT_CHARS:],
                "duration_ms": elapsed, "runtime_ms": elapsed, "memory_kb": 0,
            }
        except OSError as exc:
            return {"ok": False, "status": "Runtime Error", "phase": "runtime", "output": f"Could not start runtime: {exc.strerror or exc}", "runtime_ms": 0, "memory_kb": 0}


def run_custom_code(language: str, source: str, stdin_text: str = "", allow_local_runtimes: bool = True) -> dict:
    """Run custom code for the online workspace."""
    if language == "sql":
        return run_readonly_sql(source)
    if _executor_url() and language in REMOTE_LANGUAGE_MAP:
        return run_remote_code(language, source, stdin_text)
    if language == "python":
        return execute("python", source, stdin_text)
    if allow_local_runtimes and language in LANGUAGES:
        return execute(language, source, stdin_text)
    label = LANGUAGE_META.get(language, {}).get("name", language)
    return {
        "ok": False, "status": "Runtime Error", "phase": "unavailable",
        "output": f"Hosted execution for {label} is not configured. Set PRACTICE_LAB_EXECUTOR_URL to a Piston-compatible execution service to execute {label}.",
        "runtime_ms": 0, "memory_kb": 0,
    }


def grade_stdio_problem(language: str, source: str, problem: dict, mode: str = "submit", allow_local_runtimes: bool = True) -> dict:
    """Grade stdin/stdout multi-language problems via hosted executor or local compiler."""
    caps = get_execution_capabilities(allow_local_runtimes=allow_local_runtimes)
    if not caps.get(language, {}).get("executable"):
        label = LANGUAGE_META.get(language, {}).get("name", language)
        return {
            "ok": False, "status": "Runtime Error", "phase": "unavailable",
            "message": f"{label} execution is unavailable right now. Configure PRACTICE_LAB_EXECUTOR_URL (hosted Piston executor) or install the {label} toolchain locally.",
            "output": "", "test_results": [], "passed_count": 0, "total_count": 0, "runtime_ms": 0, "memory_kb": 0,
        }

    tests = []
    for item in problem.get("sample_tests", []):
        if isinstance(item, (list, tuple)) and len(item) == 2:
            tests.append({"stdin": str(item[0]), "expected": str(item[1]).strip(), "hidden": False})
    if mode == "submit":
        for item in problem.get("hidden_tests", []):
            if isinstance(item, (list, tuple)) and len(item) == 2:
                tests.append({"stdin": str(item[0]), "expected": str(item[1]).strip(), "hidden": True})

    if not tests:
        res = run_custom_code(language, source, "", allow_local_runtimes=allow_local_runtimes)
        return {
            "ok": res["ok"], "status": res.get("status", "Accepted" if res["ok"] else "Runtime Error"),
            "phase": res.get("phase", "ok"), "message": res.get("output", ""),
            "output": res.get("output", ""), "test_results": [],
            "passed_count": 1 if res["ok"] else 0, "total_count": 1,
            "runtime_ms": res.get("runtime_ms", 0), "memory_kb": res.get("memory_kb", 0),
        }

    results, passed_count, total_ms = [], 0, 0
    final_status, first_failure, last_output = "Accepted", "", ""
    for idx, t in enumerate(tests, start=1):
        res = run_custom_code(language, source, t["stdin"], allow_local_runtimes=allow_local_runtimes)
        total_ms += res.get("runtime_ms", 0)
        label = f"Hidden Test #{idx}" if t["hidden"] else f"Sample Test #{idx}"
        actual_out = (res.get("stdout") if "stdout" in res else res.get("output", "")).strip()
        last_output = res.get("output", "")

        if not res["ok"]:
            status = res.get("status", "Runtime Error")
            if final_status == "Accepted":
                final_status = status
                first_failure = f"{label}: {res.get('output', status)}"
            results.append({
                "name": label,
                "expression": "(hidden)" if t["hidden"] else t["stdin"].replace("\n", " / "),
                "expected": "(hidden)" if t["hidden"] else t["expected"],
                "actual": "" if t["hidden"] else actual_out,
                "passed": False, "hidden": t["hidden"], "error": res.get("output", status),
            })
            if status == "Compilation Error":
                break
            continue

        passed = actual_out == t["expected"]
        if passed:
            passed_count += 1
        elif final_status == "Accepted":
            final_status = "Wrong Answer"
            first_failure = f"{label} failed." if t["hidden"] else f"{label} failed: expected {t['expected']!r}, got {actual_out!r}."
        results.append({
            "name": label,
            "expression": "(hidden)" if t["hidden"] else t["stdin"].replace("\n", " / "),
            "expected": "(hidden)" if t["hidden"] else t["expected"],
            "actual": "(hidden)" if t["hidden"] else actual_out,
            "passed": passed, "hidden": t["hidden"], "error": "",
        })

    all_passed = passed_count == len(tests) and final_status == "Accepted"
    return {
        "ok": all_passed,
        "status": "Accepted" if all_passed else final_status,
        "phase": "ok" if all_passed else ("compile" if final_status == "Compilation Error" else "test_failure"),
        "message": f"All {len(tests)} tests passed." if all_passed else first_failure,
        "output": last_output, "test_results": results,
        "passed_count": passed_count, "total_count": len(tests),
        "runtime_ms": total_ms, "memory_kb": 0,
    }


def execute_terminal_command(command, cwd):
    """Run one trusted PowerShell command for the app's loopback-only local Studio terminal."""
    if not isinstance(command, str) or not command.strip():
        return {"ok": False, "phase": "validation", "output": "Enter a command before running it."}
    if len(command) > 2000:
        return {"ok": False, "phase": "validation", "output": "Command is too long (maximum 2000 characters)."}
    if os.name != "nt":
        return {"ok": False, "phase": "unavailable", "output": "The local PowerShell terminal is only available on Windows."}

    shell_exe = shutil.which("powershell.exe") or shutil.which("pwsh")
    if not shell_exe:
        return {"ok": False, "phase": "unavailable", "output": "PowerShell was not found on PATH."}

    started = time.monotonic()
    try:
        proc = subprocess.run(
            [shell_exe, "-NoProfile", "-NonInteractive", "-Command", command],
            cwd=str(cwd), text=True, capture_output=True, timeout=TIMEOUT_SECONDS, shell=False, check=False,
        )
        raw = proc.stdout + (("\n" if proc.stdout and proc.stderr else "") + proc.stderr)
        output = raw.strip() or ("Command finished with no output." if proc.returncode == 0 else f"Command failed with exit code {proc.returncode}.")
        return {
            "ok": proc.returncode == 0, "phase": "ok" if proc.returncode == 0 else "run",
            "exit_code": proc.returncode, "output": output[-MAX_OUTPUT_CHARS:],
            "duration_ms": int((time.monotonic() - started) * 1000),
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False, "phase": "timeout", "exit_code": 124,
            "output": f"Stopped: command exceeded the {TIMEOUT_SECONDS}-second time limit.",
            "duration_ms": int((time.monotonic() - started) * 1000),
        }
    except OSError as exc:
        return {"ok": False, "phase": "runtime", "output": f"Could not start PowerShell: {exc.strerror or exc}"}
