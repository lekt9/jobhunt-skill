# JobHunt Skill

Search Singapore job boards, score the postings against a profile, and prepare each application. A warm search asks LinkedIn, MyCareersFuture, Indeed SG, JobStreet, Greenhouse, Lever, and Ashby at the same time. In the bundled snapshot the slowest search page is **1.2 seconds**, which is how long the batch waits. The seven recorded calls add up to about 4.4 seconds.

```sh
python3 -m jobhunt_skill demo
```

No install beyond Python 3.10 is required for that replay. It prints the recorded times, the scores, and the exact application body it would send. Nothing is submitted.

| Source | Recorded search | What a warm call returns |
| --- | ---: | --- |
| Greenhouse | 320 ms | Board `jobs[]` |
| MyCareersFuture | 380 ms | Public search JSON |
| Lever | 410 ms | Postings JSON |
| Ashby | 460 ms | Job-board JSON |
| JobStreet | 740 ms | Singapore cards, newest first |
| LinkedIn | 880 ms | Public guest job cards |
| Indeed SG | 1,200 ms | Singapore search cards, decoys dropped |

Those milliseconds are stored on the fixture so the shape of a parallel search is visible. This repository did not measure a live node. The upstream app waited 4–9 seconds between page loads, so the same seven pages were paced one after another.

