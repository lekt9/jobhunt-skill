---
name: JobHunt Skill
description: >-
  Use when asked to search Singapore jobs, score postings against a candidate
  profile, or prepare an application. Covers LinkedIn public job search,
  MyCareersFuture, Indeed SG, JobStreet, and Greenhouse, Lever, and Ashby
  boards. The agent must get the user's explicit confirmation before each
  submission. There is no bulk send.
---

# JobHunt Skill

Search Singapore boards, score each posting against a profile, and prepare the application the site's own route would send. A warm search asks every learned source at once. In the bundled snapshot the slowest search page is 1.2 seconds, which is how long the batch waits. The seven recorded calls add up to about 4.4 seconds.

The harness is `python3 -m jobhunt_skill`. It speaks `unb mcp --agent first` (one JSON-RPC message per line) and calls `unbrowse_do` / `unbrowse_search`. Do not scrape the boards with a browser or with your own HTTP client when this skill is the path.

## Confirmation before every submission

`apply` prints the payload and stops. Nothing is sent.

A send requires both of these, for each job, separately:

1. The person passed `--submit`.
2. They typed `yes` for that one application after seeing the exact arguments.

Do not confirm on their behalf. Do not answer yes for a second job because they accepted the first. Do not add a "yes to all". If the session has no terminal, refuse `--submit`. MyCareersFuture (Singpass), LinkedIn, Indeed, and JobStreet are never submitted by this harness. A required screening answer that is empty, or a required question the profile does not cover, stops that job as Needs you. Do not invent the answer.

A job is marked applied only when the submit reply itself contains a confirmation (for example "Application submitted"). A call that merely returns the posting is not a confirmation.

## Before any live call

1. The node is running (`unbrowse start` or the app) at `http://127.0.0.1:7788`.
2. This machine has a grant: `unb grant first`. The token stays in the grant file. Do not print it, and do not pass it on a command line.
3. If `unb` is missing, stop and tell the person to install it. Do not fetch the boards another way.

## Commands

```sh
python3 -m jobhunt_skill learn
python3 -m jobhunt_skill search "python backend"
python3 -m jobhunt_skill match "python backend" --profile profile.md
python3 -m jobhunt_skill apply "python backend" --profile profile.md
python3 -m jobhunt_skill demo
```

`--json` prints the same result as JSON. `--dry-run` prints the `unbrowse_do` calls and does not start MCP. `--fixture fixtures/sg-example-2026-12-04` replays the recorded snapshot with no node. `demo` is that replay, including match and a dry-run apply.

`--submit` is the only switch that can send, and only with an interactive yes per job. There is no `--yes`.

## How the harness calls the node

`unb mcp` is line-delimited JSON-RPC. `initialize`, then `notifications/initialized`, then `tools/call`. A notification gets no reply.

`unbrowse_do` arguments used here, from `agent-api.json`:

| Argument | Role |
| --- | --- |
| `goal` | Same words every time for a site. The goal finds the route. |
| `url` | The page or API URL that does the job. The query is in the URL, so a new search is a new call of the same route. |
| `pages` | Up to 100 `{url, goal}` objects, fetched side by side. A page's goal wins. Learn does not send `pages`. |
| `fields` | Always `["*"]`. Some routes return null data when `fields` is omitted. |
| `wait_ms` | 120000 while learning a route, 45000 on a warm batch. The node maximum is 300000. |
| `ask` | Sent only when a reply is `how: working`, or a pages batch still has `pending`. |
| `inputs` | String map for a submit, only after confirmation. Values win over the URL query. No passwords, tokens, or API keys. |

`unbrowse_search` takes `query`.

`unb do` is a different surface. It does not send `pages`, `wait_ms`, or `ask`. Parallel reads go through MCP.

## Learn one site at a time

The node learns a new site in one shared browser profile. Parallel first-time walks block each other ("waiting for the site's profile") and jam the node.

`learn` sends one `unbrowse_do` per site and waits. Nothing in `learn` uses `pages`. The learn query is `software engineer`, so the route exists before a person's real query. A detail URL is a second route (`site:detail`). The first time those are also one call each. After a site is in `.jobhunt/learned.json` with a reply of `called`, `learned`, or `network`, later commands replay it.

