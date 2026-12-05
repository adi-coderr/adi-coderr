#!/usr/bin/env python3
"""
Builds the GitHub streak card (total contributions, current streak,
longest streak) from the GraphQL contribution calendar and writes it to
assets/streak.svg.

Generating the card here, instead of embedding a third-party card service,
means it updates every time the workflow runs and isn't stuck behind that
service's 24-hour cache or rate limits.
"""

import os
import sys
import json
import datetime as dt
import urllib.request
import urllib.error
from html import escape

GRAPHQL_URL = "https://api.github.com/graphql"
TOKEN = os.environ.get("GITHUB_TOKEN", "")
USERNAME = os.environ.get("GITHUB_USERNAME", "") or "adi-coderr"
OUTPUT = os.path.join(os.environ.get("GITHUB_WORKSPACE", "."), "assets", "streak.svg")

# Card colours: black background with blue / purple / teal accents
BG = "#000000"
DIVIDER = "#2A2E3F"
BLUE = "#70A5FD"
PURPLE = "#BF91F3"
TEAL = "#38BDAE"
FONT = "'Segoe UI', Ubuntu, 'Helvetica Neue', sans-serif"


class FetchError(Exception):
    """Raised when contribution data can't be fetched."""


def graphql(query, variables=None):
    """Run a GraphQL query and return its data. Raises FetchError on failure."""
    if not TOKEN:
        raise FetchError("GITHUB_TOKEN is not set (the GraphQL API requires a token).")
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    req = urllib.request.Request(
        GRAPHQL_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "streak-card-bot",
        },
    )
    try:
        with urllib.request.urlopen(req) as resp:
            payload = json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        raise FetchError(f"GraphQL request failed: {e.code} {e.reason}") from e
    except urllib.error.URLError as e:
        raise FetchError(f"Network error: {e.reason}") from e
    except json.JSONDecodeError as e:
        raise FetchError(f"Invalid JSON from GraphQL API: {e}") from e

    if payload.get("errors"):
        raise FetchError(f"GraphQL errors: {payload['errors']}")
    if not payload.get("data"):
        raise FetchError("GraphQL response has no data.")
    return payload["data"]


def fetch_contribution_days(username, today):
    """Return {date: count} for every day from account creation to today."""
    data = graphql(
        """
        query($login: String!) {
          user(login: $login) {
            createdAt
            contributionsCollection { contributionYears }
          }
        }
        """,
        {"login": username},
    )
    user = data.get("user")
    if not user:
        raise FetchError(f"User {username!r} not found.")

    years = sorted(user["contributionsCollection"]["contributionYears"])
    if not years:
        return {}

    # One query, one aliased contributionsCollection per year (max span is 1 year)
    now_iso = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    parts = []
    for y in years:
        to = now_iso if y == today.year else f"{y}-12-31T23:59:59Z"
        parts.append(
            f'y{y}: contributionsCollection(from: "{y}-01-01T00:00:00Z", to: "{to}") '
            "{ contributionCalendar { weeks { contributionDays { date contributionCount } } } }"
        )
    query = "query($login: String!) { user(login: $login) { " + " ".join(parts) + " } }"
    data = graphql(query, {"login": username})

    days = {}
    for y in years:
        weeks = data["user"][f"y{y}"]["contributionCalendar"]["weeks"]
        for week in weeks:
            for day in week["contributionDays"]:
                d = dt.date.fromisoformat(day["date"])
                if d <= today:
                    days[d] = day["contributionCount"]
    return days


def compute_stats(days, today):
    """Compute total, current streak and longest streak from {date: count}."""
    total = sum(days.values())
    active = sorted(d for d, c in days.items() if c > 0)
    first = active[0] if active else None

    # Longest streak: longest run of consecutive days with contributions
    longest = (0, None, None)
    run_start = prev = None
    for d in active:
        if prev is None or d - prev != dt.timedelta(days=1):
            run_start = d
        length = (d - run_start).days + 1
        if length > longest[0]:
            longest = (length, run_start, d)
        prev = d

    # Current streak: ends today, or yesterday if nothing has been done yet today
    end = today if days.get(today, 0) > 0 else today - dt.timedelta(days=1)
    start = end
    while days.get(start, 0) > 0:
        start -= dt.timedelta(days=1)
    length = (end - start).days
    current = (length, start + dt.timedelta(days=1), end) if length else (0, None, None)

    return {"total": total, "first": first, "current": current, "longest": longest}


def fmt_date(d, today):
    s = f"{d.strftime('%b')} {d.day}"
    return s if d.year == today.year else f"{s}, {d.year}"


def fmt_range(start, end, today):
    if start is None:
        return "No streak yet"
    if start == end:
        return fmt_date(start, today)
    return f"{fmt_date(start, today)} - {fmt_date(end, today)}"


def render_svg(stats, today):
    total = f"{stats['total']:,}"
    total_range = f"{fmt_date(stats['first'], today)} - Present" if stats["first"] else "No contributions yet"

    cur_len, cur_start, cur_end = stats["current"]
    current_range = fmt_range(cur_start, cur_end, today) if cur_len else fmt_date(today, today)

    long_len, long_start, long_end = stats["longest"]
    longest_range = fmt_range(long_start, long_end, today)

    def text(x, y, value, size, color, weight=400):
        return (
            f'<text x="{x}" y="{y}" text-anchor="middle" fill="{color}" font-family="{FONT}" '
            f'font-size="{size}" font-weight="{weight}">{escape(value)}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="495" height="195" viewBox="0 0 495 195" role="img" aria-label="GitHub streak stats for {escape(USERNAME)}">
  <title>{escape(USERNAME)}: {escape(total)} contributions, current streak {cur_len} days, longest streak {long_len} days</title>
  <rect width="495" height="195" rx="4.5" fill="{BG}"/>
  <line x1="165" y1="28" x2="165" y2="170" stroke="{DIVIDER}" stroke-width="1"/>
  <line x1="330" y1="28" x2="330" y2="170" stroke="{DIVIDER}" stroke-width="1"/>
  {text(82.5, 80, total, 28, BLUE, 700)}
  {text(82.5, 116, "Total Contributions", 14, BLUE)}
  {text(82.5, 146, total_range, 12, TEAL)}
  <circle cx="247.5" cy="71" r="40" fill="none" stroke="{PURPLE}" stroke-width="5"/>
  {text(247.5, 81, str(cur_len), 28, PURPLE, 700)}
  {text(247.5, 140, "Current Streak", 14, PURPLE, 700)}
  {text(247.5, 166, current_range, 12, TEAL)}
  {text(412.5, 80, str(long_len), 28, BLUE, 700)}
  {text(412.5, 116, "Longest Streak", 14, BLUE)}
  {text(412.5, 146, longest_range, 12, TEAL)}
</svg>
"""


def main():
    today = dt.datetime.now(dt.timezone.utc).date()
    print(f"Fetching contribution calendar for @{USERNAME}...")
    try:
        days = fetch_contribution_days(USERNAME, today)
    except FetchError as e:
        print(e)
        print("Aborting without changing the streak card.")
        sys.exit(1)

    stats = compute_stats(days, today)
    print(
        f"   Total: {stats['total']}, current streak: {stats['current'][0]}, "
        f"longest streak: {stats['longest'][0]}"
    )

    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as f:
        f.write(render_svg(stats, today))
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
