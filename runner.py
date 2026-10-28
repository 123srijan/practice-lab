"""Small local compiler launcher for a personal coding-practice app.

This is convenience tooling, not a security sandbox. Only run code you trust.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TIMEOUT_SECONDS = 8
MAX_SOURCE_CHARS = 20_000
MAX_OUTPUT_CHARS = 12_000
TEMP_ROOT = Path(__file__).resolve().parent / ".runtime_tmp"

# Ordered command alternatives, source file suffix, and execution strategy.
# Strategy is script, compile_run, or sql.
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


def _find_runtime(command):
    """Find an executable on PATH, including LLVM's common Windows install path."""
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
    """A compiler executable alone is not enough on Windows; check its SDK headers."""
    try:
        probe = subprocess.run(
            [compiler, "-x", "c++" if header == "iostream" else "c", "-fsyntax-only", "-"],
            input=f"#include <{header}>\nint main(void) {{ return 0; }}\n",
            text=True, capture_output=True, timeout=3, shell=False, check=False,
        )
        return probe.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def available_runtimes():
    result = []
    for key, (label, suffix, strategy, alternatives) in LANGUAGES.items():
        if strategy == "sql":
            result.append({"id": key, "name": label, "available": True,
                           "note": "SQLite is built into Python"})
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
    return result


def _format(command, file_path, binary_path):
    return [part.format(file=str(file_path), dir=str(file_path.parent), bin=str(binary_path))
            for part in command]


def _run(command, folder, stdin_text):
    return subprocess.run(command, cwd=folder, input=stdin_text, text=True,
                          capture_output=True, timeout=TIMEOUT_SECONDS,
                          shell=False, check=False)


def execute(language, source, stdin_text=""):
    if language not in LANGUAGES:
        return {"ok": False, "output": "Choose a supported language."}
    if not isinstance(source, str) or not source.strip():
        return {"ok": False, "output": "Write some code before you run it."}
    if len(source) > MAX_SOURCE_CHARS:
        return {"ok": False, "output": f"Code is too long (maximum {MAX_SOURCE_CHARS} characters)."}
    label, suffix, strategy, commands = LANGUAGES[language]
    started = time.monotonic()
    try:
        TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return {"ok": False, "output": f"Could not prepare the runner's temporary folder at {TEMP_ROOT}: {exc}"}
    with tempfile.TemporaryDirectory(prefix="practice-lab-", dir=TEMP_ROOT) as temp:
        folder = Path(temp)
        file_path = folder / ("Main" + suffix if language == "java" else "main" + suffix)
        binary_path = folder / ("main.exe" if os.name == "nt" else "main")
        try:
            file_path.write_text(source, encoding="utf-8")
            if strategy == "sql":
                if ";" in source.strip().rstrip(";"):
                    return {"ok": False, "output": "Run one SQL statement at a time."}
                db = sqlite3.connect(":memory:")
                db.execute("CREATE TABLE employees (id INTEGER, name TEXT, department TEXT, salary INTEGER)")
                db.executemany("INSERT INTO employees VALUES (?, ?, ?, ?)", [
                    (1, "Asha", "Engineering", 120000), (2, "Mina", "Engineering", 105000),
                    (3, "Ravi", "Engineering", 95000), (4, "Noah", "Marketing", 88000),
                    (5, "Ivy", "Marketing", 91000), (6, "Leo", "Sales", 82000),
                    (7, "Zara", "Sales", 97000),
                ])
                try:
                    rows = db.execute(source).fetchall()
                    output = " | ".join(str(column[0]) for column in db.execute(source).description) + "\n"
                    output += "\n".join(" | ".join(map(str, row)) for row in rows)
                    return {"ok": True, "output": output or "Query ran successfully (no rows).",
                            "duration_ms": int((time.monotonic() - started) * 1000)}
                finally:
                    db.close()

            runnable = []
            for command in commands:
                if command[0].startswith("{"):
                    runnable.append(command)
                elif _find_runtime(command[0]):
                    runnable.append(command)
            if not runnable:
                return {"ok": False, "output": f"No runtime found for {label}. Install its compiler or runtime and restart this app."}
            if strategy == "compile_run":
                compile_command = runnable[0]
                run_command = runnable[-1] if len(runnable) > 1 else None
                if compile_command[0].startswith("{"):
                    return {"ok": False, "output": f"No compiler found for {label}."}
                compiled = _run(_format(compile_command, file_path, binary_path), folder, "")
                if compiled.returncode:
                    details = "\n".join(part.strip() for part in (compiled.stdout, compiled.stderr) if part.strip())
                    if not details:
                        details = "The compiler exited without printing a diagnostic. Check the program syntax and required entry point."
                    return {"ok": False,
                            "output": f"Compilation failed (exit code {compiled.returncode}).\n\n{details}"[-MAX_OUTPUT_CHARS:],
                            "exit_code": compiled.returncode, "phase": "compile"}
                if run_command:
                    process = _run(_format(run_command, file_path, binary_path), folder, stdin_text)
                else:
                    return {"ok": True, "output": "Compiled successfully.",
                            "duration_ms": int((time.monotonic() - started) * 1000)}
            else:
                command = next((item for item in runnable if _find_runtime(item[0])), None)
                if command is None:
                    return {"ok": False, "output": f"No runtime found for {label}."}
                process = _run(_format(command, file_path, binary_path), folder, stdin_text)
            output = process.stdout
            if process.stderr:
                output += ("\n" if output else "") + process.stderr
            if not output:
                output = "Program finished successfully." if process.returncode == 0 else "Program exited with an error."
            if process.returncode:
                output = f"Program exited with code {process.returncode}.\n\n{output}"
            return {"ok": process.returncode == 0, "output": output[-MAX_OUTPUT_CHARS:],
                    "duration_ms": int((time.monotonic() - started) * 1000),
                    "exit_code": process.returncode,
                    "phase": "run"}
        except subprocess.TimeoutExpired:
            return {"ok": False, "output": f"Stopped: program exceeded the {TIMEOUT_SECONDS}-second time limit."}
        except OSError as exc:
            return {"ok": False, "output": f"Could not start runtime: {exc}"}


