-- 创建暂存区表 TempPad
-- 用于存储采集成功但未发送邮件的影片

CREATE TABLE IF NOT EXISTS temp_pad (
    id BIGSERIAL PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    actor TEXT,
    urlid TEXT,
    title TEXT,
    homepage TEXT,
    magnet TEXT,
    cover_url TEXT,
    release_date DATE,
    source TEXT,
    page_num INTEGER DEFAULT 1,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- 创建索引以提高查询性能
CREATE INDEX IF NOT EXISTS idx_temp_pad_code ON temp_pad(code);
CREATE INDEX IF NOT EXISTS idx_temp_pad_created_at ON temp_pad(created_at);

-- 添加注释
COMMENT ON TABLE temp_pad IS '暂存区表 - 用于存储采集成功但未发送邮件的影片';
COMMENT ON COLUMN temp_pad.code IS '影片番号（唯一）';
COMMENT ON COLUMN temp_pad.actor IS '演员名称';
COMMENT ON COLUMN temp_pad.urlid IS '演员 URL ID';
COMMENT ON COLUMN temp_pad.title IS '影片标题';
COMMENT ON COLUMN temp_pad.homepage IS '影片主页链接';
COMMENT ON COLUMN temp_pad.magnet IS '磁力链接';
COMMENT ON COLUMN temp_pad.cover_url IS '封面图链接';
COMMENT ON COLUMN temp_pad.release_date IS '上映日期';
COMMENT ON COLUMN temp_pad.source IS '数据来源';
COMMENT ON COLUMN temp_pad.page_num IS '采集时的页码';
COMMENT ON COLUMN temp_pad.created_at IS '创建时间';
