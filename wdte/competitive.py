"""Competitive intelligence with mandatory provenance.

Every fact here is something an operator observed at a URL on a date. Nothing is
generated: no invented competitors, prices, revenues or market sizes. The module
computes coverage — which criteria still lack research — so the dashboard can show
what is missing instead of pretending the gap is filled.
"""
from .db import connection

GAP_FIELDS = ("competicao", "mercado")


def dossier(opportunity_id):
    with connection() as db:
        opportunity = db.execute(
            "SELECT id,title,score,potential,provisional,confidence FROM opportunities WHERE id=?",
            (opportunity_id,)).fetchone()
        if not opportunity:
            raise LookupError("Oportunidade inexistente.")
        competitors = [dict(r) for r in db.execute(
            """SELECT id,name,url,price,notes,features,observed_at,source FROM competitors
               WHERE opportunity_id=? ORDER BY id DESC""", (opportunity_id,))]
        reviewed = {r["criterion"]: dict(r) for r in db.execute(
            "SELECT criterion,points,reason,url,reviewed_at FROM assessments WHERE opportunity_id=?",
            (opportunity_id,))}
    priced = [c for c in competitors if c["price"]]
    with_features = [c for c in competitors if c["features"]]
    return {
        "opportunity": dict(opportunity),
        "competitors": competitors,
        "counts": {"total": len(competitors), "with_price": len(priced),
                   "with_features": len(with_features)},
        "coverage": {field: (field in reviewed) for field in GAP_FIELDS},
        "open_research": [field for field in GAP_FIELDS if field not in reviewed],
        "note": "Preços e funcionalidades são apenas os registrados manualmente com URL e data.",
    }


def summary():
    with connection() as db:
        rows = db.execute("""SELECT o.id,o.title,o.score,o.provisional,
                                    count(k.id) AS competitors
                             FROM opportunities o LEFT JOIN competitors k ON k.opportunity_id=o.id
                             GROUP BY o.id ORDER BY o.score DESC""").fetchall()
        reviewed = {r[0] for r in db.execute(
            "SELECT DISTINCT opportunity_id FROM assessments WHERE criterion IN ('competicao','mercado')")}
    return [{"id": r["id"], "title": r["title"], "score": r["score"],
             "provisional": r["provisional"], "competitors": r["competitors"],
             "researched": r["id"] in reviewed} for r in rows]
