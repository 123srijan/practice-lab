"""Practice Lab — Coding Education Platform (Flask + SQLite).

Supports:
- 5-star difficulty problem library across 15 languages (with modular JSON pack loading)
- Browser-based coding workspace with custom input, sample tests, hidden auto-grading, and drafts
- Student profiles, streaks, activity calendar, visual charts, badges, and submission history
- Email/password authentication + Google OAuth 2.0 ("Continue with Google")
- Privacy-respecting GA4 integration (G-3PDSP0NMM3) with Consent Mode v2
- Separate local-only Studio (disabled in public/hosted mode)
"""
from __future__ import annotations

import hmac
import json
import math
import os
import secrets
import sqlite3
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

import runner
from problems_catalog import (
    DIFFICULTY_LEVELS,
    LANGUAGE_META,
    LEARNING_PATHS,
    SQL_SEED_DATA,
    get_daily_challenge,
    get_learning_path_problems,
    catalog_summary,
    load_all_problems,
)

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("PRACTICE_LAB_DB_PATH", str(BASE_DIR / "practice.db")))
SECRET_FILE = BASE_DIR / ".secret_key"
GA4_MEASUREMENT_ID = os.environ.get("PRACTICE_LAB_GA4_ID", "G-3PDSP0NMM3").strip()
PUBLIC_SITE_URL = os.environ.get("PRACTICE_LAB_PUBLIC_URL", "https://pasta-dental-deer.abasthan.app").rstrip("/")


def _is_truthy(val: str) -> bool:
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _load_secret_key() -> str:
    env_key = os.environ.get("PRACTICE_LAB_SECRET_KEY", "").strip()
    if env_key:
        return env_key
    try:
        if SECRET_FILE.is_file():
            existing = SECRET_FILE.read_text(encoding="utf-8").strip()
            if existing:
                return existing
        generated = secrets.token_hex(32)
        SECRET_FILE.write_text(generated, encoding="utf-8")
        return generated
    except OSError:
        return secrets.token_hex(32)


app = Flask(__name__)
app.config["SECRET_KEY"] = _load_secret_key()
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PUBLIC_MODE"] = _is_truthy(os.environ.get("PRACTICE_LAB_PUBLIC_MODE", ""))
app.config["LOCAL_STUDIO_ENABLED"] = (not app.config["PUBLIC_MODE"]) and (
    os.environ.get("PRACTICE_LAB_ENABLE_LOCAL_STUDIO", "1").strip().lower() not in {"0", "false", "no"}
)
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 3600
app.config["GA4_MEASUREMENT_ID"] = GA4_MEASUREMENT_ID
app.config["DB_PATH"] = str(DB_PATH)

PROBLEMS = load_all_problems()
PROBLEMS_BY_ID = {p["id"]: p for p in PROBLEMS}
CATALOG_SUMMARY = catalog_summary(PROBLEMS)
TOPICS_LIST = sorted({p["topic"] for p in PROBLEMS})

LEGACY_ID_MAP = {
    "two-sum": "py-two-sum",
    "valid-parentheses": "py-valid-parentheses",
    "reverse-string": "py-reverse-string",
    "binary-search": "py-binary-search",
    "sales-team": "sql-sales-team",
    "high-earners": "sql-high-earners",
    "dept-headcount": "sql-dept-headcount",
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        db_file = Path(app.config.get("DB_PATH", str(DB_PATH)))
        db_file.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_file))
        conn.row_factory = sqlite3.Row
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _column_exists(db: sqlite3.Connection, table: str, column: str) -> bool:
    rows = db.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r["name"] == column for r in rows)


