"""Tests for clustering, tagging, ranking, summarizer citations and fact-check parsing."""
import json

from app import config, llm
from app.db import connect
from app.models import Article, Story, UserProfile
from app.processing import cluster, tagging
from app.ranking import rank
from app.summarize import factcheck, summarizer


def art(i, title, desc="", topic="", interests=(), general=True):
    return Article(id=i, source="test", url=f"https://example.com/{i}", title=title,
                   description=desc, topic=topic, interests=list(interests), general=general)


def test_cluster_groups_same_event_and_separates_others():
    articles = [
        art(1, "Fed raises interest rates by a quarter point", "The Federal Reserve raised rates on Wednesday."),
        art(2, "Federal Reserve hikes interest rates a quarter point", "Fed officials voted to raise rates."),
        art(3, "Iowa Hawkeyes beat Nebraska in rivalry game", "Iowa won the Heroes Game on Friday."),
        art(4, "Hawkeyes top Nebraska in Heroes Game rivalry", "Iowa beat Nebraska.", topic="sports"),
        art(5, "New iPhone release date announced", "Apple announced the date."),
    ]
    stories = cluster.cluster(articles)
    groups = sorted(sorted(s.article_ids) for s in stories)
    assert groups == [[1, 2], [3, 4], [5]]
    hawks = next(s for s in stories if 3 in s.article_ids)
    assert "sports" in hawks.tags


def test_cluster_keeps_interests_and_general_flag():
    articles = [art(1, "Iowa City council votes on budget", interests=["local:iowa city, iowa"], general=False)]
    story, = cluster.cluster(articles)
    assert story.tags == ["local:iowa city, iowa"] and story.general is False


def test_tagging_regions_offline():
    stories = [Story(headline="a", tags=["state:iowa"]), Story(headline="b", tags=["world"]),
               Story(headline="c", tags=["business"])]
    assert [s.region for s in tagging.tag(stories, {})] == ["state", "international", "national"]


def test_tagging_uses_llm_labels(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)
    monkeypatch.setattr(llm, "claude", lambda *a, **k: '```json\n{"1": {"region": "international", "topics": ["politics", "bogus"]}}\n```')
    story, = tagging.tag([Story(headline="UK election results")], {})
    assert story.region == "international" and story.tags == ["politics"]


def test_rank_prefers_interests_and_skips_other_users_stories():
    stories = [
        Story(id=1, headline="Stock markets close mixed", tags=["business"], article_ids=[1]),
        Story(id=2, headline="Chicago Cubs sign a pitcher", tags=["sports", "chicago cubs"], article_ids=[2], general=False),
        Story(id=3, headline="Yankees trade rumors", tags=["sports", "new york yankees"], article_ids=[3], general=False),
    ]
    ranked = rank.rank(stories, UserProfile(user_id=1, teams=["Chicago Cubs"]), limit=5)
    ids = [r.story.id for r in ranked]
    assert ids[0] == 2 and 3 not in ids and 1 in ids


def test_feedback_changes_ranking():
    a = Story(headline="Tech company launches new chip", tags=["technology"], article_ids=[1])
    b = Story(headline="Senate debates spending bill", tags=["politics"], article_ids=[2])
    with connect() as conn:
        for s in (a, b):
            s.id = conn.execute("INSERT INTO stories (headline, tags_json, run_date) VALUES (?, ?, '2026-12-01')",
                                (s.headline, json.dumps(s.tags))).lastrowid
        conn.executemany("INSERT INTO feedback (user_id, story_id, value) VALUES (1, ?, ?)",
                         [(b.id, 1), (b.id, 1), (a.id, -1)])
    ranked = rank.rank([a, b], UserProfile(user_id=1), limit=2)
    assert [r.story.id for r in ranked] == [b.id, a.id]


def test_rank_diversity_cap():
    stories = [Story(id=i, headline=f"Game {i} recap", tags=["sports"], article_ids=[i]) for i in range(10)]
    stories.append(Story(id=99, headline="Budget news", tags=["business"], article_ids=[99]))
    ranked = rank.rank(stories, UserProfile(user_id=1, topics=["sports"]), limit=5)
    assert sum(r.story.tags[0] == "sports" for r in ranked) == 2 and ranked[-1].story.id == 99


def test_summary_lists_only_cited_sources(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)
    monkeypatch.setattr(llm, "claude", lambda *a, **k: "Rates rose a quarter point [2].")
    sources = [art(1, "One"), art(2, "Two")]
    s = summarizer.summarize(Story(id=1, headline="x"), sources, UserProfile(user_id=1))
    assert [c.article_id for c in s.citations] == [2]


def test_factcheck_claims_force_fail_and_bad_json_flags(monkeypatch):
    monkeypatch.setattr(config, "OFFLINE_MODE", False)
    monkeypatch.setattr(llm, "openai_chat", lambda *a, **k: '{"passed": true, "unsupported_claims": ["rose by half a point"]}')
    r = factcheck.check("summary", "source")
    assert not r.passed and r.unsupported_claims == ["rose by half a point"]
    monkeypatch.setattr(llm, "openai_chat", lambda *a, **k: "not json")
    assert not factcheck.check("summary", "source").passed


def test_feedback_one_vote_per_story_and_undo():
    from fastapi.testclient import TestClient
    from app.web.main import app

    with TestClient(app) as client:
        post = lambda v: client.post("/feedback", data={"story_id": 5, "value": v},
                                     headers={"Accept": "application/json"}).json()
        assert post(1) == {"story_id": 5, "value": 1}
        assert post(-1)["value"] == -1
        with connect() as conn:
            assert [r[0] for r in conn.execute("SELECT value FROM feedback WHERE story_id = 5")] == [-1]
        assert post(0)["value"] == 0
        with connect() as conn:
            assert conn.execute("SELECT COUNT(*) FROM feedback").fetchone()[0] == 0


def test_cite_links_escapes_text_and_links_numbers():
    from app.models import Citation
    from app.web.main import cite_links

    html = str(cite_links("<b>x</b> rose [1][2].", [Citation(n=1, article_id=1, url="https://a", title="A"),
                                                    Citation(n=2, article_id=2, url="https://b", title="B")]))
    assert "&lt;b&gt;" in html and 'href="https://a"' in html and 'href="https://b"' in html
    assert "rose<sup" in html
