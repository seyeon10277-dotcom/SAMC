-- ============================================================
-- SAMC 수입식품 검역 AI — 기능5 한글표시사항
-- Supabase Schema (PostgreSQL + pgvector)
-- ============================================================

-- pgvector 확장 활성화
CREATE EXTENSION IF NOT EXISTS vector;

-- ============================================================
-- 1. cases — 검역 건 목록
-- ============================================================
CREATE TABLE IF NOT EXISTS cases (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title       TEXT NOT NULL,                        -- 검역 건 이름 (예: "수입 위스키 A")
    status      TEXT NOT NULL DEFAULT 'pending'       -- pending | in_progress | completed
                CHECK (status IN ('pending', 'in_progress', 'completed')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================
-- 2. documents — 업로드 서류 + 파싱 결과
-- ============================================================
CREATE TABLE IF NOT EXISTS documents (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id     UUID NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    file_name   TEXT NOT NULL,                        -- 원본 파일명
    file_url    TEXT,                                 -- Supabase Storage URL
    parsed_md   TEXT,                                 -- PDF 파싱 결과 (Markdown)
    doc_type    TEXT DEFAULT 'ingredient_list'        -- ingredient_list | other
                CHECK (doc_type IN ('ingredient_list', 'other')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================
-- 3. pipeline_steps — 기능5 AI 결과 + 수정 이력
-- ============================================================
CREATE TABLE IF NOT EXISTS pipeline_steps (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    case_id         UUID NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    feature_num     INT NOT NULL DEFAULT 5,           -- 기능 번호 (현재 5)
    food_type       TEXT,                             -- 식품유형 (입력값 또는 AI 추론)
    draft_label     TEXT,                             -- 한글 가안 (입력값 또는 AI 생성)
    ai_result       JSONB,                            -- AI 생성 시안 (구조화 JSON)
    issues          JSONB,                            -- 검토 이슈 목록
    law_refs        JSONB,                            -- 법령 근거 (RAG 출처)
    status          TEXT NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft', 'confirmed')),
    confirmed_at    TIMESTAMPTZ,
    confirmed_by    TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================
-- 4. law_chunks — 법령 PDF 청크 + 벡터 (RAG)
-- ============================================================
CREATE TABLE IF NOT EXISTS law_chunks (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source      TEXT NOT NULL,                        -- 파일명 또는 법령 이름
    category    TEXT,                                 -- 법률 | 시행령 | 시행규칙 | 행정규칙 | 가이드라인
    chunk_index INT NOT NULL,                         -- 청크 순서
    content     TEXT NOT NULL,                        -- 청크 텍스트
    embedding   vector(1024),                         -- Voyage-3 임베딩 (1024차원)
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================
-- 5. law_alerts — 법령 개정 알림 기록
-- ============================================================
CREATE TABLE IF NOT EXISTS law_alerts (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    law_name    TEXT NOT NULL,
    alert_type  TEXT NOT NULL DEFAULT 'revision'      -- revision | new
                CHECK (alert_type IN ('revision', 'new')),
    detail      TEXT,
    alerted_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================
-- 6. feedback_logs — 담당자 AI 수정 이력
-- ============================================================
CREATE TABLE IF NOT EXISTS feedback_logs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_step_id UUID NOT NULL REFERENCES pipeline_steps(id) ON DELETE CASCADE,
    field_name      TEXT NOT NULL,                    -- 수정된 필드명
    before_value    TEXT,
    after_value     TEXT,
    modified_by     TEXT,
    modified_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================
-- 7. allergy_list — 14대 알레르기 유발 물질
-- ============================================================
CREATE TABLE IF NOT EXISTS allergy_list (
    id          SERIAL PRIMARY KEY,
    name_ko     TEXT NOT NULL UNIQUE,                 -- 한국어 명칭
    name_en     TEXT,                                 -- 영어 명칭
    aliases     TEXT[]                                -- 동의어/성분명 별칭
);

-- 14대 알레르기 기본 데이터 삽입
INSERT INTO allergy_list (name_ko, name_en, aliases) VALUES
    ('난류', 'Egg', ARRAY['계란', '달걀', 'egg', 'eggs', 'albumin']),
    ('우유', 'Milk', ARRAY['milk', 'dairy', 'lactose', 'casein', 'whey', '유청']),
    ('메밀', 'Buckwheat', ARRAY['buckwheat', 'me밀']),
    ('땅콩', 'Peanut', ARRAY['peanut', 'groundnut', '낙화생']),
    ('대두', 'Soybean', ARRAY['soy', 'soya', 'soybean', '콩', 'soy lecithin']),
    ('밀', 'Wheat', ARRAY['wheat', 'flour', 'gluten', '소맥', 'triticum']),
    ('고등어', 'Mackerel', ARRAY['mackerel']),
    ('게', 'Crab', ARRAY['crab', 'crabmeat']),
    ('새우', 'Shrimp', ARRAY['shrimp', 'prawn', 'krill']),
    ('돼지고기', 'Pork', ARRAY['pork', 'pig', 'swine', 'bacon', 'ham', 'lard']),
    ('복숭아', 'Peach', ARRAY['peach']),
    ('토마토', 'Tomato', ARRAY['tomato', 'tomatoes', 'lycopene']),
    ('아황산류', 'Sulfites', ARRAY['sulfite', 'sulphite', 'SO2', 'sulfur dioxide', '이산화황']),
    ('호두', 'Walnut', ARRAY['walnut'])
ON CONFLICT (name_ko) DO NOTHING;

-- ============================================================
-- 8. additive_label_rules — 식품첨가물 표시 규칙
-- ============================================================
CREATE TABLE IF NOT EXISTS additive_label_rules (
    id              SERIAL PRIMARY KEY,
    additive_name   TEXT NOT NULL,                    -- 첨가물 성분명
    display_name    TEXT NOT NULL,                    -- 한글 표시명
    category        TEXT,                             -- 감미료 | 보존료 | 산화방지제 | 착색료 | 착향료 등
    require_purpose BOOLEAN DEFAULT FALSE,            -- 용도 병기 필요 여부
    notes           TEXT
);

-- ============================================================
-- 9. gmo_ingredients — GMO 표시 대상 원재료
-- ============================================================
CREATE TABLE IF NOT EXISTS gmo_ingredients (
    id          SERIAL PRIMARY KEY,
    name_ko     TEXT NOT NULL,
    name_en     TEXT,
    threshold   NUMERIC DEFAULT 3.0,                  -- 표시 의무 비율 (%)
    notes       TEXT
);

-- GMO 표시 대상 기본 데이터
INSERT INTO gmo_ingredients (name_ko, name_en, threshold) VALUES
    ('콩', 'Soybean', 3.0),
    ('옥수수', 'Corn', 3.0),
    ('면화', 'Cotton', 3.0),
    ('유채', 'Rapeseed/Canola', 3.0),
    ('사탕무', 'Sugar Beet', 3.0),
    ('알팔파', 'Alfalfa', 3.0),
    ('감자', 'Potato', 3.0),
    ('papaya', 'Papaya', 3.0)
ON CONFLICT DO NOTHING;

-- ============================================================
-- 10. label_rules — 원재료명 표기 규칙
-- ============================================================
CREATE TABLE IF NOT EXISTS label_rules (
    id          SERIAL PRIMARY KEY,
    rule_type   TEXT NOT NULL,                        -- ordering | naming | percentage | compound
    description TEXT NOT NULL,
    example     TEXT,
    law_ref     TEXT                                  -- 관련 법령 조항
);

-- ============================================================
-- RPC 함수: match_law_chunks (pgvector 유사도 검색)
-- ============================================================
CREATE OR REPLACE FUNCTION match_law_chunks(
    query_embedding  vector(1024),
    match_threshold  FLOAT    DEFAULT 0.5,
    match_count      INT      DEFAULT 5
)
RETURNS TABLE (
    id          UUID,
    source      TEXT,
    category    TEXT,
    chunk_index INT,
    content     TEXT,
    similarity  FLOAT
)
LANGUAGE plpgsql
AS $$
BEGIN
    RETURN QUERY
    SELECT
        lc.id,
        lc.source,
        lc.category,
        lc.chunk_index,
        lc.content,
        1 - (lc.embedding <=> query_embedding) AS similarity
    FROM law_chunks lc
    WHERE 1 - (lc.embedding <=> query_embedding) > match_threshold
    ORDER BY lc.embedding <=> query_embedding
    LIMIT match_count;
END;
$$;

-- ============================================================
-- 인덱스
-- ============================================================
-- pgvector HNSW 인덱스 (코사인 유사도)
CREATE INDEX IF NOT EXISTS law_chunks_embedding_idx
    ON law_chunks USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- 자주 조회되는 컬럼 인덱스
CREATE INDEX IF NOT EXISTS pipeline_steps_case_id_idx ON pipeline_steps(case_id);
CREATE INDEX IF NOT EXISTS documents_case_id_idx ON documents(case_id);
CREATE INDEX IF NOT EXISTS feedback_logs_step_id_idx ON feedback_logs(pipeline_step_id);
CREATE INDEX IF NOT EXISTS law_chunks_source_idx ON law_chunks(source);

-- ============================================================
-- updated_at 자동 갱신 트리거
-- ============================================================
CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER cases_updated_at
    BEFORE UPDATE ON cases
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE TRIGGER pipeline_steps_updated_at
    BEFORE UPDATE ON pipeline_steps
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();