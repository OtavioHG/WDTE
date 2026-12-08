CREATE TABLE sources (
 id TEXT PRIMARY KEY, label TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'NOT_CONFIGURED',
 kind TEXT NOT NULL, config TEXT NOT NULL DEFAULT '{}', checkpoint TEXT NOT NULL DEFAULT '{}',
 checked_at TEXT, message TEXT NOT NULL DEFAULT ''
);
CREATE TABLE collection_runs (
 id INTEGER PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
 started_at TEXT NOT NULL, finished_at TEXT, status TEXT NOT NULL, fetched INTEGER NOT NULL DEFAULT 0,
 inserted INTEGER NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT '', channel TEXT NOT NULL DEFAULT 'connector'
);
CREATE INDEX runs_source ON collection_runs(source_id, id DESC);
CREATE UNIQUE INDEX source_running ON collection_runs(source_id) WHERE status='RUNNING';
CREATE TABLE raw_documents (
 id INTEGER PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id), run_id INTEGER NOT NULL REFERENCES collection_runs(id),
 external_id TEXT NOT NULL, url TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
 published_at TEXT, collected_at TEXT NOT NULL, language TEXT NOT NULL, digest TEXT NOT NULL,
 origin TEXT NOT NULL CHECK(origin IN ('LIVE','IMPORT','MOCK')),
 UNIQUE(source_id, origin, external_id), UNIQUE(origin,digest)
);
CREATE INDEX documents_time ON raw_documents(published_at);
CREATE TABLE problem_clusters (
 id INTEGER PRIMARY KEY, label TEXT NOT NULL, origin TEXT NOT NULL, tokens TEXT NOT NULL
);
CREATE TABLE problems (
 document_id INTEGER PRIMARY KEY REFERENCES raw_documents(id), cluster_id INTEGER REFERENCES problem_clusters(id),
 kind TEXT NOT NULL, excerpt TEXT NOT NULL, audience TEXT, payment INTEGER NOT NULL, intensity INTEGER NOT NULL
);
CREATE INDEX problems_cluster ON problems(cluster_id);
CREATE TABLE opportunities (
 id INTEGER PRIMARY KEY REFERENCES problem_clusters(id), title TEXT NOT NULL, score INTEGER NOT NULL,
 confidence INTEGER NOT NULL, priority TEXT NOT NULL, frequency INTEGER NOT NULL, generated_at TEXT NOT NULL,
 detail TEXT NOT NULL, selected INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX opportunities_score ON opportunities(score DESC, id DESC);
CREATE TABLE evidence (
 opportunity_id INTEGER NOT NULL REFERENCES opportunities(id), document_id INTEGER NOT NULL REFERENCES raw_documents(id),
 PRIMARY KEY(opportunity_id, document_id)
);
CREATE TABLE competitors (
 id INTEGER PRIMARY KEY, opportunity_id INTEGER NOT NULL REFERENCES opportunities(id), name TEXT NOT NULL,
 url TEXT NOT NULL, price TEXT, notes TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(opportunity_id,name,url)
);
CREATE TABLE trends (
 opportunity_id INTEGER PRIMARY KEY REFERENCES opportunities(id), current_count INTEGER NOT NULL,
 previous_count INTEGER NOT NULL, measured_at TEXT NOT NULL
);
CREATE TABLE user_profiles (id INTEGER PRIMARY KEY CHECK(id=1), settings TEXT NOT NULL);
CREATE TABLE skills (name TEXT PRIMARY KEY);
CREATE TABLE favorites (opportunity_id INTEGER PRIMARY KEY REFERENCES opportunities(id), created_at TEXT NOT NULL);
CREATE TABLE reports (id INTEGER PRIMARY KEY, period TEXT NOT NULL, created_at TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE notifications (event_key TEXT PRIMARY KEY, status TEXT NOT NULL, updated_at TEXT NOT NULL, message TEXT NOT NULL DEFAULT '');
CREATE TABLE jobs (name TEXT PRIMARY KEY, settings TEXT NOT NULL, last_run TEXT, status TEXT NOT NULL DEFAULT 'PENDING');
CREATE TABLE audit_logs (id INTEGER PRIMARY KEY, happened_at TEXT NOT NULL, level TEXT NOT NULL, event TEXT NOT NULL, detail TEXT NOT NULL);
CREATE TABLE analysis_state (document_id INTEGER PRIMARY KEY REFERENCES raw_documents(id));
