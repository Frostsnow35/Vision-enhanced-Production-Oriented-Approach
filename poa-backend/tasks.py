"""
Celery 异步任务队列 —— 场景分析、作答诊断与高频错误提取。
使用 Redis 作为 broker 与 result backend，任务状态写入 Redis 供前端按 task_id 轮询。
"""
import json
import logging

import redis as redis_lib
from celery import Celery

from config import CELERY_BROKER_URL, CELERY_RESULT_BACKEND, REDIS_URL, SessionLocal

logger = logging.getLogger("poa.tasks")

app = Celery("poa", broker=CELERY_BROKER_URL, backend=CELERY_RESULT_BACKEND)
app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    result_expires=600,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
)

_TASK_TTL = 600
_TASK_KEY_PREFIX = "poa:task:"


def _redis():
    return redis_lib.Redis.from_url(REDIS_URL, decode_responses=True)


def set_task_status(task_id: str, payload: dict):
    """写入任务状态，TTL 10 分钟。"""
    _redis().setex(_TASK_KEY_PREFIX + task_id, _TASK_TTL, json.dumps(payload, ensure_ascii=False, default=str))


def get_task_status(task_id: str):
    """读取任务状态；不存在返回 None。"""
    raw = _redis().get(_TASK_KEY_PREFIX + task_id)
    return json.loads(raw) if raw else None


@app.task(name="poa.analyze_scenario", bind=True)
def analyze_scenario_task(self, task_id: str, image_path: str):
    """独立 worker 进程执行 VLM 场景分析，结果写入 Redis 供 /status 轮询。"""
    from services.ai_service import get_or_analyze_scenario

    db = SessionLocal()
    try:
        result = get_or_analyze_scenario(image_path=image_path, db=db)
        set_task_status(task_id, {"status": "completed", "result": result})
        logger.info("[celery] task=%s 完成", task_id[:8])

        opening = result.get("opening_line", "")
        if opening:
            try:
                from services.chat_service import text_to_speech
                text_to_speech(opening)
            except Exception:
                pass
        return result
    except Exception as e:
        logger.exception("[celery] task=%s 失败", task_id[:8])
        set_task_status(task_id, {"status": "failed", "error": str(e)})
        raise
    finally:
        db.close()


@app.task(name="poa.diagnose_attempt")
def diagnose_attempt_task(diagnosis_text: str, scene_context: str):
    """作答诊断，作为 Celery 任务在 worker 进程执行。"""
    from services.ai_service import diagnose_attempt
    return diagnose_attempt(diagnosis_text, scene_context)


@app.task(name="poa.extract_high_freq_errors")
def extract_high_freq_errors_task(diagnosis_text: str):
    """高频错误短语提取，与诊断任务并行投递到 Celery。"""
    from services.ai_service import _extract_high_freq_errors
    return _extract_high_freq_errors(diagnosis_text)
