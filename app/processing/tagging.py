"""Tag stories with topic and region. Owner: Braden.

- Region comes from how the article was collected when we know it
  (state:/local: searches), otherwise from the LLM.
- Topics come from one batched Claude Haiku call per run (cheap: one call
  for ~40 headlines), with the provider's own category as the offline fallback.
"""
import json
import logging

from app import config, llm
from app.models import Article, Story

logger = logging.getLogger(__name__)

REGIONS = ["international", "national", "state", "local"]
TOPICS = ["world", "politics", "business", "technology", "science", "health",
          "sports", "entertainment", "crime", "weather", "other"]
BATCH = 40

SYSTEM = f"""You label news headlines for a US news digest.
For each numbered headline return its region and 1-2 topics.
region: "international" (mainly about other countries) or "national" (US-wide).
topics: choose only from {TOPICS}.
Respond with JSON only: {{"1": {{"region": "...", "topics": ["..."]}}, "2": ...}}"""


def _known_region(story: Story) -> str:
    if any(t.startswith("local:") for t in story.tags):
        return "local"
    if any(t.startswith("state:") for t in story.tags):
        return "state"
    return ""


def _llm_labels(stories: list[Story]) -> dict[int, dict]:
    labels: dict[int, dict] = {}
    for start in range(0, len(stories), BATCH):
        chunk = stories[start:start + BATCH]
        prompt = "\n".join(f"{i}. {s.headline}" for i, s in enumerate(chunk, start=1))
        try:
            raw = llm.claude(prompt, model=config.PROFILE_MODEL, system=SYSTEM, max_tokens=4000)
            data = json.loads(llm.strip_json(raw))
        except Exception as exc:  # tagging is best-effort; never fail the daily run
            logger.warning("Tagging batch failed (%s); using provider categories", type(exc).__name__)
            continue
        for key, value in data.items():
            if str(key).isdigit() and 1 <= int(key) <= len(chunk) and isinstance(value, dict):
                labels[start + int(key) - 1] = value
    return labels


def tag(stories: list[Story], articles: dict[int, Article]) -> list[Story]:
    labels = {} if config.OFFLINE_MODE else _llm_labels(stories)

    for i, s in enumerate(stories):
        label = labels.get(i, {})
        for topic in label.get("topics", []):
            if topic in TOPICS and topic not in s.tags:
                s.tags.append(topic)

        region = _known_region(s) or label.get("region", "")
        if region not in REGIONS:
            region = "international" if "world" in s.tags else "national"
        s.region = region
    return stories
