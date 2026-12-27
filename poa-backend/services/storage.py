"""
S3 对象存储 —— 预签名直传与服务端上传。
S3_BUCKET / S3_ACCESS_KEY_ID / S3_SECRET_ACCESS_KEY 三项齐备时启用；
未配置时由 upload 路由回退本地 uploads/ 静态挂载。
"""
import logging

import boto3

from config import (
    S3_ENABLED,
    S3_BUCKET,
    S3_REGION,
    S3_ENDPOINT_URL,
    S3_ACCESS_KEY_ID,
    S3_SECRET_ACCESS_KEY,
)

logger = logging.getLogger("poa.storage")


def _client():
    return boto3.client(
        "s3",
        region_name=S3_REGION or None,
        endpoint_url=S3_ENDPOINT_URL or None,
        aws_access_key_id=S3_ACCESS_KEY_ID,
        aws_secret_access_key=S3_SECRET_ACCESS_KEY,
    )


def object_url(key: str) -> str:
    """返回对象的公开访问 URL（兼容 AWS S3 与 S3 兼容存储）。"""
    if S3_ENDPOINT_URL:
        return f"{S3_ENDPOINT_URL.rstrip('/')}/{S3_BUCKET}/{key}"
    return f"https://{S3_BUCKET}.s3.{S3_REGION or 'us-east-1'}.amazonaws.com/{key}"


def download_to_local(url: str, suffix: str = "") -> str:
    """将 S3 对象 URL 或公开 URL 下载到本地临时文件，供本地图像处理链路使用。"""
    import os
    import tempfile
    import urllib.request

    if S3_ENABLED and f"/{S3_BUCKET}/" in url:
        key = url.split(f"/{S3_BUCKET}/", 1)[1]
        out = tempfile.NamedTemporaryFile(delete=False, suffix=suffix or os.path.splitext(key)[-1])
        try:
            _client().download_fileobj(S3_BUCKET, key, out)
        finally:
            out.close()
        return out.name

    out = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    try:
        with urllib.request.urlopen(url, timeout=30) as resp, open(out.name, "wb") as f:
            f.write(resp.read())
    finally:
        out.close()
    return out.name


def presign_put(key: str, content_type: str = "", expires_in: int = 900) -> str:
    """生成客户端 PUT 直传的预签名 URL。"""
    params = {"Bucket": S3_BUCKET, "Key": key}
    if content_type:
        params["ContentType"] = content_type
    return _client().generate_presigned_url("put_object", Params=params, ExpiresIn=expires_in)


def upload_fileobj(fileobj, key: str, content_type: str = "") -> str:
    """服务端上传文件对象到 S3，返回访问 URL。"""
    extra = {"ContentType": content_type} if content_type else {}
    _client().upload_fileobj(fileobj, S3_BUCKET, key, ExtraArgs=extra)
    logger.info("[s3] 上传完成 key=%s", key)
    return object_url(key)
