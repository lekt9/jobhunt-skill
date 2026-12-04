"""JobHunt Skill commands. Live reads go through `unb mcp --agent first`."""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path

from jobhunt_skill.apply import Application, Match
from jobhunt_skill.engine import (
    SEARCH_SITES,
    Boards,
    LiveEndpoint,
    describe_calls,
    load_learned,
    plan_learn,
    plan_search,
    run_apply,
    run_learn,
    run_match,
    run_search,
    save_learned,
)
from jobhunt_skill.fixture import FixtureEndpoint, FixtureStore
from jobhunt_skill.mcp import UnbrowseError
from jobhunt_skill.profile import load_profile
from jobhunt_skill.render import render_apply, render_demo, render_learn, render_match, render_search

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FIXTURE = ROOT / "fixtures" / "sg-example-2026-12-04"
DEFAULT_MCP = "unb mcp --agent first"
WARM = set(SEARCH_SITES) | {f"{site}:detail" for site in SEARCH_SITES}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="jobhunt-skill",
        description="JobHunt Skill: search Singapore jobs, score them against a profile, and prepare applications.",
    )
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="Print JSON instead of Markdown")
    common.add_argument("--fixture", type=Path, help="Recorded payloads. No MCP process is started")
    common.add_argument("--mcp-cmd", default=DEFAULT_MCP, help="MCP stdio server (default: unb mcp --agent first)")
    common.add_argument("--state", type=Path, default=Path(".jobhunt/learned.json"))
    common.add_argument("--tracker", type=Path, default=Path(".jobhunt/tracker.db"))
    common.add_argument("--dry-run", action="store_true", help="Print the unbrowse_do calls and do not start MCP")
    common.add_argument("--sites", default="", help="Comma list. Default is every bundled source")
    common.add_argument("--location", default="Singapore")
    common.add_argument("--greenhouse", default="example-sg")
    common.add_argument("--lever", default="example-sg")
    common.add_argument("--ashby", default="example-sg")
    common.add_argument("--profile", type=Path, help="Profile markdown. contact.json and screening.json sit beside it")
    common.add_argument("--scope", type=Path, help="Scope markdown with Avoid and Keywords")
    common.add_argument("--min-score", type=float, default=6)

    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("learn", parents=[common], help="Learn each site once, one at a time")
    search = sub.add_parser("search", parents=[common], help="Fan out a query across learned sources")
    search.add_argument("query", nargs="?", default="python backend")
    match = sub.add_parser("match", parents=[common], help="Score the search against a profile")
    match.add_argument("query", nargs="?", default="python backend")
    apply = sub.add_parser("apply", parents=[common], help="Prepare application payloads. Dry run unless --submit")
    apply.add_argument("query", nargs="?", default="python backend")
    apply.add_argument(
        "--submit",
        action="store_true",
        help="Send each prepared route only after an interactive yes for that one job",
    )
    demo = sub.add_parser("demo", parents=[common], help="Replay the bundled Singapore snapshot")
    demo.add_argument("--query", default="")

    args = parser.parse_args(argv)
    try:
        if args.command == "demo" and args.fixture is None:
            args.fixture = DEFAULT_FIXTURE
        return _run(args)
    except (UnbrowseError, KeyError, FileNotFoundError, OSError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _run(args: argparse.Namespace) -> int:
    boards = Boards(args.greenhouse, args.lever, args.ashby, args.location)
    sites = _sites(args.sites)
    if args.command == "demo":
        store = FixtureStore(args.fixture)
        query = args.query or store.query()
        run = run_apply(
            FixtureEndpoint(store),
            query,
            _profile(args, store.path),
            set(WARM),
            sites,
            boards,
            min_score=args.min_score,
            tracker=None,
            submit=False,
        )
        run.label = store.example_label()
        run.note = store.example_note()
        sys.stdout.write(render_demo(run, as_json=args.json))
        return 0

    query = getattr(args, "query", "")
    if args.dry_run:
        learned = set(WARM) if args.fixture else load_learned(args.state)
        if args.command == "learn":
            calls = plan_learn(sites, boards)
        else:
            calls = plan_search(query, learned, sites, boards)
        json.dump(describe_calls(calls), sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0

    if args.command == "apply" and args.submit and not sys.stdin.isatty():
        print(
            "error: --submit asks for a yes on each application, and this session has no terminal. Nothing was sent.",
            file=sys.stderr,
        )
        return 2

    if args.fixture is not None:
        store = FixtureStore(args.fixture)
        endpoint = FixtureEndpoint(store)
        learned = set() if args.command == "learn" else set(WARM)
        profile = _profile(args, store.path)
        return _emit(args, endpoint, learned, sites, boards, profile, save=False)

    learned = load_learned(args.state)
    profile = _profile(args, None)
    command = shlex.split(args.mcp_cmd)
    with _Client(command) as endpoint:
        code = _emit(args, endpoint, learned, sites, boards, profile, save=True)
    return code


class _Client:
    def __init__(self, command: list[str]):
        from jobhunt_skill.mcp import UnbrowseClient

        self.client = UnbrowseClient(command)

    def __enter__(self) -> LiveEndpoint:
        self.client.start()
        return LiveEndpoint(self.client)

    def __exit__(self, *exc: object) -> None:
        self.client.close()


def _emit(args, endpoint, learned, sites, boards, profile, *, save: bool) -> int:
    tracker = None if args.fixture is not None else args.tracker
    if args.command == "learn":
        run = run_learn(endpoint, sites, boards)
        text = render_learn(run, as_json=args.json)
    elif args.command == "search":
        run = run_search(endpoint, args.query, learned, sites, boards)
        text = render_search(run, as_json=args.json)
    elif args.command == "match":
        run = run_match(
            endpoint, args.query, profile, learned, sites, boards, min_score=args.min_score, tracker=tracker
        )
        text = render_match(run, as_json=args.json)
    else:
        run = run_apply(
            endpoint,
            args.query,
            profile,
            learned,
            sites,
            boards,
            min_score=args.min_score,
            tracker=tracker,
            submit=bool(getattr(args, "submit", False)),
            confirmer=_confirm if getattr(args, "submit", False) else None,
        )
        text = render_apply(run, as_json=args.json)
    if save:
        save_learned(args.state, learned | set(run.learned))
    sys.stdout.write(text)
    return 0


def _confirm(match: Match, application: Application) -> bool:
    job = match.job
    print(f"\nSubmit to {job.company} — {job.title}?", file=sys.stderr)
    if application.call is not None:
        print(json.dumps(application.call.arguments(), indent=2), file=sys.stderr)
    answer = input("Type yes to send this one application: ")
    return answer.strip().lower() == "yes"


def _profile(args, fixture_dir: Path | None):
    path = args.profile
    if path is None and fixture_dir is not None:
        path = fixture_dir / "profile.md"
    if path is None:
        candidate = Path("profile.md")
        if not candidate.is_file():
            raise FileNotFoundError("Pass --profile, or run from a folder that has profile.md.")
        path = candidate
    scope = args.scope
    if scope is None and path.parent.joinpath("scope.md").is_file():
        scope = path.parent / "scope.md"
    return load_profile(path, scope_path=scope)


def _sites(text: str) -> list[str]:
    if not text:
        return list(SEARCH_SITES)
    chosen = [part.strip() for part in text.split(",") if part.strip()]
    unknown = [site for site in chosen if site not in SEARCH_SITES]
    if unknown:
        raise ValueError("Unknown source: " + ", ".join(unknown))
    return chosen
