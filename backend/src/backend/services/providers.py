"""Adapters: each one knows how to read a single recruiting system.

They all return the same thing, a list of FoundJob, so the rest of the
project does not care where a job came from. To support another system,
write one more function and add it to PROVIDERS.
"""

import html
import json
import os
import re
import ssl
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote, urljoin, urlsplit

import httpx

MAX_BYTES = 15_000_000
TIMEOUT = float(os.environ.get("HIREFLOW_TIMEOUT", 10))  # seconds to wait for a site
TRY_AGAIN = {429, 500, 502, 503, 504}


class ProviderError(Exception):
    """The site could not be read. Never means that the jobs are closed."""


@dataclass
class FoundJob:
    title: str
    url: str
    location: str
    description: str = ""


# ---------- downloading ----------
def new_client() -> httpx.Client:
    return httpx.Client(
        timeout=TIMEOUT,
        verify=ssl.create_default_context(),  # trusts the certificates Windows trusts
        headers={"User-Agent": "HireFlow/0.1 (personal job search, student project)"},
    )


def download(client: httpx.Client, url: str, pause: Callable[[float], None] = time.sleep) -> str:
    """Get a page. Tries up to 3 times, waiting longer each time."""
    host = urlsplit(url).hostname
    problem = "unknown error"
    for attempt in range(3):
        if attempt:
            pause(2 ** (attempt - 1))  # 1 second, then 2 seconds
        try:
            for _ in range(4):
                with client.stream("GET", url) as response:
                    if response.is_redirect:
                        url = urljoin(url, response.headers["location"])
                        if urlsplit(url).hostname != host or urlsplit(url).scheme != "https":
                            raise ProviderError("The site redirected to another address")
                        continue
                    if response.status_code in TRY_AGAIN:
                        problem = f"HTTP {response.status_code}"
                        break
                    if response.status_code != 200:
                        raise ProviderError(f"HTTP {response.status_code}")
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        body += chunk
                        if len(body) > MAX_BYTES:
                            raise ProviderError("The page is too large")
                    return body.decode("utf-8", errors="replace")
            else:
                raise ProviderError("Too many redirects")
        except httpx.HTTPError as error:
            problem = type(error).__name__
    raise ProviderError(problem)


def to_text(value: str | None) -> str:
    """HTML to plain text."""
    text = html.unescape(value or "")
    text = re.sub(r"(?is)<(script|style).*?</\1>", "", text)
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h\d|ul|ol)>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", "", text)).replace("\xa0", " ")
    return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t]+", " ", text)).strip()


# ---------- one function per recruiting system ----------
def comeet(client: httpx.Client, board: str) -> list[FoundJob]:
    """Comeet has no open API for job seekers. Its public page contains the jobs as JSON."""
    page_url = f"https://www.comeet.com/jobs/{board}"
    page = download(client, page_url)
    marker = re.search(r"COMPANY_POSITIONS_DATA\s*=\s*", page)
    if not marker:
        raise ProviderError("No job data found on the Comeet page")
    positions, _ = json.JSONDecoder().raw_decode(page, marker.end())
    jobs = []
    for item in positions:
        if item.get("is_internal"):
            continue
        place = item.get("location") or {}
        names = [place.get("name"), place.get("city"), "Israel" if place.get("country") == "IL" else None]
        details = item.get("details") or (item.get("custom_fields") or {}).get("details") or []
        jobs.append(FoundJob(
            title=item["name"],
            url=item.get("url_comeet_hosted_page") or item.get("url_active_page") or f"{page_url}#{item['uid']}",
            location=", ".join(dict.fromkeys(n for n in names if n)),
            description="\n\n".join(f"{d.get('name') or ''}\n{to_text(d.get('value'))}" for d in details),
        ))
    return jobs


