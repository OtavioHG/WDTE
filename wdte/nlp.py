"""Deterministic text processing for the WDTE intelligence pipeline.

Standard library only. Everything here is pure and cheap so it can run on the
operator's CPU (Ryzen 3 2200G) without a model server.
"""
import hashlib
import math
import re
import unicodedata
from collections import Counter

WORD = re.compile(r"[a-z][a-z0-9+#]{1,30}")

# Function words in both supported languages. Kept small on purpose: the goal is
# to drop grammar, not meaning.
STOP = set("""
a an the and or but if then than that this these those there here
is are was were be been being am do does did doing done have has had having
i you he she it we they me him her us them my your his its our their
to of in on at by for with from about into over under between during
as so such not no nor only own same too very can could will would shall should may might must
what which who whom whose when where why how all any both each few more most other some
just also even still yet again once here now then because while until
get got make made use used using want wants wanted need needs needed
like likes thing things something anything nothing everything
one two three lot lots way ways time times day days week weeks month months year years
aplicativo app ferramenta tool tools software sistema system produto product
""".split())

# Portuguese function words
STOP |= set("""
o a os as um uma uns umas de do da dos das em no na nos nas por para com sem
que e ou mas se como quando onde porque pois então
eu tu ele ela nós vós eles elas me te lhe nos vos lhes
meu minha seu sua nosso nossa este esta estes estas esse essa esses essas aquele aquela
é são foi eram ser sido ter tem tinha há havia
não mais muito menos já ainda também apenas somente
ao aos à às pelo pela pelos pelas num numa
""".split())

MEANINGLESS = set("""http https www com org net html href src img span div class id gt lt amp quot nbsp""".split())


def folded(text):
    """Casefold + strip accents. 'Não' -> 'nao'."""
    if not isinstance(text, str):
        return ""
    return "".join(ch for ch in unicodedata.normalize("NFKD", text.casefold().replace("\u2019", "'"))
                   if not unicodedata.combining(ch))


def clean_text(text, limit=20000):
    """Collapse whitespace and strip control characters."""
    if not isinstance(text, str):
        return ""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", " ", text[:limit])
    return "\n".join(line for row in text.splitlines() if (line := " ".join(row.split())))


# --- stemming -------------------------------------------------------------
# A deliberately conservative suffix stripper. Full Porter/Snowball would need a
# dependency; this captures the inflection that matters for matching
# (plurals, -ing/-ed/-ção/-mente) without destroying short roots.
_EN_SUFFIXES = ("ational", "ization", "iveness", "fulness", "ousness", "ization",
                "ements", "ations", "ingly", "fully", "ously", "ments", "ness",
                "ings", "edly", "ment", "tion", "sion", "able", "ible", "ance",
                "ence", "ings", "ing", "ers", "est", "ful", "ous", "ive", "ed", "es", "ly", "s")
_PT_SUFFIXES = ("amentos", "imentos", "amento", "imento", "ações", "acoes", "mente",
                "idade", "idades", "ando", "endo", "indo", "aram", "eram", "iram",
                "ções", "coes", "são", "sao", "ção", "cao", "oso", "osa", "eis",
                "ais", "res", "ndo", "ado", "ada", "ido", "ida", "ar", "er", "ir", "s")


def stem(word):
    w = word
    if len(w) <= 4:
        return w
    for suffix in _PT_SUFFIXES + _EN_SUFFIXES:
        if w.endswith(suffix) and len(w) - len(suffix) >= 4:
            return w[: -len(suffix)]
    return w


def tokens(text):
    """Stemmed, stop-free tokens. Order preserved (useful for excerpts)."""
    out = []
    for word in WORD.findall(folded(text)):
        if word in STOP or word in MEANINGLESS or len(word) < 3:
            continue
        out.append(stem(word))
    return out


def token_set(text):
    return frozenset(tokens(text))


def features(text):
    """Unigrams plus adjacent bigrams.

    Bigrams are what separate "is there a tool" (a question) from "i wish there
    was" (a demand) — unigrams alone conflate them and tank precision.
    """
    stems = tokens(text)
    unigram = set(stems)
    bigram = {f"{a}_{b}" for a, b in zip(stems, stems[1:])}
    return frozenset(unigram | bigram)


PT_MARKERS = set("""nao uma para com isso voce muito tambem quando porque estou tem tem sido
fazer algo sistema aplicativo ferramenta precisa procurando existe deveria""".split())
EN_MARKERS = set("""the and that this with have would could should there their what when
which about because need want looking tool app software""".split())


