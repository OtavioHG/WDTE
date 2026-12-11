ALTER TABLE jobs ADD COLUMN heartbeat TEXT;
ALTER TABLE collection_runs ADD COLUMN rejected INTEGER;
ALTER TABLE collection_runs ADD COLUMN filtered INTEGER;
ALTER TABLE collection_runs ADD COLUMN duplicates INTEGER;
ALTER TABLE collection_runs ADD COLUMN http_status INTEGER;
ALTER TABLE problems ADD COLUMN detector_model TEXT;
