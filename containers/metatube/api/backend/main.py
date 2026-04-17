from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import logging

from backend.routers.search import router as search_router
from backend.routers.enhanced_search import router as enhanced_search_router
from backend.routers.covers_router import router as covers_router

# 配置日志
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

app = FastAPI(title="JavGet API", version="1.0.0")

# CORS 配置 - 允许所有来源
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(search_router, prefix="/v1", tags=["search"])
app.include_router(enhanced_search_router, prefix="/v1", tags=["enhanced-search", "movies"])
app.include_router(covers_router, prefix="/v1", tags=["covers"])


@app.get("/health")
async def health():
    return {"status": "ok"}


# 添加简化搜索端点（向后兼容）
from fastapi.responses import RedirectResponse
from backend.routers.search import search as search_function

@app.get("/search")
async def search_redirect(code: str):
    """简化的搜索端点，重定向到 v1/search"""
    # 直接调用搜索函数
    return await search_function(code=code)


@app.get("/")
async def root():
    return {
        "app": "javget-api",
        "version": "1.0.2",
        "metatube": "https://metahub1-metatube1.hf.space",
        "features": ["cover_generation", "bff_server", "roi_cropping"]
    }


@app.get("/test_javdb")
async def test_javdb(code: str = "AVSW-068"):
    """测试 javdb_cover.py 中的函数"""
    result = {"code": code, "test_type": "using_javdb_cover_module"}
    
    # 先测试导入
    try:
        from backend.services.javdb_cover import fetch_javdb_cover_url, build_cover_url_from_id
        result["import_success"] = True
    except Exception as e:
        result["import_error"] = f"{type(e).__name__}: {str(e)}"
        result["success"] = False
        return result
    
    # 测试函数调用
    try:
        cover_url = await fetch_javdb_cover_url(code)
        result["javdb_cover_url"] = cover_url
        result["success"] = cover_url is not None
        
        # 如果失败，测试直接构造
        if not cover_url:
            result["fallback_test"] = build_cover_url_from_id("WwynAe")
    except Exception as e:
        import traceback
        result["error"] = f"{type(e).__name__}: {str(e)}"
        result["traceback"] = traceback.format_exc()
        result["success"] = False
    
    return result


@app.get("/test_javdb_direct")
async def test_javdb_direct(code: str = "AVSW-068"):
    """直接测试 JavDB（不经过 javdb_cover.py）"""
    import httpx
    from urllib.parse import quote
    from bs4 import BeautifulSoup
    
    result = {"code": code, "test_type": "direct"}
    
    try:
        timeout = httpx.Timeout(10.0, connect=5.0)
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        
        async with httpx.AsyncClient(timeout=timeout, headers=headers, follow_redirects=True) as client:
            search_url = f"https://javdb.com/search?q={quote(code)}&f=all"
            result["search_url"] = search_url
            
            resp = await client.get(search_url)
            result["status_code"] = resp.status_code
            
            if resp.status_code != 200:
                result["error"] = f"HTTP {resp.status_code}"
                return result
            
            soup = BeautifulSoup(resp.text, "html.parser")
            
            # 查找 /v/ 链接
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if "/v/" in href:
                    video_id = href.split("/v/")[-1].split("?")[0].split("#")[0]
                    if video_id and len(video_id) >= 2:
                        prefix = video_id[:2].lower()
                        cover_url = f"https://c0.jdbstatic.com/covers/{prefix}/{video_id}.jpg"
                        result["video_id"] = video_id
                        result["javdb_cover_url"] = cover_url
                        result["success"] = True
                        return result
            
            result["error"] = "No /v/ links found"
            result["success"] = False
            return result
            
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {str(e)}"
        result["success"] = False
        return result


@app.get("/test_cover_generation")
async def test_cover_generation(code: str = "AVSW-068"):
    """测试封面生成功能"""
    result = {"code": code, "test_type": "cover_generation"}

    try:
        from backend.services.cover_storage import cover_storage

        # 测试生成一个已知的封面URL
        test_cover_url = "https://c0.jdbstatic.com/covers/a3/AID-118.jpg"

        storage_result = await cover_storage.generate_and_store_cover(code, test_cover_url)

        result["storage_result"] = storage_result
        result["success"] = storage_result['success']

        if storage_result['success']:
            result["cover_id"] = storage_result['cover_id']
            result["cover_urls"] = storage_result['cover_urls']

    except Exception as e:
        import traceback
        result["error"] = f"{type(e).__name__}: {str(e)}"
        result["traceback"] = traceback.format_exc()
        result["success"] = False

    return result


