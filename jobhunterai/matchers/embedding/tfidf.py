"""Dependency-free lexical TF-IDF cosine similarity.

This is the V1 default semantic component. It requires no third-party packages
(pure stdlib), so the app always works locally with zero install friction and
negligible memory — aligned with the 8 GB / no-mandatory-download constraint.

It compares two texts with sublinear TF weighting, English stopword removal and
cosine similarity. IDF is computed treating the two inputs as a 2-document
corpus, which down-weights terms common to both. An optional richer backend
(MiniLM-ONNX) can replace this behind ``EmbeddingBackend`` later.
"""

from __future__ import annotations

import math
from collections import Counter

from jobhunterai.domain.vocab import normalize_text
from jobhunterai.matchers.embedding.base import EmbeddingBackend

# Small English stoplist (kept minimal; tech tokens are never stopwords).
_STOPWORDS = frozenset(
    """a an and are as at be by for from has have in is it its of on or that the
    to with will you your we our they their this these those an be been being can
    could should would may might must do does did not no nor so than then there
    here when where which who whom why how all any both each few more most other
    some such only own same too very s t can just into out up down off over under
    again further once about against between during before after above below role
    work working team teams ability strong good excellent including etc within""".split()
)


def _tokens(text: str) -> list[str]:
    norm = normalize_text(text)
    out: list[str] = []
    for tok in norm.split():
        if tok in _STOPWORDS:
            continue
        # keep tech tokens with symbols (c++, ci/cd) or words of length >= 2
        if len(tok) >= 2 or any(c in tok for c in "+#/."):
            out.append(tok)
    return out


class TfidfBackend(EmbeddingBackend):
    name = "tfidf-lite"

    def similarity(self, text_a: str, text_b: str) -> float:
        ta, tb = _tokens(text_a), _tokens(text_b)
        if not ta or not tb:
            return 0.0

        ca, cb = Counter(ta), Counter(tb)
        vocab = set(ca) | set(cb)

        # IDF over the 2-doc corpus: df is 1 or 2 → idf in {log(2/1), log(2/2)+..}
        # smoothed so shared terms still carry a little weight.
        def idf(term: str) -> float:
            df = (1 if term in ca else 0) + (1 if term in cb else 0)
            return math.log((1 + 2) / (1 + df)) + 1.0

        def weight(count: int, term: str) -> float:
            tf = 1.0 + math.log(count)  # sublinear
            return tf * idf(term)

        va = {term: weight(ca[term], term) for term in ca}
        vb = {term: weight(cb[term], term) for term in cb}

        dot = sum(va.get(term, 0.0) * vb.get(term, 0.0) for term in vocab)
        na = math.sqrt(sum(v * v for v in va.values()))
        nb = math.sqrt(sum(v * v for v in vb.values()))
        if na == 0.0 or nb == 0.0:
            return 0.0
        return max(0.0, min(1.0, dot / (na * nb)))
