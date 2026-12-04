"""Standing sources. URLs and facts were checked on public pages on 4 Dec 2026.

Directory rows (Devpost hackathons, and a bounty list when a page returns one)
come from the reply. They are not copied here. A catalog entry is the program
page itself. It is used when a successful reply has no structured programs.
"""

from __future__ import annotations

from urllib.parse import urlencode, urlparse

CHECKED = "2026-12-04"
LEARN_QUERY = "ai developer tools"

SEARCH_SOURCES = (
    "macrogrants",
    "emergent",
    "devpost",
    "google",
    "aws",
    "nvidia",
    "producthunt",
    "betalist",
    "yc",
)

URLS = {
    "macrogrants": "https://macrogrants.com/",
    "emergent": "https://www.mercatus.org/emergent-ventures",
    "google": "https://cloud.google.com/startup",
    "aws": "https://aws.amazon.com/startups/credits/",
    "nvidia": "https://www.nvidia.com/en-us/startups/",
    "producthunt": "https://www.producthunt.com/launch",
    "betalist": "https://betalist.com/submissions/new/",
    "yc": "https://www.ycombinator.com/apply",
}

GOALS = {
    "macrogrants": "read the macrogrants programs and how to apply",
    "emergent": "read Emergent Ventures eligibility and application",
    "devpost": "search open online hackathons on Devpost",
    "google": "read the Google for Startups Cloud Program",
    "aws": "read AWS Activate credits for startups",
    "nvidia": "read the NVIDIA Inception program for startups",
    "producthunt": "read how to launch a product on Product Hunt",
    "betalist": "read how to submit a startup on BetaList",
    "yc": "read the Y Combinator application and deal",
}

# Safety policy from those pages. Text scanning can add to this. It does not remove it.
SOURCE_BLOCKS = {
    "macrogrants": ["no_form"],
    "emergent": ["captcha", "ai_written"],
    "devpost": ["sign_in"],
    "google": ["sign_in"],
    "aws": ["sign_in"],
    "nvidia": ["sign_in"],
    "producthunt": ["sign_in"],
    "betalist": ["fee", "sign_in"],
    "yc": ["equity", "sign_in"],
}

_MACRO_SEND = "Email team@macrogrants.com or text (415) 516-3509. There is no application form."
_MACRO_EXCLUDE = ["for-profit"]
_MACRO_QUESTIONS = [
    {"topic": "description", "label": "Short description of what you want to do", "required": True},
    {"topic": "use_of_funds", "label": "Rough budget", "required": False},
    {"topic": "website", "label": "Link to something you have built", "required": False},
]

