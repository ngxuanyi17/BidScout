"""Lexical retrieval (TF-IDF). Chosen over embeddings: no extra vendor, transparent, and
government notices are keyword-dense (NAICS terms, product names, FAR clauses)."""
from __future__ import annotations

import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel


def rank_notices_for_profile(notices: pd.DataFrame, profile_text: str) -> pd.Series:
    """Similarity of each notice (title + description) to the company's capability text, 0-1."""
    docs = (notices["title"].fillna("") + ". " + notices["description"].fillna("").str[:4000]).tolist()
    if not docs:
        return pd.Series(dtype=float)
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), min_df=1, sublinear_tf=True)
    m = vec.fit_transform(docs + [profile_text])
    sims = linear_kernel(m[-1], m[:-1]).ravel()
    return pd.Series(sims, index=notices.index)


def search_chunks(chunks: list[dict], query: str, k: int = 5) -> list[dict]:
    if not chunks:
        return []
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
    m = vec.fit_transform([c["text"] for c in chunks] + [query])
    sims = linear_kernel(m[-1], m[:-1]).ravel()
    order = sims.argsort()[::-1][:k]
    return [{**chunks[i], "score": round(float(sims[i]), 3)} for i in order if sims[i] > 0]
