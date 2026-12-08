import pytest

from app import config, llm
from app.models import Depth
from app.preferences.profile import build_profile, load_profile, save_profile


def test_build_profile_offline_uses_form_answers_and_user_id():
    profile = build_profile(7, {"location": "Iowa City, IA", "teams": ["Iowa Hawkeyes"],
                                "depth": "deep", "audio": False, "user_id": 999,
                                "unexpected": "ignored"})
    assert profile.user_id == 7
    assert profile.location == "Iowa City, IA"
    assert profile.teams == ["Iowa Hawkeyes"]
    assert profile.depth == Depth.deep
    assert profile.audio is False


def test_build_profile_parses_fenced_model_json(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)
    monkeypatch.setattr(llm, "claude", lambda *a, **k:
        ' ```json\n{"location":"Chicago","teams":["Cubs"],"depth":"brief","audio":true}\n``` ')
    profile = build_profile(12, {"location": "Chicago"})
    assert profile.user_id == 12 and profile.teams == ["Cubs"]
    assert profile.depth == Depth.brief and profile.audio is True


def test_build_profile_rejects_invalid_model_output(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)
    monkeypatch.setattr(llm, "claude", lambda *a, **k: "not json")
    with pytest.raises(ValueError):
        build_profile(1, {})


def test_profile_storage_roundtrip():
    profile = build_profile(3, {"teams": ["Chicago Cubs"], "audio": True})
    save_profile(profile, "Test User")
    loaded = load_profile(3)
    assert loaded is not None and loaded.model_dump() == profile.model_dump()


def test_missing_profile_returns_none():
    assert load_profile(404) is None

def test_preferences_web_route_uses_profile_builder(monkeypatch):
    from app.web import main as web_main
    from app.models import UserProfile

    captured = {}

    def fake_build_profile(user_id, answers):
        captured["user_id"] = user_id
        captured["answers"] = answers
        return UserProfile(user_id=user_id, **answers)

    def fake_save_profile(profile):
        captured["profile"] = profile

    monkeypatch.setattr(web_main, "build_profile", fake_build_profile)
    monkeypatch.setattr(web_main, "save_profile", fake_save_profile)

    response = web_main.preferences_submit(
        location="Iowa City, IA",
        teams="Iowa Hawkeyes, Chicago Cubs",
        leagues="NFL, MLB",
        topics="technology, business",
        depth=Depth.deep,
        leaning="balanced",
        audio=True,
    )

    assert response.status_code == 303
    assert captured["answers"]["teams"] == ["Iowa Hawkeyes", "Chicago Cubs"]
    assert captured["answers"]["topics"] == ["technology", "business"]
    assert captured["profile"].user_id == captured["user_id"]
    assert captured["profile"].audio is True
