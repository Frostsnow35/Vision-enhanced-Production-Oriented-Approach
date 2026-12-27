"""
场景路由 —— 上传场景图片后，AI 分析并返回场景要素 + POA 任务参数。
使用 MD5 哈希缓存，同一张图片不会重复调用 VLM。

采用 Celery + Redis「触发 + 轮询」模式适配移动端：
- POST /analyze 投递 Celery 任务，立即返回 task_id
- GET /status/{task_id} 从 Redis 读取任务状态与结果（2s 间隔）
- 避免手机端浏览器/运营商代理杀死 >60s 的长连接
"""
import os
import logging
import uuid

from fastapi import APIRouter

from config import UPLOAD_DIR
from schemas import ScenarioAnalyzeRequest
from tasks import analyze_scenario_task, get_task_status, set_task_status

logger = logging.getLogger("poa.scenario")
router = APIRouter(prefix="/api/scenario", tags=["scenario"])


def _resolve_image_path(raw_path: str) -> str:
    """将前端传入的 URL 路径解析为服务器本地文件路径。S3 URL 时下载到临时文件。"""
    from services.storage import download_to_local

    image_path = raw_path
    if image_path.startswith(("http://", "https://")):
        return download_to_local(image_path)
    if image_path.startswith("/"):
        image_path = image_path[1:]
    if not os.path.isfile(image_path):
        resolved = os.path.join(UPLOAD_DIR, image_path.replace("uploads/", "", 1) if "uploads/" in image_path else image_path)
        if os.path.isfile(resolved):
            image_path = resolved
    if not os.path.isfile(image_path):
        raise ValueError(f"图片文件不存在: {raw_path} (尝试路径: {image_path})")
    return image_path


@router.post("/analyze")
async def analyze_scene(req: ScenarioAnalyzeRequest):
    """
    投递 Celery 异步任务，立即返回 task_id。
    前端通过 GET /api/scenario/status/{task_id} 轮询结果。
    """
    image_path = _resolve_image_path(req.image_path)
    task_id = str(uuid.uuid4())
    set_task_status(task_id, {"status": "processing"})
    analyze_scenario_task.delay(task_id, image_path)
    logger.info("[celery] task=%s 已投递, image_path=%s", task_id[:8], image_path[:60])
    return {"task_id": task_id, "status": "processing"}


@router.get("/status/{task_id}")
async def get_analysis_status(task_id: str):
    """轮询场景分析结果。返回 {status, result?} 或 {status, error?}。"""
    try:
        task = get_task_status(task_id)
    except Exception as e:
        logger.error("[celery] 读取任务状态失败 task=%s: %s", task_id[:8], e)
        return {"status": "not_found"}
    return task or {"status": "not_found"}
