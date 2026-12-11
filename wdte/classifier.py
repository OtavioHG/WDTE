"""Hybrid problem detector: lexicon + statistical model + optional LLM.

Architecture
------------
Layer 1 (local, always available, zero cost)
    a) A curated lexicon (`lexicon.py`) finds demand language and returns the
       literal span that matched — that span becomes the evidence excerpt.
    b) A statistically trained model over stemmed unigrams+bigrams recovers
       wording the lexicon does not enumerate.
    c) Both are computed at document level and at sentence level. A long technical
       question dilutes its one demanding sentence at document level, so the two
       signals are OR-ed: `doc_score >= t_doc  or  best_sentence >= t_sent`.
    Thresholds are calibrated on the dev split and shipped in `model.json`.

Layer 2 (optional, OpenAI-compatible gateway)
    Documents Layer 1 rejects are offered to the model, which must return a
    literal excerpt from the text, a category and a confidence. Extractive-only,
    so a hallucinating model cannot invent evidence.

Every decision is reproducible and cites its reason. Nothing here touches the
network: the LLM call lives in `wdte.intelligence`.
"""
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import lexicon
from .nlp import NaiveBayes, folded

MODEL_PATH = Path(__file__).with_name("model.json")

STRONG = {"unmet_need", "manual_work", "expensive", "feature_request", "market_gap"}
MEDIUM = {"complaint", "bad_experience", "productivity", "automation"}

SENTENCE = re.compile(r"(?<=[.!?;])\s+|\n+")


@dataclass
class Signal:
    kind: str
    excerpt: str
    audience: str | None
    payment: bool
    intensity: int
    categories: list = field(default_factory=list)
    lexicon_score: float = 0.0
    model_score: float = 0.0
    combined: float = 0.0
    source: str = "rules"
    scope: str = "document"

    def as_dict(self):
        return {"kind": self.kind, "excerpt": self.excerpt, "audience": self.audience,
                "payment": self.payment, "intensity": self.intensity,
                "categories": list(self.categories), "lexicon_score": round(self.lexicon_score, 3),
                "model_score": round(self.model_score, 3), "combined": round(self.combined, 3),
                "source": self.source, "scope": self.scope}


def sentences(text, minimum=30, cap=80):
    return [part.strip() for part in SENTENCE.split(text or "") if len(part.strip()) >= minimum][:cap]


class LexiconAnalyzer:
    """Rule-based detector: cheap, explainable, high precision, modest recall."""

    def analyse(self, title, body):
        combined = f"{title}\n{body}"
        normalized = folded(combined)
        hits, spans = {}, []
        for name, patterns in lexicon.COMPILED.items():
            best = 0
            for pattern, weight in patterns:
                if match := pattern.search(normalized):
                    best = max(best, weight)
                    spans.append((max(0, match.start() - 140), min(len(normalized), match.end() + 220)))
            if best:
                hits[name] = best

        categories = sorted((name for name in hits if name in lexicon.DEMAND_CATEGORIES),
                            key=lambda c: -(lexicon.CATEGORY_WEIGHTS.get(c, 0.5) * hits[c]))
        payment = "payment" in hits
        raw = sum(min(3, value) for name, value in hits.items() if name != "payment")
        raw += 3 if payment else 0
        score = min(1.0, raw / 6.0)

        if not categories and not payment:
            return None, 0.0, [], False, ""

        primary = categories[0] if categories else "pagamento"
        excerpt = _best_excerpt(spans, combined, normalized)
        return primary, score, categories, payment, excerpt


def _best_excerpt(spans, text, normalized):
    offsets = range(len(text) + 1) if len(text) == len(normalized) else [
        index for index, char in enumerate(text) for _ in folded(char)
    ] + [len(text)]
    excerpts = [text[offsets[start]:offsets[end]].strip() for start, end in spans]
    return next((span for span in excerpts if 18 <= len(span) <= 420), text.strip()[:420])


