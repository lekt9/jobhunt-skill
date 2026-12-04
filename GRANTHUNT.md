---
name: GrantHunt Skill
description: >-
  Use when asked to find grants, cloud credits, fellowships, hackathons, or
  launch directories for a startup and prepare an application. The intended
  project is Unbrowse. The agent must get explicit confirmation before each
  submission. There is no bulk send. Do not invent traction or other facts.
---

# GrantHunt Skill

Find programs a founder can actually apply to, score them against a project profile, and draft the answers from an answer bank. The project this skill is for is [Unbrowse](https://unbrowse.ai), a consumer tool that connects your AI to your apps. The bundled demo does not use Unbrowse's numbers. It uses a fictional project, Harbor Relay, so a missing fact stays missing.

The harness is `python3 -m granthunt_skill`. It speaks `unb mcp --agent first` (one JSON-RPC message per line) and calls `unbrowse_do` through the same client as JobHunt Skill (`jobhunt_skill/mcp.py`). Do not fetch these sites with a browser or with your own HTTP client when this skill is the path.

A warm search asks every learned source at once. In the bundled snapshot the slowest recorded search page is 880 ms, which is how long that batch would wait. The nine recorded calls add up to 4,670 ms. Those figures are packaged with the snapshot. They are not a live measurement.

## Confirmation before every submission

`apply` prints the draft and stops. Nothing is sent.

A send requires both of these, for each program, separately:

1. The person passed `--submit`.
2. They typed `yes` for that one application after seeing the exact arguments.

Do not confirm on their behalf. Do not answer yes for a second program because they accepted the first. There is no "yes to all" and no `--yes`. If the session has no terminal, refuse `--submit`.

The harness never submits a program that charges a fee, takes equity, asks for Singpass or another government ID, uses a CAPTCHA, uses a code or 2FA, or needs the person's own sign-in. Those are marked for the person. A required answer that is not in the answer bank is the words `Needs you`. Do not invent it. Do not invent revenue, users, a working MVP, an incorporation, or a cloud account id.

A program is marked applied only when the submit reply itself contains a confirmation (for example "Application submitted"). A call that merely returns the page is not a confirmation.

## Before any live call

1. The node is running (`unbrowse start` or the app) at `http://127.0.0.1:7788`.
2. This machine has a grant: `unb grant first`. The token stays in the grant file. Do not print it, and do not pass it on a command line.
3. If `unb` is missing, stop and tell the person to install it. Do not fetch the sites another way.

## Commands

```sh
python3 -m granthunt_skill learn
python3 -m granthunt_skill search "ai developer tools"
python3 -m granthunt_skill match "ai developer tools" --profile profile.md
python3 -m granthunt_skill apply "ai developer tools" --profile profile.md
python3 -m granthunt_skill demo
```

`--json` prints the same result as JSON. `--dry-run` prints the `unbrowse_do` calls and does not start MCP. `--fixture fixtures/grants-example-2026-12-04` replays the recorded snapshot with no node. `demo` is that replay, including match and a dry-run apply. The project in the snapshot is fictional.

`--submit` is the only switch that can send, and only with an interactive yes per application.

## How the harness calls the node

Same arguments as JobHunt Skill, from `agent-api.json`:

| Argument | Role |
| --- | --- |
| `goal` | Same words every time for a source. The goal finds the route. |
| `url` | The page or API URL. Devpost puts the query in the URL. Catalog pages keep one URL. |
| `pages` | Up to 100 `{url, goal}` objects, fetched side by side. Learn does not send `pages`. |
| `fields` | Always `["*"]`. |
| `wait_ms` | 120000 while learning a route, 45000 on a warm batch. The node maximum is 300000. |
| `ask` | Sent only when a reply is `how: working`, or a pages batch still has `pending`. |
| `inputs` | String map for a submit, only after confirmation. No passwords, tokens, or API keys. |

`unb do` does not send `pages`, `wait_ms`, or `ask`. Parallel reads go through MCP.

## Learn one source at a time

The node learns a new site in one shared browser profile. Parallel first-time walks block each other.

`learn` sends one `unbrowse_do` per source and waits. Nothing in `learn` uses `pages`. The learn query is `ai developer tools`. After a source is in `.granthunt/learned.json` with a reply of `called`, `learned`, or `network`, later commands replay it.

## Then replay warm routes together

`search`, `match`, and `apply` put warm URLs in one `pages` array (split at 100). A source that is not learned yet is still a single call first. The same goal string is reused. Only the Devpost URL changes with the query.

Standing programs (everything except Devpost) are the page itself. Devpost is a directory: the public hackathon JSON is parsed, and hackathons that do not come back in that payload are not added. If a catalog reply succeeds but has no structured programs, the harness lists the copy checked on 4 Dec 2026 and says so. A reply of `how: error` or `how: browse` does not use that copy. This harness does not drive `unbrowse_browse`.

If `data` is null and the source is not a standing catalog page, say so. Do not invent a program, a prize, or a deadline.

| Source | Kind | URL the harness learns | What a live submit would require |
| --- | --- | --- | --- |
| macrogrants | Fast grant | `https://macrogrants.com/` | No form. The person emails team@macrogrants.com or texts the number on that page. Grants are described as $500 to $25,000, with a decision in a day or two. The nonprofit says it cannot fund for-profit initiatives and that it will match those with other funders. Claudestronomy ($50,000, astronomy) and Unemployment Labs (invite only) are sections of the same page. |
| Emergent Ventures | Fellowship and grant | `https://www.mercatus.org/emergent-ventures` | CAPTCHA, and they reject AI-written applications beyond proofreading. The draft is notes for the person to rewrite. No published grant range. Applicants must be at least 13. Profit is allowed. |
| Devpost | Hackathons | `https://devpost.com/api/hackathons?search=…&status[]=open&challenge_type[]=online` | A Devpost account. The form on each hackathon was not read. Prize text is taken from the JSON, with the HTML stripped. |
| Google for Startups | Cloud credits | `https://cloud.google.com/startup` | Google Cloud sign-in and a billing account id. Up to $350,000 in credits is what the page states. Credits are not cash. Nonprofits and government entities are excluded. |
| AWS Activate | Cloud credits | `https://aws.amazon.com/startups/credits/` | An AWS Builder ID. Self-funded tier up to $5,000; portfolio tier up to $200,000 with a provider Org ID. Pre-Series B, founded in the last 10 years. |
| NVIDIA Inception | Credits, no equity | `https://www.nvidia.com/en-us/startups/` | A sign-in. The page says there is no application fee and no equity. No credit amount is published, so none is filled in. Incorporated, under 10 years, with a NVIDIA use case. |
| Product Hunt | Launch directory | `https://www.producthunt.com/launch` | The person's Product Hunt sign-in. Free. Not a grant. |
| BetaList | Launch directory | `https://betalist.com/submissions/new/` | A paid plan, plus an emailed login code. Nothing is published until then. The harness will not submit. |
| Y Combinator | Accelerator | `https://www.ycombinator.com/apply` | Equity and a YC sign-in. The standard deal is a $500,000 investment (7% plus an MFN SAFE), documented at `https://www.ycombinator.com/deal/`. Not a grant. Late applications for Winter 2027 were still open on the apply page checked 4 Dec 2026. |

Bounty programs use the same shape when a reply contains a `bounties` array. The initial source list has no bounty board. The public challenge pages that were checked were already closed, and a closed bounty is not listed as open.

Checked 4 Dec 2026. Re-run `search` on a live node before telling someone a program or a hackathon is still open.

## Match

The fit check is code, not a model's written judgement:

- Scam language (a fee to release a grant, a wire, a seed phrase, "you have been selected", a guaranteed grant) is a skip. Nothing is drafted for submission.
- A focus or avoid word on the profile is applied to the page. `astronomy` also matches `astronomical`.
- A past deadline is a skip, unless the page says late applications are still accepted. A blank deadline is not treated as open forever and it is not invented.
- Invite-only is a skip unless the answer bank says the project was invited.
- A stated cash-grant maximum under the profile's minimum is a skip. Credits, hackathon prizes, and investments are not compared to that cash minimum. An amount the page does not state is not treated as clearing the minimum.
- Entity, incorporation, age of the company, stage, and "must be based in …" are hard checks only when the answer bank has the fact. A missing entity on a program that excludes someone is `review`, not a silent pass.
- Focus overlap is 0–10, from the lines in `## Focus`. The default line for a draft is 6 (`--min-score`).
- A fee, equity, CAPTCHA, 2FA, government ID, or sign-in does not hide the row. The tracker marks it Needs you, and `apply` will not build a submit call.

## Answer bank

Approved facts live in `answers.md` next to `profile.md`. The drafter copies those sentences and the contact file. It does not paraphrase a blank into a number.

```
profile.md          ## Summary, ## Focus, ## Avoid
answers.md          one section per fact, plus ## Eligibility
contact.json        name, email, phone, location, links
```

`## Eligibility` is a list of `Key: value` lines: Entity, Incorporated, Founded, Stage, Funding, Location, Min amount, Equity, Fees, Invited, Age. Equity and Fees on the profile do not unlock a submit. The harness still refuses equity and fees.

Empty sections stay empty. A required question with no section becomes `Needs you` in the draft, and that application cannot be sent.

`examples/unbrowse/` is a starter for the real project. It has the public description and the site URL. Traction, funding, incorporation, and team are blank. Fill those only with facts a person has approved. `demo` does not read that folder. It reads `fixtures/grants-example-2026-12-04/`, whose founder and company are fictional.

## Tracker

The commands print a table with name, link, amount, deadline, eligibility, and status. The same rows are stored in `.granthunt/tracker.db`.

| Status | When |
| --- | --- |
| Ready | A draft is complete and the route is one the harness is allowed to send. Nothing has been sent. |
| Needs you | A person has to finish it: a missing fact, a fee, equity, an ID check, a CAPTCHA, a sign-in, or no web form. |
| Applied | The submit reply contained a confirmation. |
| Skipped | Ineligible, closed, invite-only, past deadline, scam, avoid word, or below the score line with nothing for a person to submit. |

The directory is gitignored. Do not put passwords or account ids in it. An account id belongs in the answer bank only when the person has written it there, and a missing one stays `Needs you`.

## Honesty

- Say which lines came from a warm batch and which were a first learn.
- Say when a row is the checked catalog because the reply had no structured programs.
- Harbor Relay, Avery Quinn, and `harborrelay.example` are fictional. The program URLs are not.
- The Devpost rows are three of the six open online hackathons returned for `ai developer tools` on 4 Dec 2026. The other three were not stored. Deadlines on a hackathon move. Re-run search before relying on one.
- macrogrants will not be drafted as if a for-profit has been awarded the nonprofit grant. The draft includes the for-profit fact and the page's offer to match those projects with other funders.
- NVIDIA's "no fee" and "no equity" sentences are not treated as a fee or an equity demand.
- A scam flag is a skip. Do not negotiate with it and do not submit.