CATALOG: dict[str, list[dict]] = {
    "macrogrants": [
        {
            "id": "macrogrants",
            "name": "macrogrants",
            "url": "https://macrogrants.com/",
            "kind": "grant",
            "amount": "$500 to $25,000",
            "deadline": "",
            "eligibility": (
                "California nonprofit, 501(c)(3) pending. Grants typically $500 to $25,000. "
                "They say a decision takes a day or two. No application form. "
                "They fund science, education, and public-benefit projects. "
                "They can't fund for-profit initiatives from the nonprofit."
            ),
            "text": (
                "macrogrants funds projects quickly and says it will also help with the work. "
                "The page offers to match for-profit initiatives with people who can give without the deduction."
            ),
            "alternate_path": (
                "They can't fund for-profit initiatives from the nonprofit, and they say they will "
                "match those with people who can give without the deduction."
            ),
            "excludes": list(_MACRO_EXCLUDE),
            "send_via": _MACRO_SEND,
            "questions": list(_MACRO_QUESTIONS),
        },
        {
            "id": "claudestronomy",
            "name": "Claudestronomy",
            "url": "https://macrogrants.com/",
            "kind": "grant",
            "amount": "$50,000, plus compute and model credits",
            "deadline": "",
            "eligibility": (
                "Grant program on the macrogrants page for people using AI agents for astronomical "
                "research on public sky data. The page says it is open to anyone, from first-timers "
                "to professional astronomers. Same nonprofit limit: for-profit initiatives are not "
                "funded from macrogrants."
            ),
            "text": "Claudestronomy is the astronomy program on https://macrogrants.com/.",
            "excludes": list(_MACRO_EXCLUDE),
            "send_via": _MACRO_SEND,
            "questions": list(_MACRO_QUESTIONS),
        },
        {
            "id": "unemployment-labs",
            "name": "Unemployment Labs",
            "url": "https://macrogrants.com/",
            "kind": "grant",
            "amount": "No published amount",
            "deadline": "",
            "eligibility": (
                "Research group in formation on the macrogrants page. Invite only. "
                "Generally self-funded. The page says some projects are backed with money, compute, and introductions."
            ),
            "text": "Unemployment Labs is listed as invite only.",
            "invite_only": True,
            "excludes": list(_MACRO_EXCLUDE),
            "send_via": _MACRO_SEND,
            "questions": list(_MACRO_QUESTIONS),
        },
    ],
    "emergent": [
        {
            "id": "emergent-ventures",
            "name": "Emergent Ventures",
            "url": "https://www.mercatus.org/emergent-ventures",
            "kind": "fellowship",
            "amount": "No published range. Funding is project specific.",
            "deadline": "",
            "eligibility": (
                "Fellowship and grant program at the Mercatus Center. Applicants must be at least 13 years old. "
                "The form says a profit is allowed. No deadline is published on the program page. "
                "The page says Emergent Ventures no longer accepts AI-written applications, other than proofreading. "
                "The form keeps submit disabled until a CAPTCHA is completed: https://mercatus.tfaforms.net/5099527"
            ),
            "text": "Low-overhead fellowship and grant program. One application per person and project.",
            "questions": [
                {"topic": "one_liner", "label": "How do you describe your idea in a tweet?", "required": True},
                {"topic": "description", "label": "Tell us about your proposal", "required": True},
                {"topic": "personal_story", "label": "Personal story", "required": True},
                {"topic": "mainstream_view", "label": "One mainstream view you agree with", "required": True},
                {"topic": "location", "label": "Where are you physically located most of the time?", "required": True},
                {"topic": "age", "label": "Confirm the applicant is at least 13", "required": True},
                {"topic": "use_of_funds", "label": "Ballpark budget", "required": False},
            ],
        }
    ],
    "google": [
        {
            "id": "google-startups",
            "name": "Google for Startups Cloud Program",
            "url": "https://cloud.google.com/startup",
            "kind": "credits",
            "amount": (
                "Up to $350,000 in Google Cloud credits (Start tier $2,000; funded tiers $200,000 to $350,000). "
                "Credits, not cash."
            ),
            "deadline": "",
            "eligibility": (
                "Google for Startups Cloud Program. Cloud credits for AI startups. "
                "The Start tier is for startups founded in the past 2 years with a working MVP. "
                "Funded tiers are described as Pre-Seed to Series A. "
                "The page says it cannot accept nonprofits, government entities, schools, dev shops, "
                "consultancies, or agencies. A Google Cloud billing account and sign-in are required."
            ),
            "text": "Credits for AI startups on Google Cloud. Not a cash grant.",
            "excludes": ["nonprofit", "government"],
            "questions": [
                {"topic": "website", "label": "Website", "required": True},
                {"topic": "email", "label": "Business email", "required": True},
                {"topic": "description", "label": "What the company does", "required": True},
                {"topic": "stage", "label": "Stage", "required": True},
                {"topic": "funding", "label": "Funding", "required": True},
                {"topic": "billing_account", "label": "Google Cloud billing account ID", "required": True},
                {"topic": "mvp", "label": "Working MVP", "required": True},
            ],
        }
    ],
    "aws": [
        {
            "id": "aws-activate",
            "name": "AWS Activate",
            "url": "https://aws.amazon.com/startups/credits/",
            "kind": "credits",
            "amount": (
                "Up to $200,000 in AWS credits (self-funded tier up to $5,000; portfolio tier up to $200,000 "
                "with a provider Org ID). Credits, not cash."
            ),
            "deadline": "",
            "eligibility": (
                "AWS Activate credits for startups. Pre-Series B, founded in the last 10 years, "
                "and an AWS account on a paid plan. The page also describes further credits for AI startups. "
                "Applying needs an AWS Builder ID, which is a sign-in."
            ),
            "text": "Promotional AWS credits. The self-funded tier and the portfolio tier are different amounts.",
            "questions": [
                {"topic": "description", "label": "Product", "required": True},
                {"topic": "stage", "label": "Funding stage", "required": True},
                {"topic": "funding", "label": "Funding status", "required": True},
                {"topic": "website", "label": "Website", "required": True},
                {"topic": "aws_account", "label": "AWS Builder ID", "required": True},
            ],
        }
    ],
    "nvidia": [
        {
            "id": "nvidia-inception",
            "name": "NVIDIA Inception",
            "url": "https://www.nvidia.com/en-us/startups/",
            "kind": "credits",
            "amount": "No published credit amount. The program is free and includes cloud credits.",
            "deadline": "None. NVIDIA says the program has no deadlines.",
            "eligibility": (
                "NVIDIA Inception is a free program for AI startups. It includes cloud credits. "
                "The page says the program doesn't have application fees, membership fees, or equity requirements. "
                "Members must be officially incorporated, less than 10 years old, keep a working website, "
                "be operated by at least one founder, and have a clear NVIDIA use case. "
                "Not for consultancies, cryptocurrency companies, cloud providers, resellers, or public companies. "
                "Applying needs a sign-in."
            ),
            "text": "Free startup program with cloud credits. No figure is published on the program page.",
            "questions": [
                {"topic": "description", "label": "What the company does", "required": True},
                {"topic": "website", "label": "Website", "required": True},
                {"topic": "incorporation", "label": "Incorporated", "required": True},
                {"topic": "founded", "label": "Year founded", "required": True},
                {"topic": "nvidia_use", "label": "NVIDIA use case", "required": True},
                {"topic": "name", "label": "Primary contact", "required": True},
                {"topic": "second_contact", "label": "Second contact", "required": True},
            ],
        }
    ],
    "producthunt": [
        {
            "id": "product-hunt",
            "name": "Product Hunt",
            "url": "https://www.producthunt.com/launch",
            "kind": "launch",
            "amount": "$0",
            "deadline": "",
            "eligibility": (
                "Product Hunt launch guide. Submitting a launch is free. "
                "It needs the person's Product Hunt sign-in. Contact on the guide: hello@producthunt.com."
            ),
            "text": "Launch directory. The public page is a guide, not a grant.",
            "questions": [
                {"topic": "product_name", "label": "Product name", "required": True},
                {"topic": "one_liner", "label": "Tagline", "required": True},
                {"topic": "description", "label": "Description", "required": True},
                {"topic": "website", "label": "URL", "required": True},
            ],
        }
    ],
    "betalist": [
        {
            "id": "betalist",
            "name": "BetaList",
            "url": "https://betalist.com/submissions/new/",
            "kind": "launch",
            "amount": "No grant. A paid plan is required before a listing is published.",
            "deadline": "",
            "eligibility": (
                "BetaList submit page for early startups. It takes a website URL and an email. "
                "The page says nothing is published until you pick a plan, and it tells an agent to "
                "return a link to review and pay. It also emails you a code to log in."
            ),
            "text": "Launch directory with a required payment. Not a grant.",
            "questions": [
                {"topic": "product_name", "label": "Product name", "required": True},
                {"topic": "one_liner", "label": "Pitch", "required": True},
                {"topic": "description", "label": "Description", "required": True},
                {"topic": "website", "label": "Website URL", "required": True},
                {"topic": "email", "label": "Email", "required": True},
            ],
        }
    ],
    "yc": [
        {
            "id": "y-combinator",
            "name": "Y Combinator",
            "url": "https://www.ycombinator.com/apply",
            "kind": "accelerator",
            "amount": "$500,000 investment, not a grant",
            "deadline": (
                "On-time deadline was November 2, 2026. Late applications are still being accepted "
                "for the Winter 2027 batch."
            ),
            "eligibility": (
                "Y Combinator Winter 2027 batch, January to March, in person in San Francisco. "
                "Late applications are still being accepted. "
                "The standard deal invests $500,000 and takes equity: 7% of your company plus an MFN SAFE. "
                "https://www.ycombinator.com/deal/ Applying needs a YC account sign-in."
            ),
            "text": "Accelerator for startup founders. This is an investment, not a grant.",
            "questions": [
                {"topic": "description", "label": "What is your company going to make?", "required": True},
                {"topic": "one_liner", "label": "Describe the company in one sentence", "required": True},
                {"topic": "team", "label": "Who are the founders?", "required": True},
                {"topic": "website", "label": "Company URL", "required": True},
                {"topic": "location", "label": "Where do you live?", "required": True},
                {"topic": "traction", "label": "Traction", "required": False},
            ],
        }
    ],
}


def source_url(source: str, query: str) -> str:
    if source == "devpost":
        return "https://devpost.com/api/hackathons?" + urlencode(
            [
                ("search", query or LEARN_QUERY),
                ("status[]", "open"),
                ("challenge_type[]", "online"),
                ("per_page", "20"),
            ]
        )
    if source not in URLS:
        raise KeyError(source)
    return URLS[source]


def site_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if "macrogrants.com" in host:
        return "macrogrants"
    if "mercatus.org" in host or host.endswith("tfaforms.net"):
        return "emergent"
    if "devpost.com" in host:
        return "devpost"
    if host == "cloud.google.com" or host.endswith(".cloud.google.com"):
        return "google"
    if "aws.amazon.com" in host:
        return "aws"
    if "nvidia.com" in host:
        return "nvidia"
    if "producthunt.com" in host:
        return "producthunt"
    if "betalist.com" in host:
        return "betalist"
    if "ycombinator.com" in host:
        return "yc"
    return ""
