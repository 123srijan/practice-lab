"""Focused regression tests for Practice Lab safety, correctness, and learner workflows."""
from __future__ import annotations

import os
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

import app as practice_app
import runner


def _extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    if match:
        return match.group(1)
    match = re.search(r'id="csrf-data"[^>]*>"([^"]+)"', html)
    if match:
        return match.group(1)
    raise AssertionError("CSRF token not found in HTML response")


class SqlValidationTests(unittest.TestCase):
    def test_valid_select_queries_pass_validation_and_execute(self):
        valid_queries = [
            "SELECT name, salary FROM employees ORDER BY salary DESC",
            "SELECT name FROM employees WHERE department = 'Sales' ORDER BY name;",
            "-- leading comment\nSELECT COUNT(*) FROM employees;",
            "/* block comment */ SELECT name FROM employees WHERE name = 'a;b';",
            "WITH top_eng AS (SELECT name, salary FROM employees WHERE department = 'Engineering') SELECT name FROM top_eng ORDER BY salary DESC;",
        ]
        for query in valid_queries:
            with self.subTest(query=query):
                ok, err = runner.validate_readonly_sql(query)
                self.assertTrue(ok, f"Expected valid query, got error: {err}")
                res = runner.execute("sql", query)
                self.assertTrue(res["ok"], f"Studio SQL execution failed: {res}")

    def test_unsafe_and_multi_statement_sql_rejected_everywhere(self):
        unsafe_queries = [
            "",
            "   -- only a comment",
            "ATTACH DATABASE 'pwn.db' AS pwn",
            "/* sneaky */ ATTACH DATABASE 'pwn.db' AS pwn",
            "-- SELECT 1\nDELETE FROM employees",
            "INSERT INTO employees (name, department, salary) VALUES ('X', 'Sales', 1)",
            "UPDATE employees SET salary = 0",
            "DELETE FROM employees",
            "DROP TABLE employees",
            "ALTER TABLE employees ADD COLUMN hack TEXT",
            "CREATE TABLE hack (x INT)",
            "PRAGMA table_info(employees)",
            "VACUUM",
            "SELECT 1; SELECT 2",
            "SELECT name FROM employees; DROP TABLE employees;",
            "SELECT 'unterminated",
            "/* unclosed comment SELECT 1",
            "WITH cte AS (SELECT 1) DELETE FROM employees",
        ]
        problem = practice_app.SQL_PROBLEMS[0]
        for query in unsafe_queries:
            with self.subTest(query=query):
                ok, _ = runner.validate_readonly_sql(query)
                self.assertFalse(ok, f"Expected query to be rejected: {query!r}")

                studio_res = runner.execute("sql", query)
                self.assertFalse(studio_res["ok"], f"Studio should reject: {query!r}")
                self.assertNotIn("C:\\", studio_res["output"])

                ex_res = practice_app.run_sql_submission(query, problem)
                self.assertFalse(ex_res["ok"], f"Exercise should reject: {query!r}")

    def test_sql_cannot_read_users_table(self):
        query = "SELECT username, email, password_hash FROM users"
        studio_res = runner.execute("sql", query)
        self.assertFalse(studio_res["ok"])
        ex_res = practice_app.run_sql_submission(query, practice_app.SQL_PROBLEMS[0])
        self.assertFalse(ex_res["ok"])


class CurriculumContentTests(unittest.TestCase):
    def test_all_dsa_reference_solutions_pass(self):
        for problem in practice_app.DSA_PROBLEMS:
            with self.subTest(problem=problem["id"]):
                res = practice_app.run_python_submission(problem["solution"], problem)
                self.assertTrue(res["ok"], f"{problem['id']} reference solution failed: {res}")
                self.assertEqual(len(res["test_results"]), len(problem["tests"]))

    def test_all_sql_reference_solutions_pass(self):
        for problem in practice_app.SQL_PROBLEMS:
            with self.subTest(problem=problem["id"]):
                res = practice_app.run_sql_submission(problem["solution"], problem)
                self.assertTrue(res["ok"], f"{problem['id']} reference solution failed: {res}")

    def test_python_dsa_handles_failures_syntax_and_timeout(self):
        problem = practice_app.DSA_PROBLEMS[0]
        wrong = practice_app.run_python_submission("def two_sum(nums, target):\n    return [0, 0]\n", problem)
        self.assertFalse(wrong["ok"])
        self.assertEqual(wrong["phase"], "test_failure")
        self.assertTrue(any(not r["passed"] for r in wrong["test_results"]))

        syntax = practice_app.run_python_submission("def two_sum(:\n    pass\n", problem)
        self.assertFalse(syntax["ok"])
        self.assertEqual(syntax["phase"], "syntax")

        old_timeout = runner.DSA_TIMEOUT_SECONDS
        runner.DSA_TIMEOUT_SECONDS = 1
        try:
            loop = practice_app.run_python_submission("def two_sum(nums, target):\n    while True:\n        pass\n", problem)
            self.assertFalse(loop["ok"])
            self.assertEqual(loop["phase"], "timeout")
        finally:
            runner.DSA_TIMEOUT_SECONDS = old_timeout


class AppIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.orig_db = practice_app.DB_PATH
        practice_app.DB_PATH = Path(self.tmpdir.name) / "test_practice.db"
        practice_app.app.config["TESTING"] = True
        practice_app.init_db()
        self.client = practice_app.app.test_client()

    def tearDown(self):
        practice_app.DB_PATH = self.orig_db
        self.tmpdir.cleanup()

    def _register(self, client, username="alice", email="alice@example.com", password="password123"):
        resp = client.get("/register")
        csrf = _extract_csrf(resp.get_data(as_text=True))
        return client.post(
            "/register",
            data={"csrf_token": csrf, "username": username, "email": email, "password": password},
            follow_redirects=True,
        )

    def test_auth_csrf_and_safe_next_redirect(self):
        api_unauth = self.client.post("/api/run", json={"language": "python", "source": "print(1)"})
        self.assertEqual(api_unauth.status_code, 401)
        self.assertEqual(api_unauth.get_json()["phase"], "auth")

        bad_reg = self.client.post("/register", data={"username": "bob", "email": "bob@example.com", "password": "password123"})
        self.assertEqual(bad_reg.status_code, 400)

        reg = self._register(self.client)
        self.assertEqual(reg.status_code, 200)
        self.assertIn("alice", reg.get_data(as_text=True))

        csrf = _extract_csrf(reg.get_data(as_text=True))
        self.client.post("/logout", data={"csrf_token": csrf}, follow_redirects=True)

        login_page = self.client.get("/login?next=//evil.example.com")
        csrf = _extract_csrf(login_page.get_data(as_text=True))
        resp = self.client.post(
            "/login",
            data={"csrf_token": csrf, "login_id": "alice", "password": "password123", "next": "//evil.example.com"},
            follow_redirects=False,
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.headers["Location"], "/")

        fp_page = self.client.get("/forgot-password")
        csrf = _extract_csrf(fp_page.get_data(as_text=True))
        fp_resp = self.client.post("/forgot-password", data={"csrf_token": csrf, "email": "nobody@example.com"}, follow_redirects=True)
        self.assertIn("If that email belongs to an account", fp_resp.get_data(as_text=True))

    def test_credits_cannot_be_farmed_and_progress_is_account_scoped(self):
        self._register(self.client, "alice", "alice@example.com", "password123")
        ex_page = self.client.get("/dsa/reverse-string")
        csrf = _extract_csrf(ex_page.get_data(as_text=True))
        solution = "def reverse_string(text):\n    return text[::-1]\n"

        first = self.client.post("/dsa/reverse-string", data={"csrf_token": csrf, "code": solution, "action": "run"})
        self.assertIn("+10 credits", first.get_data(as_text=True))

        second = self.client.post("/dsa/reverse-string", data={"csrf_token": csrf, "code": solution, "action": "run"})
        self.assertNotIn("+10 credits", second.get_data(as_text=True))
        self.assertIn("Already solved", second.get_data(as_text=True))

        no_csrf = self.client.post("/api/run", json={"language": "python", "source": "print('hi')"})
        self.assertEqual(no_csrf.status_code, 403)

        studio_page = self.client.get("/studio")
        studio_csrf = _extract_csrf(studio_page.get_data(as_text=True))
        run1 = self.client.post(
            "/api/run",
            json={"language": "python", "source": "print('hi')"},
            headers={"X-CSRF-Token": studio_csrf},
        )
        self.assertEqual(run1.status_code, 200)
        self.assertEqual(run1.get_json()["credits_awarded"], 2)

        run2 = self.client.post(
            "/api/run",
            json={"language": "python", "source": "print('hi again')"},
            headers={"X-CSRF-Token": studio_csrf},
        )
        self.assertEqual(run2.status_code, 200)
        self.assertEqual(run2.get_json()["credits_awarded"], 0)

        sql_attack = self.client.post(
            "/api/run",
            json={"language": "sql", "source": "ATTACH DATABASE 'x.db' AS x"},
            headers={"X-CSRF-Token": studio_csrf},
        )
        self.assertEqual(sql_attack.status_code, 200)
        self.assertFalse(sql_attack.get_json()["ok"])

        remote_run = self.client.post(
            "/api/run",
            json={"language": "python", "source": "print(1)"},
            headers={"X-CSRF-Token": studio_csrf},
            environ_base={"REMOTE_ADDR": "192.168.1.50"},
        )
        self.assertEqual(remote_run.status_code, 403)

        client2 = practice_app.app.test_client()
        reg2 = self._register(client2, "bob", "bob@example.com", "password123")
        html2 = reg2.get_data(as_text=True)
        self.assertIn("0/12", html2)
        self.assertIn('id="credit-score">0<', html2)

    def test_bookmark_filters_and_saved_code_reset(self):
        self._register(self.client, "carol", "carol@example.com", "password123")
        ex_page = self.client.get("/sql/sales-team")
        csrf = _extract_csrf(ex_page.get_data(as_text=True))

        bm = self.client.post("/bookmark/sql/sales-team", data={"csrf_token": csrf}, follow_redirects=True)
        self.assertEqual(bm.status_code, 200)
        self.assertIn("Bookmarked", bm.get_data(as_text=True))

        filtered = self.client.get("/?status=bookmarked")
        html = filtered.get_data(as_text=True)
        self.assertIn("<h3>Sales Team</h3>", html)
        self.assertNotIn("<h3>Two Sum</h3>", html)

        draft = "SELECT name FROM employees WHERE department = 'Engineering'"
        self.client.post("/sql/sales-team", data={"csrf_token": csrf, "code": draft, "action": "run"})
        revisit = self.client.get("/sql/sales-team").get_data(as_text=True)
        self.assertIn("WHERE department = &#39;Engineering&#39;", revisit)

        reset = self.client.post("/sql/sales-team", data={"csrf_token": csrf, "action": "reset"}, follow_redirects=True)
        self.assertIn("-- Filter to Sales and sort by name", reset.get_data(as_text=True))

        not_found = self.client.get("/dsa/does-not-exist")
        self.assertEqual(not_found.status_code, 404)
        self.assertIn("Page not found", not_found.get_data(as_text=True))

    def test_public_demo_disables_python_and_terminal_execution(self):
        self._register(self.client, "demo", "demo@example.com", "password123")
        old_public_demo = practice_app.app.config.get("PUBLIC_DEMO", False)
        practice_app.app.config["PUBLIC_DEMO"] = True
        try:
            studio_page = self.client.get("/studio")
            csrf = _extract_csrf(studio_page.get_data(as_text=True))
            python_run = self.client.post(
                "/api/run", json={"language": "python", "source": "print('no')"},
                headers={"X-CSRF-Token": csrf},
            )
            self.assertEqual(python_run.status_code, 403)
            self.assertFalse(python_run.get_json()["ok"])

            terminal_run = self.client.post(
                "/api/terminal", json={"command": "whoami"},
                headers={"X-CSRF-Token": csrf},
            )
            self.assertEqual(terminal_run.status_code, 403)

            sql_run = self.client.post(
                "/api/run", json={"language": "sql", "source": "SELECT name FROM employees LIMIT 1"},
                headers={"X-CSRF-Token": csrf},
            )
            self.assertEqual(sql_run.status_code, 200)
            self.assertTrue(sql_run.get_json()["ok"])

            dsa_page = self.client.get("/dsa/two-sum")
            csrf = _extract_csrf(dsa_page.get_data(as_text=True))
            dsa_run = self.client.post(
                "/dsa/two-sum", data={"csrf_token": csrf, "action": "run", "code": "raise SystemExit"},
                follow_redirects=True,
            )
            self.assertIn("Python execution is disabled", dsa_run.get_data(as_text=True))
        finally:
            practice_app.app.config["PUBLIC_DEMO"] = old_public_demo


if __name__ == "__main__":
    unittest.main()