def init_db() -> None:
    """Create or migrate SQLite tables while preserving all existing student records."""
    db_file = Path(app.config.get("DB_PATH", str(DB_PATH)))
    db_file.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(db_file))
    db.row_factory = sqlite3.Row
    try:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                display_name TEXT DEFAULT '',
                google_sub TEXT DEFAULT '',
                avatar_url TEXT DEFAULT '',
                bio TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS progress (
                user_id INTEGER NOT NULL,
                exercise_id TEXT NOT NULL,
                solved INTEGER NOT NULL DEFAULT 0,
                bookmarked INTEGER NOT NULL DEFAULT 0,
                saved_code TEXT DEFAULT '',
                solved_at TEXT DEFAULT '',
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, exercise_id)
            );
            CREATE TABLE IF NOT EXISTS learner_stats (
                user_id INTEGER PRIMARY KEY,
                credits INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                problem_id TEXT NOT NULL,
                language TEXT NOT NULL,
                stars INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL,
                passed_count INTEGER NOT NULL DEFAULT 0,
                total_count INTEGER NOT NULL DEFAULT 0,
                runtime_ms INTEGER NOT NULL DEFAULT 0,
                memory_kb INTEGER NOT NULL DEFAULT 0,
                code TEXT NOT NULL,
                output TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS drafts (
                user_id INTEGER NOT NULL,
                problem_id TEXT NOT NULL,
                language TEXT NOT NULL,
                code TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, problem_id)
            );
            CREATE INDEX IF NOT EXISTS idx_submissions_user_date ON submissions(user_id, created_at DESC);
            CREATE TABLE IF NOT EXISTS daily_completions (
                user_id INTEGER NOT NULL,
                challenge_date TEXT NOT NULL,
                problem_id TEXT NOT NULL,
                completed_at TEXT NOT NULL,
                PRIMARY KEY (user_id, challenge_date)
            );
            CREATE INDEX IF NOT EXISTS idx_submissions_user_problem ON submissions(user_id, problem_id);
            CREATE INDEX IF NOT EXISTS idx_progress_user_solved ON progress(user_id, solved);
            """
        )
        # Additive migrations for existing practice.db databases
        for col, ddl in [
            ("display_name", "ALTER TABLE users ADD COLUMN display_name TEXT DEFAULT ''"),
            ("google_sub", "ALTER TABLE users ADD COLUMN google_sub TEXT DEFAULT ''"),
            ("avatar_url", "ALTER TABLE users ADD COLUMN avatar_url TEXT DEFAULT ''"),
            ("bio", "ALTER TABLE users ADD COLUMN bio TEXT DEFAULT ''"),
            ("leaderboard_opt_in", "ALTER TABLE users ADD COLUMN leaderboard_opt_in INTEGER NOT NULL DEFAULT 0"),
            ("public_handle", "ALTER TABLE users ADD COLUMN public_handle TEXT DEFAULT ''"),
        ]:
            if not _column_exists(db, "users", col):
                db.execute(ddl)
        if not _column_exists(db, "progress", "solved_at"):
            db.execute("ALTER TABLE progress ADD COLUMN solved_at TEXT DEFAULT ''")
        db.commit()
    finally:
        db.close()


init_db()


def get_csrf_token() -> str:
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def verify_csrf() -> bool:
    expected = session.get("_csrf_token", "")
    supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token") or ""
    if not expected or not supplied:
        return False
    return hmac.compare_digest(expected, supplied)


def current_user() -> dict | None:
    if hasattr(g, "_current_user"):
        return g._current_user
    uid = session.get("user_id")
    if not uid:
        g._current_user = None
        return None
    row = get_db().execute(
        "SELECT id, email, display_name, google_sub, avatar_url, bio, leaderboard_opt_in, public_handle, created_at FROM users WHERE id = ?",
        (uid,),
    ).fetchone()
    if row is None:
        session.pop("user_id", None)
        g._current_user = None
        return None
    user = dict(row)
    if not user["display_name"]:
        user["display_name"] = user["email"].split("@")[0].replace(".", " ").title()
    g._current_user = user
    return user


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            flash("Sign in to view your profile, submissions, and saved progress.", "info")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def _is_loopback_request() -> bool:
    addr = (request.remote_addr or "").strip()
    return addr in {"127.0.0.1", "::1", "localhost"} or addr.startswith("::ffff:127.")


def google_oauth_configured() -> bool:
    return bool(os.environ.get("GOOGLE_CLIENT_ID", "").strip() and os.environ.get("GOOGLE_CLIENT_SECRET", "").strip())


def _get_user_progress_map(user_id: int | None) -> dict[str, dict]:
    if not user_id:
        return {}
    rows = get_db().execute(
        "SELECT exercise_id, solved, bookmarked, saved_code, solved_at, updated_at FROM progress WHERE user_id = ?",
        (user_id,),
    ).fetchall()
    return {r["exercise_id"]: dict(r) for r in rows}


def _compute_streaks(activity_dates: set[date]) -> tuple[int, int]:
    """Compute (current_streak_days, longest_streak_days) from UTC activity dates."""
    if not activity_dates:
        return 0, 0
    ordered = sorted(activity_dates)
    longest = 1
    run = 1
    for i in range(1, len(ordered)):
        if (ordered[i] - ordered[i - 1]).days == 1:
            run += 1
            longest = max(longest, run)
        else:
            run = 1

    today = datetime.now(timezone.utc).date()
    yesterday = today - timedelta(days=1)
    if today in activity_dates:
        anchor = today
    elif yesterday in activity_dates:
        anchor = yesterday
    else:
        return 0, longest

    current = 0
    d = anchor
    while d in activity_dates:
        current += 1
        d -= timedelta(days=1)
    return current, longest


def _build_activity_calendar(counts_by_day: dict[str, int], days: int = 84) -> list[dict]:
    """Build an 84-day (12-week) activity heatmap list for the profile calendar."""
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=days - 1)
    cells = []
    for offset in range(days):
        d = start + timedelta(days=offset)
        iso = d.isoformat()
        cnt = counts_by_day.get(iso, 0)
        level = 0 if cnt == 0 else (1 if cnt == 1 else (2 if cnt <= 3 else (3 if cnt <= 5 else 4)))
        cells.append({"date": iso, "count": cnt, "level": level, "label": d.strftime("%b %d")})
    return cells


STAR_POINTS = {1: 10, 2: 20, 3: 35, 4: 55, 5: 80}


def _compute_badges(solved_ids: set[str], current_streak: int, longest_streak: int, total_subs: int) -> list[dict]:
    solved_problems = [PROBLEMS_BY_ID[pid] for pid in solved_ids if pid in PROBLEMS_BY_ID]
    total_solved = len(solved_problems)
    py_solved = sum(1 for pr in solved_problems if pr["language"] == "python")
    sql_solved = sum(1 for pr in solved_problems if pr["language"] == "sql")
    graph_solved = sum(1 for pr in solved_problems if pr["topic"] == "Graphs")
    hard_solved = sum(1 for pr in solved_problems if pr["stars"] >= 4)
    expert_solved = sum(1 for pr in solved_problems if pr["stars"] == 5)
    best_streak = max(current_streak, longest_streak)

    specs = [
        ("first-solve", "First Solve", "Solve your first coding problem.", total_solved, 1),
        ("ten-solved", "10 Problems Solved", "Solve 10 distinct problems.", total_solved, 10),
        ("fifty-solved", "50 Problems Solved", "Solve 50 distinct problems.", total_solved, 50),
        ("hundred-solved", "100 Problems Solved", "Solve 100 distinct problems.", total_solved, 100),
        ("streak-7", "7-Day Streak", "Record coding activity on 7 consecutive days.", best_streak, 7),
        ("streak-30", "30-Day Streak", "Record coding activity on 30 consecutive days.", best_streak, 30),
        ("sql-explorer", "SQL Explorer", "Solve 5 distinct SQL queries.", sql_solved, 5),
        ("python-practitioner", "Python Practitioner", "Solve 10 distinct Python DSA problems.", py_solved, 10),
        ("graph-specialist", "Graph Specialist", "Solve 3 distinct Graph problems.", graph_solved, 3),
        ("hard-solver", "Hard Problem Solver", "Solve at least 1 Hard (4-star+) problem.", hard_solved, 1),
        ("expert-solver", "Expert Challenge Solver", "Solve at least 1 Expert (5-star) problem.", expert_solved, 1),
    ]
    badges = []
    for bid, title, desc, cur, target in specs:
        clamped = min(cur, target)
        badges.append({
            "id": bid,
            "title": title,
            "desc": desc,
            "current": cur,
            "target": target,
            "pct": round((clamped / target) * 100, 1) if target else 100.0,
            "earned": cur >= target,
        })
    return badges


def compute_learning_paths_progress(solved_ids: set[str]) -> list[dict]:
    items = []
    for lp in LEARNING_PATHS:
        lp_probs = get_learning_path_problems(lp, PROBLEMS)
        total = len(lp_probs)
        solved_cnt = sum(1 for pr in lp_probs if pr["id"] in solved_ids)
        remaining = max(0, total - solved_cnt)
        pct = round((solved_cnt / total) * 100, 1) if total else 0.0
        next_prob = next((pr for pr in lp_probs if pr["id"] not in solved_ids), lp_probs[0] if lp_probs else None)
        items.append({
            **lp,
            "total": total,
            "solved": solved_cnt,
            "remaining": remaining,
            "pct": pct,
            "completed": total > 0 and solved_cnt >= total,
            "next_problem": next_prob,
            "problems": lp_probs,
        })
    return items


def compute_daily_challenge_state(user_id: int | None, archive_days: int = 14) -> dict:
    today = datetime.now(timezone.utc).date()
    today_iso = today.isoformat()
    today_prob = get_daily_challenge(today_iso, PROBLEMS)

    completed_dates: set[str] = set()
    if user_id is not None:
        rows = get_db().execute(
            "SELECT challenge_date FROM daily_completions WHERE user_id = ?",
            (user_id,),
        ).fetchall()
        completed_dates = {r["challenge_date"] for r in rows}

    daily_streak = 0
    cursor = today if today_iso in completed_dates else (today - timedelta(days=1))
    while cursor.isoformat() in completed_dates:
        daily_streak += 1
        cursor -= timedelta(days=1)

    archive = []
    for offset in range(archive_days):
        d = today - timedelta(days=offset)
        iso = d.isoformat()
        prob = get_daily_challenge(iso, PROBLEMS)
        archive.append({
            "date": iso,
            "label": "Today" if offset == 0 else d.strftime("%b %d, %Y"),
            "problem": prob,
            "completed": iso in completed_dates,
            "is_today": offset == 0,
        })

    return {
        "today_date": today_iso,
        "today_label": today.strftime("%B %d, %Y"),
        "problem": today_prob,
        "completed_today": today_iso in completed_dates,
        "daily_streak": daily_streak,
        "total_daily_completed": len(completed_dates),
        "archive": archive,
    }

def compute_student_dashboard(user_id: int | None) -> dict:
    """Compute complete profile & progress metrics for a student (or empty guest snapshot)."""
    progress_map = _get_user_progress_map(user_id)
    solved_ids = {pid for pid, row in progress_map.items() if row["solved"] and pid in PROBLEMS_BY_ID}
    bookmarked_ids = {pid for pid, row in progress_map.items() if row["bookmarked"] and pid in PROBLEMS_BY_ID}

    subs: list[dict] = []
    if user_id:
        rows = get_db().execute(
            "SELECT id, problem_id, language, stars, status, passed_count, total_count, runtime_ms, memory_kb, created_at "
            "FROM submissions WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        ).fetchall()
        subs = [dict(r) for r in rows]

    total_submissions = len(subs)
    accepted_submissions = sum(1 for s in subs if s["status"] == "Accepted")
    acceptance_rate = round((accepted_submissions / total_submissions) * 100, 1) if total_submissions else 0.0
    attempted_ids = {s["problem_id"] for s in subs if s["problem_id"] in PROBLEMS_BY_ID} | solved_ids

    counts_by_day: dict[str, int] = {}
    activity_dates: set[date] = set()
    for s in subs:
        day_str = (s["created_at"] or "")[:10]
        if len(day_str) == 10:
            counts_by_day[day_str] = counts_by_day.get(day_str, 0) + 1
            try:
                activity_dates.add(date.fromisoformat(day_str))
            except ValueError:
                pass

    current_streak, longest_streak = _compute_streaks(activity_dates)
    calendar_cells = _build_activity_calendar(counts_by_day, days=84)

    # 5-star difficulty breakdown
    difficulty_breakdown = []
    for star in range(1, 6):
        total_star = sum(1 for p in PROBLEMS if p["stars"] == star)
        solved_star = sum(1 for pid in solved_ids if PROBLEMS_BY_ID[pid]["stars"] == star)
        pct = round((solved_star / total_star) * 100, 1) if total_star else 0.0
        difficulty_breakdown.append({
            "stars": star,
            "label": DIFFICULTY_LEVELS[star]["label"],
            "display": DIFFICULTY_LEVELS[star]["display"],
            "solved": solved_star,
            "total": total_star,
            "pct": pct,
        })

    # Topic-wise progress
    topic_progress = []
    for topic in TOPICS_LIST:
        t_total = sum(1 for p in PROBLEMS if p["topic"] == topic)
        t_solved = sum(1 for pid in solved_ids if PROBLEMS_BY_ID[pid]["topic"] == topic)
        topic_progress.append({
            "topic": topic,
            "solved": t_solved,
            "total": t_total,
            "pct": round((t_solved / t_total) * 100, 1) if t_total else 0.0,
        })

    # Languages practiced
    lang_counts: dict[str, int] = {}
    for pid in solved_ids:
        lang = PROBLEMS_BY_ID[pid]["language"]
        lang_counts[lang] = lang_counts.get(lang, 0) + 1
    for s in subs:
        lang = s["language"]
        if lang not in lang_counts and lang in LANGUAGE_META:
            lang_counts[lang] = 0
    languages_practiced = [
        {"id": lang, "name": LANGUAGE_META[lang]["name"], "solved": cnt}
        for lang, cnt in sorted(lang_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        if lang in LANGUAGE_META
    ]

    recent_submissions = []
    for s in subs[:10]:
        prob = PROBLEMS_BY_ID.get(s["problem_id"])
        recent_submissions.append({
            **s,
            "problem_title": prob["title"] if prob else s["problem_id"],
            "star_display": DIFFICULTY_LEVELS.get(s["stars"], DIFFICULTY_LEVELS[1])["display"],
            "difficulty": DIFFICULTY_LEVELS.get(s["stars"], DIFFICULTY_LEVELS[1])["label"],
            "language_name": LANGUAGE_META.get(s["language"], {}).get("name", s["language"]),
        })

    badges = _compute_badges(solved_ids, current_streak, longest_streak, total_submissions)
    bookmarked_problems = [PROBLEMS_BY_ID[pid] for pid in sorted(bookmarked_ids)]

    return {
        "total_problems": len(PROBLEMS),
        "solved_count": len(solved_ids),
        "solved_pct": round((len(solved_ids) / len(PROBLEMS)) * 100, 1) if PROBLEMS else 0.0,
        "attempted_count": len(attempted_ids),
        "total_submissions": total_submissions,
        "accepted_submissions": accepted_submissions,
        "acceptance_rate": acceptance_rate,
        "current_streak": current_streak,
        "longest_streak": longest_streak,
        "difficulty_breakdown": difficulty_breakdown,
        "topic_progress": topic_progress,
        "languages_practiced": languages_practiced,
        "calendar_cells": calendar_cells,
        "recent_submissions": recent_submissions,
        "badges": badges,
        "earned_badges_count": sum(1 for b in badges if b["earned"]),
        "bookmarked_problems": bookmarked_problems,
        "solved_ids": solved_ids,
        "attempted_ids": attempted_ids,
        "bookmarked_ids": bookmarked_ids,
        "recently_attempted": [
            PROBLEMS_BY_ID[pid] for pid in list(dict.fromkeys(s["problem_id"] for s in subs if s["problem_id"] in PROBLEMS_BY_ID))[:4]
        ],
        "learning_paths_progress": compute_learning_paths_progress(solved_ids),
    }


def recommend_next_problems(solved_ids: set[str], limit: int = 4) -> list[dict]:
    """Recommend next unsolved problems calibrated to the student's current level."""
    caps = runner.get_execution_capabilities(allow_local_runtimes=app.config["LOCAL_STUDIO_ENABLED"])
    solved_stars = [PROBLEMS_BY_ID[pid]["stars"] for pid in solved_ids if pid in PROBLEMS_BY_ID]
    target_star = min(5, max(1, (max(solved_stars) if solved_stars else 1)))
    if solved_stars and sum(1 for s in solved_stars if s == target_star) >= 3:
        target_star = min(5, target_star + 1)

    unsolved = [p for p in PROBLEMS if p["id"] not in solved_ids]
    unsolved.sort(
        key=lambda p: (
            0 if caps.get(p["language"], {}).get("executable") else 1,
            abs(p["stars"] - target_star),
            p["stars"],
            0 if p["language"] in {"python", "sql"} else 1,
            p["title"],
        )
    )
    return unsolved[:limit]


