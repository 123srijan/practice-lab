"""Regression and integration tests for Practice Lab."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

import problems_catalog as pc
import runner

try:
    import app as practice_app
    HAS_FLASK = True
except ModuleNotFoundError:
    practice_app = None
    HAS_FLASK = False


class CatalogAndRunnerTests(unittest.TestCase):
    def test_catalog_structure_and_uniqueness(self):
        problems = pc.load_all_problems()
        self.assertGreaterEqual(len(problems), 225)
        ids = [p["id"] for p in problems]
        self.assertEqual(len(ids), len(set(ids)), "Duplicate problem IDs found")
        summary = pc.catalog_summary(problems)
        for lang in pc.LANGUAGE_META:
            self.assertGreaterEqual(summary["by_language"][lang], 1, f"Missing problems for {lang}")
        for star in range(1, 6):
            self.assertGreaterEqual(summary["by_stars"][star], 1, f"Missing problems for {star}-star")

    def test_all_python_reference_solutions_pass_sample_and_hidden(self):
        py_problems = [p for p in pc.load_all_problems() if p["language"] == "python"]
        self.assertGreaterEqual(len(py_problems), 80)
        for prob in py_problems:
            res = runner.grade_python_problem(prob["solution"], prob, mode="submit")
            self.assertTrue(res["ok"], f"{prob['id']} failed: {res}")
            self.assertEqual(res["status"], "Accepted")
            self.assertEqual(res["passed_count"], res["total_count"])

    def test_all_sql_reference_solutions_pass(self):
        sql_problems = [p for p in pc.load_all_problems() if p["language"] == "sql"]
        self.assertGreaterEqual(len(sql_problems), 40)
        for prob in sql_problems:
            res = runner.grade_sql_problem(prob["solution"], prob)
            self.assertTrue(res["ok"], f"{prob['id']} failed: {res}")
            self.assertEqual(res["status"], "Accepted")

    def test_shared_readonly_sql_blocks_mutations_attach_and_multi_statements(self):
        blocked = [
            "DELETE FROM employees",
            "UPDATE employees SET salary = 0",
            "INSERT INTO employees VALUES (99, 'X', 'Sales', 3, 1, 2025, NULL)",
            "DROP TABLE employees",
            "ATTACH DATABASE ':memory:' AS extra",
            "PRAGMA table_info(employees)",
            "SELECT * FROM sqlite_master",
            "SELECT name FROM employees; DROP TABLE employees;",
        ]
        for query in blocked:
            res_direct = runner.run_readonly_sql(query)
            self.assertFalse(res_direct["ok"], f"run_readonly_sql allowed: {query}")
            res_studio = runner.execute("sql", query)
            self.assertFalse(res_studio["ok"], f"Studio execute('sql') allowed: {query}")

    def test_python_error_verdicts(self):
        prob = next(p for p in pc.load_all_problems() if p["id"] == "py-reverse-string")
        syn = runner.grade_python_problem("def reverse_string(text:\n    return text", prob)
        self.assertEqual(syn["status"], "Compilation Error")
        wa = runner.grade_python_problem("def reverse_string(text):\n    return text", prob)
        self.assertEqual(wa["status"], "Wrong Answer")
        re_res = runner.grade_python_problem("def reverse_string(text):\n    return 1 / 0", prob)
        self.assertEqual(re_res["status"], "Runtime Error")


@unittest.skipUnless(HAS_FLASK, "Flask not installed in this Python environment")
class FlaskPlatformTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_file = Path(self.tmp.name) / "test.db"
        practice_app.app.config["DB_PATH"] = str(self.db_file)
        practice_app.app.config["TESTING"] = True
        practice_app.app.config["LOCAL_STUDIO_ENABLED"] = True
        practice_app.init_db()
        self.client = practice_app.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def _get_csrf(self):
        self.client.get("/")
        with self.client.session_transaction() as sess:
            return sess["_csrf_token"]

    def _register_and_login(self, email="student@example.com", password="password123", name="Test Student"):
        csrf = self._get_csrf()
        resp = self.client.post(
            "/register",
            data={"csrf_token": csrf, "display_name": name, "email": email, "password": password},
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        return self._get_csrf()

    def test_home_problems_privacy_and_ga4_consent(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"G-3PDSP0NMM3", r.data)
        self.assertIn(b"analytics_storage", r.data)

        p = self.client.get("/problems?language=python&stars=1")
        self.assertEqual(p.status_code, 200)
        self.assertIn(b"Reverse a String", p.data)

        priv = self.client.get("/privacy")
        self.assertEqual(priv.status_code, 200)
        self.assertIn(b"G-3PDSP0NMM3", priv.data)

    def test_submit_deduplicates_solved_and_records_history_and_profile(self):
        csrf = self._register_and_login()
        solution = "def reverse_string(text):\n    return text[::-1]\n"

        # Submit twice; solved count must stay 1, total submissions 2
        r1 = self.client.post(
            "/api/problem/py-reverse-string/submit",
            json={"code": solution, "language": "python"},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(r1.status_code, 200)
        d1 = r1.get_json()
        self.assertTrue(d1["ok"])
        self.assertTrue(d1["newly_solved"])

        r2 = self.client.post(
            "/api/problem/py-reverse-string/submit",
            json={"code": solution, "language": "python"},
            headers={"X-CSRF-Token": csrf},
        )
        d2 = r2.get_json()
        self.assertTrue(d2["ok"])
        self.assertFalse(d2["newly_solved"])

        prof = self.client.get("/profile")
        self.assertEqual(prof.status_code, 200)
        self.assertIn(b"100.0%", prof.data)

        subs = self.client.get("/submissions")
        self.assertEqual(subs.status_code, 200)
        self.assertIn(b"Reverse a String", subs.data)

        detail = self.client.get(f"/submissions/{d1['submission_id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b"reverse_string", detail.data)

    def test_draft_persistence_and_bookmark(self):
        csrf = self._register_and_login(email="draft@example.com")
        r = self.client.post(
            "/api/problem/py-two-sum/draft",
            json={"code": "# saved draft\ndef two_sum(nums, target):\n    return []\n", "language": "python"},
            headers={"X-CSRF-Token": csrf},
        )
        self.assertEqual(r.status_code, 200)
        ws = self.client.get("/problem/py-two-sum")
        self.assertIn(b"# saved draft", ws.data)

        bm = self.client.post("/bookmark/py-two-sum", json={}, headers={"X-CSRF-Token": csrf})
        self.assertTrue(bm.get_json()["bookmarked"])

    def test_google_oauth_unconfigured_redirects_gracefully(self):
        os.environ.pop("GOOGLE_CLIENT_ID", None)
        os.environ.pop("GOOGLE_CLIENT_SECRET", None)
        r = self.client.get("/auth/google", follow_redirects=True)
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Continue with Google", r.data)

    def test_public_mode_disables_local_studio(self):
        practice_app.app.config["LOCAL_STUDIO_ENABLED"] = False
        r = self.client.get("/studio")
        self.assertEqual(r.status_code, 403)
        api = self.client.post("/api/terminal", json={"command": "echo hi"})
        self.assertEqual(api.status_code, 403)


if __name__ == "__main__":
    unittest.main()
