"""Rank stories for one user. Owner: Braden.

score = W_MATCH    * (# of the user's interests the story was collected for / matches)
      + W_SIM      * cosine(profile text, story text)          (TF-IDF)
      + W_COVERAGE * log(1 + # of outlets covering the story)  (importance)
      + W_FEEDBACK * learned preference for the story's tags   (likes/dislikes)

Stories collected only for someone else's interests are skipped. A per-tag
cap keeps one topic from taking over the whole digest.
"""
import json
import math

from sklearn.metrics.pairwise import cosine_similarity

from app import config
from app.collection.interests import normalized, profile_searches
from app.db import connect
from app.models import RankedStory, Story, UserProfile
from app.processing.text import vectorizer

W_MATCH = 2.0
W_SIM = 1.5
W_COVERAGE = 0.5
W_FEEDBACK = 1.0
MAX_PER_TAG_FRACTION = 0.4
FEEDBACK_DAYS = 30


def profile_tags(profile: UserProfile) -> set[str]:
    tags = {s.tag for s in profile_searches(profile)}
    tags |= {normalized(t) for t in profile.topics}
    return tags


def profile_text(profile: UserProfile) -> str:
    return " ".join([*profile.topics, *profile.teams, *profile.leagues, profile.location])


def feedback_weights(user_id: int) -> dict[str, float]:
    """Per-tag preference in [-1, 1] from the user's recent likes/dislikes."""
    totals: dict[str, list[int]] = {}
    with connect() as conn:
        rows = conn.execute(
            f"""SELECT f.value, s.tags_json FROM feedback f JOIN stories s ON s.id = f.story_id
                WHERE f.user_id = ? AND f.created_at >= datetime('now', '-{FEEDBACK_DAYS} days')""",
            (user_id,),
        ).fetchall()
    for row in rows:
        for t in json.loads(row["tags_json"] or "[]"):
            score, count = totals.get(t, [0, 0])
            totals[t] = [score + row["value"], count + 1]
    # +2 in the denominator so one click nudges rather than dominates.
    return {t: score / (count + 2) for t, (score, count) in totals.items()}


def rank(stories: list[Story], profile: UserProfile,
         limit: int = config.STORIES_PER_DIGEST) -> list[RankedStory]:
    wanted = profile_tags(profile)
    candidates = [s for s in stories if s.general or wanted & set(s.tags)]
    if not candidates:
        return []

    texts = [f"{s.headline} {' '.join(s.tags)}" for s in candidates]
    query = profile_text(profile)
    if query.strip():
        vec = vectorizer().fit(texts + [query])
        sims = cosine_similarity(vec.transform([query]), vec.transform(texts)).ravel()
    else:
        sims = [0.0] * len(candidates)

    prefs = feedback_weights(profile.user_id)

    ranked = []
    for s, sim in zip(candidates, sims):
        matches = len(wanted & set(s.tags))
        fb = [prefs[t] for t in s.tags if t in prefs]
        score = (W_MATCH * min(matches, 2)
                 + W_SIM * float(sim)
                 + W_COVERAGE * math.log1p(len(s.article_ids))
                 + W_FEEDBACK * (sum(fb) / len(fb) if fb else 0.0))
        ranked.append(RankedStory(story=s, score=round(score, 4)))
    ranked.sort(key=lambda r: r.score, reverse=True)

    # Diversity: no single primary tag fills more than ~40% of the digest.
    cap = max(1, math.ceil(limit * MAX_PER_TAG_FRACTION))
    picked, per_tag = [], {}
    for r in ranked:
        primary = r.story.tags[0] if r.story.tags else ""
        if per_tag.get(primary, 0) >= cap:
            continue
        per_tag[primary] = per_tag.get(primary, 0) + 1
        picked.append(r)
        if len(picked) == limit:
            break
    return picked
