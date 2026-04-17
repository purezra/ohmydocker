from pydantic import BaseModel, Field
from typing import Optional
from schemas.movie import MovieResponse


class CheckUpdatesRequest(BaseModel):
    limit: Optional[int] = Field(default=50, ge=0, le=500, description="采集数量上限 (0-500)")
    dry_run: Optional[bool] = Field(default=False, description="测试运行模式（不写库）")
    send_email: Optional[bool] = Field(default=False, description="是否发送邮件")
    task_id: Optional[int] = Field(default=None, ge=1, description="指定任务 ID")
    force_email: Optional[bool] = Field(default=False, description="强制发送（忽略已发送检查）")


class CheckUpdatesResponse(BaseModel):
    task_id: int
    new_movies_count: int
    movies: list[MovieResponse]
    email_sent: bool = False