## Then replay warm routes together

`search`, `match`, and `apply` put warm search URLs in one `pages` array (split at 100). The node runs that batch side by side. A site that is not learned yet is still a single call first. Detail URLs for already-learned detail routes go in a second batch. The same goal string is reused for a site. Only the URL changes.

| Source | URL the harness learns | What comes back |
| --- | --- | --- |
| MyCareersFuture | `https://www.mycareersfuture.gov.sg/search?search=…&sortBy=new_posting_date&page=0` | Public search JSON (`results[]`). Applying needs Singpass, so these stay Needs you. |
| LinkedIn | `https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=…&location=Singapore&start=0` | Public guest cards. Apply needs the person's own session. |
| Indeed SG | `https://sg.indeed.com/jobs?q=…&l=Singapore&sort=date` | Search-card JSON. Trap-card job keys are dropped. Apply needs the person's own session. |
| JobStreet | `https://sg.jobstreet.com/{slug}-jobs/in-Singapore?page=1&sortmode=ListedDate` | Job cards. Apply stays on JobStreet. |
| Greenhouse | `https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true` | `jobs[]`. Submit URL is `…/jobs/{id}` and is used only after confirmation. |
| Lever | `https://api.lever.co/v0/postings/{company}?mode=json` | Postings. The submit URL is the hosted page `https://jobs.lever.co/{company}/{id}`. No partner key is added. |
| Ashby | `https://api.ashbyhq.com/posting-api/job-board/{board}` | `jobs[]`. The public posting API is read-only. The submit URL is the hosted application page. |

Recorded search milliseconds in `fixtures/sg-example-2026-12-04` (a packaged snapshot, not a live measurement): MyCareersFuture 380, Greenhouse 320, Lever 410, Ashby 460, JobStreet 740, LinkedIn 880, Indeed 1200. Side by side, the batch waits 1200 ms. Added together the seven calls are about 4.4 s. `demo` prints those recorded milliseconds. It does not time a live node.

Default board slugs are `example-sg`. Pass `--greenhouse`, `--lever`, and `--ashby` for real boards. The slug is letters, numbers, `_`, and `-` only.

If a reply is `how: browse`, the page needs clicks. The harness does not drive `unbrowse_browse`. Say so, and finish that site in the app before learning it again.

If `data` is null even with `fields: ["*"]`, say so. Do not invent listings or a salary.

## Match

The fit check is the code JobHunt already used for hard skips, plus a skill overlap score:

- A title that hits the scope's Avoid list is a skip. `intern` also matches `internship`.
- A stated salary whose top, in SGD a month, is under the profile's expected salary is a skip. Yearly figures are divided by 12. Hourly, weekly, and foreign-currency pay are not compared.
- Skills are the capitalised tokens in the profile's Skills section. The score is 0–10.
- The default line for `apply` is 6 (`--min-score`).

This is not the upstream model's written judgement. Gaps stay gaps. The harness does not write a tailored resume or invent experience. The notes field on a prepared application is the profile Summary only.

Screening answers (work authorisation, sponsorship, notice period, current salary, expected salary, years of experience, relocation) are copied from `screening.json`. An empty required answer stops that job.

## Profile files

Same shapes as the upstream app, next to the profile markdown:

- `profile.md` with `## Summary` and `## Skills`
- `contact.json`: `name`, `email`, `phone`, `location`, `links`
- `screening.json`: the seven screening fields
- `scope.md`: `## Avoid` and `## Keywords`

`demo` uses the fictional candidate in `fixtures/sg-example-2026-12-04/`.

## Tracker

`.jobhunt/tracker.db` records Found-style states the upstream app used: Ready, Needs you, Applied, Skipped. Applied is written only after a confirmed submit reply. The directory is gitignored. Do not put passwords in it.

## Honesty

- Say which lines came from a warm batch and which were a first learn.
- The fixture companies are fictional. Re-run `search` on a live node before telling someone a role is open.
- Greenhouse's application URL is the documented board path. Lever and Ashby submits are the hosted application pages, because putting a partner key in the URL would store a credential.
- A salary the posting does not state is not treated as clearing the floor, and it is not invented.
- Indeed's decoy job keys are dropped, the same way the upstream parser dropped them.
