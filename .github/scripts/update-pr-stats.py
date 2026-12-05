#!/usr/bin/env python3
"""
Fetches PR stats for the authenticated GitHub user and updates README.md
with a table showing merged and open PRs per repository.
"""

import os
import re
import sys
import json
import urllib.request
import urllib.error

GITHUB_API = "https://api.github.com"
TOKEN = os.environ.get("GITHUB_TOKEN", "")
USERNAME = os.environ.get("GITHUB_USERNAME", "") or "adi-coderr"

HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "pr-stats-bot",
}
if TOKEN:
    HEADERS["Authorization"] = f"Bearer {TOKEN}"

# Markers in README.md
START_MARKER = "<!-- PR-STATS:START -->"
END_MARKER = "<!-- PR-STATS:END -->"


class FetchError(Exception):
    """Raised when the GitHub API can't be reached or returns an error."""


def gh_request(url):
    """Make a GET request to the GitHub API and return parsed JSON.

    Raises FetchError on any failure, so partial or empty data is never
    written to the README.
    """
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        raise FetchError(f"Error fetching {url}: {e.code} {e.reason}") from e
    except urllib.error.URLError as e:
        raise FetchError(f"Network error fetching {url}: {e.reason}") from e
    except json.JSONDecodeError as e:
        raise FetchError(f"Invalid JSON from {url}: {e}") from e


def fetch_all_search_results(query):
    """Paginate through all results from the GitHub Search API."""
    results = []
    page = 1
    while True:
        url = f"{GITHUB_API}/search/issues?q={query}&page={page}&per_page=100"
        data = gh_request(url)
        if not isinstance(data, dict):
            raise FetchError(f"Unexpected response from {url}")
        items = data.get("items", [])
        results.extend(items)
        total = data.get("total_count", 0)
        if len(results) >= total or len(items) < 100:
            break
        page += 1
    return results


def get_pr_stats(username):
    """
    Fetch all PRs authored by the user across all of GitHub.
    Returns a dict: { "owner/repo": {"merged": N, "open": N} }
    """
    stats = {}

    # Fetch merged PRs
    merged_prs = fetch_all_search_results(f"type:pr+author:{username}+is:public+is:merged")

    for pr in merged_prs:
        repo_url = pr.get("repository_url", "")
        # repository_url looks like https://api.github.com/repos/owner/repo
        repo_name = "/".join(repo_url.split("/")[-2:])
        if repo_name not in stats:
            stats[repo_name] = {"merged": 0, "open": 0}
        stats[repo_name]["merged"] += 1

    # Fetch open PRs
    open_prs = fetch_all_search_results(f"type:pr+author:{username}+is:public+is:open")

    for pr in open_prs:
        repo_url = pr.get("repository_url", "")
        repo_name = "/".join(repo_url.split("/")[-2:])
        if repo_name not in stats:
            stats[repo_name] = {"merged": 0, "open": 0}
        stats[repo_name]["open"] += 1

    return stats


def build_table(stats, username=""):
    """Build a markdown table from the PR stats dict."""
    if not stats:
        return "_No pull requests found yet. Start contributing!_\n"

    # Sort repos: most total PRs first
    sorted_repos = sorted(
        stats.items(), key=lambda x: x[1]["merged"] + x[1]["open"], reverse=True
    )

    lines = []
    lines.append("| Repository | Merged | Open |")
    lines.append("|:-----------|-------:|-----:|")

    user_query = f"+author:{username}" if username else ""

    for repo, counts in sorted_repos:
        repo_link = f"[{repo}](https://github.com/{repo})"
        merged_count = counts["merged"]
        open_count = counts["open"]

        merged_cell = (
            f"[{merged_count}](https://github.com/{repo}/pulls?q=is:pr{user_query}+is:merged)"
            if merged_count > 0
            else "0"
        )
        open_cell = (
            f"[{open_count}](https://github.com/{repo}/pulls?q=is:pr{user_query}+is:open)"
            if open_count > 0
            else "0"
        )
        lines.append(f"| {repo_link} | {merged_cell} | {open_cell} |")

    # Summary row
    total_merged = sum(c["merged"] for c in stats.values())
    total_open = sum(c["open"] for c in stats.values())

    total_merged_cell = (
        f"[{total_merged}](https://github.com/search?q=is:pr{user_query}+is:merged&type=pullrequests)"
        if total_merged > 0
        else "0"
    )
    total_open_cell = (
        f"[{total_open}](https://github.com/search?q=is:pr{user_query}+is:open&type=pullrequests)"
        if total_open > 0
        else "0"
    )
    lines.append(f"| **Total** | **{total_merged_cell}** | **{total_open_cell}** |")

    return "\n".join(lines) + "\n"


def update_readme(table_content):
    """Replace content between markers in README.md."""
    readme_path = os.path.join(os.environ.get("GITHUB_WORKSPACE", "."), "README.md")

    with open(readme_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Build the replacement block
    replacement = f"{START_MARKER}\n{table_content}{END_MARKER}"

    pattern = re.compile(
        re.escape(START_MARKER) + r".*?" + re.escape(END_MARKER),
        re.DOTALL,
    )

    if pattern.search(content):
        # Use a function so the replacement text is inserted literally
        new_content = pattern.sub(lambda _: replacement, content, count=1)
    else:
        # If markers don't exist, append before the end of file
        new_content = content.rstrip() + f"\n\n{replacement}\n"

    with open(readme_path, "w", encoding="utf-8") as f:
        f.write(new_content)

    print("README.md updated successfully!")


def main():
    print(f"Fetching PR stats for @{USERNAME}...")
    try:
        stats = get_pr_stats(USERNAME)
    except FetchError as e:
        print(e)
        print("Aborting without changing README.md.")
        sys.exit(1)
    print(f"   Found PRs across {len(stats)} repositories.")

    table = build_table(stats, USERNAME)
    print("\nGenerated table:\n")
    print(table)

    update_readme(table)


if __name__ == "__main__":
    main()
