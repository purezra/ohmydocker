from fastapi import APIRouter, Depends

from core.security import require_service_api_key
from sqlalchemy.ext.asyncio import AsyncSession
from db.session import get_db
from schemas.check_updates import CheckUpdatesRequest, CheckUpdatesResponse
from services.update_service import UpdateService

router = APIRouter()


async def _fetch_for_telegram(limit: int = 15):
    """
    Telegram Bot 专用接口
    执行采集并返回完整影片数据（JSON），供 n8n 解析并发送给 Telegram
    """
    from db.session import async_session_factory
    from core.config import get_settings

    settings = get_settings()

    async with async_session_factory() as session:
        service = UpdateService(session)
        result = await service.run(limit=limit, dry_run=False, send_email=False)

    task_id = result["task_id"]
    count = result["new_movies_count"]
    movies = result["movies"]

    return {
        "task_id": task_id,
        "count": count,
        "movies": [
            {
                "code": m.code,
                "title": m.title,
                "actor": m.actor,
                "cover_url": m.cover_url,
                "magnet": m.magnet,
                "homepage": m.homepage,
                "release_date": str(m.release_date) if m.release_date else None,
            }
            for m in movies
        ],
    }


@router.post("/fetch/telegram", dependencies=[Depends(require_service_api_key)])
async def fetch_for_telegram(limit: int = 15):
    return await _fetch_for_telegram(limit)


@router.get(
    "/fetch/telegram",
    deprecated=True,
    dependencies=[Depends(require_service_api_key)],
)
async def fetch_for_telegram_legacy(limit: int = 15):
    return await _fetch_for_telegram(limit)


@router.post("/check-updates", response_model=CheckUpdatesResponse)
async def check_updates(
    request: CheckUpdatesRequest,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(require_service_api_key),
) -> CheckUpdatesResponse:
    """
    检查更新接口 - n8n 唯一调用点

    执行流程：
    1. 生成/使用 task_id
    2. 读取收藏演员
    3. 抓取影片
    4. 过滤磁链
    5. 去重
    6. 写入数据库（带 task_id）
    7. 可选：发送邮件（基于 task_id 查询）
    8. 返回结果
    """
    service = UpdateService(db)
    result = await service.run(
        limit=request.limit or 50,
        dry_run=request.dry_run or False,
        send_email=request.send_email or False,
        task_id=request.task_id,
        force_email=request.force_email or False,
    )

    return CheckUpdatesResponse(
        task_id=result["task_id"],
        new_movies_count=result["new_movies_count"],
        movies=result["movies"],
        email_sent=result["email_sent"],
    )
