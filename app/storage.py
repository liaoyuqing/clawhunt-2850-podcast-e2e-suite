"""Media storage adapter: MinIO/S3 in compose, local directory for offline runs."""
from __future__ import annotations

import hashlib
import io
import os
import pathlib
import time

from .config import settings


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class LocalStorage:
    backend = "local"

    def __init__(self, root: str) -> None:
        self.root = pathlib.Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> pathlib.Path:
        target = (self.root / key).resolve()
        if not str(target).startswith(str(self.root.resolve())):
            raise ValueError("key escapes storage root")
        return target

    def put(self, key: str, data: bytes, content_type: str) -> dict:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return {"key": key, "size": len(data), "sha256": sha256_hex(data), "content_type": content_type}

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def describe(self) -> dict:
        return {"backend": self.backend, "root": str(self.root)}


class S3Storage:
    backend = "s3"

    def __init__(self) -> None:
        import boto3
        from botocore.config import Config

        self.bucket = settings.s3_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            region_name=settings.s3_region,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )

    def ensure_bucket(self) -> None:
        from botocore.exceptions import ClientError

        last_error: Exception | None = None
        for _ in range(30):
            try:
                self.client.head_bucket(Bucket=self.bucket)
                return
            except ClientError as error:
                code = str(error.response.get("Error", {}).get("Code", ""))
                if code in {"404", "NoSuchBucket", "NotFound"}:
                    try:
                        self.client.create_bucket(Bucket=self.bucket)
                        return
                    except ClientError as create_error:
                        last_error = create_error
                else:
                    last_error = error
            except Exception as error:  # object store not reachable yet
                last_error = error
            time.sleep(2)
        raise RuntimeError(f"object store bucket '{self.bucket}' is not usable: {last_error}")

    def probe(self) -> dict:
        """Liveness probe for the object store: bucket reachable and owned by this key."""
        try:
            head = self.client.head_bucket(Bucket=self.bucket)
            status = head.get("ResponseMetadata", {}).get("HTTPStatusCode", 200)
            return {"ok": True, "bucket": self.bucket, "endpoint": settings.s3_endpoint_url, "status": status}
        except Exception as error:
            return {"ok": False, "bucket": self.bucket, "endpoint": settings.s3_endpoint_url, "error": type(error).__name__}

    def put(self, key: str, data: bytes, content_type: str) -> dict:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)
        return {"key": key, "size": len(data), "sha256": sha256_hex(data), "content_type": content_type}

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError:
            return False

    def read(self, key: str) -> bytes:
        response = self.client.get_object(Bucket=self.bucket, Key=key)
        return response["Body"].read()

    def describe(self) -> dict:
        return {"backend": self.backend, "bucket": self.bucket, "endpoint": settings.s3_endpoint_url}


_storage = None


def get_storage():
    global _storage
    if _storage is None:
        if settings.storage_backend == "s3":
            _storage = S3Storage()
        else:
            _storage = LocalStorage(settings.storage_dir)
    return _storage


def reset_storage() -> None:
    global _storage
    _storage = None
