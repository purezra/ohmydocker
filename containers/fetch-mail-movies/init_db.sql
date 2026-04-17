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
    pushed_at TIMESTAMPTZ DEFAULT now()
);

-- 表 3：task_runs（任务运行记录）
CREATE TABLE IF NOT EXISTS task_runs (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    emailed_at TIMESTAMPTZ
);

-- 创建索引
CREATE INDEX IF NOT EXISTS idx_pushed_movies_code ON pushed_movies(code);
CREATE INDEX IF NOT EXISTS idx_pushed_movies_task_id ON pushed_movies(task_id);
CREATE INDEX IF NOT EXISTS idx_pushed_movies_urlid ON pushed_movies(urlid);
CREATE INDEX IF NOT EXISTS idx_pushed_movies_pushed_at ON pushed_movies(pushed_at DESC);
CREATE INDEX IF NOT EXISTS idx_favorite_actors_actor ON favorite_actors(actor);
