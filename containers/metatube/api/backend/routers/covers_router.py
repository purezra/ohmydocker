"""
封面API路由
根据PRD要求实现：
- GET /v1/covers/{cover_id}?type=list|detail
- 只读本地文件，返回FileResponse
- 文件缺失返回COVER_NOT_FOUND
- 禁止运行时回源第三方
"""

import logging
from typing import Optional
from fastapi import APIRouter, Query, HTTPException, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi import status

from backend.services.cover_storage import cover_storage

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("/covers/{cover_id}")
async def get_cover(
    cover_id: str,
    type: str = Query(..., pattern="^(list|detail)$", description="Cover type: list or detail")
):
    """
    获取封面图片
    
    Args:
        cover_id: 封面ID
        type: 封面类型 ('list' 或 'detail')
    
    Returns:
        JPEG图片文件
        
    Raises:
        HTTPException: 文件不存在时返回COVER_NOT_FOUND
    """
    try:
        # 验证cover_id格式
        if not cover_id or len(cover_id) < 8:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid cover_id format"
            )
        
        # 检查封面文件是否存在
        if not cover_storage.cover_exists(cover_id, type):
            logger.warning(f"[CoverAPI] Cover not found: {cover_id} ({type})")
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="COVER_NOT_FOUND"
            )
        
        # 读取封面文件
        cover_data = cover_storage.read_cover_file(cover_id, type)
        if not cover_data:
            logger.error(f"[CoverAPI] Failed to read cover file: {cover_id} ({type})")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to read cover file"
            )
        
        # 获取文件路径用于设置Content-Type
        list_path, detail_path = cover_storage.get_cover_paths(cover_id)
        file_path = list_path if type == 'list' else detail_path
        
        logger.info(f"[CoverAPI] Successfully serving cover: {cover_id} ({type})")
        
        # 返回文件响应
        return FileResponse(
            path=file_path,
            media_type='image/jpeg',
            filename=f"{cover_id}_{type}.jpg"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[CoverAPI] Unexpected error serving cover {cover_id} ({type}): {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error"
        )


@router.get("/covers/{cover_id}/info")
async def get_cover_info(cover_id: str):
    """
    获取封面信息
    
    Args:
        cover_id: 封面ID
    
    Returns:
        封面信息JSON
    """
    try:
        # 验证cover_id格式
        if not cover_id or len(cover_id) < 8:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid cover_id format"
            )
        
        # 获取封面信息
        info = cover_storage.get_cover_info(cover_id)
        if not info:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="COVER_NOT_FOUND"
            )
        
        return info
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[CoverAPI] Error getting cover info {cover_id}: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error"
        )


@router.get("/covers/{cover_id}/exists")
async def check_cover_exists(cover_id: str):
    """
    检查封面是否存在
    
    Args:
        cover_id: 封面ID
    
    Returns:
        存在状态JSON
    """
    try:
        # 验证cover_id格式
        if not cover_id or len(cover_id) < 8:
            return {
                'cover_id': cover_id,
                'exists': False,
                'error': 'Invalid cover_id format'
            }
        
        exists = cover_storage.cover_exists(cover_id, "both")
        
        return {
            'cover_id': cover_id,
            'exists': exists,
            'list_exists': cover_storage.cover_exists(cover_id, "list"),
            'detail_exists': cover_storage.cover_exists(cover_id, "detail")
        }
        
    except Exception as e:
        logger.error(f"[CoverAPI] Error checking cover existence {cover_id}: {e}")
        return {
            'cover_id': cover_id,
            'exists': False,
            'error': str(e)
        }