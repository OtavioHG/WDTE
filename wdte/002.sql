CREATE TABLE cluster_terms (
 term TEXT NOT NULL, origin TEXT NOT NULL, cluster_id INTEGER NOT NULL REFERENCES problem_clusters(id),
 PRIMARY KEY(origin,term,cluster_id)
);
