"""Connectors for public job-board APIs, normalised to one shape.

- Greenhouse and Lever: public career-board APIs that many product companies
  (including Indian ones like Razorpay, Groww, Meesho, Paytm) publish openly.
- Remotive: remote jobs. Its terms ask that listings link back to Remotive and
  credit it as the source, and that the API is called at most ~4 times a day;
  we keep the original URL, store source="remotive", and cache fetches.

Each source takes an httpx.Client so tests can swap in a fake transport.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

import httpx

USER_AGENT = "MAJHeT-job-helper/0.4 (personal job search tool)"


@dataclass
class FoundJob:
    source: str
    external_id: str
    title: str
    company: str
    location: str
    url: str
    description: str
    employment_type: str | None = None
    posted_at: datetime | None = None
    remote: bool = False
    company_type: str | None = None  # "product" for curated product-company boards
    extra: dict = field(default_factory=dict)


def html_to_text(s: str | None) -> str:
    if not s:
        return ""
    s = html.unescape(html.unescape(s))  # Greenhouse double-escapes
    s = re.sub(r"<\s*(br|/p|/li|/h\d|/div)\s*/?>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"<li[^>]*>", "\n- ", s, flags=re.IGNORECASE)
    s = re.sub(r"<[^>]+>", "", s)
    s = s.replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


_COMPANY_SUFFIX = re.compile(
    r"\s*(careers|job board|jobs|software private limited|private limited|pvt\.? ltd\.?|technologies|"
    r"technology|inc\.?|ltd\.?|llc)\s*$", re.IGNORECASE)


def clean_company(name: str) -> str:
    original = name = (name or "").strip()
    prev = None
    while prev != name:  # strip stacked suffixes like "Foo Technologies Pvt Ltd"
        prev, name = name, _COMPANY_SUFFIX.sub("", name).strip(" ,")
    return name or original


def _parse_dt(value) -> datetime | None:
    if value is None or value == "":
        return None
    try:
        if isinstance(value, (int, float)) or str(value).isdigit():
            return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc)
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (ValueError, OSError):
        return None


class JobSource:
    key: str  # unique per board, used for fetch caching
    cache_minutes: int | None = None

    def fetch(self, client: httpx.Client) -> list[FoundJob]:
        raise NotImplementedError


class GreenhouseSource(JobSource):
    def __init__(self, board: str):
        self.board = board
        self.key = f"greenhouse:{board}"

    def fetch(self, client: httpx.Client) -> list[FoundJob]:
        r = client.get(f"https://boards-api.greenhouse.io/v1/boards/{self.board}/jobs",
                       params={"content": "true"})
        r.raise_for_status()
        out = []
        for j in r.json().get("jobs", []):
            loc = (j.get("location") or {}).get("name") or ""
            out.append(FoundJob(
                source="greenhouse", external_id=f"{self.board}:{j['id']}",
                title=j.get("title", "").strip(),
                company=clean_company(j.get("company_name") or self.board.title()),
                location=loc, url=j.get("absolute_url", ""),
                description=html_to_text(j.get("content")),
                posted_at=_parse_dt(j.get("first_published") or j.get("updated_at")),
                remote="remote" in loc.lower(), company_type="product",
            ))
        return out


class LeverSource(JobSource):
    def __init__(self, company: str):
        self.company = company
        self.key = f"lever:{company}"

    def fetch(self, client: httpx.Client) -> list[FoundJob]:
        r = client.get(f"https://api.lever.co/v0/postings/{self.company}", params={"mode": "json"})
        r.raise_for_status()
        out = []
        for j in r.json():
            cats = j.get("categories") or {}
            loc = cats.get("location") or ", ".join(cats.get("allLocations") or []) or ""
            lists = "\n".join(f"{l.get('text', '')}\n{html_to_text(l.get('content'))}"
                              for l in j.get("lists") or [])
            desc = "\n".join(filter(None, [j.get("descriptionPlain") or html_to_text(j.get("description")),
                                           lists, j.get("additionalPlain")]))
            out.append(FoundJob(
                source="lever", external_id=f"{self.company}:{j['id']}",
                title=j.get("text", "").strip(),
                company=self.company.replace("-", " ").title(),
                location=loc, url=j.get("hostedUrl", ""), description=desc.strip(),
                employment_type=cats.get("commitment"),
                posted_at=_parse_dt(j.get("createdAt")),
                remote=(j.get("workplaceType") == "remote") or "remote" in loc.lower(),
                company_type="product",
            ))
        return out


class RemotiveSource(JobSource):
    key = "remotive"

    def __init__(self, cache_minutes: int = 360):
        self.cache_minutes = cache_minutes

    def fetch(self, client: httpx.Client) -> list[FoundJob]:
        # One unfiltered call (cached for hours) instead of one call per search.
        r = client.get("https://remotive.com/api/remote-jobs")
        r.raise_for_status()
        out = []
        for j in r.json().get("jobs", []):
            out.append(FoundJob(
                source="remotive", external_id=str(j["id"]), title=j.get("title", "").strip(),
                company=j.get("company_name", ""), location=j.get("candidate_required_location") or "Remote",
                url=j.get("url", ""), description=html_to_text(j.get("description")),
                employment_type=j.get("job_type"), posted_at=_parse_dt(j.get("publication_date")),
                remote=True, extra={"salary": j.get("salary") or None, "via": "Remotive"},
            ))
        return out


def make_client() -> httpx.Client:
    return httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT}, follow_redirects=True)
