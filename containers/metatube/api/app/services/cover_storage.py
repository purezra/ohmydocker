"""
封面存储管理服务
根据PRD要求实现：
- 目录：COVER_STORAGE_DIR=/data/covers
- 存储路径：/data/covers/<CODE>/list.jpg 和 detail.jpg
- 同一code只下载一次，所有设备复用
"""

import os
import logging
from typing import Dict, Any, Optional, Tuple
from pathlib import Path

from .cover_processor import cover_processor


logger = logging.getLogger(__name__)


class CoverStorage:
    """封面存储管理器"""
    
    # 默认存储目录 - 使用项目根目录
    DEFAULT_STORAGE_DIR = "../covers"
    
    def __init__(self):
        self.storage_dir = os.getenv('COVER_STORAGE_DIR', self.DEFAULT_STORAGE_DIR)
        self._ensure_storage_dir()
    
    def _ensure_storage_dir(self):
        """确保存储目录存在"""
        try:
            Path(self.storage_dir).mkdir(parents=True, exist_ok=True)
            logger.info(f"[CoverStorage] Storage directory ready: {self.storage_dir}")
        except Exception as e:
            logger.error(f"[CoverStorage] Failed to create storage directory: {e}")
            raise
    
    def get_cover_paths(self, cover_id: str) -> Tuple[str, str]:
        """
        根据cover_id获取list和detail封面文件路径
        
        Args:
            cover_id: 封面ID
            
        Returns:
            Tuple[list_path, detail_path]: list和detail封面文件路径
        """
        cover_dir = os.path.join(self.storage_dir, cover_id)
        list_path = os.path.join(cover_dir, "list.jpg")
        detail_path = os.path.join(cover_dir, "detail.jpg")
        
        return list_path, detail_path
    
    def get_cover_urls(self, cover_id: str) -> Dict[str, str]:
        """
        根据cover_id获取封面URLs
        
        Args:
            cover_id: 封面ID
            
        Returns:
            包含list和detail URL的字典
        """
        return {
            'list': f'/v1/covers/{cover_id}?type=list',
            'detail': f'/v1/covers/{cover_id}?type=detail'
        }
    
    def cover_exists(self, cover_id: str, cover_type: str = "both") -> bool:
        """
        检查封面文件是否存在
        
        Args:
            cover_id: 封面ID
            cover_type: 检查类型 ('list', 'detail', 'both')
            
        Returns:
            是否存在
        """
        list_path, detail_path = self.get_cover_paths(cover_id)
        
        if cover_type == "list":
            return os.path.exists(list_path)
        elif cover_type == "detail":
            return os.path.exists(detail_path)
        elif cover_type == "both":
            return os.path.exists(list_path) and os.path.exists(detail_path)
        else:
            return False
    
    async def generate_and_store_cover(self, code: str, original_url: str) -> Dict[str, Any]:
        """
        生成并存储封面
        
        Args:
            code: 番号
            original_url: 原始封面URL
            
        Returns:
            存储结果
        """
        result = {
            'success': False,
            'cover_id': None,
            'cover_urls': {},
            'files_created': [],
            'error': None
        }
        
        try:
            # 生成cover_id
            cover_id = cover_processor.generate_cover_id(code, original_url)
            result['cover_id'] = cover_id
            
            # 检查是否已存在
            if self.cover_exists(cover_id, "both"):
                logger.info(f"[CoverStorage] Cover already exists for {code} ({cover_id})")
                result['success'] = True
                result['cover_urls'] = self.get_cover_urls(cover_id)
                result['message'] = 'Cover already exists'
                return result
            
            # 处理封面
            process_result = await cover_processor.process_cover_from_url(code, original_url)
            if not process_result['success']:
                result['error'] = process_result['error']
                return result
            
            # 创建存储目录
            cover_dir = os.path.join(self.storage_dir, cover_id)
            os.makedirs(cover_dir, exist_ok=True)
            
            # 保存文件
            list_path, detail_path = self.get_cover_paths(cover_id)
            
            # 保存list封面
            with open(list_path, 'wb') as f:
                f.write(process_result['list_cover']['data'])
            result['files_created'].append(list_path)
            
            # 保存detail封面
            with open(detail_path, 'wb') as f:
                f.write(process_result['detail_cover']['data'])
            result['files_created'].append(detail_path)
            
            # 设置URLs
            result['cover_urls'] = self.get_cover_urls(cover_id)
            result['success'] = True
            
            logger.info(f"[CoverStorage] Successfully stored cover for {code}")
            logger.info(f"[CoverStorage] Cover ID: {cover_id}")
            logger.info(f"[CoverStorage] Files: {result['files_created']}")
            
        except Exception as e:
            result['error'] = f'Storage failed: {str(e)}'
            logger.error(f"[CoverStorage] Storage failed for {code}: {e}")
        
        return result
    
    def read_cover_file(self, cover_id: str, cover_type: str) -> Optional[bytes]:
        """
        读取封面文件
        
        Args:
            cover_id: 封面ID
            cover_type: 封面类型 ('list' 或 'detail')
            
        Returns:
            文件内容，失败返回None
        """
        try:
            list_path, detail_path = self.get_cover_paths(cover_id)
            
            file_path = list_path if cover_type == 'list' else detail_path
            
            if not os.path.exists(file_path):
                logger.warning(f"[CoverStorage] Cover file not found: {file_path}")
                return None
            
            with open(file_path, 'rb') as f:
                return f.read()
                
        except Exception as e:
            logger.error(f"[CoverStorage] Failed to read cover file: {e}")
            return None
    
    def get_cover_info(self, cover_id: str) -> Optional[Dict[str, Any]]:
        """
        获取封面信息
        
        Args:
            cover_id: 封面ID
            
        Returns:
            封面信息字典，不存在返回None
        """
        try:
            list_path, detail_path = self.get_cover_paths(cover_id)
            
            if not os.path.exists(list_path) or not os.path.exists(detail_path):
                return None
            
            info = {
                'cover_id': cover_id,
                'urls': self.get_cover_urls(cover_id),
                'files': {
                    'list': {
                        'path': list_path,
                        'size': os.path.getsize(list_path),
                        'modified': os.path.getmtime(list_path)
                    },
                    'detail': {
                        'path': detail_path,
                        'size': os.path.getsize(detail_path),
                        'modified': os.path.getmtime(detail_path)
                    }
                }
            }
            
            return info
            
        except Exception as e:
            logger.error(f"[CoverStorage] Failed to get cover info: {e}")
            return None
    
    def cleanup_failed_cover(self, cover_id: str):
        """
        清理失败的封面文件
        
        Args:
            cover_id: 封面ID
        """
        try:
            list_path, detail_path = self.get_cover_paths(cover_id)
            cover_dir = os.path.join(self.storage_dir, cover_id)
            
            # 删除文件
            for file_path in [list_path, detail_path]:
                if os.path.exists(file_path):
                    os.remove(file_path)
                    logger.info(f"[CoverStorage] Removed failed file: {file_path}")
            
            # 如果目录为空，删除目录
            if os.path.exists(cover_dir) and not os.listdir(cover_dir):
                os.rmdir(cover_dir)
                logger.info(f"[CoverStorage] Removed empty directory: {cover_dir}")
                
        except Exception as e:
            logger.error(f"[CoverStorage] Failed to cleanup failed cover: {e}")


# 全局实例
cover_storage = CoverStorage()