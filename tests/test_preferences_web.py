from fastapi.testclient import TestClient

from app.models import UserProfile
from app.preferences.profile import load_profile


def test_preferences_form_saves_profile_through_builder():
    from app.web.main import app

    client = TestClient(app)
    response = client.post("/preferences", data={
        "location": "Iowa City, IA",
        "teams": "Iowa Hawkeyes, Chicago Cubs",
        "leagues": "ncaafb, mlb",
        "topics": "technology, local news",
        "depth": "deep",
        "leaning": "balanced",
        "audio": "true",
    }, follow_redirects=False)

    assert response.status_code == 303
    profile = load_profile(1)
    assert isinstance(profile, UserProfile)
    assert profile.location == "Iowa City, IA"
    assert profile.teams == ["Iowa Hawkeyes", "Chicago Cubs"]
    assert profile.depth.value == "deep"
    assert profile.audio is True
