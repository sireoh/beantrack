"""Small Backblaze B2 native API v2 client."""

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx

AUTHORIZE_URL = "https://api.backblazeb2.com/b2api/v2/b2_authorize_account"


class B2Error(Exception):
    """Base error for B2 client failures."""


class B2AuthenticationError(B2Error):
    """B2 rejected the configured application key."""


class B2BucketError(B2Error):
    """The configured bucket is missing or not allowed by the application key."""


class B2NotFoundError(B2Error):
    """The requested file is no longer present in B2."""


class B2UpstreamError(B2Error):
    """B2 could not be reached or returned an unusable response."""


@dataclass(frozen=True)
class B2File:
    """Metadata for one B2 file version."""

    id: str
    name: str
    size: int
    uploaded_at: datetime


@dataclass(frozen=True)
class _Auth:
    token: str
    api_url: str
    download_url: str
    bucket_id: str


class B2Client:
    """Use a restricted B2 application key to manage files in one bucket."""

    def __init__(
        self,
        http: httpx.Client,
        *,
        key_id: str,
        application_key: str,
        bucket_name: str,
    ) -> None:
        self._http = http
        self._key_id = key_id
        self._application_key = application_key
        self._bucket_name = bucket_name
        self._auth: _Auth | None = None

    def upload(self, name: str, data: bytes, content_type: str) -> B2File:
        """Upload bytes and return the resulting B2 file metadata."""
        auth = self._authorize()
        target = self._json(
            "POST",
            f"{auth.api_url}/b2api/v2/b2_get_upload_url",
            auth.token,
            {"bucketId": auth.bucket_id},
        )
        response = self._send(
            "POST",
            str(target["uploadUrl"]),
            content=data,
            headers={
                "Authorization": str(target["authorizationToken"]),
                "X-Bz-File-Name": quote(name, safe="/"),
                "Content-Type": content_type,
                "Content-Length": str(len(data)),
                "X-Bz-Content-Sha1": hashlib.sha1(data).hexdigest(),
            },
        )
        return _to_file(_body(response))

    def list_files(self, prefix: str) -> list[B2File]:
        """Return every file whose B2 name starts with ``prefix``."""
        auth = self._authorize()
        files: list[B2File] = []
        start: str | None = None
        while True:
            body: dict[str, str | int] = {
                "bucketId": auth.bucket_id,
                "prefix": prefix,
                "maxFileCount": 1000,
            }
            if start:
                body["startFileName"] = start
            page = self._json(
                "POST",
                f"{auth.api_url}/b2api/v2/b2_list_file_names",
                auth.token,
                body,
            )
            files.extend(_to_file(item) for item in page.get("files", []))
            start = page.get("nextFileName")
            if not start:
                return files

    def delete(self, file: B2File) -> None:
        """Delete the exact B2 file version represented by ``file``."""
        auth = self._authorize()
        self._json(
            "POST",
            f"{auth.api_url}/b2api/v2/b2_delete_file_version",
            auth.token,
            {"fileName": file.name, "fileId": file.id},
        )

    def download(self, name: str) -> bytes:
        """Download a file by bucket-relative name."""
        auth = self._authorize()
        url = f"{auth.download_url}/file/{quote(self._bucket_name)}/{quote(name, safe='/')}"
        response = self._send("GET", url, headers={"Authorization": auth.token})
        if response.status_code == 404:
            raise B2NotFoundError(f"B2 file {name} not found")
        _raise_for_status(response)
        return response.content

    def _authorize(self) -> _Auth:
        if self._auth is not None:
            return self._auth
        response = self._send(
            "GET",
            AUTHORIZE_URL,
            auth=(self._key_id, self._application_key),
        )
        if response.status_code == 401:
            raise B2AuthenticationError("Backblaze rejected the B2 application key")
        data = _body(response)

        token = str(data["authorizationToken"])
        api_url = str(data["apiUrl"])
        allowed = data.get("allowed") or {}
        bucket_id = allowed.get("bucketId")
        if allowed.get("bucketName") not in (None, self._bucket_name):
            raise B2BucketError("The B2 key is restricted to a different bucket")
        if not bucket_id:
            buckets = self._json(
                "POST",
                f"{api_url}/b2api/v2/b2_list_buckets",
                token,
                {"accountId": data["accountId"], "bucketName": self._bucket_name},
            ).get("buckets", [])
            if not buckets:
                raise B2BucketError(f"B2 bucket {self._bucket_name} not found")
            bucket_id = buckets[0]["bucketId"]

        self._auth = _Auth(
            token=token,
            api_url=api_url,
            download_url=str(data["downloadUrl"]),
            bucket_id=str(bucket_id),
        )
        return self._auth

    def _json(
        self, method: str, url: str, token: str, body: dict[str, Any]
    ) -> dict[str, Any]:
        return _body(self._send(method, url, json=body, headers={"Authorization": token}))

    def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        try:
            return self._http.request(method, url, timeout=120.0, **kwargs)
        except httpx.HTTPError as exc:
            raise B2UpstreamError("Backblaze B2 is unreachable") from exc


def _raise_for_status(response: httpx.Response) -> None:
    if response.is_error:
        try:
            body = response.json()
            message = body.get("message") if isinstance(body, dict) else None
            message = message or response.text
        except ValueError:
            message = response.text
        raise B2UpstreamError(f"Backblaze B2 returned HTTP {response.status_code}: {message}")


def _body(response: httpx.Response) -> dict[str, Any]:
    _raise_for_status(response)
    try:
        data = response.json()
    except ValueError as exc:
        raise B2UpstreamError("Backblaze B2 returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise B2UpstreamError("Backblaze B2 returned an unexpected response")
    return data


def _to_file(item: dict[str, Any]) -> B2File:
    return B2File(
        id=str(item["fileId"]),
        name=str(item["fileName"]),
        size=int(item.get("contentLength") or 0),
        uploaded_at=datetime.fromtimestamp(int(item["uploadTimestamp"]) / 1000, tz=UTC),
    )
