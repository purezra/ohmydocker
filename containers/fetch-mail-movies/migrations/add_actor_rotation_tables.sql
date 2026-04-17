-- Telegram 轮转采集：演员任务抽样记录 + 演员最新推送状态

CREATE TABLE IF NOT EXISTS actor_fetch_state (
    urlid TEXT PRIMARY KEY,
    actor TEXT NOT NULL,
    last_sent_code TEXT NULL,
    last_sent_release_date DATE NULL,
    last_selected_task_id BIGINT NULL,
    last_checked_at TIMESTAMPTZ NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_actor_fetch_state_last_selected_task_id
ON actor_fetch_state(last_selected_task_id);

CREATE TABLE IF NOT EXISTS task_actor_draws (
    id BIGSERIAL PRIMARY KEY,
    task_id BIGINT NOT NULL,
    urlid TEXT NOT NULL,
    actor TEXT NOT NULL,
    pick_type TEXT NOT NULL,
    pick_order BIGINT NOT NULL,
    status TEXT NOT NULL DEFAULT 'selected',
    movie_code TEXT NULL,
    movie_release_date DATE NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_task_actor_draws_task_id
ON task_actor_draws(task_id);

CREATE INDEX IF NOT EXISTS idx_task_actor_draws_urlid
ON task_actor_draws(urlid);

CREATE INDEX IF NOT EXISTS idx_task_actor_draws_task_pick_type
ON task_actor_draws(task_id, pick_type);

-- 可选：根据历史 pushed_movies 预热 actor_fetch_state，避免新逻辑启用后首轮把历史已推送片重复发出。
INSERT INTO actor_fetch_state (
    urlid,
    actor,
    last_sent_code,
    last_sent_release_date,
    last_selected_task_id,
    last_checked_at,
    updated_at
)
SELECT DISTINCT ON (pm.urlid)
    pm.urlid,
    COALESCE(pm.actor, fa.actor) AS actor,
    pm.code AS last_sent_code,
    pm.release_date AS last_sent_release_date,
    pm.task_id AS last_selected_task_id,
    pm.pushed_at AS last_checked_at,
    NOW() AS updated_at
FROM pushed_movies pm
LEFT JOIN favorite_actors fa ON fa.urlid = pm.urlid
WHERE pm.urlid IS NOT NULL
ORDER BY pm.urlid, pm.pushed_at DESC, pm.id DESC
ON CONFLICT (urlid) DO NOTHING;