@app.context_processor
def inject_globals():
    user = current_user()
    return {
        "current_user": user,
        "csrf_token": get_csrf_token(),
        "ga4_id": app.config["GA4_MEASUREMENT_ID"],
        "local_studio_enabled": app.config["LOCAL_STUDIO_ENABLED"],
        "difficulty_levels": DIFFICULTY_LEVELS,
        "language_meta": LANGUAGE_META,
        "catalog_summary": CATALOG_SUMMARY,
        "google_oauth_ready": google_oauth_configured(),
        "public_site_url": PUBLIC_SITE_URL,
    }


@app.route("/")
def index():
    user = current_user()
    dashboard = compute_student_dashboard(user["id"] if user else None)
    daily_state = compute_daily_challenge_state(user["id"] if user else None, archive_days=7)
    recommended = recommend_next_problems(dashboard["solved_ids"], limit=6)
    caps = runner.get_execution_capabilities(allow_local_runtimes=app.config["LOCAL_STUDIO_ENABLED"])
    executable_count = sum(1 for c in caps.values() if c["executable"])
    return render_template(
        "index.html",
        dashboard=dashboard,
        daily_state=daily_state,
        recommended=recommended,
        learning_paths=dashboard["learning_paths_progress"],
        capabilities=caps,
        executable_count=executable_count,
    )