def execute_terminal_command(command, cwd):
    """Run one trusted PowerShell command for the app's loopback-only terminal."""
    if not isinstance(command, str) or not command.strip():
        return {"ok": False, "output": "Enter a command, for example: Get-Location or python --version."}
    if len(command) > 6000:
        return {"ok": False, "output": "Command is too long (maximum 6,000 characters)."}
    shell = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
    if not shell:
        return {"ok": False, "output": "PowerShell was not found on this computer."}
    cwd = Path(cwd).resolve()
    if not cwd.is_dir():
        return {"ok": False, "output": f"Current folder does not exist: {cwd}"}
    marker = "__PRACTICE_LAB_CWD__"
    script = "$ErrorActionPreference = 'Stop'; try {\n" + command + f"\n}} catch {{ [Console]::Error.WriteLine(($_ | Out-String).Trim()); exit 1 }}; Write-Output ('{marker}' + (Get-Location).Path)"
    try:
        process = subprocess.run(
            [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
            cwd=str(cwd), text=True, capture_output=True, timeout=12,
            shell=False, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        if isinstance(stdout, bytes): stdout = stdout.decode(errors="replace")
        if isinstance(stderr, bytes): stderr = stderr.decode(errors="replace")
        details = "\n".join(part.strip() for part in (stdout, stderr) if part.strip())
        return {"ok": False, "output": (details + "\n" if details else "") + "Command stopped after the 12-second time limit.", "exit_code": 124}
    except OSError as exc:
        return {"ok": False, "output": f"Could not start PowerShell: {exc}"}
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
    if not output:
        output = "Command completed successfully (no output)." if process.returncode == 0 else "Command failed without printing details."
    if process.returncode:
        output = f"Command exited with code {process.returncode}.\n\n{output}"
    return {"ok": process.returncode == 0, "output": output[-MAX_OUTPUT_CHARS:], "exit_code": process.returncode, "cwd": str(new_cwd)}
