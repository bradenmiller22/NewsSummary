
"""ESPN scores for the morning brief and current conference/division standings."""
import logging
from datetime import date, timedelta

import httpx

from app import config
from app.models import GameResult

logger = logging.getLogger(__name__)

PATHS = {
    "nfl": "football/nfl",
    "nba": "basketball/nba",
    "mlb": "baseball/mlb",
    "ncaafb": "football/college-football",
}


def _espn(league: str, resource: str, params: dict) -> dict:
    """Fetch an ESPN resource, returning an empty dictionary on failure."""
    if league not in PATHS:
        return {}

    prefix = "apis/v2" if resource == "standings" else "apis/site/v2"
    url = (
        f"https://site.api.espn.com/{prefix}/sports/"
        f"{PATHS[league]}/{resource}"
    )

    try:
        response = httpx.get(url, params=params, timeout=15)
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else {}
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning(
            "ESPN %s %s unavailable (%s)",
            league,
            resource,
            type(exc).__name__,
        )
        return {}


def _score(value) -> int | None:
    """Convert an ESPN score to an integer, or None if unavailable."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def fetch_scores(league: str) -> list[GameResult]:
    """Fetch completed games from yesterday for a supported league."""
    if league not in PATHS:
        return []

    if config.OFFLINE_MODE:
        return [
            GameResult(
                league=league,
                home="Home Team",
                away="Away Team",
                home_score=24,
                away_score=17,
                status="final",
            )
        ]

    yesterday = date.today() - timedelta(days=1)
    params = {
        "dates": yesterday.strftime("%Y%m%d"),
        "limit": 200,
    }

    if league == "ncaafb":
        params["groups"] = 80  # FBS, including unranked teams

    data = _espn(league, "scoreboard", params)
    events = data.get("events", [])

    if not isinstance(events, list):
        return []

    games = []

    for event in events:
        if not isinstance(event, dict):
            continue

        competitions = event.get("competitions", [])
        if not isinstance(competitions, list):
            continue

        for match in competitions:
            if not isinstance(match, dict):
                continue

            status = match.get("status") or event.get("status") or {}
            if not isinstance(status, dict):
                continue

            status_type = status.get("type") or {}
            if not isinstance(status_type, dict):
                continue

            if not status_type.get("completed"):
                continue

            competitors = match.get("competitors", [])
            if not isinstance(competitors, list):
                continue

            sides = {
                side.get("homeAway"): side
                for side in competitors
                if isinstance(side, dict)
                and side.get("homeAway") in ("home", "away")
            }

            home = sides.get("home")
            away = sides.get("away")

            if not isinstance(home, dict) or not isinstance(away, dict):
                continue

            home_team = home.get("team") or {}
            away_team = away.get("team") or {}

            if not isinstance(home_team, dict) or not isinstance(away_team, dict):
                continue

            home_name = home_team.get("displayName")
            away_name = away_team.get("displayName")

            if not isinstance(home_name, str) or not home_name.strip():
                continue

            if not isinstance(away_name, str) or not away_name.strip():
                continue

            games.append(
                GameResult(
                    league=league,
                    home=home_name.strip(),
                    away=away_name.strip(),
                    home_score=_score(home.get("score")),
                    away_score=_score(away.get("score")),
                    status="final",
                )
            )

    return games


def fetch_standings(league: str) -> list[tuple[str, str]]:
    """Fetch standings, including nested conference and division groups."""
    if league not in PATHS or config.OFFLINE_MODE:
        return []

    rows = []

    def read_group(group):
        if not isinstance(group, dict):
            return

        label = group.get("name") or league.upper()
        standings = group.get("standings") or {}

        if isinstance(standings, dict):
            entries = standings.get("entries", [])

            if isinstance(entries, list):
                for index, entry in enumerate(entries, 1):
                    if not isinstance(entry, dict):
                        continue

                    team_data = entry.get("team") or {}
                    if not isinstance(team_data, dict):
                        continue

                    team = team_data.get("displayName")
                    if not isinstance(team, str) or not team.strip():
                        continue

                    stats_list = entry.get("stats", [])
                    stats = {}

                    if isinstance(stats_list, list):
                        for stat in stats_list:
                            if not isinstance(stat, dict):
                                continue
                            name = stat.get("name")
                            value = stat.get("displayValue")
                            if isinstance(name, str) and value is not None:
                                stats[name] = str(value)

                    record = stats.get("overall") or stats.get("summary")

                    if not record and stats.get("wins") and stats.get("losses"):
                        record = f"{stats['wins']}-{stats['losses']}"
                        if stats.get("ties") and stats["ties"] != "0":
                            record += f"-{stats['ties']}"

                    place = (
                        stats.get("playoffSeed")
                        or stats.get("rank")
                        or str(index)
                    )

                    description = (
                        f"{league.upper()} · {label} · {place}. {team}"
                    )

                    if record:
                        description += f" ({record})"

                    rows.append((team, description))

        children = group.get("children", [])
        if isinstance(children, list):
            for child in children:
                read_group(child)

    data = _espn(league, "standings", {})
    read_group(data)

    return rows