@app.route("/problems")
def problems_page():
    user = current_user()
    dashboard = compute_student_dashboard(user["id"] if user else None)
    caps = runner.get_execution_capabilities(allow_local_runtimes=app.config["LOCAL_STUDIO_ENABLED"])

    q = request.args.get("q", "").strip().lower()
    lang = request.args.get("language", "").strip().lower()
    stars_raw = request.args.get("stars", "").strip()
    topic = request.args.get("topic", "").strip()
    status = request.args.get("status", "all").strip().lower()
    sort_by = request.args.get("sort", "default").strip().lower()
    path_id = request.args.get("path", "").strip()
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1
    per_page = 18

    active_path = next((lp for lp in LEARNING_PATHS if lp["id"] == path_id), None)
    filtered = get_learning_path_problems(active_path, PROBLEMS) if active_path else list(PROBLEMS)
    if lang and lang in LANGUAGE_META:
        filtered = [p for p in filtered if p["language"] == lang]
    if stars_raw.isdigit() and int(stars_raw) in DIFFICULTY_LEVELS:
        star_val = int(stars_raw)
        filtered = [p for p in filtered if p["stars"] == star_val]
    if topic:
        filtered = [p for p in filtered if p["topic"] == topic]
    if q:
        filtered = [
            p for p in filtered
            if q in p["title"].lower()
            or q in p["topic"].lower()
            or q in p["language_name"].lower()
            or any(q in tag.lower() for tag in p["tags"])
        ]
    if status == "solved":
        filtered = [p for p in filtered if p["id"] in dashboard["solved_ids"]]
    elif status == "unsolved":
        filtered = [p for p in filtered if p["id"] not in dashboard["solved_ids"]]
    elif status == "bookmarked":
        filtered = [p for p in filtered if p["id"] in dashboard["bookmarked_ids"]]
    elif status == "attempted":
        filtered = [p for p in filtered if p["id"] in dashboard["attempted_ids"]]

    if sort_by == "difficulty_asc":
        filtered.sort(key=lambda pr: (pr["stars"], pr["title"]))
    elif sort_by == "difficulty_desc":
        filtered.sort(key=lambda pr: (-pr["stars"], pr["title"]))
    elif sort_by == "title_asc":
        filtered.sort(key=lambda pr: pr["title"].lower())

    total_filtered = len(filtered)
    total_pages = max(1, math.ceil(total_filtered / per_page))
    page = min(page, total_pages)
    start_idx = (page - 1) * per_page
    page_items = filtered[start_idx : start_idx + per_page]

    recommended = recommend_next_problems(dashboard["solved_ids"], limit=3)

    return render_template(
        "problems.html",
        problems=page_items,
        total_filtered=total_filtered,
        page=page,
        total_pages=total_pages,
        filters={"q": request.args.get("q", ""), "language": lang, "stars": stars_raw, "topic": topic, "status": status, "sort": sort_by, "path": path_id},
        topics=TOPICS_LIST,
        learning_paths=LEARNING_PATHS,
        active_path=active_path,
        dashboard=dashboard,
        recommended=recommended,
        capabilities=caps,
    )


@app.route("/problem/<problem_id>")
def problem_workspace(problem_id: str):
    problem = PROBLEMS_BY_ID.get(problem_id)
    if not problem:
        abort(404)

    user = current_user()
    caps = runner.get_execution_capabilities(allow_local_runtimes=app.config["LOCAL_STUDIO_ENABLED"])
    lang_cap = caps.get(problem["language"], {"executable": False, "mode": "unavailable", "note": ""})

    draft_code = problem["starter"]
    is_solved = False
    is_bookmarked = False
    past_submissions = []

    if user:
        db = get_db()
        draft = db.execute(
            "SELECT code FROM drafts WHERE user_id = ? AND problem_id = ?",
            (user["id"], problem_id),
        ).fetchone()
        if draft and draft["code"]:
            draft_code = draft["code"]
        prog = db.execute(
            "SELECT solved, bookmarked, saved_code FROM progress WHERE user_id = ? AND exercise_id = ?",
            (user["id"], problem_id),
        ).fetchone()
        if prog:
            is_solved = bool(prog["solved"])
            is_bookmarked = bool(prog["bookmarked"])
            if not draft and prog["saved_code"]:
                draft_code = prog["saved_code"]
        rows = db.execute(
            "SELECT id, language, status, passed_count, total_count, runtime_ms, memory_kb, created_at "
            "FROM submissions WHERE user_id = ? AND problem_id = ? ORDER BY id DESC LIMIT 10",
            (user["id"], problem_id),
        ).fetchall()
        past_submissions = [dict(r) for r in rows]
    else:
        guest_drafts = session.get("guest_drafts", {})
        if problem_id in guest_drafts:
            draft_code = guest_drafts[problem_id]

    sql_schema_preview = {}
    if problem["language"] == "sql":
        tables = problem.get("sql_tables") or ["employees"]
        for tbl in tables:
            if tbl in SQL_SEED_DATA:
                sql_schema_preview[tbl] = SQL_SEED_DATA[tbl][:5]

    return render_template(
        "workspace.html",
        problem=problem,
        draft_code=draft_code,
        is_solved=is_solved,
        is_bookmarked=is_bookmarked,
        lang_cap=lang_cap,
        capabilities=caps,
        past_submissions=past_submissions,
        sql_schema_preview=sql_schema_preview,
    )