Powered by [Unbrowse](https://unbrowse.ai).

## Quickstart

```sh
python3 -m jobhunt_skill demo
python3 -m jobhunt_skill search "python backend" --fixture fixtures/sg-example-2026-12-04
python3 -m jobhunt_skill match "python backend" --fixture fixtures/sg-example-2026-12-04
python3 -m jobhunt_skill apply "python backend" --fixture fixtures/sg-example-2026-12-04
python3 -m jobhunt_skill learn --dry-run
```

`apply` is a dry run. It prints the `unbrowse_do` arguments and stops. `--dry-run` prints the planned calls and does not start a process. `--json` switches the printout to JSON.

## Install

Python 3.10 or newer. The harness uses the standard library.

The live path needs a local Unbrowse node (Node 20.3+), then a one-time grant so `unb mcp --agent first` can sign calls. The grant never prints the token, and the token is not stored in this repo.

```sh
npm install -g unbrowse
unbrowse start
unb grant first
```

The desktop app does the same job: leave the node on `http://127.0.0.1:7788` and approve the agent from the Agents screen. Downloads are on the [Unbrowse releases](https://github.com/unbrowse-ai/unbrowse/releases).

Then, from this repo:

```sh
python3 -m jobhunt_skill learn
python3 -m jobhunt_skill search "python backend"
python3 -m jobhunt_skill match "python backend" --profile profile.md
python3 -m jobhunt_skill apply "python backend" --profile profile.md
```

`learn` walks each site once, one call at a time, and records it in `.jobhunt/learned.json`. The next search sends the warm URLs together in one `pages` batch (at most 100). A site that is not learned yet is still fetched alone before it joins a batch. Pass `--greenhouse`, `--lever`, and `--ashby` with the board slug you actually want. The default slug is `example-sg`, which is the fictional board in the fixture.

To send one application, run `apply` again with `--submit`. The harness prints that job's arguments and waits for you to type `yes`. It then does the next job, and waits again. A session with no terminal refuses `--submit`. There is no flag that confirms every job at once.

## How it works

Job search, job-detail reads, and application submit all go through one stdio client aimed at `unb mcp --agent first`. The client writes one JSON-RPC message per line (`initialize`, then `notifications/initialized`, then `tools/call`). It calls `unbrowse_do` with `goal`, `url`, `pages`, `fields`, `wait_ms`, and, only for a confirmed submit, `inputs`. `fields` is always `["*"]`, because some routes return null data when the field list is missing. `unbrowse_search` takes `query`.

The goal string is stable per site. The query lives in the URL, so a new search replays the route. Learn uses a 120 second wait. A warm batch uses 45 seconds. If a reply is still `how: working`, the client sends the `ask` token back, with `fields` still set.

First visits are serial. The node learns a new site in one shared browser profile, and parallel first-time walks block each other. Detail pages are a second route per site (`linkedin:detail` and the rest). They are serial the first time and batched after that.

| Source | Search URL |
| --- | --- |
| MyCareersFuture | `https://www.mycareersfuture.gov.sg/search?search=…&sortBy=new_posting_date&page=0` |
| LinkedIn | `https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=…&location=Singapore&start=0` |
| Indeed SG | `https://sg.indeed.com/jobs?q=…&l=Singapore&sort=date` |
| JobStreet | `https://sg.jobstreet.com/{slug}-jobs/in-Singapore?page=1&sortmode=ListedDate` |
| Greenhouse | `https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true` |
| Lever | `https://api.lever.co/v0/postings/{company}?mode=json` |
| Ashby | `https://api.ashbyhq.com/posting-api/job-board/{board}` |

Matching keeps the upstream hard rules and adds a skill overlap score from 0 to 10. A title on the scope Avoid list is a skip (`intern` also matches `internship`). A stated salary whose monthly top is under the expected salary in `screening.json` is a skip. Yearly pay is divided by 12. Hourly, weekly, and foreign-currency figures are not compared, the same way `jobhunt/extract.py` left them. The default line for a draft is 6.

Screening answers are copied from the profile. A required question with no saved answer, or a question the seven known topics do not cover, becomes Needs you. The harness does not guess, and it does not write a tailored resume. The `notes` field is the profile Summary.

The tracker is `.jobhunt/tracker.db`. A row becomes Applied only after the submit reply contains a confirmation such as "Application submitted". The directory is gitignored.

## Speed demo

```sh
python3 -m jobhunt_skill demo
```

Illustrative snapshot packaged on 4 Dec 2026. Companies are fictional. Re-run `search` on a live node before treating a role as open.

```
Warm search fan-out: 1 pages batch, 7 jobs parsed. The slowest search page in this run is 1,200 ms.

| Score | Decision | Source | Role | Company | Why |
| ---: | --- | --- | --- | --- | --- |
| 10 | apply | MyCareersFuture | Backend Engineer (Python) | Northwind Logistics Pte Ltd | Skills in the posting: Python, FastAPI, AWS, Docker. |
| 9 | apply | Ashby | Backend Engineer | Paper Kite | Skills in the posting: Python, FastAPI, AWS. |
| 9 | apply | Greenhouse | Senior Backend Engineer | Example SG | Skills in the posting: Python, FastAPI, AWS. |
| 9 | apply | JobStreet | Backend Engineer (Python) | Kent Ridge Systems | Skills in the posting: Python, FastAPI, AWS. |
| 9 | apply | LinkedIn | Backend Engineer | Harbourline Payments | Skills in the posting: Python, FastAPI, AWS. |
| 0 | skip | Indeed SG | Python Engineer | Smallboat Studio | Stated pay tops out at SGD 7,000 a month, under the SGD 8,500 floor. |
| 0 | skip | Lever | Python Internship | Example SG | Title matches an avoid word (intern). |
```

The Greenhouse row is the one submit route in the snapshot. `demo` prints its `unbrowse_do` body (`goal`, `url`, `fields`, `inputs`, `wait_ms`) and does not send it. MyCareersFuture stops on Singpass. Ashby stops because Current salary is empty in the sample screening file. LinkedIn, Indeed, and JobStreet stop because those applies need the person's own session.

Side by side, the search batch's recorded wait is the Indeed page at 1,200 ms. A detail batch follows for the postings (280–900 ms each, also side by side once those routes are learned).

## Caveats

- The fixture times are recorded for the demo. They are not a live measurement, and they will not match a cold learn. A first learn of a site is a single call with a 120 second budget, and several of those run one after another on purpose.
- LinkedIn's public guest search, Indeed's search cards, and JobStreet's cards are what the parsers read. A reply of `how: browse` is reported and left alone. This harness does not drive a browser.
- MyCareersFuture applications need Singpass. The harness will not submit them.
- Greenhouse submit uses the documented board application URL. Lever and Ashby use the hosted application page. No partner key, password, cookie, or Singpass secret is placed in the payload or the repo.
- A salary the posting does not state is not filled in, and it does not silently clear the floor.
- The score is skill overlap plus the upstream skip rules. It is not the written judgement the Windows app asked a model for, and it does not produce a Harvard resume. That tailoring still lives in `jobhunt/`.
- Board listings are filtered to the query after the payload returns, because those URLs are the whole board. Keyword sites already carry the query in the URL.
- `.jobhunt/` can contain your profile's trail in the tracker. It is gitignored. Do not commit it.

## What changed from upstream

This tree is [steefpls/JobHunt](https://github.com/steefpls/JobHunt), itself a rebuild of [Hyde's JobHunt](https://github.com/hydrater/jobhunt). The Windows app is still in `jobhunt/` (`python -m jobhunt`). The skill harness is the path that searches, reads postings, and prepares applications.

| Upstream JobHunt | This skill |
| --- | --- |
| Chromium for LinkedIn, JobStreet, and Indeed; `httpx` for MyCareersFuture | `unbrowse_do` for search, detail, and submit. No browser and no HTTP client in the harness. |
| 4–9 seconds between page loads, sites one after another | Warm sources in one `pages` batch. The fixture's slowest search page is 1.2 s. |
| A model scores each posting | The same salary-floor and avoid-list rules, plus a skill overlap score, so a demo runs with no model key |
| Draft mode, Applied only after a confirmation on the page, screening answers never guessed | Same rules. `apply` is a dry run. `--submit` plus a typed `yes` per job. Empty screening answers stay Needs you. |
| MyCareersFuture, JobStreet, LinkedIn, Indeed | Those four, plus Greenhouse, Lever, and Ashby board routes |
| SQLite tracker written only by code | A smaller `.jobhunt/tracker.db` with the same Applied / Needs you / Ready / Skipped outcomes |

The upstream repository has no licence file. See `NOTICE`. Credit steefpls/JobHunt and Hyde's JobHunt if you share this.

## GrantHunt Skill

Sibling harness for grants, cloud credits, fellowships, hackathons, and launch directories. The intended project is [Unbrowse](https://unbrowse.ai). The offline demo uses a fictional project so it does not invent Unbrowse's traction.

```sh
python3 -m granthunt_skill demo
```

`apply` prints the draft and does not send it. A real send needs `--submit` and a typed `yes` for that one application. Fees, equity, government ID, CAPTCHA, 2FA, and a sign-in are left for the person. The workflow, the answer bank, and the source list are in `GRANTHUNT.md`. A starter profile with only public Unbrowse facts is `examples/unbrowse/`.

## Layout

```
SKILL.md                 JobHunt agent workflow
GRANTHUNT.md             GrantHunt agent workflow
jobhunt_skill/           job harness (python3 -m jobhunt_skill)
  mcp.py                 unb mcp stdio client, shared with GrantHunt
granthunt_skill/         grant harness (python3 -m granthunt_skill)
fixtures/sg-example-2026-12-04/
fixtures/grants-example-2026-12-04/
examples/unbrowse/       starter answer bank, public facts only
tests/skill/             unittest, fixtures and a fake MCP process
jobhunt/                 upstream Windows app
```

## Tests

```sh
python3 -m unittest discover -s tests/skill -v
```

The tests parse the fixtures, plan the calls, and talk to a fake line-delimited MCP process. They do not open a socket. The upstream Windows tests remain `pytest` and are separate. They still exercise the local app, which is not this harness.

## What this environment did not verify

There is no Unbrowse node and no agent grant here, so the live `unb mcp` path was not executed against a job board or a grant site. The client was checked against a fake line-delimited MCP process and against `agent-api.json` from unbrowse-ai/unbrowse (`unbrowse_do` args `goal`, `url`, `pages`, `fields`, `wait_ms`, `ask`, `inputs`; `unbrowse_search` takes `query`; `unb mcp` writes one JSON-RPC message per line). Job pages were not fetched. Submit was not sent to Greenhouse, Lever, or Ashby, or to any grant program. The 320–1,200 ms job figures and the 300–880 ms grant figures are the fixtures' recorded values, printed by `demo`, not a measurement from this machine. GrantHunt's program URLs were read as public pages on 4 Dec 2026, and the Devpost rows in that fixture are a slice of the public hackathon JSON from that day.
