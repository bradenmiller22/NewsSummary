
import httpx

from app import config
from app.models import GameResult
from app.sports import highlights


def sample_game():
    return GameResult(
        league="ncaafb",
        home="Iowa Hawkeyes",
        away="Iowa State Cyclones",
        home_score=20,
        away_score=17,
        status="final",
    )


def test_highlights_disabled_in_offline_mode(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", True)
    monkeypatch.setattr(config, "YOUTUBE_API_KEY", "test-key")

    assert highlights.find_highlights(sample_game()) == []


def test_highlights_missing_api_key(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)
    monkeypatch.setattr(config, "YOUTUBE_API_KEY", "")

    assert highlights.find_highlights(sample_game()) == []


def test_highlights_returns_valid_videos(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)
    monkeypatch.setattr(config, "YOUTUBE_API_KEY", "test-key")

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "items": [
                    {
                        "snippet": {"title": "Iowa game highlights"},
                        "id": {"videoId": "abc123"},
                    }
                ]
            }

    monkeypatch.setattr(
        highlights.httpx,
        "get",
        lambda *args, **kwargs: FakeResponse(),
    )

    result = highlights.find_highlights(sample_game())

    assert len(result) == 1
    assert result[0].title == "Iowa game highlights"
    assert result[0].url == "https://www.youtube.com/watch?v=abc123"
    assert result[0].team == "Iowa Hawkeyes"


def test_highlights_handles_api_errors(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)
    monkeypatch.setattr(config, "YOUTUBE_API_KEY", "test-key")

    def failed_request(*args, **kwargs):
        raise httpx.TimeoutException("Request timed out")

    monkeypatch.setattr(highlights.httpx, "get", failed_request)

    assert highlights.find_highlights(sample_game()) == []


def test_highlights_skips_malformed_videos(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)
    monkeypatch.setattr(config, "YOUTUBE_API_KEY", "test-key")

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "items": [
                    {"snippet": {"title": "Missing video ID"}, "id": {}},
                    {
                        "snippet": {"title": "Valid video"},
                        "id": {"videoId": "valid123"},
                    },
                ]
            }

    monkeypatch.setattr(
        highlights.httpx,
        "get",
        lambda *args, **kwargs: FakeResponse(),
    )

    result = highlights.find_highlights(sample_game())

    assert len(result) == 1
    assert result[0].title == "Valid video"


def test_highlights_rejects_zero_results(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)
    monkeypatch.setattr(config, "YOUTUBE_API_KEY", "test-key")

    assert highlights.find_highlights(sample_game(), max_results=0) == []

from app.collection import espn


def test_espn_fetch_scores_parses_completed_games(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)

    monkeypatch.setattr(
        espn,
        "_espn",
        lambda *args, **kwargs: {
            "events": [
                {
                    "competitions": [
                        {
                            "status": {"type": {"completed": True}},
                            "competitors": [
                                {
                                    "homeAway": "home",
                                    "team": {"displayName": "Iowa"},
                                    "score": "20",
                                },
                                {
                                    "homeAway": "away",
                                    "team": {"displayName": "Iowa State"},
                                    "score": "17",
                                },
                            ],
                        }
                    ]
                }
            ]
        },
    )

    games = espn.fetch_scores("ncaafb")

    assert len(games) == 1
    assert games[0].home == "Iowa"
    assert games[0].away == "Iowa State"
    assert games[0].home_score == 20
    assert games[0].away_score == 17


def test_espn_fetch_scores_skips_incomplete_games(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)

    monkeypatch.setattr(
        espn,
        "_espn",
        lambda *args, **kwargs: {
            "events": [
                {
                    "competitions": [
                        {
                            "status": {"type": {"completed": False}},
                            "competitors": [],
                        }
                    ]
                }
            ]
        },
    )

    assert espn.fetch_scores("nfl") == []


def test_espn_fetch_scores_handles_malformed_response(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)

    monkeypatch.setattr(
        espn,
        "_espn",
        lambda *args, **kwargs: {"events": None},
    )

    assert espn.fetch_scores("nba") == []


def test_espn_fetch_scores_handles_missing_scores(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)

    monkeypatch.setattr(
        espn,
        "_espn",
        lambda *args, **kwargs: {
            "events": [
                {
                    "competitions": [
                        {
                            "status": {"type": {"completed": True}},
                            "competitors": [
                                {
                                    "homeAway": "home",
                                    "team": {"displayName": "Iowa"},
                                },
                                {
                                    "homeAway": "away",
                                    "team": {"displayName": "Nebraska"},
                                    "score": "not available",
                                },
                            ],
                        }
                    ]
                }
            ]
        },
    )

    games = espn.fetch_scores("ncaafb")

    assert len(games) == 1
    assert games[0].home_score is None
    assert games[0].away_score is None


def test_espn_fetch_standings_formats_records(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)

    monkeypatch.setattr(
        espn,
        "_espn",
        lambda *args, **kwargs: {
            "name": "Big Ten",
            "standings": {
                "entries": [
                    {
                        "team": {"displayName": "Iowa"},
                        "stats": [
                            {"name": "wins", "displayValue": "8"},
                            {"name": "losses", "displayValue": "4"},
                        ],
                    }
                ]
            },
        },
    )

    rows = espn.fetch_standings("ncaafb")

    assert len(rows) == 1
    assert rows[0][0] == "Iowa"
    assert "8-4" in rows[0][1]
    assert "·" in rows[0][1]


def test_espn_fetch_standings_handles_malformed_data(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)

    monkeypatch.setattr(
        espn,
        "_espn",
        lambda *args, **kwargs: {"standings": None, "children": None},
    )

    assert espn.fetch_standings("nfl") == []