class HybridClassifier:
    """Dual-path (document + sentence) detector with calibrated thresholds."""

    DEFAULTS = {"t_doc": 0.55, "t_sent": 0.60, "w_model": 0.6, "w_lexicon": 0.4}
    MODEL_ONLY_THRESHOLD = 0.95

    def __init__(self, model_path=MODEL_PATH):
        self.lexicon = LexiconAnalyzer()
        self.model = None
        self.config = dict(self.DEFAULTS)
        self.meta = {}
        if os.getenv("WDTE_DISABLE_MODEL") != "1":
            self._load(model_path)
        self.config["t_doc"] = float(os.getenv("WDTE_DETECT_DOC_THRESHOLD", self.config["t_doc"]))
        self.config["t_sent"] = float(os.getenv("WDTE_DETECT_SENT_THRESHOLD", self.config["t_sent"]))

    def _load(self, path):
        try:
            payload = json.loads(Path(path).read_text())
        except (OSError, ValueError):
            return
        nb = NaiveBayes()
        nb.counts = {label: _counter(block) for label, block in payload["counts"].items()}
        nb.docs = payload["docs"]
        nb.prior = _counter(payload["prior"])
        nb.vocab = set(payload["vocab"])
        self.model = nb
        self.meta = payload.get("meta", {})
        self.config.update({k: v for k, v in payload.get("config", {}).items() if k in self.DEFAULTS})

    # --- scoring ----------------------------------------------------------
    def _model(self, text):
        return self.model.probability(text) if self.model else 0.0

    def _blend(self, model_score, lexicon_score):
        """Evidence rule: the strongest independent signal decides.

        A plain average let an uncertain statistical model veto an unambiguous
        lexicon hit (Portuguese demo text scored 0.37 overall despite matching an
        explicit "eu pagaria por" payment statement). Taking the maximum means the
        lexicon can stand alone at high precision while the model still rescues
        documents the rules miss.
        """
        blended = self.config["w_model"] * model_score + self.config["w_lexicon"] * lexicon_score
        return max(lexicon_score, blended)

    def score(self, title, body):
        """Return both document-level and best-sentence evidence."""
        combined_text = f"{title}\n{body}"
        primary, lex, categories, payment, excerpt = self.lexicon.analyse(title, body)
        doc_model = self._model(combined_text)
        doc_score = self._blend(doc_model, lex)

        best = None
        for sentence in [title] + sentences(body):
            s_primary, s_lex, s_cats, s_pay, s_excerpt = self.lexicon.analyse("", sentence)
            if s_lex <= 0:
                continue
            s_model = self._model(sentence)
            s_score = self._blend(s_model, s_lex)
            if best is None or s_score > best["combined"]:
                best = {"combined": s_score, "model": s_model, "lexicon": s_lex,
                        "categories": s_cats, "payment": s_pay, "excerpt": s_excerpt,
                        "primary": s_primary, "scope": "sentence"}
        return {
            "document": {"combined": doc_score, "model": doc_model, "lexicon": lex,
                         "categories": categories, "payment": payment,
                         "excerpt": excerpt, "primary": primary, "scope": "document"},
            "sentence": best,
        }

    def decide(self, title, body):
        """Return (is_problem, winning_evidence_dict or None)."""
        scored = self.score(title, body)
        doc, sent = scored["document"], scored["sentence"]
        if doc["combined"] >= self.config["t_doc"] and doc["excerpt"]:
            return True, doc
        if sent and sent["combined"] >= self.config["t_sent"]:
            return True, sent
        if not doc["excerpt"] and doc["model"] >= self.MODEL_ONLY_THRESHOLD:
            excerpts = [part for part in [title.strip(), *sentences(body)] if part]
            if excerpts:
                excerpt = max(excerpts, key=self._model)[:420]
                return True, {**doc, "excerpt": excerpt, "combined": doc["model"], "scope": "sentence"}
        return False, None

    def detect(self, title, body):
        positive, evidence = self.decide(title, body)
        if not positive or not evidence:
            return None
        text = f"{title}\n{body}"
        audience = next((label for label, pattern in lexicon.AUDIENCE_RE.items()
                         if pattern.search(folded(text))), None)
        return Signal(
            kind=evidence["primary"] or "reclamacao",
            excerpt=(evidence["excerpt"] or "")[:420],
            audience=audience,
            payment=bool(evidence["payment"]),
            intensity=self._intensity(evidence, text),
            categories=evidence["categories"],
            lexicon_score=evidence["lexicon"],
            model_score=evidence["model"],
            combined=evidence["combined"],
            source="hybrid",
            scope=evidence["scope"],
        )

    @staticmethod
    def _intensity(evidence, text):
        level = 1
        if evidence["lexicon"] >= 0.5 or len(evidence["categories"]) >= 2:
            level = 2
        recurring = any(p.search(folded(text)) for p, _ in lexicon.COMPILED["productivity"])
        manual = any(p.search(folded(text)) for p, _ in lexicon.COMPILED["manual_work"])
        if level == 2 and (recurring or manual):
            level = 3
        return level


def _counter(mapping):
    from collections import Counter
    return Counter(mapping)


def train(samples, *, min_count=2):
    """Fit the statistical model and return a serialisable payload."""
    nb = NaiveBayes().fit(samples)
    keep = {term for term, count in (nb.counts["problem"] + nb.counts["other"]).items()
            if count >= min_count}
    return {
        "counts": {label: {t: c for t, c in nb.counts[label].items() if t in keep}
                   for label in ("problem", "other")},
        "docs": dict(nb.docs),
        "prior": dict(nb.prior),
        "vocab": sorted(keep),
    }