@app.route("/dsa/<problem_id>")
@app.route("/sql/<problem_id>")
def legacy_exercise_redirect(problem_id: str):
    mapped = LEGACY_ID_MAP.get(problem_id, problem_id)
    if mapped in PROBLEMS_BY_ID:
        return redirect(url_for("problem_workspace", problem_id=mapped))
    abort(404)


@app.route("/language/<lang_id>")
def legacy_language_redirect(lang_id: str):
    if lang_id in LANGUAGE_META:
        return redirect(url_for("problems_page", language=lang_id))
    abort(404)


@app.route("/api/problem/<problem_id>/draft", methods=["POST"])
def api_save_draft(problem_id: str):
    if not verify_csrf():
        return jsonify({"ok": False, "error": "Invalid CSRF token."}), 403
    problem = PROBLEMS_BY_ID.get(problem_id)
    if not problem:
        return jsonify({"ok": False, "error": "Problem not found."}), 404
    data = request.get_json(silent=True) or {}
    code = str(data.get("code", ""))[: runner.MAX_SOURCE_CHARS]
    language = str(data.get("language", problem["language"])).lower()
    if language not in LANGUAGE_META:
        language = problem["language"]

    user = current_user()
    now = utc_now_iso()
    if user:
        db = get_db()
        db.execute(
            """
            INSERT INTO drafts (user_id, problem_id, language, code, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id, problem_id) DO UPDATE SET
                language = excluded.language,
                code = excluded.code,
                updated_at = excluded.updated_at
            """,
            (user["id"], problem_id, language, code, now),
        )
        db.commit()
    else:
        guest_drafts = dict(session.get("guest_drafts", {}))
        guest_drafts[problem_id] = code
        session["guest_drafts"] = guest_drafts

    return jsonify({"ok": True, "saved_at": now})


@app.route("/api/problem/<problem_id>/run", methods=["POST"])
def api_run_problem(problem_id: str):
    if not verify_csrf():
        return jsonify({"ok": False, "error": "Invalid CSRF token."}), 403
    problem = PROBLEMS_BY_ID.get(problem_id)
    if not problem:
        return jsonify({"ok": False, "error": "Problem not found."}), 404

    data = request.get_json(silent=True) or {}
    code = str(data.get("code", ""))
    mode = str(data.get("mode", "sample")).lower()  # "sample" or "custom"
    stdin_text = str(data.get("stdin", ""))
    language = str(data.get("language", problem["language"])).lower()
    if language not in LANGUAGE_META:
        language = problem["language"]

    if mode == "custom":
        res = runner.run_custom_code(
            language, code, stdin_text, allow_local_runtimes=app.config["LOCAL_STUDIO_ENABLED"]
        )
        return jsonify({
            "ok": res["ok"],
            "status": res.get("status", "Accepted" if res["ok"] else "Runtime Error"),
            "phase": res.get("phase", "ok"),
            "message": res.get("output", ""),
            "output": res.get("output", ""),
            "runtime_ms": res.get("runtime_ms", 0),
            "memory_kb": res.get("memory_kb", 0),
            "test_results": [],
        })

    # Sample test run
    if problem["language"] == "python" and language == "python":
        res = runner.grade_python_problem(code, problem, mode="sample")
    elif problem["language"] == "sql" and language == "sql":
        res = runner.grade_sql_problem(code, problem)
    else:
        res = runner.grade_stdio_problem(
            language, code, problem, mode="sample", allow_local_runtimes=app.config["LOCAL_STUDIO_ENABLED"]
        )
    return jsonify(res)