def language(text):
    words = set(WORD.findall(folded(text)))
    pt = len(words & PT_MARKERS)
    en = len(words & EN_MARKERS)
    if max(pt, en) < 2 or pt == en:
        return "und"
    return "pt" if pt > en else "en"


# --- vectorisers ----------------------------------------------------------
class HashingVectorizer:
    """Hashed TF-IDF vectors. Deterministic across processes (blake2b, not hash())."""

    def __init__(self, dim=768):
        self.dim = dim
        self.df = Counter()
        self.n = 0

    def _index(self, token, salt):
        digest = hashlib.blake2b(f"{salt}:{token}".encode(), digest_size=8).digest()
        return int.from_bytes(digest, "big") % self.dim

    def fit(self, documents):
        self.df.clear()
        self.n = len(documents)
        for doc in documents:
            for token in set(tokens(doc)):
                self.df[token] += 1
        return self

    def _idf(self, token):
        df = self.df.get(token, 0)
        return math.log((1 + self.n) / (1 + df)) + 1.0

    def transform(self, text):
        counts = Counter(tokens(text))
        if not counts:
            return [0.0] * self.dim
        vec = [0.0] * self.dim
        for token, count in counts.items():
            vec[self._index(token, "v")] += (1.0 + math.log(count)) * self._idf(token)
        norm = math.sqrt(sum(v * v for v in vec))
        return [v / norm for v in vec] if norm else vec


def cosine(a, b):
    if not a or not b:
        return 0.0
    return sum(x * y for x, y in zip(a, b))


# --- naive bayes ----------------------------------------------------------
class NaiveBayes:
    """Bernoulli Naive Bayes over a fixed vocabulary.

    Multinomial NB is wrong here: with presence/absence features the class-total
    term becomes a length prior, so any class with more (and longer) documents
    wins by a constant margin and every probability saturates at 1.0. Bernoulli
    NB scores both presence *and* absence of each vocabulary term, which stays
    calibrated on small, imbalanced corpora like ours.
    """

    def __init__(self, alpha=1.0):
        self.alpha = alpha
        self.counts = {}
        self.docs = {}
        self.prior = {}
        self.vocab = set()

    def fit(self, samples):
        """samples: iterable of (text, label) where label in {'problem','other'}."""
        self.counts = {"problem": Counter(), "other": Counter()}
        self.docs = {"problem": 0, "other": 0}
        self.prior = Counter()
        for text, label in samples:
            feats = features(text)
            self.vocab |= feats
            self.prior[label] += 1
            self.counts[label].update(feats)
            self.docs[label] += 1
        return self

    def log_ratio(self, text):
        """Log-odds of 'problem' over 'other' using only *present* terms.

        Scoring absent terms too (classic Bernoulli) would make the minority class
        lose by a constant margin proportional to the vocabulary size, so recall
        collapsed. Restricting the sum to observed terms keeps the estimate
        conditioned on what the document actually says; class imbalance is then
        expressed only through the prior, where it belongs.
        """
        present = features(text) & self.vocab
        n_p = max(self.docs.get("problem", 0), 1)
        n_o = max(self.docs.get("other", 0), 1)
        a = self.alpha
        problem = self.counts.get("problem", Counter())
        other = self.counts.get("other", Counter())
        total = 0.0
        for term in present:
            total += (math.log((problem.get(term, 0) + a) / (n_p + 2 * a))
                      - math.log((other.get(term, 0) + a) / (n_o + 2 * a)))
        # Dampen by document length: a 200-feature Stack Overflow question would
        # otherwise accumulate enough tiny per-term leanings to look certain.
        prior = math.log(max(self.prior.get("problem", 1), 1)) - \
            math.log(max(self.prior.get("other", 1), 1))
        return prior + total / math.sqrt(max(1, len(present)))

    def probability(self, text):
        """Squashed log-odds in [0,1]. Monotone in the score, so ranking is preserved."""
        if not self.vocab:
            return 0.0
        ratio = self.log_ratio(text)
        if ratio > 30:
            return 1.0
        if ratio < -30:
            return 0.0
        return 1.0 / (1.0 + math.exp(-ratio))

    def top_features(self, label="problem", n=25):
        counter = self.counts.get(label, Counter())
        n_class = max(1, self.docs.get(label, 0))
        other = self.counts.get("other", Counter())
        n_other = max(1, self.docs.get("other", 0))
        ratio = {t: ((counter[t] + 0.5) / n_class) / ((other[t] + 0.5) / n_other)
                 for t in self.vocab}
        return sorted(ratio.items(), key=lambda kv: -kv[1])[:n]
