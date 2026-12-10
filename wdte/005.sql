-- 005: persistent task queue (coleta e análise fora do ciclo HTTP).

CREATE TABLE task_queue (
 id INTEGER PRIMARY KEY, kind TEXT NOT NULL,
 payload TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'PENDING',
 created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT,
 result TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', attempts INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX task_pending ON task_queue(status, id);
CREATE UNIQUE INDEX task_running_one ON task_queue(kind) WHERE status='RUNNING';