def greenhouse(client: httpx.Client, board: str) -> list[FoundJob]:
    data = json.loads(download(client, f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"))
    return [FoundJob(j["title"], j["absolute_url"], (j.get("location") or {}).get("name") or "",
                     to_text(html.unescape(j.get("content") or ""))) for j in data["jobs"]]


def _lever(host: str, client: httpx.Client, board: str) -> list[FoundJob]:
    jobs = []
    for j in json.loads(download(client, f"https://{host}/v0/postings/{board}?mode=json")):
        info = j.get("categories") or {}
        places = list(info.get("allLocations") or [info.get("location") or ""])
        if j.get("country") == "IL" and "israel" not in " ".join(places).lower():
            places.append("Israel")
        parts = [j.get("descriptionPlain") or ""]
        parts += [f"{part['text']}\n{to_text(part['content'])}" for part in j.get("lists") or []]
        jobs.append(FoundJob(j["text"], j["hostedUrl"], ", ".join(p for p in places if p), "\n\n".join(parts)))
    return jobs


def lever(client: httpx.Client, board: str) -> list[FoundJob]:
    return _lever("api.lever.co", client, board)


def lever_eu(client: httpx.Client, board: str) -> list[FoundJob]:
    return _lever("api.eu.lever.co", client, board)


def ashby(client: httpx.Client, board: str) -> list[FoundJob]:
    data = json.loads(download(client, f"https://api.ashbyhq.com/posting-api/job-board/{board}"))
    jobs = []
    for j in data["jobs"]:
        places = [j.get("location")] + [p.get("location") for p in j.get("secondaryLocations") or []]
        jobs.append(FoundJob(j["title"], j["jobUrl"], ", ".join(p for p in places if p),
                             j.get("descriptionPlain") or ""))
    return jobs


def smartrecruiters(client: httpx.Client, board: str) -> list[FoundJob]:
    """The list has no descriptions, so the user reads them through the link."""
    jobs: list[FoundJob] = []
    for offset in range(0, 1000, 100):
        data = json.loads(download(client, f"https://api.smartrecruiters.com/v1/companies/{board}/postings"
                                           f"?country=il&limit=100&offset={offset}"))
        for j in data["content"]:
            city = (j.get("location") or {}).get("city") or ""
            jobs.append(FoundJob(j["name"], f"https://jobs.smartrecruiters.com/{board}/{j['id']}",
                                 f"{city}, Israel".strip(", ")))
        if offset + 100 >= data.get("totalFound", 0):
            break
    return jobs


PROVIDERS: dict[str, Callable[[httpx.Client, str], list[FoundJob]]] = {
    "comeet": comeet, "greenhouse": greenhouse, "lever": lever, "lever_eu": lever_eu,
    "ashby": ashby, "smartrecruiters": smartrecruiters,
}


# ---------- which system does a company use? ----------
HOSTS = {
    "www.comeet.com": "comeet", "comeet.com": "comeet",
    "boards.greenhouse.io": "greenhouse", "job-boards.greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever", "jobs.eu.lever.co": "lever_eu",
    "jobs.ashbyhq.com": "ashby", "jobs.smartrecruiters.com": "smartrecruiters",
    "careers.smartrecruiters.com": "smartrecruiters",
}


def detect(careers_url: str | None) -> tuple[str, str] | None:
    """Careers URL -> (provider, board). None if the system is not supported.

    Requests go only to the fixed addresses above, never to the raw URL,
    so a malicious careers_url cannot send the server to another machine.
    """
    parts = urlsplit(careers_url or "")
    provider = HOSTS.get(parts.hostname or "")
    path = [p for p in parts.path.split("/") if p]
    if provider == "comeet":
        path = path[1:3] if path[:1] == ["jobs"] and len(path) >= 3 else []
    else:
        path = path[:1]
    if not provider or not path or not all(re.fullmatch(r"[\w.\-]+", p) and p.strip(".") for p in path):
        return None
    return provider, "/".join(quote(p) for p in path)


def fetch_jobs(client: httpx.Client, provider: str, board: str) -> list[FoundJob]:
    try:
        return PROVIDERS[provider](client, board)
    except (KeyError, TypeError, AttributeError, ValueError) as error:
        raise ProviderError("The site returned data in an unexpected format") from error
