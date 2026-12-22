ALTER TABLE analysis
ADD COLUMN ai_summary TEXT;

ALTER TABLE analysis
ADD COLUMN confidence_score REAL DEFAULT 0.0;
