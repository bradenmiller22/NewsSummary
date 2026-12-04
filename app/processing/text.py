"""Shared text vectors for clustering and ranking. Owner: Braden.

TF-IDF over title + description. Runs locally (no API cost, no large model
download) and is good enough to group headlines about the same event.
The proposal named BGE-M3; swapping it in later only means replacing vectorize().
"""
import re

from sklearn.feature_extraction.text import TfidfVectorizer

from app.models import Article

_PROVIDER_TAIL = re.compile(r"\s*(\[\+\d+ chars\]|…|\.\.\.)\s*$")  # NewsAPI-style truncation markers


def clean(text: str) -> str:
    return _PROVIDER_TAIL.sub("", text or "").strip()


def article_text(a: Article) -> str:
    # Title counts twice: it's the most reliable signal across providers.
    return f"{a.title} {a.title} {clean(a.description)}"


def vectorizer() -> TfidfVectorizer:
    """Word TF-IDF: used for profile <-> story similarity in ranking."""
    return TfidfVectorizer(stop_words="english", sublinear_tf=True, ngram_range=(1, 2), min_df=1)


def cluster_vectorizer() -> TfidfVectorizer:
    """Character 3-5-gram TF-IDF: matches paraphrased headlines ("quake"/"Earthquake",
    "Cubs sign pitcher"/"Cubs land pitcher") far better than whole words."""
    return TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
