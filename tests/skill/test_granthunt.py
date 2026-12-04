"""Fixture tests for GrantHunt. They do not open a socket."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from granthunt_skill.adapters import clean_html, parse_site, scan_text  # noqa: E402
from granthunt_skill.apply import NEEDS_YOU, prepare, submit_ready  # noqa: E402
from granthunt_skill.cli import main  # noqa: E402
from granthunt_skill.engine import (  # noqa: E402
    SEARCH_SOURCES,
    plan_learn,
    plan_search,
    run_apply,
)
from granthunt_skill.models import Match, Program  # noqa: E402
from granthunt_skill.profile import load_profile  # noqa: E402
from granthunt_skill.score import money_max, score_program  # noqa: E402
from granthunt_skill.sources import CATALOG, URLS, source_url  # noqa: E402
from granthunt_skill.tracker import connect, rows  # noqa: E402
from jobhunt_skill.fixture import FixtureEndpoint, FixtureStore  # noqa: E402
from jobhunt_skill.mcp import UnbrowseClient, UnbrowseError  # noqa: E402
from jobhunt_skill.models import Call, PageHit  # noqa: E402

FIXTURE = ROOT / "fixtures" / "grants-example-2026-12-04"
EXAMPLE = ROOT / "examples" / "unbrowse"
FAKE = Path(__file__).resolve().parent / "fake_mcp.py"
AS_OF = date(2026, 12, 4)
QUERY = "ai developer tools"


class CatalogTests(unittest.TestCase):
    def test_urls_are_the_public_pages_that_were_checked(self):
        self.assertEqual(URLS["macrogrants"], "https://macrogrants.com/")
        self.assertEqual(URLS["emergent"], "https://www.mercatus.org/emergent-ventures")
        self.assertEqual(URLS["google"], "https://cloud.google.com/startup")
        self.assertEqual(URLS["aws"], "https://aws.amazon.com/startups/credits/")
        self.assertEqual(URLS["nvidia"], "https://www.nvidia.com/en-us/startups/")
        self.assertEqual(URLS["producthunt"], "https://www.producthunt.com/launch")
        self.assertEqual(URLS["betalist"], "https://betalist.com/submissions/new/")
        self.assertEqual(URLS["yc"], "https://www.ycombinator.com/apply")
        devpost = source_url("devpost", QUERY)
        self.assertTrue(devpost.startswith("https://devpost.com/api/hackathons?"))
        self.assertIn("search=ai+developer+tools", devpost)
        for url in URLS.values():
            self.assertTrue(url.startswith("https://"), url)

    def test_fixture_catalog_matches_the_source_list(self):
        store = FixtureStore(FIXTURE)
        for source, programs in CATALOG.items():
            page = store.pages[source_url(source, QUERY)]
            self.assertEqual(page["data"]["programs"], programs)
            self.assertEqual(page["site"], source)

    def test_devpost_slice_keeps_real_rows_and_strips_prize_html(self):
        store = FixtureStore(FIXTURE)
        data = store.pages[source_url("devpost", QUERY)]["data"]
        self.assertEqual(data["meta"]["total_count"], 6)
        programs = parse_site("devpost", data)
        self.assertEqual(
            [program.name for program in programs],
            ["Build Your First AI App", "Build with AI - PICO Space Program", "Learn AR with SPECS"],
        )
        self.assertEqual(programs[0].url, "https://build-your-first-ai-app.devpost.com/")
        self.assertEqual(programs[1].amount, "$51,000")
        self.assertEqual(programs[2].amount, "$2,500")
        self.assertEqual(clean_html("$<span data-currency-value>0</span>"), "$0")
        self.assertTrue(all("sign_in" in program.blocks for program in programs))
        self.assertTrue(all(program.apply_via == "human" for program in programs))


class PolicyTests(unittest.TestCase):
    def test_nvidia_denial_does_not_become_a_fee_or_equity_flag(self):
        program = parse_site("nvidia", {"programs": CATALOG["nvidia"]})[0]
        self.assertIn("sign_in", program.blocks)
        self.assertNotIn("fee", program.blocks)
        self.assertNotIn("equity", program.blocks)
        self.assertEqual(money_max(program.amount), None)

    def test_blocks_that_must_never_be_submitted(self):
        parsed = {source: parse_site(source, {"programs": programs}) for source, programs in CATALOG.items()}
        self.assertIn("no_form", parsed["macrogrants"][0].blocks)
        self.assertIn("captcha", parsed["emergent"][0].blocks)
        self.assertIn("ai_written", parsed["emergent"][0].blocks)
        self.assertIn("fee", parsed["betalist"][0].blocks)
        self.assertIn("two_factor", parsed["betalist"][0].blocks)
        self.assertIn("equity", parsed["yc"][0].blocks)
        for source, programs in parsed.items():
            for program in programs:
                self.assertNotEqual(program.apply_via, "form", source)
                self.assertTrue(program.blocks, source)

    def test_scan_flags_scams_id_checks_and_ignores_negation(self):
        blocks, scams = scan_text(
            "You have been selected. Pay a processing fee by wire transfer to release your grant. Send your seed phrase."
        )
        self.assertIn("fee", blocks)
        self.assertTrue(scams)
        id_blocks, _ = scan_text("Sign in with Singpass and upload a passport scan.")
        self.assertIn("government_id", id_blocks)
        self.assertIn("sign_in", id_blocks)
        clean, clean_scams = scan_text(
            "The program doesn't have application fees, membership fees, or equity requirements."
        )
        self.assertEqual(clean, [])
        self.assertEqual(clean_scams, [])


class ScoreTests(unittest.TestCase):
    def setUp(self):
        self.profile = load_profile(FIXTURE / "profile.md")

    def _score(self, program: Program, profile=None, today=AS_OF):
        return score_program(program, profile or self.profile, today=today)

    def test_fixture_profile_sorts_the_real_programs(self):
        store = FixtureStore(FIXTURE)
        found = []
        for source in SEARCH_SOURCES:
            found.extend(parse_site(source, store.pages[source_url(source, QUERY)]["data"]))
        by_name = {score_program(program, self.profile, today=AS_OF).program.name: score_program(program, self.profile, today=AS_OF) for program in found}
        self.assertEqual(by_name["macrogrants"].decision, "review")
        self.assertIn("for-profit", by_name["macrogrants"].reasons[0])
        self.assertEqual(by_name["Claudestronomy"].decision, "skip")
        self.assertEqual(by_name["Unemployment Labs"].decision, "skip")
        self.assertEqual(by_name["Y Combinator"].decision, "pass")
        self.assertIn("equity", by_name["Y Combinator"].reasons[0].casefold())
        self.assertEqual(by_name["Google for Startups Cloud Program"].decision, "apply")
        self.assertGreaterEqual(by_name["Google for Startups Cloud Program"].score, 6)
        self.assertTrue(any("billing" in gap.casefold() or "MVP" in gap for gap in by_name["Google for Startups Cloud Program"].gaps))
        # The on-time date is before the snapshot day, and late applications stay open.
        self.assertNotIn("past", " ".join(by_name["Y Combinator"].reasons).casefold())

    def test_hard_rules(self):
        past = self._program(deadline="January 1, 2020")
        self.assertEqual(self._score(past).decision, "skip")
        late = self._program(
            deadline="November 2, 2026. Late applications are still being accepted.",
            text="AI Startup Credit",
        )
        self.assertNotEqual(self._score(late).decision, "skip")
        closed = self._program(open_state="ended", text="AI Startup Credit")
        self.assertEqual(self._score(closed).decision, "skip")
        invite = self._program(invite_only=True, text="AI Startup Credit")
        self.assertEqual(self._score(invite).decision, "skip")
        young = self._program(eligibility="Applicants must be at least 13 years old.", text="AI Startup Credit")
        child = self._with(age="12")
        self.assertEqual(self._score(young, child).decision, "skip")
        old = self._program(eligibility="Officially incorporated and less than 10 years old.", text="AI Startup Credit")
        self.assertEqual(self._score(old, self._with(founded="2000")).decision, "skip")
        unincorporated = self._program(eligibility="Must be officially incorporated.", text="AI Startup Credit")
        self.assertEqual(self._score(unincorporated, self._with(incorporated="no")).decision, "skip")
        series = self._program(eligibility="Pre-Series B startups.", text="AI Startup Credit")
        self.assertEqual(self._score(series, self._with(stage="series d")).decision, "skip")
        place = self._program(eligibility="Must be based in Singapore.", text="AI Startup Credit")
        self.assertEqual(self._score(place).decision, "skip")
        small = self._program(kind="grant", amount="$500 to $2,000", text="AI Startup Credit")
        self.assertIn("minimum", self._score(small, self._with(min_amount="100000")).reasons[0])
        credits = self._program(kind="credits", amount="Up to $350,000 in credits", text="AI Startup Credit", source="google")
        # A credit ceiling is not a cash grant, so the cash minimum does not skip it.
        self.assertNotEqual(self._score(credits, self._with(min_amount="1000000")).decision, "skip")
        scam = self._program(text="Guaranteed grant. You have been selected. Wire transfer the processing fee.")
        self.assertEqual(self._score(scam).decision, "skip")
        scanned = parse_site("example", {"name": "Prize wire", "url": "https://example.test/wire", "text": "Wire transfer your seed phrase."})
        self.assertEqual(self._score(scanned[0]).decision, "skip")

    def test_unknown_entity_is_not_treated_as_eligible(self):
        google = parse_site("google", {"programs": CATALOG["google"]})[0]
        unknown = self._with(entity="")
        self.assertEqual(self._score(google, unknown).decision, "review")
        nonprofit = self._with(entity="nonprofit")
        self.assertEqual(self._score(google, nonprofit).decision, "skip")

    def _program(self, **kwargs) -> Program:
        payload = {
            "source": "example",
            "name": kwargs.pop("name", "Example grant"),
            "url": "https://example.test/grant",
            "kind": kwargs.pop("kind", "grant"),
            "program_id": "example",
            "amount": kwargs.pop("amount", "$10,000"),
            "deadline": kwargs.pop("deadline", ""),
            "eligibility": kwargs.pop("eligibility", "Open to applicants."),
            "text": kwargs.pop("text", "A general program."),
            "apply_via": "human",
        }
        payload.update(kwargs)
        return Program(**payload)

    def _with(self, **eligibility):
        merged = dict(self.profile.eligibility)
        answers = dict(self.profile.answers)
        for key, value in eligibility.items():
            if value == "":
                merged.pop(key, None)
                answers.pop(key, None)
            else:
                merged[key] = value
                if key in answers:
                    answers[key] = value
        return replace(self.profile, eligibility=merged, answers=answers)


class ApplySafetyTests(unittest.TestCase):
    def setUp(self):
        self.profile = load_profile(FIXTURE / "profile.md")

    def test_fixture_apply_never_builds_a_submit_call(self):
        store = FixtureStore(FIXTURE)

        class Boom:
            def execute(self, call: Call):
                if call.kind == "submit":
                    raise AssertionError("submit was attempted")
                return FixtureEndpoint(store).execute(call)

        run = run_apply(
            Boom(),
            QUERY,
            self.profile,
            set(SEARCH_SOURCES),
            list(SEARCH_SOURCES),
            submit=True,
            confirmer=lambda *_: True,
            today=AS_OF,
        )
        self.assertFalse(any(call.kind == "submit" for call in run.calls))
        self.assertTrue(run.applications)
        self.assertTrue(all(item.call is None and item.submitted is False for item in run.applications))
        macro = next(item for item in run.applications if item.program.name == "macrogrants")
        self.assertEqual(macro.payload["entity"], "for-profit")
        self.assertIn("for-profit", macro.payload["note_on_eligibility"])
        self.assertNotIn("users", macro.payload["Short description of what you want to do"].casefold())
        google = next(item for item in run.applications if "Google" in item.program.name)
        self.assertEqual(google.payload["Google Cloud billing account ID"], NEEDS_YOU)
        self.assertEqual(google.payload["Working MVP"], NEEDS_YOU)
        self.assertNotEqual(google.payload["What the company does"], NEEDS_YOU)

    def test_a_clean_form_is_dry_run_until_each_one_is_confirmed(self):
        def program(name):
            return Program(
                source="example",
                name=name,
                url=f"https://example.test/{name}",
                kind="grant",
                program_id=name,
                amount="$10,000",
                text="AI Startup Credit",
                apply_via="form",
                questions=[{"topic": "description", "label": "Description", "required": True}],
            )

        prepared = [prepare(Match(program(name), "apply", 10), self.profile) for name in ("one", "two")]
        self.assertTrue(all(item.call is not None and item.status == "dry_run" for item in prepared))
        self.assertEqual(prepared[0].call.arguments()["fields"], ["*"])
        self.assertNotIn("password", json.dumps(prepared[0].call.arguments()).casefold())
        answers = iter([True, False])
        chosen = submit_ready(prepared, lambda *_: next(answers))
        self.assertEqual(len(chosen), 1)
        self.assertEqual(prepared[1].status, "declined")

    def test_blocked_form_and_secret_question_have_no_call(self):
        equity = Program(
            source="example",
            name="Equity form",
            url="https://example.test/equity",
            kind="accelerator",
            apply_via="form",
            blocks=["equity"],
            text="Takes equity.",
            questions=[{"topic": "description", "label": "Description", "required": True}],
        )
        blocked = prepare(Match(equity, "apply", 10), self.profile)
        self.assertIsNone(blocked.call)
        self.assertEqual(blocked.status, "needs_you")
        secret = Program(
            source="example",
            name="Secret form",
            url="https://example.test/secret",
            kind="grant",
            apply_via="form",
            questions=[{"topic": "password", "label": "Account password", "required": True}],
        )
        poisoned = replace(self.profile, answers={**self.profile.answers, "password": "hunter2"})
        drafted = prepare(Match(secret, "apply", 10), poisoned)
        self.assertIsNone(drafted.call)
        self.assertEqual(drafted.payload["Account password"], NEEDS_YOU)
        self.assertNotIn("hunter2", json.dumps(drafted.payload))

    def test_confirmation_text_is_required(self):
        from granthunt_skill.apply import mark_reply

        program = Program(
            source="example",
            name="Form",
            url="https://example.test/form",
            kind="grant",
            apply_via="form",
            questions=[{"topic": "description", "label": "Description", "required": True}],
        )
        application = prepare(Match(program, "apply", 10), self.profile)
        mark_reply(application, {"how": "called", "data": {"message": "Thanks for reading"}})
        self.assertFalse(application.submitted)
        self.assertEqual(application.status, "needs_you")
        mark_reply(application, {"how": "called", "data": {"message": "Application submitted"}})
        self.assertTrue(application.submitted)
        self.assertEqual(application.status, "applied")

    def test_submit_flag_without_a_terminal_sends_nothing(self):
        from unittest import mock

        with mock.patch("sys.stdin") as stdin:
            stdin.isatty.return_value = False
            code = main(["apply", "--fixture", str(FIXTURE), "--submit"])
        self.assertEqual(code, 2)


class TrackerTests(unittest.TestCase):
    def test_rows_use_the_tracker_columns_and_do_not_mark_applied(self):
        store = FixtureStore(FIXTURE)
        profile = load_profile(FIXTURE / "profile.md")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tracker.db"
            run_apply(
                FixtureEndpoint(store),
                QUERY,
                profile,
                set(SEARCH_SOURCES),
                list(SEARCH_SOURCES),
                tracker=path,
                submit=False,
                today=AS_OF,
            )
            found = {row["name"]: row for row in rows(path)}
            with connect(path) as con:
                columns = [row[1] for row in con.execute("PRAGMA table_info(programs)")]
        for column in ("name", "link", "amount", "deadline", "eligibility", "status"):
            self.assertIn(column, columns)
        self.assertEqual(found["macrogrants"]["link"], "https://macrogrants.com/")
        self.assertEqual(found["macrogrants"]["status"], "Needs you")
        self.assertEqual(found["Claudestronomy"]["status"], "Skipped")
        self.assertEqual(found["Unemployment Labs"]["status"], "Skipped")
        self.assertEqual(found["Y Combinator"]["status"], "Needs you")
        self.assertEqual(found["BetaList"]["status"], "Needs you")
        self.assertNotIn("Applied", {row["status"] for row in found.values()})


class DemoTests(unittest.TestCase):
    def test_demo_json_stays_unsent(self):
        from io import StringIO
        from unittest import mock

        buf = StringIO()
        with mock.patch("sys.stdout", buf):
            code = main(["demo", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["slowest_ms"], 880)
        self.assertEqual(len(payload["matches"]), 13)
        self.assertTrue(payload["applications"])
        self.assertTrue(all(item["submitted"] is False and "call" not in item for item in payload["applications"]))
        self.assertTrue(any(item["name"] == "macrogrants" for item in payload["tracker"]))

    def test_demo_text_names_the_recorded_wait_and_the_blocks(self):
        from io import StringIO
        from unittest import mock

        buf = StringIO()
        with mock.patch("sys.stdout", buf):
            code = main(["demo"])
        self.assertEqual(code, 0)
        text = buf.getvalue()
        self.assertIn("880 ms", text)
        self.assertIn("4,670 ms", text)
        self.assertIn("Dry run. Nothing was sent.", text)
        self.assertIn("Needs you", text)
        self.assertIn("for-profit", text)
        self.assertIn("CAPTCHA", text)
        self.assertIn("Takes equity", text)
        self.assertIn("Charges a fee", text)
        self.assertIn("Build with AI - PICO Space Program", text)
        self.assertNotIn("Status: applied", text)
        self.assertNotIn("Exact `unbrowse_do` arguments", text)
        self.assertNotIn("10,000 users", text)


class FallbackTests(unittest.TestCase):
    def test_a_successful_empty_reply_uses_the_checked_catalog(self):
        from granthunt_skill.engine import run_search

        class Empty:
            def execute(self, call: Call):
                return [PageHit(site=call.site, url=call.url, how="called", ms=10, data=None, phase=call.kind)]

        run = run_search(Empty(), QUERY, set(), ["macrogrants"])
        self.assertEqual([program.name for program in run.programs], ["macrogrants", "Claudestronomy", "Unemployment Labs"])
        self.assertTrue(all(program.catalog_fallback for program in run.programs))

        class Down:
            def execute(self, call: Call):
                return [PageHit(site=call.site, url=call.url, how="error", ms=None, data=None, error="down", phase=call.kind)]

        self.assertEqual(run_search(Down(), QUERY, set(), ["macrogrants"]).programs, [])


class PlanTests(unittest.TestCase):
    def test_learn_is_sequential_and_search_fans_out(self):
        learn = plan_learn(list(SEARCH_SOURCES))
        self.assertEqual(len(learn), len(SEARCH_SOURCES))
        for call in learn:
            self.assertIsNone(call.pages)
            self.assertEqual(call.fields, ["*"])
            self.assertEqual(call.wait_ms, 120_000)
            self.assertNotIn("pages", call.arguments())
        cold = plan_search(QUERY, set(), list(SEARCH_SOURCES))
        self.assertTrue(all(call.pages is None for call in cold))
        warm = plan_search(QUERY, set(SEARCH_SOURCES), list(SEARCH_SOURCES))
        self.assertEqual(len(warm), 1)
        self.assertEqual(len(warm[0].pages), len(SEARCH_SOURCES))
        self.assertEqual(warm[0].fields, ["*"])
        self.assertEqual(warm[0].wait_ms, 45_000)
        self.assertEqual(len({page["goal"] for page in warm[0].pages}), len(SEARCH_SOURCES))

    def test_dry_run_prints_calls_without_a_process(self):
        from io import StringIO
        from unittest import mock

        buf = StringIO()
        with mock.patch("sys.stdout", buf):
            self.assertEqual(main(["learn", "--dry-run"]), 0)
        learn = json.loads(buf.getvalue())
        self.assertEqual(len(learn), len(SEARCH_SOURCES))
        self.assertTrue(all("pages" not in item["arguments"] for item in learn))
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "learned.json"
            state.write_text(json.dumps({"sites": list(SEARCH_SOURCES)}), encoding="utf-8")
            buf = StringIO()
            with mock.patch("sys.stdout", buf):
                self.assertEqual(main(["search", QUERY, "--dry-run", "--state", str(state)]), 0)
        plan = json.loads(buf.getvalue())
        self.assertEqual(len(plan), 1)
        self.assertEqual(len(plan[0]["arguments"]["pages"]), len(SEARCH_SOURCES))
        self.assertEqual(plan[0]["arguments"]["fields"], ["*"])


class ExampleProfileTests(unittest.TestCase):
    def test_unbrowse_example_has_no_invented_traction(self):
        text = (EXAMPLE / "answers.md").read_text(encoding="utf-8") + (EXAMPLE / "profile.md").read_text(encoding="utf-8")
        self.assertNotIn("users", text.casefold())
        self.assertNotRegex(text, r"\$\s*\d")
        self.assertNotIn("MRR", text)
        profile = load_profile(EXAMPLE / "profile.md")
        self.assertEqual(profile.answer("traction"), "")
        self.assertEqual(profile.answer("funding"), "")
        self.assertEqual(profile.entity, "")
        self.assertEqual(profile.answer("website"), "https://unbrowse.ai")
        program = parse_site("macrogrants", {"programs": CATALOG["macrogrants"]})[0]
        match = score_program(program, profile, today=AS_OF)
        self.assertEqual(match.decision, "review")
        drafted = prepare(match, profile)
        blob = json.dumps(drafted.payload)
        self.assertNotIn("users", blob.casefold())
        self.assertNotRegex(blob, r"\$\s*\d")
        self.assertIsNone(drafted.call)


class McpTests(unittest.TestCase):
    def test_stdio_client_is_the_jobhunt_client(self):
        command = [sys.executable, str(FAKE)]
        with UnbrowseClient(command, request_timeout=5, client_name="granthunt-skill", skill_label="GrantHunt Skill") as client:
            first = client.do(goal="read the macrogrants programs and how to apply", url="https://macrogrants.com/", fields=["*"], wait_ms=45000)
            echo = first["result"]["data"]["echo"]
            self.assertEqual(echo["fields"], ["*"])
            self.assertNotIn("pages", echo)
            followed = client.do(goal="follow", url="https://example.test/", fields=["*"])
            self.assertEqual(followed["result"]["data"]["echo"]["ask"], "ask-token")
            self.assertEqual(followed["result"]["data"]["echo"]["fields"], ["*"])

    def test_missing_binary_names_the_skill(self):
        with self.assertRaises(UnbrowseError) as grant:
            UnbrowseClient(["unb-not-installed-granthunt"], skill_label="GrantHunt Skill").start()
        self.assertIn("GrantHunt Skill", str(grant.exception))
        with self.assertRaises(UnbrowseError) as job:
            UnbrowseClient(["unb-not-installed-granthunt"]).start()
        self.assertIn("JobHunt Skill", str(job.exception))


class BountyTests(unittest.TestCase):
    def test_bounty_payload_parses_without_a_made_up_listing(self):
        programs = parse_site(
            "example",
            {
                "bounties": [
                    {
                        "id": "sample",
                        "name": "Sample bounty",
                        "url": "https://example.test/bounty",
                        "kind": "bounty",
                        "amount": "$1,000",
                        "deadline": "December 31, 2026",
                        "eligibility": "Open. Sign-in required.",
                        "text": "A shape test, not a real bounty board.",
                    }
                ]
            },
        )
        self.assertEqual(programs[0].kind, "bounty")
        self.assertEqual(programs[0].amount, "$1,000")
        self.assertIn("sign_in", programs[0].blocks)


if __name__ == "__main__":
    unittest.main()
