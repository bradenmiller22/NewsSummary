"""Turn preference answers into a validated UserProfile. Owner: Julian."""
import json
from typing import Any

from app import config, llm
from app.db import connect
from app.models import UserProfile

SYSTEM = """Convert the user's answers into JSON matching this schema exactly:
{"location": str, "teams": [str], "leagues": [str], "topics": [str],
 "depth": "brief"|"standard"|"deep", "leaning": str, "audio": bool}
Use official team and league names where possible. Preserve the user's stated
preferences; do not invent interests. Respond with one JSON object only."""


def _profile_fields(values: dict[str, Any]) -> dict[str, Any]:
    allowed = {"location", "teams", "leagues", "topics", "depth", "leaning", "audio"}
    return {key: value for key, value in values.items() if key in allowed and value is not None}


def build_profile(user_id: int, form_answers: dict) -> UserProfile:
    """Convert preference answers to a validated profile; the application owns user_id."""
    if config.OFFLINE_MODE:
        data = _profile_fields(form_answers)
    else:
        raw = llm.claude(json.dumps(_profile_fields(form_answers), ensure_ascii=False),
                        model=config.PROFILE_MODEL, system=SYSTEM, max_tokens=1200)
        data = json.loads(llm.strip_json(raw))
        if not isinstance(data, dict):
            raise ValueError("Preference model must return a JSON object.")
        data = _profile_fields(data)
    return UserProfile(user_id=user_id, **data)



def save_profile(profile: UserProfile, name: str = "") -> int:
    """Insert or update a user's serialized profile."""
    user_id = profile.user_id or None

    with connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO users (id, name, profile_json)
            VALUES (?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                profile_json = excluded.profile_json
            """,
            (user_id, name, profile.model_dump_json()),
        )
        return user_id if user_id is not None else cur.lastrowid



def load_profile(user_id: int) -> UserProfile | None:
    """Load and validate a saved profile, or return None when absent."""
    with connect() as conn:
        row = conn.execute("SELECT profile_json FROM users WHERE id = ?", (user_id,)).fetchone()
    return UserProfile.model_validate_json(row["profile_json"]) if row else None
