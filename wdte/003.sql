CREATE TABLE assessments (
 opportunity_id INTEGER NOT NULL REFERENCES opportunities(id),
 criterion TEXT NOT NULL CHECK(criterion IN ('lacuna','competicao','viabilidade','crescimento','tendencia')),
 points INTEGER NOT NULL CHECK(points>=0 AND points<=15),
 reason TEXT NOT NULL, url TEXT NOT NULL, reviewed_at TEXT NOT NULL,
 PRIMARY KEY(opportunity_id,criterion)
);
