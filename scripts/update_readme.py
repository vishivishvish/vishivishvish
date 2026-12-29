#!/usr/bin/env python3
"""Refresh README.md with repos committed to in the last 48 hours.

Uses the GitHub REST API via urllib.request (Python 3 standard library only).
"""

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

USER = "vishivishvish"
API_BASE = "https://api.github.com"
SINCE_WINDOW_HOURS = 48
MAX_RETRIES = 3
MAX_WAIT_SECONDS = 120

ALLOWED_EMAILS = {
    "12468417+vishivishvish@users.noreply.github.com",
    "vishnu.subramanian93@gmail.com",
}

LAST_RATE_LIMIT_REMAINING = None


class ApiError(Exception):
    def __init__(self, code, body, headers):
        super().__init__(f"HTTP {code}")
        self.code = code
        self.body = body
        self.headers = headers


def now_utc():
    return datetime.now(timezone.utc)


def iso_utc(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s):
    s = (s or "").strip()
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S.%fZ"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def get_github_token():
    return os.environ.get("GITHUB_TOKEN", "") or ""


def build_headers(token):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "vishivishvish-readme-updater",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def is_rate_limited(resp_headers, body_str):
    if resp_headers.get("x-ratelimit-remaining") == "0":
        return True
    if resp_headers.get("retry-after"):
        return True
    if "rate limit" in body_str.lower():
        return True
    return False


def wait_seconds_from_headers(resp_headers, body_str):
    retry_after = resp_headers.get("retry-after")
    if retry_after:
        try:
            return max(int(retry_after), 1)
        except ValueError:
            pass
    reset = resp_headers.get("x-ratelimit-reset")
    if reset:
        try:
            reset_dt = datetime.fromtimestamp(int(reset), tz=timezone.utc)
            wait = (reset_dt - now_utc()).total_seconds()
            if wait > 0:
                return max(int(wait), 1)
        except (ValueError, OSError):
            pass
    return MAX_WAIT_SECONDS


def fetch_json(url, token):
    """Return (data, headers). Retries on rate limits; raises ApiError otherwise."""
    global LAST_RATE_LIMIT_REMAINING
    attempt = 0
    while True:
        attempt += 1
        req = urllib.request.Request(url, headers=build_headers(token))
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read().decode("utf-8")
                resp_headers = {k.lower(): v for k, v in resp.headers.items()}
                LAST_RATE_LIMIT_REMAINING = resp_headers.get("x-ratelimit-remaining")
                data = json.loads(body) if body else None
                return data, resp_headers
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            resp_headers = {k.lower(): v for k, v in e.headers.items()}
            LAST_RATE_LIMIT_REMAINING = resp_headers.get("x-ratelimit-remaining")
            if e.code in (403, 429) and is_rate_limited(resp_headers, body):
                if attempt <= MAX_RETRIES:
                    wait = min(wait_seconds_from_headers(resp_headers, body), MAX_WAIT_SECONDS)
                    print(
                        f"rate limited; waiting {wait}s (attempt {attempt}/{MAX_RETRIES})",
                        file=sys.stderr,
                    )
                    time.sleep(wait)
                    continue
            raise ApiError(e.code, body, resp_headers)
        except urllib.error.URLError as e:
            print(f"error fetching {url}: {e}", file=sys.stderr)
            sys.exit(1)


def next_page_url(link_header):
    if not link_header:
        return None
    for part in link_header.split(","):
        part = part.strip()
        m = re.match(r'<([^>]+)>;\s*rel="next"', part)
        if m:
            return m.group(1)
    return None


def list_repos(token):
    repos = []
    url = f"{API_BASE}/users/{USER}/repos?type=owner&per_page=100"
    while url:
        data, headers = fetch_json(url, token)
        for repo in data or []:
            if repo.get("private"):
                continue
            if repo.get("owner", {}).get("login") != USER:
                continue
            repos.append(repo)
        url = next_page_url(headers.get("link", ""))
    return repos


