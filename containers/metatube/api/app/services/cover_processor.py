"""
封面图片处理服务
根据PRD要求实现：
- ROI：右侧 53%
- list_cover：宽 280-320（默认 300），JPEG q=75
- detail_cover：完整封面，JPEG q=85
- cover_id：base32(sha1(code + original_url))[:16]
"""

import os
import hashlib
import base64
from io import BytesIO
from typing import Tuple, Optional, Dict, Any
from urllib.parse import urlparse

from PIL import Image
import httpx


class CoverProcessor:
    """封面图片处理器"""
    
    # 默认配置
    DEFAULT_LIST_WIDTH = 300
    DEFAULT_LIST_QUALITY = 75
    DEFAULT_DETAIL_QUALITY = 85
    
    # ROI配置
    ROI_RATIO = 0.53  # 右侧53%
    
    def __init__(self):
        self.config = {
            'list_width': int(os.getenv('LIST_COVER_WIDTH', self.DEFAULT_LIST_WIDTH)),
            'list_quality': int(os.getenv('LIST_COVER_QUALITY', self.DEFAULT_LIST_QUALITY)),
            'detail_quality': int(os.getenv('DETAIL_COVER_QUALITY', self.DEFAULT_DETAIL_QUALITY)),
        }
    
    def generate_cover_id(self, code: str, original_url: str) -> str:
        """
        生成稳定的cover_id
        
        Args:
            code: 番号
            original_url: 原始封面URL
        
        Returns:
            cover_id: 16位base32编码
        """
        # 使用code + original_url生成hash，确保同一code只下载一次
        combined = f"{code}{original_url}".encode('utf-8')
        sha1_hash = hashlib.sha1(combined).digest()
        
        # base32编码并取前16位
        cover_id = base64.b32encode(sha1_hash).decode('utf-8')[:16].lower()
        return cover_id
    
    def calculate_roi_params(self, width: int, height: int) -> Tuple[int, int, int, int]:
        """
        计算ROI裁剪参数（右侧53%）
        
        Args:
            width: 原图宽度
            height: 原图高度
            
        Returns:
            Tuple[x0, y0, x1, y1]: 裁剪区域
        """
        roi_width = round(width * self.ROI_RATIO)
        x0 = width - roi_width
        
        return (x0, 0, width, height)
    
    async def download_image(self, url: str) -> Optional[Image.Image]:
        """
        下载图片
        
        Args:
            url: 图片URL
            
        Returns:
            PIL Image对象，失败返回None
        """
        try:
            timeout = httpx.Timeout(15.0, connect=5.0)
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            }
            
            # JavBus需要Referer
            if "javbus.com" in url:
                headers["Referer"] = "https://www.javbus.com/"
            
            async with httpx.AsyncClient(timeout=timeout, headers=headers, follow_redirects=True) as client:
                resp = await client.get(url)
                if resp.status_code == 200:
                    content_type = resp.headers.get('content-type', '')
                    if content_type.startswith('image/'):
                        return Image.open(BytesIO(resp.content))
        except Exception as e:
            print(f"[CoverProcessor] 下载图片失败 {url}: {e}")
        
        return None
    
    def process_list_cover(self, image: Image.Image) -> Image.Image:
        """
        处理list封面：ROI裁剪 + resize到指定宽度
        
        Args:
            image: 原始图片
            
        Returns:
            处理后的list封面
        """
        width, height = image.size
        
        # ROI裁剪（右侧53%）
        x0, y0, x1, y1 = self.calculate_roi_params(width, height)
        roi_image = image.crop((x0, y0, x1, y1))
        
        # 计算目标高度
        roi_width, roi_height = roi_image.size
        target_width = self.config['list_width']
        target_height = round(roi_height * target_width / roi_width)
        
        # resize到目标尺寸
        list_cover = roi_image.resize((target_width, target_height), Image.Resampling.LANCZOS)
        
        return list_cover
    
    def process_detail_cover(self, image: Image.Image) -> Image.Image:
        """
        处理detail封面：完整封面，轻微压缩
        
        Args:
            image: 原始图片
            
        Returns:
            处理后的detail封面
        """
        # 保持原尺寸，仅压缩
        return image
    
    def save_cover_as_jpeg(self, image: Image.Image, quality: int, target_size_kb: Optional[int] = None) -> bytes:
        """
        保存封面为JPEG格式
        
        Args:
            image: 图片对象
            quality: JPEG质量 (1-100)
            target_size_kb: 目标文件大小KB，None表示不限制
            
        Returns:
            JPEG字节数据
        """
        output = BytesIO()
        
        if target_size_kb:
            # 如果有目标大小要求，尝试多次压缩
            quality_range = range(quality, 30, -5)
            for q in quality_range:
                output.seek(0)
                output.truncate()
                image.save(output, format='JPEG', quality=q, optimize=True)
                
                size_kb = len(output.getvalue()) / 1024
                if size_kb <= target_size_kb or q == 30:
                    return output.getvalue()
        else:
            image.save(output, format='JPEG', quality=quality, optimize=True)
            return output.getvalue()
        
        # 如果无法达到目标大小，返回最后一次的结果
        return output.getvalue()
    
    async def process_cover_from_url(self, code: str, original_url: str) -> Dict[str, Any]:
        """
        从URL处理封面，生成list和detail两个版本
        
        Args:
            code: 番号
            original_url: 原始封面URL
            
        Returns:
            包含处理结果和文件路径的字典
        """
        result = {
            'success': False,
            'cover_id': self.generate_cover_id(code, original_url),
            'original_url': original_url,
            'files': {},
            'error': None
        }
        
        try:
            # 下载原始图片
            original_image = await self.download_image(original_url)
            if not original_image:
                result['error'] = 'Failed to download original image'
                return result
            
            width, height = original_image.size
            result['original_size'] = {'width': width, 'height': height}
            
            # 生成list封面
            list_image = self.process_list_cover(original_image)
            list_data = self.save_cover_as_jpeg(
                list_image, 
                self.config['list_quality'], 
                target_size_kb=55  # 40-55KB范围
            )
            
            # 生成detail封面
            detail_image = self.process_detail_cover(original_image)
            detail_data = self.save_cover_as_jpeg(
                detail_image, 
                self.config['detail_quality']
            )
            
            result['list_cover'] = {
                'data': list_data,
                'size': len(list_data),
                'dimensions': list_image.size,
                'quality': self.config['list_quality']
            }
            
            result['detail_cover'] = {
                'data': detail_data,
                'size': len(detail_data),
                'dimensions': detail_image.size,
                'quality': self.config['detail_quality']
            }
            
            result['success'] = True
            
        except Exception as e:
            result['error'] = f'Processing failed: {str(e)}'
        
        return result


# 全局实例
cover_processor = CoverProcessor()