@app.get("/test_translation")
async def test_translation(text: str = "テストテキスト"):
    """测试翻译功能"""
    result = {"test_type": "translation", "input_text": text}

    try:
        from backend.services.translator import translate_text, TencentTranslator
        from backend import config

        result["config"] = {
            "ENABLE_TRANSLATION": config.ENABLE_TRANSLATION,
            "has_secret_id": bool(config.TENCENT_TRANSLATE_SECRET_ID),
            "has_secret_key": bool(config.TENCENT_TRANSLATE_SECRET_KEY),
            "region": config.TENCENT_TRANSLATE_REGION,
            "endpoint": config.TENCENT_TRANSLATE_ENDPOINT,
        }

        # 测试翻译器初始化
        translator = TencentTranslator()
        result["translator_enabled"] = translator.enabled

        # 尝试翻译
        translated = await translate_text(text, source="auto", target="zh")
        result["translated_text"] = translated
        result["success"] = translated is not None and translated != text

        if not result["success"]:
            result["message"] = "翻译失败或返回原文本"

    except Exception as e:
        import traceback
        result["error"] = f"{type(e).__name__}: {str(e)}"
        result["traceback"] = traceback.format_exc()
        result["success"] = False

    return result


@app.get("/test_best_cover")
async def test_best_cover(code: str = "CAWD-924"):
    """测试最优封面选择功能"""
    result = {"test_type": "best_cover_selection", "code": code}
    
    try:
        from backend.services.best_cover_selector import best_cover_selector
        
        # 模拟元数据
        test_metadata = {
            "code": code,
            "source_data": {
                "metatube": {
                    "cover_url": "https://pics.dmm.co.jp/mono/movie/adult/cawd924/cawd924pl.jpg"
                },
                "javbus": {
                    "cover_url": "https://www.javbus.com/pics/cover/bwz8_b.jpg"
                },
                "javdb": {
                    "cover_url": "https://c0.jdbstatic.com/covers/ca/cawd-924.jpg"
                }
            },
            "provider_data": {
                "DMM": {
                    "cover_url": "https://pics.dmm.co.jp/mono/movie/adult/cawd924/cawd924pl.jpg"
                },
                "DMM_AWS": {
                    "cover_url": "https://awsimgsrc.dmm.co.jp/pics_dig/digital/video/cawd00924/cawd00924pl.jpg"
                }
            },
            "platform_urls": {
                "javbus_url": "https://www.javbus.com/pics/cover/bwz8_b.jpg",
                "dmm_url": "https://pics.dmm.co.jp/mono/movie/adult/cawd924/cawd924pl.jpg",
                "dmm_aws_url": "https://awsimgsrc.dmm.co.jp/pics_dig/digital/video/cawd00924/cawd00924pl.jpg"
            }
        }
        
        # 提取所有 cover_url
        cover_urls = best_cover_selector.extract_all_cover_urls(test_metadata)
        result["extracted_urls"] = cover_urls
        result["url_count"] = len(cover_urls)
        
        # 选择最优封面
        best_cover = await best_cover_selector.select_best_cover(cover_urls)
        result["best_cover"] = best_cover
        result["success"] = best_cover is not None
        
    except Exception as e:
        import traceback
        result["error"] = f"{type(e).__name__}: {str(e)}"
        result["traceback"] = traceback.format_exc()
        result["success"] = False
    
    return result


@app.get("/test_actor_mapping")
async def test_actor_mapping():
    """测试演员名称映射功能"""
    result = {"test_type": "actor_mapping"}
    
    try:
        from backend.services.actor_mapper import actor_mapper
        
        # 模拟元数据
        test_metadata = {
            "code": "TEST-001",
            "source_data": {
                "metatube": {
                    "actors": ["田中レモン"]
                },
                "javbus": {
                    "actors": ["田中レモン", "楓カレン", "明里つむぎ"]
                },
                "javdb": {
                    "actors": ["田中レモン", "楓カレン"]
                }
            }
        }
        
        # 选择最长的 actors
        actors = actor_mapper.select_longest_actors(test_metadata)
        result["selected_actors"] = actors
        
        # 映射演员名称
        if actors:
            mapped_actors = actor_mapper.map_actors_list(actors)
            result["mapped_actors"] = mapped_actors
            result["mapping_count"] = sum(1 for orig, mapped in zip(actors, mapped_actors) if orig != mapped)
        
        # 处理完整元数据
        processed = actor_mapper.process_metadata(test_metadata)
        result["final_actors"] = processed.get("actors")
        result["original_actors"] = processed.get("actors_original")
        result["success"] = True
        
    except Exception as e:
        import traceback
        result["error"] = f"{type(e).__name__}: {str(e)}"
        result["traceback"] = traceback.format_exc()
        result["success"] = False
    
    return result