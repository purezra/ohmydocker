-- 智能跳页优化：为 pushed_movies 表添加 page_num 字段
-- 记录该影片采集时在演员详情页的页码

-- 添加 page_num 列
ALTER TABLE pushed_movies ADD COLUMN IF NOT EXISTS page_num INTEGER DEFAULT 1;

-- 为已有数据设置默认值
UPDATE pushed_movies SET page_num = 1 WHERE page_num IS NULL;

-- 添加注释（PostgreSQL）
COMMENT ON COLUMN pushed_movies.page_num IS '采集时该影片在演员详情页的页码，用于智能跳页';
