ALTER TABLE task_queue ADD COLUMN available_at TEXT;
CREATE INDEX task_ready ON task_queue(status,available_at,id);
