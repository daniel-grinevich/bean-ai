import asyncio
from typing import BinaryIO, Self

import boto3
from boto3.exceptions import Boto3Error
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from .config import StorageSettings
from .constants import CONNECT_TIMEOUT_SECONDS, READ_TIMEOUT_SECONDS


class StorageError(RuntimeError):
    """The file couldn't be stored or read."""


class StorageClient:
    """Files in one S3 bucket. boto3 isn't async, so each call runs in a thread."""

    def __init__(self, settings: StorageSettings) -> None:
        self._bucket = settings.bucket
        # Doesn't connect yet: a wrong key or bucket shows up on the first upload or download.
        self._s3 = boto3.client(
            "s3",
            endpoint_url=settings.url,
            aws_access_key_id=settings.access_key_id,
            aws_secret_access_key=settings.secret_access_key,
            region_name=settings.region,
            # path: http://host/bucket/key. The default can be http://bucket.host/key, which needs DNS.
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                connect_timeout=CONNECT_TIMEOUT_SECONDS,
                read_timeout=READ_TIMEOUT_SECONDS,
            ),
        )

    @classmethod
    def from_env(cls) -> Self | None:
        settings = StorageSettings()

        if not settings.url:
            return None

        if not (
            settings.access_key_id and settings.secret_access_key and settings.bucket
        ):
            raise RuntimeError(
                "STORAGE_URL is set, so STORAGE_ACCESS_KEY_ID, STORAGE_SECRET_ACCESS_KEY "
                "and STORAGE_BUCKET must be set too"
            )

        return cls(settings)

    async def upload(self, key: str, file: BinaryIO) -> None:
        try:
            await asyncio.to_thread(self._s3.upload_fileobj, file, self._bucket, key)
        except (Boto3Error, BotoCoreError, ClientError) as e:
            raise StorageError(f"Couldn't store {key!r}: {e}") from e

    async def download(self, key: str) -> bytes:
        try:
            return await asyncio.to_thread(self._read, key)
        except (Boto3Error, BotoCoreError, ClientError) as e:
            raise StorageError(f"Couldn't read {key!r}: {e}") from e

    def _read(self, key: str) -> bytes:
        with self._s3.get_object(Bucket=self._bucket, Key=key)["Body"] as body:
            return body.read()

    async def delete(self, key: str) -> None:
        """Deleting a key that isn't there is fine, so this can be retried."""
        try:
            await asyncio.to_thread(
                self._s3.delete_object, Bucket=self._bucket, Key=key
            )
        except (Boto3Error, BotoCoreError, ClientError) as e:
            raise StorageError(f"Couldn't delete {key!r}: {e}") from e

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        self._s3.close()
