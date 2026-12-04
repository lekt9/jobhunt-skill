"""Fixture tests for the skill harness. They do not open a socket."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from jobhunt_skill.adapters import indeed_job_key, parse_indeed, parse_linkedin, parse_site  # noqa: E402
from jobhunt_skill.apply import prepare, screening_topic, submit_ready  # noqa: E402
from jobhunt_skill.cli import main  # noqa: E402
from jobhunt_skill.engine import (  # noqa: E402
    SEARCH_SITES,
    Boards,
    plan_details,
    plan_learn,
    plan_search,
    run_apply,
    run_match,
)
from jobhunt_skill.fixture import FixtureEndpoint, FixtureStore  # noqa: E402
from jobhunt_skill.mcp import UnbrowseClient, UnbrowseError  # noqa: E402
from jobhunt_skill.models import Call, Job, Match, PageHit  # noqa: E402
from jobhunt_skill.profile import load_profile  # noqa: E402
from jobhunt_skill.salary import parse_salary_floor, salary_top_monthly  # noqa: E402
from jobhunt_skill.score import score_job  # noqa: E402
from jobhunt_skill.tracker import connect  # noqa: E402

FIXTURE = ROOT / "fixtures" / "sg-example-2026-12-04"
FAKE = Path(__file__).resolve().parent / "fake_mcp.py"


class SalaryTests(unittest.TestCase):
    def test_monthly_and_yearly_examples_from_jobhunt(self):
        self.assertEqual(salary_top_monthly("$5,500 – $8,000 per month"), 8000)
        self.assertEqual(salary_top_monthly("$84,000 – $120,000 per year"), 10000)
        self.assertEqual(salary_top_monthly("USD 8,000 per month"), 0)
        self.assertEqual(parse_salary_floor("SGD 8,500 per month"), 8500)
        self.assertEqual(parse_salary_floor("180k a year"), 15000)


class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.profile = load_profile(FIXTURE / "profile.md", scope_path=FIXTURE / "scope.md")

    def test_floor_and_avoid_and_a_real_match(self):
        self.assertGreaterEqual(self.profile.salary_floor, 8500)
        self.assertNotIn("design", [skill.casefold() for skill in self.profile.skills])
        low = Job(source="indeed", title="Python Engineer", company="A", location="Singapore", salary="$6,000 - $7,000 a month", text="Python")
        skipped = score_job(low, self.profile, query="python backend")
        self.assertEqual(skipped.decision, "skip")
        self.assertEqual(skipped.score, 0)
        intern = Job(source="lever", title="Python Internship", company="A", location="Singapore", text="Python", apply_via="lever")
        self.assertEqual(score_job(intern, self.profile, query="python").decision, "skip")
        good = Job(
            source="greenhouse",
            title="Backend Engineer",
            company="A",
            location="Singapore",
            salary="SGD 9,000 - 12,000 per month",
            text="Python FastAPI AWS PostgreSQL",
            apply_via="greenhouse",
        )
        matched = score_job(good, self.profile, query="python backend")
        self.assertEqual(matched.decision, "apply")
        self.assertGreaterEqual(matched.score, 6)


class AdapterTests(unittest.TestCase):
    def test_linkedin_guest_card_and_indeed_decoy(self):
        html = (FIXTURE / "responses.json").read_text(encoding="utf-8")
        payload = json.loads(html)
        linkedin = payload["pages"][
            "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=python+backend&location=Singapore&start=0"
        ]["data"]
        jobs = parse_linkedin(linkedin)
        self.assertEqual(jobs[0].job_id, "4012345678")
        self.assertEqual(jobs[0].company, "Harbourline Payments")
        self.assertEqual(jobs[0].apply_via, "human")
        self.assertEqual(indeed_job_key("a1b2c3d4e5f67890"), "")
        self.assertEqual(indeed_job_key("c0ffee00c0ffee01"), "c0ffee00c0ffee01")
        indeed = parse_indeed(payload["pages"]["https://sg.indeed.com/jobs?q=python+backend&l=Singapore&sort=date"]["data"])
        self.assertEqual([job.job_id for job in indeed], ["c0ffee00c0ffee01"])

    def test_boards_keep_questions(self):
        raw = json.loads((FIXTURE / "responses.json").read_text(encoding="utf-8"))
        detail = raw["pages"]["https://boards-api.greenhouse.io/v1/boards/example-sg/jobs/401"]["data"]
        jobs = parse_site("greenhouse", detail, board="example-sg")
        self.assertEqual(jobs[0].apply_url, "https://boards-api.greenhouse.io/v1/boards/example-sg/jobs/401")
        self.assertTrue(any(q["label"] == "Work authorisation" for q in jobs[0].questions))


class PlanTests(unittest.TestCase):
    def test_learn_is_sequential_and_search_fans_out(self):
        boards = Boards()
        learn = plan_learn(list(SEARCH_SITES), boards)
        self.assertEqual(len(learn), len(SEARCH_SITES))
        for call in learn:
            self.assertIsNone(call.pages)
            self.assertEqual(call.fields, ["*"])
            self.assertEqual(call.wait_ms, 120_000)
            self.assertNotIn("pages", call.arguments())
        cold = plan_search("python backend", set(), list(SEARCH_SITES), boards)
        self.assertTrue(all(call.pages is None for call in cold))
        warm = plan_search("python backend", set(SEARCH_SITES), list(SEARCH_SITES), boards)
        self.assertEqual(len(warm), 1)
        self.assertEqual(len(warm[0].pages), len(SEARCH_SITES))
        self.assertEqual(warm[0].fields, ["*"])
        self.assertEqual(warm[0].wait_ms, 45_000)
        goals = [page["goal"] for page in warm[0].pages]
        self.assertEqual(len(set(goals)), len(SEARCH_SITES))

    def test_detail_routes_stay_sequential_until_learned(self):
        job = Job(source="greenhouse", title="Backend", company="A", detail_url="https://boards-api.greenhouse.io/v1/boards/example-sg/jobs/1", job_id="1")
        cold = plan_details([job], set())
        self.assertIsNone(cold[0].pages)
        warm = plan_details([job], {"greenhouse:detail"})
        self.assertEqual(len(warm), 1)
        self.assertEqual(warm[0].pages[0]["url"], job.detail_url)


class DemoTests(unittest.TestCase):
    def test_demo_json_reports_the_batch_and_stays_unsent(self):
        from io import StringIO
        from unittest import mock

        buf = StringIO()
        with mock.patch("sys.stdout", buf):
            code = main(["demo", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["slowest_ms"], 1200)
        self.assertTrue(payload["applications"])
        self.assertTrue(all(item["submitted"] is False for item in payload["applications"]))

    def test_demo_text_names_the_slowest_page_and_does_not_send(self):
        from io import StringIO
        from unittest import mock

        buf = StringIO()
        with mock.patch("sys.stdout", buf):
            code = main(["demo"])
        self.assertEqual(code, 0)
        text = buf.getvalue()
        self.assertIn("1,200 ms", text)
        self.assertIn("Dry run. Nothing was sent.", text)
        self.assertIn("submit the Greenhouse application", text)
        self.assertIn("Singpass", text)
        self.assertIn("Current salary", text)
        self.assertNotIn("Status: applied", text)
        store = FixtureStore(FIXTURE)
        profile = load_profile(FIXTURE / "profile.md", scope_path=FIXTURE / "scope.md")
        run = run_apply(
            FixtureEndpoint(store),
            store.query(),
            profile,
            set(SEARCH_SITES) | {f"{site}:detail" for site in SEARCH_SITES},
            list(SEARCH_SITES),
            Boards(),
            submit=False,
        )
        self.assertTrue(any(call.pages and len(call.pages) == 7 for call in run.calls))
        self.assertFalse(any(call.kind == "submit" for call in run.calls))
        greenhouse = next(item for item in run.applications if item.job.apply_via == "greenhouse")
        self.assertEqual(greenhouse.status, "dry_run")
        self.assertEqual(greenhouse.call.arguments()["fields"], ["*"])
        self.assertNotIn("password", json.dumps(greenhouse.call.arguments()).lower())


class ApplySafetyTests(unittest.TestCase):
    def setUp(self):
        self.profile = load_profile(FIXTURE / "profile.md", scope_path=FIXTURE / "scope.md")

    def test_submit_flag_without_a_terminal_sends_nothing(self):
        from unittest import mock

        with mock.patch("sys.stdin") as stdin:
            stdin.isatty.return_value = False
            code = main(["apply", "--fixture", str(FIXTURE), "--submit"])
        self.assertEqual(code, 2)

    def test_each_job_is_confirmed_on_its_own(self):
        def job(title, via):
            return Job(
                source=via,
                title=title,
                company="Example",
                location="Singapore",
                url=f"https://example.test/{title}",
                apply_url=f"https://boards-api.greenhouse.io/v1/boards/example-sg/jobs/{title}",
                apply_via=via,
                job_id=title,
                board="example-sg",
                text="Python FastAPI AWS",
                salary="SGD 10,000 per month",
                questions=[{"label": "Work authorisation", "required": True}],
            )

        matches = [
            score_job(job("one", "greenhouse"), self.profile, query="python"),
            score_job(job("two", "greenhouse"), self.profile, query="python"),
        ]
        prepared = [prepare(match, self.profile) for match in matches]
        self.assertTrue(all(item.call is not None for item in prepared))
        answers = iter([True, False])
        chosen = submit_ready(prepared, lambda *_: next(answers))
        self.assertEqual(len(chosen), 1)
        self.assertEqual(prepared[1].status, "declined")

    def test_confirmation_text_is_required_and_human_routes_have_no_call(self):
        store = FixtureStore(FIXTURE)
        profile = self.profile
        calls = []

        class Scripted:
            def execute(self, call: Call):
                if call.kind == "submit":
                    calls.append(call)
                    return [
                        PageHit(
                            site=call.site,
                            url=call.url,
                            how="called",
                            ms=50,
                            data={"message": "Application submitted"},
                            phase="submit",
                        )
                    ]
                return FixtureEndpoint(store).execute(call)

        run = run_apply(
            Scripted(),
            store.query(),
            profile,
            set(SEARCH_SITES) | {f"{site}:detail" for site in SEARCH_SITES},
            list(SEARCH_SITES),
            Boards(),
            submit=True,
            confirmer=lambda *_: True,
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].goal, "submit the Greenhouse application for this job")
        sent = [item for item in run.applications if item.submitted]
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0].status, "applied")
        human = [item for item in run.applications if item.job.apply_via == "human"]
        self.assertTrue(human)
        self.assertTrue(all(item.call is None and not item.submitted for item in human))
        blocked = next(item for item in run.applications if "Current salary" in item.reason)
        self.assertEqual(blocked.status, "needs_you")
        self.assertIsNone(blocked.call)

    def test_screening_topic_matches_jobhunt_labels(self):
        self.assertEqual(screening_topic("Work authorisation"), "work_auth")
        self.assertEqual(screening_topic("Current salary"), "current_salary")
        self.assertEqual(screening_topic("Notice period"), "notice_period")


class TrackerTests(unittest.TestCase):
    def test_dry_run_does_not_mark_applied(self):
        store = FixtureStore(FIXTURE)
        profile = load_profile(FIXTURE / "profile.md", scope_path=FIXTURE / "scope.md")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tracker.db"
            run_match(
                FixtureEndpoint(store),
                store.query(),
                profile,
                set(SEARCH_SITES) | {f"{site}:detail" for site in SEARCH_SITES},
                list(SEARCH_SITES),
                Boards(),
                tracker=path,
            )
            run_apply(
                FixtureEndpoint(store),
                store.query(),
                profile,
                set(SEARCH_SITES) | {f"{site}:detail" for site in SEARCH_SITES},
                list(SEARCH_SITES),
                Boards(),
                tracker=path,
                submit=False,
            )
            with connect(path) as con:
                states = {row["role"]: row["state"] for row in con.execute("SELECT role, state FROM jobs")}
        self.assertEqual(states["Python Internship"], "Skipped")
        self.assertEqual(states["Python Engineer"], "Skipped")
        self.assertEqual(states["Senior Backend Engineer"], "Ready")
        self.assertNotIn("Applied", states.values())


class McpTests(unittest.TestCase):
    def test_stdio_client_sends_fields_and_follows_ask(self):
        command = [sys.executable, str(FAKE)]
        with UnbrowseClient(command, request_timeout=5) as client:
            first = client.do(goal="search Indeed Singapore jobs", url="https://sg.indeed.com/jobs?q=python", fields=["*"], wait_ms=45000)
            echo = first["result"]["data"]["echo"]
            self.assertEqual(echo["fields"], ["*"])
            self.assertNotIn("pages", echo)
            followed = client.do(goal="follow", url="https://example.test/", fields=["*"])
            self.assertEqual(followed["result"]["data"]["echo"]["ask"], "ask-token")
            self.assertEqual(followed["result"]["data"]["echo"]["fields"], ["*"])
            with self.assertRaises(UnbrowseError):
                client.do(goal="too many", pages=[{"url": f"https://example.test/{i}"} for i in range(101)])

    def test_missing_binary(self):
        with self.assertRaises(UnbrowseError):
            UnbrowseClient(["unb-not-installed-93ff"]).start()


class CliPlanTests(unittest.TestCase):
    def test_dry_run_learn_and_search(self):
        from io import StringIO
        from unittest import mock

        buf = StringIO()
        with mock.patch("sys.stdout", buf):
            self.assertEqual(main(["learn", "--dry-run"]), 0)
        learn = json.loads(buf.getvalue())
        self.assertTrue(all("pages" not in item["arguments"] for item in learn))
        self.assertEqual(len(learn), len(SEARCH_SITES))
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "learned.json"
            state.write_text(json.dumps({"sites": list(SEARCH_SITES)}), encoding="utf-8")
            buf = StringIO()
            with mock.patch("sys.stdout", buf):
                self.assertEqual(main(["search", "python backend", "--dry-run", "--state", str(state)]), 0)
        plan = json.loads(buf.getvalue())
        self.assertEqual(len(plan), 1)
        self.assertEqual(len(plan[0]["arguments"]["pages"]), len(SEARCH_SITES))
        self.assertEqual(plan[0]["arguments"]["fields"], ["*"])


if __name__ == "__main__":
    unittest.main()
