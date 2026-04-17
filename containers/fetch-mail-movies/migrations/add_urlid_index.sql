-- 添加 urlid 索引以优化按演员查询最新影片的性能
-- 用于 pushed_repo.get_actor_last_record() 方法

CREATE INDEX IF NOT EXISTS idx_pushed_movies_urlid ON pushed_movies(urlid);
