"""BeanTrack error adapter for the reusable ``b2_backup`` package."""

from collections.abc import Callable
from typing import TypeVar

import httpx

from b2_backup.client import (
    B2AuthenticationError,
    B2BucketError,
    B2Client as _B2Client,
    B2Error,
    B2File,
    B2NotFoundError,
    B2UpstreamError,
)
from app.core.config import Settings
from app.core.errors import AppError, NotFoundError, UpstreamError

T = TypeVar("T")

__all__ = ["B2Client", "B2File"]


class B2Client:
    """Translate reusable-client failures into BeanTrack's HTTP error hierarchy."""

    def __init__(
        self, http: httpx.Client, *, key_id: str, application_key: str, bucket_name: str
    ) -> None:
        self._client = _B2Client(
            http,
            key_id=key_id,
            application_key=application_key,
            bucket_name=bucket_name,
        )

    @classmethod
    def from_settings(cls, http: httpx.Client, settings: Settings) -> "B2Client":
        return cls(
            http,
            key_id=settings.b2_key_id,
            application_key=settings.b2_application_key.get_secret_value(),
            bucket_name=settings.b2_bucket_name,
        )

    def upload(self, name: str, data: bytes, content_type: str) -> B2File:
        return self._call(lambda: self._client.upload(name, data, content_type))

    def list_files(self, prefix: str) -> list[B2File]:
        return self._call(lambda: self._client.list_files(prefix))

    def delete(self, file: B2File) -> None:
        self._call(lambda: self._client.delete(file))

    def download(self, name: str) -> bytes:
        return self._call(lambda: self._client.download(name))

    @staticmethod
    def _call(operation: Callable[[], T]) -> T:
        try:
            return operation()
        except (B2AuthenticationError, B2BucketError) as exc:
            raise AppError(str(exc)) from exc
        except B2NotFoundError as exc:
            raise NotFoundError(str(exc)) from exc
        except B2UpstreamError as exc:
            raise UpstreamError(str(exc)) from exc
        except B2Error as exc:
            raise UpstreamError(str(exc)) from exc
