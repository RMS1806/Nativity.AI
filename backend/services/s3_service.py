"""
Cloudflare R2 storage (S3-compatible, accessed with boto3).

Uploads go straight from the browser to R2 through a presigned PUT URL.
The bucket has a public URL (R2_PUBLIC_URL) so Gemini and FFmpeg can read
videos without downloading them through the API server.
"""

import mimetypes
import os
import re
import uuid
from typing import Iterable, Optional
from urllib.parse import quote, unquote

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from config import settings

UPLOAD_URL_EXPIRY_S = 3600
DOWNLOAD_URL_EXPIRY_S = 6 * 3600


def safe_filename(name: str) -> str:
    """Keep letters, digits, dot, dash and underscore; everything else becomes '_'."""
    base = os.path.basename((name or "").replace("\\", "/")).strip() or "video.mp4"
    stem, ext = os.path.splitext(base)
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_") or "video"
    ext = re.sub(r"[^A-Za-z0-9.]+", "", ext)[:10]
    return stem[:100] + ext


class S3Service:

    def __init__(self, client=None):
        self._client = client

    @property
    def bucket_name(self) -> str:
        return settings.R2_BUCKET_NAME

    @property
    def client(self):
        if self._client is None:
            self._client = boto3.client(
                "s3",
                endpoint_url=f"https://{settings.R2_ACCOUNT_ID}.r2.cloudflarestorage.com",
                aws_access_key_id=settings.R2_ACCESS_KEY_ID,
                aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
                region_name="auto",
                config=Config(signature_version="s3v4"),
            )
        return self._client

    def is_configured(self) -> bool:
        return bool(settings.R2_ACCOUNT_ID and settings.R2_ACCESS_KEY_ID
                    and settings.R2_SECRET_ACCESS_KEY and settings.R2_BUCKET_NAME)

    # ── URLs ────────────────────────────────────────────────────────────────

    def public_url(self, key: str) -> Optional[str]:
        """Public URL for a key (URL-encoded), or None when R2_PUBLIC_URL is unset."""
        base = (settings.R2_PUBLIC_URL or "").rstrip("/")
        return f"{base}/{quote(key, safe='/')}" if base and key else None

    def generate_presigned_upload_url(self, user_id: str, file_name: str, content_type: str = "video/mp4") -> dict:
        """
        Presigned PUT URL for a browser upload. Keys are unique per upload
        (uploads/<user>/<uuid>/<name>) so files never overwrite each other.
        """
        if not self.is_configured():
            return {"error": "R2 storage not configured"}
        owner = safe_filename(user_id)
        file_key = f"uploads/{owner}/{uuid.uuid4().hex}/{safe_filename(file_name)}"
        try:
            url = self.client.generate_presigned_url(
                "put_object",
                Params={"Bucket": self.bucket_name, "Key": file_key, "ContentType": content_type},
                ExpiresIn=UPLOAD_URL_EXPIRY_S,
            )
        except (ClientError, BotoCoreError) as err:
            return {"error": str(err)}
        return {"upload_url": url, "file_key": file_key, "bucket": self.bucket_name, "expires_in": UPLOAD_URL_EXPIRY_S}

    def download_url(self, key: Optional[str]) -> Optional[str]:
        """
        A URL the browser can open for a stored key: the public URL when the
        bucket is public, otherwise a presigned GET URL. Accepts a bare key or
        an old full URL (the key is extracted).
        """
        if not key or not self.is_configured():
            return None
        key = key_from_url(key)
        public = self.public_url(key)
        if public:
            return public
        try:
            return self.client.generate_presigned_url(
                "get_object", Params={"Bucket": self.bucket_name, "Key": key}, ExpiresIn=DOWNLOAD_URL_EXPIRY_S,
            )
        except (ClientError, BotoCoreError) as err:
            print(f"[R2] presign failed for {key}: {err}")
            return None

    # ── Objects ─────────────────────────────────────────────────────────────

    def upload_file(self, local_path: str, key: str) -> dict:
        if not self.is_configured():
            return {"error": "R2 storage not configured"}
        content_type = mimetypes.guess_type(key)[0] or "application/octet-stream"
        try:
            self.client.upload_file(local_path, self.bucket_name, key, ExtraArgs={"ContentType": content_type})
            return {"success": True, "key": key}
        except (ClientError, BotoCoreError) as err:
            return {"error": str(err)}

    def download_file(self, key: str, local_path: str) -> dict:
        if not self.is_configured():
            return {"error": "R2 storage not configured"}
        try:
            os.makedirs(os.path.dirname(local_path), exist_ok=True)
            self.client.download_file(self.bucket_name, key, local_path)
            return {"success": True, "local_path": local_path}
        except (ClientError, BotoCoreError) as err:
            return {"error": str(err)}

    def delete_files(self, keys: Iterable[Optional[str]]) -> int:
        """Delete objects (ignores empty keys). Returns how many were requested."""
        objects = [{"Key": key_from_url(k)} for k in keys if k]
        if not objects or not self.is_configured():
            return 0
        try:
            self.client.delete_objects(Bucket=self.bucket_name, Delete={"Objects": objects, "Quiet": True})
        except (ClientError, BotoCoreError) as err:
            print(f"[R2] delete failed: {err}")
            return 0
        return len(objects)

    def delete_file(self, key: Optional[str]) -> int:
        return self.delete_files([key])


def key_from_url(value: str) -> str:
    """Turn an old stored URL (R2 public, R2 API or S3) back into a bare key."""
    if "://" not in value:
        return value
    path = value.split("://", 1)[1].split("?", 1)[0]
    path = path.split("/", 1)[1] if "/" in path else ""
    host = value.split("://", 1)[1].split("/", 1)[0]
    # Path-style R2 API URLs include the bucket as the first path element.
    if ".r2.cloudflarestorage.com" in host and settings.R2_BUCKET_NAME and path.startswith(settings.R2_BUCKET_NAME + "/"):
        path = path[len(settings.R2_BUCKET_NAME) + 1:]
    return unquote(path)


s3_service = S3Service()
