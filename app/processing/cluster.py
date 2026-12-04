"""Group articles about the same event into Stories. Owner: Braden.

Average-linkage agglomerative clustering on character n-gram TF-IDF vectors
(cosine distance).
Articles from different providers about the same event end up in one Story,
which is what the summarizer cites from.
"""
import numpy as np
from sklearn.cluster import AgglomerativeClustering
from sklearn.metrics.pairwise import cosine_similarity

from app.models import Article, Story
from app.processing.text import article_text, cluster_vectorizer

# Cosine distance under which two articles count as the same story.
# Lower = stricter. 0.85 merged paraphrased same-event headlines with no false
# merges on a hand-made 16-headline test set; re-check on real data.
DISTANCE_THRESHOLD = 0.85
MAX_SOURCES_PER_STORY = 6


def _story(group: list[Article], vectors, rows: list[int]) -> Story:
    # Headline = the article closest to the cluster centroid (most representative).
    sub = vectors[rows]
    centroid = np.asarray(sub.mean(axis=0))
    best = int(np.argmax(cosine_similarity(sub, centroid).ravel()))
    order = [best] + [i for i in range(len(group)) if i != best]
    members = [group[i] for i in order][:MAX_SOURCES_PER_STORY]

    tags: list[str] = []
    for a in group:
        for t in [a.topic, *a.interests]:
            if t and t not in tags:
                tags.append(t)
    return Story(
        headline=members[0].title,
        article_ids=[a.id for a in members if a.id],
        tags=tags,
        # A story is "general" (shown to everyone) if any source came from a general feed.
        general=any(a.general for a in group),
    )


def cluster(articles: list[Article]) -> list[Story]:
    articles = [a for a in articles if a.title]
    if not articles:
        return []
    if len(articles) == 1:
        return [_story(articles, cluster_vectorizer().fit_transform([article_text(articles[0])]), [0])]

    vectors = cluster_vectorizer().fit_transform([article_text(a) for a in articles])
    labels = AgglomerativeClustering(
        n_clusters=None, metric="cosine", linkage="average",
        distance_threshold=DISTANCE_THRESHOLD,
    ).fit_predict(vectors.toarray())

    groups: dict[int, list[int]] = {}
    for row, label in enumerate(labels):
        groups.setdefault(int(label), []).append(row)

    stories = [_story([articles[r] for r in rows], vectors, rows) for rows in groups.values()]
    # Bigger stories (more outlets covering them) first; stable for equal sizes.
    stories.sort(key=lambda s: len(s.article_ids), reverse=True)
    return stories