@app.route("/api/problem/<problem_id>/submit", methods=["POST"])
def api_submit_problem(problem_id: str):
    if not verify_csrf():
        return jsonify({"ok": False, "error": "Invalid CSRF token."}), 403
    problem = PROBLEMS_BY_ID.get(problem_id)
    if not problem:
        return jsonify({"ok": False, "error": "Problem not found."}), 404

    data = request.get_json(silent=True) or {}
    code = str(data.get("code", ""))
    language = str(data.get("language", problem["language"])).lower()
    if language not in LANGUAGE_META:
        language = problem["language"]

    if problem["language"] == "python" and language == "python":
        res = runner.grade_python_problem(code, problem, mode="submit")
    elif problem["language"] == "sql" and language == "sql":
        res = runner.grade_sql_problem(code, problem)
    else:
        res = runner.grade_stdio_problem(
            language, code, problem, mode="submit", allow_local_runtimes=app.config["LOCAL_STUDIO_ENABLED"]
        )

    user = current_user()
    submission_id = None
    newly_solved = False
    daily_completed = False
    now = utc_now_iso()

    if user and res.get("phase") != "unavailable":
        db = get_db()
        cur = db.execute(
            """
            INSERT INTO submissions
            (user_id, problem_id, language, stars, status, passed_count, total_count, runtime_ms, memory_kb, code, output, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user["id"],
                problem_id,
                language,
                problem["stars"],
                res.get("status", "Runtime Error"),
                int(res.get("passed_count", 0)),
                int(res.get("total_count", 0)),
                int(res.get("runtime_ms", 0)),
                int(res.get("memory_kb", 0)),
                code[: runner.MAX_SOURCE_CHARS],
                str(res.get("message") or res.get("output") or "")[:4000],
                now,
            ),
        )
        submission_id = cur.lastrowid

        # Persist draft
        db.execute(
            """
            INSERT INTO drafts (user_id, problem_id, language, code, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id, problem_id) DO UPDATE SET
                language = excluded.language,
                code = excluded.code,
                updated_at = excluded.updated_at
            """,
            (user["id"], problem_id, language, code[: runner.MAX_SOURCE_CHARS], now),
        )

        # Count each solved problem once even if submitted repeatedly
        existing = db.execute(
            "SELECT solved, bookmarked, solved_at FROM progress WHERE user_id = ? AND exercise_id = ?",
            (user["id"], problem_id),
        ).fetchone()
        already_solved = bool(existing and existing["solved"])
        is_accepted = res.get("status") == "Accepted" and res.get("ok")
        if is_accepted and not already_solved:
            newly_solved = True

        solved_flag = 1 if (already_solved or is_accepted) else 0
        solved_at = (existing["solved_at"] if existing and existing["solved_at"] else (now if is_accepted else ""))
        bookmarked_flag = int(existing["bookmarked"]) if existing else 0

        db.execute(
            """
            INSERT INTO progress (user_id, exercise_id, solved, bookmarked, saved_code, solved_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, exercise_id) DO UPDATE SET
                solved = MAX(progress.solved, excluded.solved),
                saved_code = excluded.saved_code,
                solved_at = CASE WHEN progress.solved_at != '' THEN progress.solved_at ELSE excluded.solved_at END,
                updated_at = excluded.updated_at
            """,
            (user["id"], problem_id, solved_flag, bookmarked_flag, code[: runner.MAX_SOURCE_CHARS], solved_at, now),
        )

        if newly_solved:
            db.execute(
                """
                INSERT INTO learner_stats (user_id, credits) VALUES (?, 10)
                ON CONFLICT(user_id) DO UPDATE SET credits = credits + 10
                """,
                (user["id"],),
            )
        if is_accepted:
            today_iso = datetime.now(timezone.utc).date().isoformat()
            today_daily = get_daily_challenge(today_iso, PROBLEMS)
            if problem_id == today_daily["id"]:
                cur_daily = db.execute(
                    """
                    INSERT OR IGNORE INTO daily_completions (user_id, challenge_date, problem_id, completed_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (user["id"], today_iso, problem_id, now),
                )
                daily_completed = cur_daily.rowcount > 0
        db.commit()

    return jsonify({
        **res,
        "submission_id": submission_id,
        "newly_solved": newly_solved,
        "daily_completed": bool(user and daily_completed),
        "saved_to_profile": bool(user and submission_id is not None),
    })


@app.route("/bookmark/<problem_id>", methods=["POST"])
@login_required
def toggle_bookmark(problem_id: str):
    if not verify_csrf():
        if request.is_json:
            return jsonify({"ok": False, "error": "Invalid CSRF token."}), 403
        abort(403)
    if problem_id not in PROBLEMS_BY_ID:
        abort(404)
    user = current_user()
    db = get_db()
    existing = db.execute(
        "SELECT solved, bookmarked, saved_code, solved_at FROM progress WHERE user_id = ? AND exercise_id = ?",
        (user["id"], problem_id),
    ).fetchone()
    new_val = 0 if (existing and existing["bookmarked"]) else 1
    now = utc_now_iso()
    db.execute(
        """
        INSERT INTO progress (user_id, exercise_id, solved, bookmarked, saved_code, solved_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id, exercise_id) DO UPDATE SET
            bookmarked = excluded.bookmarked,
            updated_at = excluded.updated_at
        """,
        (
            user["id"],
            problem_id,
            int(existing["solved"]) if existing else 0,
            new_val,
            existing["saved_code"] if existing else "",
            existing["solved_at"] if existing else "",
            now,
        ),
    )
    db.commit()
    if request.is_json:
        return jsonify({"ok": True, "bookmarked": bool(new_val)})
    return redirect(request.referrer or url_for("problem_workspace", problem_id=problem_id))


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile_page():
    user = current_user()
    if request.method == "POST":
        if not verify_csrf():
            abort(403)
        display_name = request.form.get("display_name", "").strip()[:60]
        bio = request.form.get("bio", "").strip()[:240]
        public_handle = request.form.get("public_handle", "").strip()[:40]
        opt_in = 1 if request.form.get("leaderboard_opt_in") == "1" else 0
        db = get_db()
        db.execute(
            "UPDATE users SET display_name = ?, bio = ?, public_handle = ?, leaderboard_opt_in = ? WHERE id = ?",
            (display_name, bio, public_handle, opt_in, user["id"]),
        )
        db.commit()
        flash("Profile settings updated.", "success")
        return redirect(url_for("profile_page"))

    dashboard = compute_student_dashboard(user["id"])
    daily_state = compute_daily_challenge_state(user["id"], archive_days=7)
    completed_paths = [lp for lp in dashboard["learning_paths_progress"] if lp["completed"]]
    return render_template(
        "profile.html",
        profile_user=user,
        dashboard=dashboard,
        daily_state=daily_state,
        completed_paths=completed_paths,
    )


@app.route("/submissions")
@login_required
def submissions_page():
    user = current_user()
    status_filter = request.args.get("status", "").strip()
    lang_filter = request.args.get("language", "").strip().lower()
    q_filter = request.args.get("q", "").strip().lower()
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1
    per_page = 20

    where = ["user_id = ?"]
    params: list = [user["id"]]
    if status_filter:
        where.append("status = ?")
        params.append(status_filter)
    if lang_filter:
        where.append("language = ?")
        params.append(lang_filter)
    if q_filter:
        matched_ids = [pid for pid, pr in PROBLEMS_BY_ID.items() if q_filter in pr["title"].lower() or q_filter in pr["topic"].lower()]
        if matched_ids:
            placeholders = ",".join("?" for _ in matched_ids)
            where.append(f"problem_id IN ({placeholders})")
            params.extend(matched_ids)
        else:
            where.append("1 = 0")

    db = get_db()
    total = db.execute(f"SELECT COUNT(*) FROM submissions WHERE {' AND '.join(where)}", params).fetchone()[0]
    total_pages = max(1, math.ceil(total / per_page))
    page = min(page, total_pages)
    offset = (page - 1) * per_page

    rows = db.execute(
        f"SELECT id, problem_id, language, stars, status, passed_count, total_count, runtime_ms, memory_kb, created_at "
        f"FROM submissions WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ? OFFSET ?",
        [*params, per_page, offset],
    ).fetchall()

    items = []
    for r in rows:
        prob = PROBLEMS_BY_ID.get(r["problem_id"])
        items.append({
            **dict(r),
            "problem_title": prob["title"] if prob else r["problem_id"],
            "star_display": DIFFICULTY_LEVELS.get(r["stars"], DIFFICULTY_LEVELS[1])["display"],
            "difficulty": DIFFICULTY_LEVELS.get(r["stars"], DIFFICULTY_LEVELS[1])["label"],
            "language_name": LANGUAGE_META.get(r["language"], {}).get("name", r["language"]),
        })

    return render_template(
        "submissions.html",
        submissions=items,
        total=total,
        page=page,
        total_pages=total_pages,
        status_filter=status_filter,
        lang_filter=lang_filter,
        q_filter=request.args.get("q", "").strip(),
    )


@app.route("/submissions/<int:sub_id>")
@login_required
def submission_detail(sub_id: int):
    user = current_user()
    row = get_db().execute(
        "SELECT * FROM submissions WHERE id = ? AND user_id = ?",
        (sub_id, user["id"]),
    ).fetchone()
    if row is None:
        abort(404)
    sub = dict(row)
    prob = PROBLEMS_BY_ID.get(sub["problem_id"])
    sub["problem_title"] = prob["title"] if prob else sub["problem_id"]
    sub["star_display"] = DIFFICULTY_LEVELS.get(sub["stars"], DIFFICULTY_LEVELS[1])["display"]
    sub["difficulty"] = DIFFICULTY_LEVELS.get(sub["stars"], DIFFICULTY_LEVELS[1])["label"]
    sub["language_name"] = LANGUAGE_META.get(sub["language"], {}).get("name", sub["language"])
    return render_template("submission_detail.html", sub=sub, problem=prob)




@app.route("/daily")
def daily_challenge_page():
    user = current_user()
    daily_state = compute_daily_challenge_state(user["id"] if user else None, archive_days=14)
    caps = runner.get_execution_capabilities(allow_local_runtimes=app.config["LOCAL_STUDIO_ENABLED"])
    return render_template("daily.html", daily_state=daily_state, capabilities=caps)


@app.route("/paths")
def learning_paths_page():
    user = current_user()
    dashboard = compute_student_dashboard(user["id"] if user else None)
    return render_template("paths.html", learning_paths=dashboard["learning_paths_progress"], dashboard=dashboard)


@app.route("/paths/<path_id>")
def learning_path_detail(path_id: str):
    user = current_user()
    dashboard = compute_student_dashboard(user["id"] if user else None)
    path_item = next((lp for lp in dashboard["learning_paths_progress"] if lp["id"] == path_id), None)
    if path_item is None:
        abort(404)
    caps = runner.get_execution_capabilities(allow_local_runtimes=app.config["LOCAL_STUDIO_ENABLED"])
    return render_template("path_detail.html", path_item=path_item, dashboard=dashboard, capabilities=caps)


def _compute_leaderboard(period: str = "weekly") -> list[dict]:
    """Compute opt-in leaderboard with star-weighted unique-problem scoring and deterministic tie-breaks."""
    db = get_db()
    opted_users = db.execute(
        "SELECT id, display_name, public_handle, email FROM users WHERE leaderboard_opt_in = 1"
    ).fetchall()
    if not opted_users:
        return []

    cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat() if period == "weekly" else ""
    entries = []
    for u in opted_users:
        uid = u["id"]
        if period == "weekly":
            rows = db.execute(
                "SELECT exercise_id, solved_at FROM progress WHERE user_id = ? AND solved = 1 AND solved_at >= ?",
                (uid, cutoff_iso),
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT exercise_id, solved_at FROM progress WHERE user_id = ? AND solved = 1",
                (uid,),
            ).fetchall()
        unique_ids = {r["exercise_id"] for r in rows if r["exercise_id"] in PROBLEMS_BY_ID}
        points = sum(STAR_POINTS.get(PROBLEMS_BY_ID[pid]["stars"], 10) for pid in unique_ids)
        hard_plus = sum(1 for pid in unique_ids if PROBLEMS_BY_ID[pid]["stars"] >= 4)

        sub_dates = db.execute(
            "SELECT created_at FROM submissions WHERE user_id = ? ORDER BY id DESC LIMIT 200",
            (uid,),
        ).fetchall()
        act_dates: set[date] = set()
        for r in sub_dates:
            try:
                act_dates.add(datetime.fromisoformat(r["created_at"][:10]).date())
            except ValueError:
                pass
        cur_streak, _ = _compute_streaks(act_dates)
        public_name = (u["public_handle"] or "").strip() or (u["display_name"] or "").strip() or u["email"].split("@")[0].title()
        entries.append({
            "user_id": uid,
            "public_name": public_name,
            "points": points,
            "solved_count": len(unique_ids),
            "hard_plus": hard_plus,
            "current_streak": cur_streak,
        })

    entries.sort(key=lambda e: (-e["points"], -e["solved_count"], -e["hard_plus"], -e["current_streak"], e["public_name"].lower()))
    for idx, entry in enumerate(entries, 1):
        entry["rank"] = idx
    return entries


@app.route("/leaderboard", methods=["GET", "POST"])
def leaderboard_page():
    user = current_user()
    if request.method == "POST":
        if not user:
            return redirect(url_for("login"))
        if not verify_csrf():
            abort(403)
        opt_in = 1 if request.form.get("leaderboard_opt_in") == "1" else 0
        public_handle = request.form.get("public_handle", "").strip()[:40]
        db = get_db()
        db.execute(
            "UPDATE users SET leaderboard_opt_in = ?, public_handle = ? WHERE id = ?",
            (opt_in, public_handle, user["id"]),
        )
        db.commit()
        flash("Leaderboard visibility updated." if opt_in else "You have opted out of the public leaderboard.", "success")
        return redirect(url_for("leaderboard_page", period=request.args.get("period", "weekly")))

    period = request.args.get("period", "weekly").strip().lower()
    if period not in ("weekly", "all-time"):
        period = "weekly"
    entries = _compute_leaderboard(period)
    return render_template("leaderboard.html", entries=entries, period=period)


@app.route("/privacy")
def privacy_page():
    return render_template("privacy.html")


# ==================== AUTHENTICATION (EMAIL + GOOGLE OAUTH 2.0) ====================


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        return redirect(url_for("index"))
    if request.method == "POST":
        if not verify_csrf():
            abort(403)
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        row = get_db().execute("SELECT id, password_hash FROM users WHERE email = ?", (email,)).fetchone()
        if not row or not row["password_hash"] or not check_password_hash(row["password_hash"], password):
            flash("Invalid email or password.", "error")
            return render_template("auth.html", mode="login", email=email), 400
        session["user_id"] = row["id"]
        flash("Signed in successfully.", "success")
        next_url = request.args.get("next", "")
        if next_url.startswith("/") and not next_url.startswith("//"):
            return redirect(next_url)
        return redirect(url_for("index"))
    return render_template("auth.html", mode="login", email="")


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user():
        return redirect(url_for("index"))
    if request.method == "POST":
        if not verify_csrf():
            abort(403)
        display_name = request.form.get("display_name", "").strip()[:60]
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if "@" not in email or "." not in email.split("@")[-1]:
            flash("Enter a valid email address.", "error")
            return render_template("auth.html", mode="register", email=email, display_name=display_name), 400
        if len(password) < 8:
            flash("Password must be at least 8 characters.", "error")
            return render_template("auth.html", mode="register", email=email, display_name=display_name), 400
        db = get_db()
        existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            flash("An account with that email already exists. Try signing in instead.", "error")
            return render_template("auth.html", mode="register", email=email, display_name=display_name), 400
        cur = db.execute(
            "INSERT INTO users (email, password_hash, display_name, created_at) VALUES (?, ?, ?, ?)",
            (email, generate_password_hash(password), display_name or email.split("@")[0].title(), utc_now_iso()),
        )
        db.commit()
        session["user_id"] = cur.lastrowid
        flash("Account created! Your progress is now saved across sessions.", "success")
        return redirect(url_for("index"))
    return render_template("auth.html", mode="register", email="", display_name="")


@app.route("/logout", methods=["POST"])
def logout():
    if not verify_csrf():
        abort(403)
    session.pop("user_id", None)
    flash("Signed out.", "info")
    return redirect(url_for("index"))


@app.route("/auth/google")
def auth_google():
    if not google_oauth_configured():
        flash(
            "Google sign-in is not configured yet on this server. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET (see README setup instructions).",
            "info",
        )
        return redirect(url_for("login"))

    state = secrets.token_urlsafe(32)
    session["google_oauth_state"] = state
    redirect_uri = os.environ.get("GOOGLE_REDIRECT_URI", "").strip() or url_for("auth_google_callback", _external=True)
    params = urllib.parse.urlencode({
        "client_id": os.environ["GOOGLE_CLIENT_ID"].strip(),
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    })
    return redirect(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")


@app.route("/auth/google/callback")
def auth_google_callback():
    if not google_oauth_configured():
        flash("Google sign-in is not configured on this server.", "error")
        return redirect(url_for("login"))

    expected_state = session.pop("google_oauth_state", "")
    returned_state = request.args.get("state", "")
    if not expected_state or not returned_state or not hmac.compare_digest(expected_state, returned_state):
        flash("Google sign-in session expired or failed verification. Please try again.", "error")
        return redirect(url_for("login"))

    code = request.args.get("code", "")
    if not code:
        flash("Google sign-in was cancelled.", "info")
        return redirect(url_for("login"))

    redirect_uri = os.environ.get("GOOGLE_REDIRECT_URI", "").strip() or url_for("auth_google_callback", _external=True)
    token_data = urllib.parse.urlencode({
        "code": code,
        "client_id": os.environ["GOOGLE_CLIENT_ID"].strip(),
        "client_secret": os.environ["GOOGLE_CLIENT_SECRET"].strip(),
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }).encode("utf-8")

    try:
        token_req = urllib.request.Request(
            "https://oauth2.googleapis.com/token",
            data=token_data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(token_req, timeout=10) as resp:
            tokens = json.loads(resp.read().decode("utf-8"))
        access_token = tokens.get("access_token", "")
        if not access_token:
            raise ValueError("Missing access token")

        info_req = urllib.request.Request(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        with urllib.request.urlopen(info_req, timeout=10) as resp:
            userinfo = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, ValueError, json.JSONDecodeError):
        flash("Could not complete Google sign-in right now. Please try again.", "error")
        return redirect(url_for("login"))

    email = (userinfo.get("email") or "").strip().lower()
    google_sub = (userinfo.get("sub") or "").strip()
    name = (userinfo.get("name") or "").strip()[:60]
    picture = (userinfo.get("picture") or "").strip()[:300]
    if not email or not google_sub or userinfo.get("email_verified") is False:
        flash("Google account did not provide a verified email address.", "error")
        return redirect(url_for("login"))

    db = get_db()
    row = db.execute("SELECT id, display_name FROM users WHERE google_sub = ? OR email = ?", (google_sub, email)).fetchone()
    if row:
        db.execute(
            "UPDATE users SET google_sub = ?, avatar_url = ?, display_name = CASE WHEN display_name = '' THEN ? ELSE display_name END WHERE id = ?",
            (google_sub, picture, name or email.split("@")[0].title(), row["id"]),
        )
        db.commit()
        session["user_id"] = row["id"]
    else:
        cur = db.execute(
            "INSERT INTO users (email, password_hash, display_name, google_sub, avatar_url, created_at) VALUES (?, '', ?, ?, ?, ?)",
            (email, name or email.split("@")[0].title(), google_sub, picture, utc_now_iso()),
        )
        db.commit()
        session["user_id"] = cur.lastrowid

    flash("Signed in with Google.", "success")
    return redirect(url_for("index"))


# ==================== LOCAL-ONLY STUDIO (SEPARATE FROM PUBLIC PLATFORM) ====================


@app.route("/studio")
def studio():
    if not app.config["LOCAL_STUDIO_ENABLED"] or not _is_loopback_request():
        return render_template(
            "error.html",
            code=403,
            title="Local Studio Unavailable",
            message="Local Studio runs commands directly on a developer's machine and is disabled for public/non-loopback traffic. Use the Online Coding Workspace under Problems instead.",
        ), 403
    runtimes = runner.available_runtimes()
    return render_template("studio.html", runtimes=runtimes, languages=runner.LANGUAGES)


@app.route("/api/run", methods=["POST"])
def api_studio_run():
    if not app.config["LOCAL_STUDIO_ENABLED"] or not _is_loopback_request():
        return jsonify({"ok": False, "output": "Local Studio is disabled for public requests."}), 403
    if not verify_csrf():
        return jsonify({"ok": False, "output": "Invalid CSRF token."}), 403
    data = request.get_json(silent=True) or {}
    language = str(data.get("language", "python")).lower()
    source = str(data.get("code", ""))
    stdin_text = str(data.get("stdin", ""))
    return jsonify(runner.execute(language, source, stdin_text))


@app.route("/api/terminal", methods=["POST"])
def api_studio_terminal():
    if not app.config["LOCAL_STUDIO_ENABLED"] or not _is_loopback_request():
        return jsonify({"ok": False, "output": "Local PowerShell terminal is disabled for public requests."}), 403
    if not verify_csrf():
        return jsonify({"ok": False, "output": "Invalid CSRF token."}), 403
    data = request.get_json(silent=True) or {}
    command = str(data.get("command", ""))
    return jsonify(runner.execute_terminal_command(command, BASE_DIR))


@app.errorhandler(404)
def not_found(_exc):
    return render_template("error.html", code=404, title="Page Not Found", message="The page or problem you requested could not be found."), 404


@app.errorhandler(403)
def forbidden(_exc):
    return render_template("error.html", code=403, title="Access Denied", message="Your request could not be authorized. Refresh the page and try again."), 403


if __name__ == "__main__":
    host = os.environ.get("PRACTICE_LAB_HOST", "127.0.0.1")
    port = int(os.environ.get("PORT") or os.environ.get("PRACTICE_LAB_PORT") or "5000")
    app.run(host=host, port=port, debug=False)
