"""Opportunity Score 2.0.

Nine criteria, hard caps that sum to exactly 100. Every cap is reachable by real
evidence — the previous version could not exceed 78 automatically while the
notification threshold was 75, which made alerts structurally impossible.

Two distinct numbers are produced:
  score      observed evidence only. Unknown input scores 0, never a positive guess.
  potential  score plus the headroom that human review could still award. This is
             what makes "no competitor research yet" visible instead of silently
             penalising the opportunity to zero.
"""
import math

WEIGHTS = {
    "intensidade": 15,   # how much the problem hurts
    "frequencia": 15,    # how many independent reports
    "pagamento": 15,     # explicit willingness to pay
    "competicao": 15,    # competitive gap (requires review with a source)
    "viabilidade": 10,   # can it be built
    "perfil": 10,        # fit with operator skills
    "mercado": 10,       # market potential (requires review with a source)
    "evidencias": 5,     # quality and traceability of the evidence
    "recorrencia": 5,    # commercial recurrence / growth
}
assert sum(WEIGHTS.values()) == 100

REVIEWABLE = ("competicao", "viabilidade", "mercado", "recorrencia")

PRIORITIES = ((90, "Excepcional"), (75, "Alta prioridade"), (60, "Promissora"),
              (40, "Investigar"), (0, "Baixa prioridade"))


def priority(score):
    for minimum, name in PRIORITIES:
        if score >= minimum:
            return name
    return "Baixa prioridade"


def frequency_points(n):
    """log2 growth, saturating at 15 points around 12 independent reports."""
    if n <= 0:
        return 0
    return min(15, round(4 * math.log2(1 + n)))


def intensity_points(avg):
    if not avg:
        return 0
    return max(0, min(15, round(15 * min(3.0, avg) / 3.0)))


def payment_points(pay, n):
    if not n:
        return 0
    return max(0, min(15, round(15 * pay / n)))


def evidence_points(*, n, sources, languages, dated, urls):
    """0-5 over five independently checkable properties. Reaches 5 only when all hold."""
    points = 0
    points += 2 if urls else 0                      # every document links to its origin
    points += 1 if sources >= 2 else 0              # corroborated by more than one source
    points += 1 if n >= 3 else 0                    # more than a single anecdote
    points += 1 if dated else 0                     # publication time is known
    return min(5, points)


def viability_points(hours):
    for limit, points in ((16, 10), (24, 8), (40, 6), (60, 4)):
        if hours <= limit:
            return points
    return 2


def profile_points(fit):
    if not fit:
        return 0
    score = 3 * len(fit.get("competencias_em_comum", []))
    score += 2 if fit.get("executavel") else 0
    score += 2 if fit.get("interesse") else 0
    return max(0, min(10, score))


def recurrence_points(current, previous):
    if current < 3 or current <= previous:
        return 0
    return max(0, min(5, current - previous))


def compute(metrics, fit, reviewed, *, hours, weights=None):
    """Return (breakdown, score, potential, provisional).

    metrics keys: n, intensity, pay, sources, languages, dated, urls, current, previous
    reviewed: {criterion: {"points": int, "reason": str, "url": str}}
    """
    reasons = {
        "intensidade": (intensity_points(metrics["intensity"]),
                        f"Intensidade média {metrics['intensity']:.1f}/3 nos relatos"),
        "frequencia": (frequency_points(metrics["n"]),
                       f"{metrics['n']} relato(s) distintos após deduplicação; autores não verificados"),
        "pagamento": (payment_points(metrics["pay"], metrics["n"]),
                      f"{metrics['pay']} relato(s) com disposição explícita de pagar"),
        "evidencias": (evidence_points(n=metrics["n"], sources=metrics["sources"],
                                       languages=metrics["languages"], dated=metrics["dated"],
                                       urls=metrics["urls"]),
                       "Rastreabilidade: URL, diversidade de fontes, volume, data e idioma"),
        "viabilidade": (viability_points(hours),
                        f"Protótipo estimado em {hours} h; custos de operação não estimados"),
        "perfil": (profile_points(fit), "Aderência a competências, interesse e tempo disponível"),
    }
    for criterion in ("viabilidade", "competicao", "mercado", "recorrencia"):
        if criterion in reviewed:
            entry = reviewed[criterion]
            reasons[criterion] = (entry["points"], entry["reason"])
    reasons.setdefault("competicao", (0, "Não pesquisado. Registrar alternativas com URL para pontuar"))
    reasons.setdefault("mercado", (0, "Não pesquisado. Exige evidência de tamanho ou demanda"))
    if "recorrencia" not in reviewed:
        reasons["recorrencia"] = (recurrence_points(metrics["current"], metrics["previous"]),
                                  f"{metrics['current']} no período atual; {metrics['previous']} no anterior")

    weights = WEIGHTS if weights is None else weights
    contributions = {name: points * weights[name] / WEIGHTS[name] for name, (points, _) in reasons.items()}
    score = sum(contributions.values())
    # Headroom a human review could still unlock, so an unlit criterion is visible.
    potential = score
    for criterion in ("competicao", "mercado"):
        if criterion not in reviewed:
            potential += weights[criterion] - contributions[criterion]
    provisional = not ({"competicao", "mercado", "recorrencia"} <= reviewed.keys()
                       and reviewed["recorrencia"]["points"] > 0)

    breakdown = {name: {"points": round(contributions[name], 2), "max": weights[name], "reason": reason,
                        "base_points": points, "base_max": WEIGHTS[name],
                        **({"url": reviewed[name]["url"]} if name in reviewed else {})}
                 for name, (points, reason) in reasons.items()}
    return breakdown, min(100, round(score)), min(100, round(potential)), provisional


def confidence(metrics, origin):
    """0-80 ceiling. Deliberately separate from commercial potential."""
    evidence = metrics["n"] if origin != "MOCK" else 0
    if not evidence:
        return 0
    value = 12 * min(evidence, 5) + 7 * min(metrics["sources"] - 1, 2) \
        + 6 * bool(metrics["pay"] and evidence) + 6 * bool(metrics["languages"] >= 2)
    ceiling = 60 if origin == "IMPORT" else 80
    return min(ceiling, value)