def within_window(commit, since_dt, now_dt):
    for key in ("commit.author.date", "commit.committer.date"):
        parts = key.split(".")
        node = commit
        for p in parts[:-1]:
            node = node.get(p, {}) if isinstance(node, dict) else {}
        date_str = node.get("date") if isinstance(node, dict) else None
        if not date_str:
            continue
        dt = parse_iso(date_str)
        if dt and dt >= since_dt:
            return True
    return False


def should_count(commit, since_dt, now_dt):
    author = commit.get("author")
    if author is not None and isinstance(author, dict):
        login = author.get("login") or ""
        if login.lower() != USER:
            return False
    else:
        email = (
            commit.get("commit", {}).get("author", {}).get("email", "")
        )
        if email not in ALLOWED_EMAILS:
            return False
    return within_window(commit, since_dt, now_dt)


def count_commits(token, repo_name, default_branch, since_dt, now_dt, since_iso):
    count = 0
    url = (
        f"{API_BASE}/repos/{USER}/{repo_name}/commits"
        f"?sha={default_branch}&since={since_iso}&per_page=100"
    )
    while url:
        try:
            data, headers = fetch_json(url, token)
        except ApiError as e:
            if e.code == 409:
                return count  # empty repository
            print(
                f"error fetching commits for {repo_name}: HTTP {e.code} {e.body}",
                file=sys.stderr,
            )
            sys.exit(1)
        for commit in data or []:
            if should_count(commit, since_dt, now_dt):
                count += 1
        url = next_page_url(headers.get("link", ""))
    return count


def format_ist(dt):
    tz = ZoneInfo("Asia/Kolkata")
    local = dt.astimezone(tz)
    return local.strftime("%d %b %Y, %I:%M %p") + " IST"


def get_grammar_line(readme_path):
    if os.path.exists(readme_path):
        with open(readme_path) as f:
            for line in f:
                line = line.rstrip("\n")
                if re.match(r"^<!-- readme-grammar-pass: .* -->$", line):
                    return line
    return "<!-- readme-grammar-pass: 2026-12-22 -->"


def build_readme(repo_counts, grammar_line, now):
    lines = ["## Recent commits (last 48 hours)", ""]
    if repo_counts:
        lines += ["| Repository | Commits |", "| --- | ---: |"]
        for name, count in repo_counts:
            lines.append(
                f"| [{name}](https://github.com/vishivishvish/{name}) | {count} |"
            )
        lines += ["", f"_Last updated: {format_ist(now)}_", ""]
    else:
        lines += [
            "No commits to public repositories in the last 48 hours.",
            "",
            f"_Last updated: {format_ist(now)}_",
            "",
        ]
    lines += [
        "**say hi:** [X (@vishivishx)](https://x.com/vishivishx) "
        "· [LinkedIn](https://linkedin.com/in/vishnu-subramanian-iyer)",
        "",
        grammar_line,
    ]
    return "\n".join(lines) + "\n"


def main():
    token = get_github_token()
    now = now_utc()
    since_dt = now - timedelta(hours=SINCE_WINDOW_HOURS)
    since_iso = iso_utc(since_dt)

    repos = list_repos(token)
    repo_counts = []
    for repo in repos:
        name = repo["name"]
        default_branch = repo.get("default_branch") or "main"
        count = count_commits(
            token, name, default_branch, since_dt, now, since_iso
        )
        if count > 0:
            repo_counts.append((name, count))

    repo_counts.sort(key=lambda x: (-x[1], x[0]))

    grammar_line = get_grammar_line("README.md")
    readme = build_readme(repo_counts, grammar_line, now)
    with open("README.md", "w") as f:
        f.write(readme)

    total = sum(c for _, c in repo_counts)
    print(
        f"scanned {len(repos)} repos; {len(repo_counts)} with commits; "
        f"{total} total commits; rate limit remaining: {LAST_RATE_LIMIT_REMAINING}"
    )


if __name__ == "__main__":
    main()
