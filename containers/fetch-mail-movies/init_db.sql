-- 初始化数据库表结构

-- 表 1：favorite_actors（收藏演员）
CREATE TABLE IF NOT EXISTS favorite_actors (
    id BIGSERIAL PRIMARY KEY,
    actor TEXT UNIQUE NOT NULL,
    urlid TEXT UNIQUE NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now()
);

-- 表 2：pushed_movies（已推送影片）
CREATE TABLE IF NOT EXISTS pushed_movies (
    id BIGSERIAL PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    actor TEXT,
    urlid TEXT,
    title TEXT,
    homepage TEXT,
    magnet TEXT,
    cover_url TEXT,
    release_date DATE,
    source TEXT,
    task_id BIGINT NOT NULL,
    page_num INTEGER DEFAULT 1,
    pushed_at TIMESTAMPTZ DEFAULT now()
);

-- 表 3：task_runs（任务运行记录）
CREATE TABLE IF NOT EXISTS task_runs (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    emailed_at TIMESTAMPTZ
);

-- 表 4：temp_pad（邮件失败暂存区）
CREATE TABLE IF NOT EXISTS temp_pad (
    id BIGSERIAL PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    actor TEXT,
    urlid TEXT,
    title TEXT,
    homepage TEXT,
    magnet TEXT,
    cover_url TEXT,
    release_date DATE,
    source TEXT,
    page_num INTEGER DEFAULT 1,
    created_at TIMESTAMPTZ DEFAULT now()
);

-- 表 5：actor_fetch_state（演员最新推送状态）
CREATE TABLE IF NOT EXISTS actor_fetch_state (
    urlid TEXT PRIMARY KEY,
    actor TEXT NOT NULL,
    last_sent_code TEXT,
    last_sent_release_date DATE,
    last_selected_task_id BIGINT,
    last_checked_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 表 6：task_actor_draws（每次任务抽中的演员与结果）
CREATE TABLE IF NOT EXISTS task_actor_draws (
    id BIGSERIAL PRIMARY KEY,
    task_id BIGINT NOT NULL,
    urlid TEXT NOT NULL,
    actor TEXT NOT NULL,
    pick_type TEXT NOT NULL,
    pick_order BIGINT NOT NULL,
    status TEXT NOT NULL DEFAULT 'selected',
    movie_code TEXT,
    movie_release_date DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 创建索引
CREATE INDEX IF NOT EXISTS idx_pushed_movies_code ON pushed_movies(code);
CREATE INDEX IF NOT EXISTS idx_pushed_movies_task_id ON pushed_movies(task_id);
CREATE INDEX IF NOT EXISTS idx_pushed_movies_urlid ON pushed_movies(urlid);
CREATE INDEX IF NOT EXISTS idx_pushed_movies_pushed_at ON pushed_movies(pushed_at DESC);
CREATE INDEX IF NOT EXISTS idx_favorite_actors_actor ON favorite_actors(actor);
CREATE INDEX IF NOT EXISTS idx_temp_pad_code ON temp_pad(code);
CREATE INDEX IF NOT EXISTS idx_temp_pad_created_at ON temp_pad(created_at);
CREATE INDEX IF NOT EXISTS idx_actor_fetch_state_last_selected_task_id ON actor_fetch_state(last_selected_task_id);
CREATE INDEX IF NOT EXISTS idx_task_actor_draws_task_id ON task_actor_draws(task_id);
CREATE INDEX IF NOT EXISTS idx_task_actor_draws_urlid ON task_actor_draws(urlid);
CREATE INDEX IF NOT EXISTS idx_task_actor_draws_task_pick_type ON task_actor_draws(task_id, pick_type);
