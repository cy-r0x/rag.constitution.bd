CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS chunks (
  chunk_id TEXT PRIMARY KEY,
  parent_id TEXT REFERENCES chunks(chunk_id),
  role TEXT NOT NULL CHECK (role IN ('parent', 'child')),
  kind TEXT NOT NULL,
  language TEXT NOT NULL,
  doc_id TEXT NOT NULL,
  source_url TEXT,
  part_no TEXT,
  part_name TEXT,
  chapter_no TEXT,
  chapter_name TEXT,
  article_no TEXT,
  article_title TEXT,
  citation TEXT,
  clause_no TEXT,
  subclause TEXT,
  term TEXT,
  text TEXT NOT NULL,
  footnote_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
  footnotes JSONB NOT NULL DEFAULT '{}'::jsonb,
  is_omitted BOOLEAN NOT NULL DEFAULT FALSE,
  child_ids JSONB,
  embed_text TEXT,
  embedding vector(384),
  search_vector tsvector
);

ALTER TABLE chunks ADD COLUMN IF NOT EXISTS footnotes JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS search_vector tsvector;

CREATE INDEX IF NOT EXISTS chunks_parent_id_idx ON chunks (parent_id);
CREATE INDEX IF NOT EXISTS chunks_language_role_idx ON chunks (language, role);
CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw_idx
  ON chunks USING hnsw (embedding vector_cosine_ops)
  WHERE embedding IS NOT NULL;
CREATE INDEX IF NOT EXISTS chunks_search_vector_idx
  ON chunks USING gin (search_vector);
