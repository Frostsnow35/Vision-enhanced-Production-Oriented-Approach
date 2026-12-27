"""
上传路由 —— 处理图片和音频文件上传。
S3 凭证齐备时走 S3 预签名直传 / 服务端上传；否则回退本地 uploads/ 目录。
"""
import os
import uuid
import shutil

from fastapi import APIRouter, UploadFile, File, HTTPException
from pydantic import BaseModel

from config import UPLOAD_DIR, S3_ENABLED
from services import storage

router = APIRouter(prefix="/api/upload", tags=["upload"])


class PresignRequest(BaseModel):
    filename: str
    content_type: str = ""
    category: str = "images"  # images / audio / tts


# === POST /api/upload/presign ===
@router.post("/presign")
async def presign_upload(req: PresignRequest):
    """生成 S3 预签名直传 URL；未配置 S3 时返回 enabled=false。"""
    if not S3_ENABLED:
        return {"enabled": False, "upload_url": None, "file_url": None}
    ext = os.path.splitext(req.filename or "")[-1].lower()
    category = req.category if req.category in {"images", "audio", "tts"} else "images"
    key = f"{category}/{uuid.uuid4().hex}{ext}"
    upload_url = storage.presign_put(key, req.content_type)
    return {"enabled": True, "upload_url": upload_url, "file_url": storage.object_url(key), "key": key}


# === POST /api/upload/image ===
@router.post("/image")
async def upload_image(file: UploadFile = File(...)):
    """
    接收图片上传，S3 启用时上传对象存储，否则保存到 uploads/images/。
    支持格式：jpg / jpeg / png / webp
    """
    allowed_exts = {".jpg", ".jpeg", ".png", ".webp"}
    ext = os.path.splitext(file.filename or ".jpg")[-1].lower()
    if ext not in allowed_exts:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的图片格式 '{ext}'，允许: {allowed_exts}",
        )

    filename = f"{uuid.uuid4().hex}{ext}"
    if S3_ENABLED:
        image_url = storage.upload_fileobj(file.file, f"images/{filename}", file.content_type or "")
        return {"image_url": image_url}

    save_dir = os.path.join(UPLOAD_DIR, "images")
    os.makedirs(save_dir, exist_ok=True)
    with open(os.path.join(save_dir, filename), "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    return {"image_url": f"/uploads/images/{filename}"}


# === POST /api/upload/audio ===
@router.post("/audio")
async def upload_audio(file: UploadFile = File(...)):
    """
    接收音频上传，S3 启用时上传对象存储，否则保存到 uploads/audio/。
    支持格式：webm / mp3 / wav / ogg
    """
    allowed_exts = {".webm", ".mp3", ".wav", ".ogg", ".m4a", ".mp4", ".aac"}
    ext = os.path.splitext(file.filename or ".webm")[-1].lower()
    if ext not in allowed_exts:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的音频格式 '{ext}'，允许: {allowed_exts}",
        )

    filename = f"{uuid.uuid4().hex}{ext}"
    if S3_ENABLED:
        audio_url = storage.upload_fileobj(file.file, f"audio/{filename}", file.content_type or "")
        return {"audio_url": audio_url}

    save_dir = os.path.join(UPLOAD_DIR, "audio")
    os.makedirs(save_dir, exist_ok=True)
    with open(os.path.join(save_dir, filename), "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    return {"audio_url": f"/uploads/audio/{filename}"}
