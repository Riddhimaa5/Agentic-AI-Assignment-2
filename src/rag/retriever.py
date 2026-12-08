"""Step 2 of RAG: find the clauses that best match a question.

Backend: TF-IDF (scikit-learn). It needs no network or API key, is deterministic
and is easy to explain. A word-level and a character-level TF-IDF are blended so
that "exams" still matches "examination".

Two things the agents rely on later:
  * every result carries a citation string  -> grounded, citable answers
  * `retrieve()` returns a `weak` flag      -> missing evidence is escalated to a human

"Weak" uses TWO signals, because a similarity score alone is not enough:
  1. the best passage scores below WEAK_EVIDENCE_THRESHOLD, or
  2. at least half of the question's meaningful words never appear in ANY document
     (e.g. "hostel mess charges": "hostel" and "mess" are in no document, yet the
     word "charges" alone gives a misleadingly decent score).

Usage:
    python -m src.rag.retriever "What is the library fine per day?"
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from .ingest import Chunk, INDEX_PATH, load_chunks

# Below this top-1 score we treat the question as "not covered by the documents".
# Tuned on the sample questions in tests/test_rag.py; re-tune if you add documents.
WEAK_EVIDENCE_THRESHOLD = 0.20
UNKNOWN_TERM_FRACTION = 0.5

# Words that carry no meaning for matching in this domain.
_EXTRA_STOP = {"student", "students", "college", "required", "allowed", "rule", "rules",
               "much", "many", "need", "get", "can", "does", "will"}


@dataclass
class Passage:
    chunk: Chunk
    score: float

    @property
    def citation(self) -> str:
        return self.chunk.citation

    def to_dict(self) -> dict:
        """JSON-safe form, used to pass evidence between agents and over A2A."""
        c = self.chunk
        return {"id": c.id, "citation": c.citation, "doc": c.doc, "doc_title": c.doc_title,
                "clause": c.clause, "page": c.page_start, "issued": c.issued, "ref": c.ref,
                "text": c.text, "score": round(self.score, 3)}

    def __repr__(self) -> str:  # compact, readable in logs
        return f"Passage({self.citation}, score={self.score:.2f})"


@dataclass
class RetrievalResult:
    query: str
    passages: list[Passage]
    unknown_terms: list[str]   # question words that no document mentions
    weak: bool                 # True -> not enough evidence, escalate / say "not covered"
    reason: str                # human-readable explanation, shown to staff

    @property
    def context(self) -> str:
        return format_context(self.passages)


class Retriever:
    def __init__(self, chunks: list[Chunk], word_weight: float = 0.6):
        if not chunks:
            raise ValueError("No chunks to index. Run: python -m src.rag.ingest")
        self.chunks = chunks
        self.word_weight = word_weight
        corpus = [c.context_text for c in chunks]

        from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
        stop = list(ENGLISH_STOP_WORDS | _EXTRA_STOP)

        self._word = TfidfVectorizer(ngram_range=(1, 2), stop_words=stop,
                                     sublinear_tf=True, lowercase=True)
        self._char = TfidfVectorizer(analyzer="char_wb", ngram_range=(4, 5),
                                     sublinear_tf=True, lowercase=True)
        self._word_m = self._word.fit_transform(corpus)
        self._char_m = self._char.fit_transform(corpus)

    @classmethod
    def from_index(cls, path=INDEX_PATH) -> "Retriever":
        return cls(load_chunks(path))

    def search(self, query: str, top_k: int = 4) -> list[Passage]:
        q = _normalise(query)
        w = (self._word_m @ self._word.transform([q]).T).toarray().ravel()
        c = (self._char_m @ self._char.transform([q]).T).toarray().ravel()
        scores = self.word_weight * w + (1 - self.word_weight) * c
        order = np.argsort(-scores)[:top_k]
        return [Passage(self.chunks[i], float(scores[i])) for i in order if scores[i] > 0]

    def unknown_terms(self, query: str) -> list[str]:
        """Meaningful question words that no document mentions (prefix-tolerant, so
        'exams' counts as known because 'examination' exists)."""
        vocab = [t for t in self._word.vocabulary_ if " " not in t]
        analyzer = self._word.build_analyzer()
        terms = [t for t in analyzer(_normalise(query)) if " " not in t and len(t) > 2]
        unknown = []
        for t in dict.fromkeys(terms):  # unique, keep order
            stem = t[:4]
            if not any(v.startswith(stem) or t.startswith(v[:4]) for v in vocab):
                unknown.append(t)
        return unknown

    def retrieve(self, query: str, top_k: int = 4) -> RetrievalResult:
        """The one call the rest of the system uses: passages + an evidence verdict."""
        passages = self.search(query, top_k)
        unknown = self.unknown_terms(query)
        analyzer = self._word.build_analyzer()
        n_terms = len({t for t in analyzer(_normalise(query)) if " " not in t and len(t) > 2})

        if not passages:
            weak, reason = True, "No passage matched the question."
        elif passages[0].score < WEAK_EVIDENCE_THRESHOLD:
            weak = True
            reason = f"Best match scored {passages[0].score:.2f} (< {WEAK_EVIDENCE_THRESHOLD})."
        elif n_terms and len(unknown) / n_terms >= UNKNOWN_TERM_FRACTION:
            weak = True
            reason = ("Documents never mention: " + ", ".join(unknown) + ".")
        else:
            weak, reason = False, "Relevant passages found."
        return RetrievalResult(query, passages, unknown, weak, reason)


def format_context(passages: list[Passage]) -> str:
    """Render passages for an LLM prompt. The citation tag is placed in front of each
    passage so the model can copy it verbatim into its answer."""
    return "\n".join(
        f"{p.citation} (issued {p.chunk.issued}, {p.chunk.ref}): {p.chunk.text}"
        for p in passages)


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "What is the library fine per day?"
    result = Retriever.from_index().retrieve(question)
    print(f"Q: {question}")
    print(("WEAK EVIDENCE -> escalate. " if result.weak else "OK. ") + result.reason + "\n")
    for p in result.passages:
        print(f"  {p.score:.2f}  {p.citation}\n        {p.chunk.text[:110]}")
