
"""Find YouTube highlight videos for completed games.

YouTube Data API search costs 100 quota units per call, so search once
per relevant game rather than once per user.
"""
import logging

import httpx

from app import config
from app.models import GameResult, Highlight

logger = logging.getLogger(__name__)

SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
REQUEST_TIMEOUT = 20


def find_highlights(
    game: GameResult,
    max_results: int = 1,
) -> list[Highlight]:
    """Return available highlights without interrupting the daily digest."""
    if config.OFFLINE_MODE or not config.YOUTUBE_API_KEY:
        return []

    if max_results <= 0:
        return []

    # YouTube's API allows a maximum of 50 results per request.
    max_results = min(max_results, 50)

    params = {
        "part": "snippet",
        "q": f"{game.away} vs {game.home} highlights",
        "type": "video",
        "maxResults": max_results,
        "key": config.YOUTUBE_API_KEY,
    }

    try:
        response = httpx.get(
            SEARCH_URL,
            params=params,
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning(
            "YouTube highlights unavailable for %s vs %s (%s)",
            game.away,
            game.home,
            type(exc).__name__,
        )
        return []

    if not isinstance(data, dict):
        return []

    highlights = []

    for item in data.get("items", []):
        if not isinstance(item, dict):
            continue

        snippet = item.get("snippet")
        video_id = item.get("id", {}).get("videoId") if isinstance(
            item.get("id"), dict
        ) else None

        if not isinstance(snippet, dict) or not video_id:
            continue

        title = snippet.get("title")
        if not isinstance(title, str) or not title.strip():
            continue

        highlights.append(
            Highlight(
                title=title.strip(),
                url=f"https://www.youtube.com/watch?v={video_id}",
                team=game.home,
            )
        )

    return highlights
