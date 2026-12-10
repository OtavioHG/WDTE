-- 004: hybrid intelligence, Opportunity Score 2.0, AI gateway state.

-- Signal metadata produced by the hybrid detector. Kept denormalised on `problems`
-- because it is written once per document and read whole.
ALTER TABLE problems ADD COLUMN categories TEXT NOT NULL DEFAULT '[]';
ALTER TABLE problems ADD COLUMN lexicon_score REAL NOT NULL DEFAULT 0;
ALTER TABLE problems ADD COLUMN model_score REAL NOT NULL DEFAULT 0;
ALTER TABLE problems ADD COLUMN detector TEXT NOT NULL DEFAULT 'rules';
ALTER TABLE problems ADD COLUMN scope TEXT NOT NULL DEFAULT 'document';

-- Score 2.0 needs to distinguish a score that was computed from evidence only
-- ("provisional") from one a human has reviewed with sourced criteria.
ALTER TABLE opportunities ADD COLUMN provisional INTEGER NOT NULL DEFAULT 1;
ALTER TABLE opportunities ADD COLUMN potential INTEGER NOT NULL DEFAULT 0;
ALTER TABLE opportunities ADD COLUMN validated_at TEXT;

-- Reviewable criteria changed: 'lacuna' and 'crescimento' were folded into
-- 'competicao' and 'mercado'. 'recorrencia' replaced 'tendencia'. SQLite cannot alter
-- a CHECK constraint in place, so the table is rebuilt preserving every row.
CREATE TABLE assessments_v2 (
 opportunity_id INTEGER NOT NULL REFERENCES opportunities(id),
 criterion TEXT NOT NULL CHECK(criterion IN ('competicao','viabilidade','mercado','recorrencia')),
 points INTEGER NOT NULL CHECK(points>=0 AND points<=15),
 reason TEXT NOT NULL, url TEXT NOT NULL, reviewed_at TEXT NOT NULL,
 PRIMARY KEY(opportunity_id,criterion)
);
INSERT INTO assessments_v2(opportunity_id,criterion,points,reason,url,reviewed_at)
  SELECT opportunity_id,
         CASE criterion WHEN 'lacuna' THEN 'mercado' WHEN 'crescimento' THEN 'mercado'
                        WHEN 'tendencia' THEN 'recorrencia' ELSE criterion END,
         min(points,15), reason, url, reviewed_at
    FROM assessments
   WHERE criterion IN ('lacuna','competicao','viabilidade','crescimento','tendencia')
   GROUP BY opportunity_id, 2;
DROP TABLE assessments;
ALTER TABLE assessments_v2 RENAME TO assessments;

-- Gateway response cache: identical prompt + model must never be paid twice.
CREATE TABLE ai_cache (
 key TEXT PRIMARY KEY, response TEXT NOT NULL, created_at TEXT NOT NULL
);

-- Token accounting. Powers /api/ai/usage and the cost panel.
CREATE TABLE ai_usage (
 id INTEGER PRIMARY KEY, model TEXT NOT NULL, prompt_tokens INTEGER NOT NULL DEFAULT 0,
 completion_tokens INTEGER NOT NULL DEFAULT 0, latency_ms INTEGER NOT NULL DEFAULT 0,
 ok INTEGER NOT NULL DEFAULT 1, cached INTEGER NOT NULL DEFAULT 0, happened_at TEXT NOT NULL
);
CREATE INDEX ai_usage_time ON ai_usage(happened_at DESC);

-- Circuit breaker state (single row).
CREATE TABLE ai_state (
 id INTEGER PRIMARY KEY CHECK(id=1), failures INTEGER NOT NULL DEFAULT 0,
 opened_at TEXT, last_error TEXT NOT NULL DEFAULT ''
);
INSERT OR IGNORE INTO ai_state(id,failures,opened_at,last_error) VALUES(1,0,NULL,'');

-- Competitor intelligence with provenance. Prices and features are only ever
-- stored with the URL and date they were observed.
ALTER TABLE competitors ADD COLUMN observed_at TEXT;
ALTER TABLE competitors ADD COLUMN features TEXT NOT NULL DEFAULT '';
ALTER TABLE competitors ADD COLUMN source TEXT NOT NULL DEFAULT 'manual';
