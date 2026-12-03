from __future__ import annotations

import os
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from hexallinonepack.cache import FileCache
from hexallinonepack.mirror import MirrorConfig, download_url_candidates


class HttpClient:
    def __init__(
        self,
        cache: FileCache,
        *,
        mirror: MirrorConfig | None = None,
        user_agent: str = "HexALLinOnePack/0.1",
    ) -> None:
        self.cache = cache
        self.mirror = mirror or MirrorConfig(
            enabled=False,
            base_url="https://bmclapi2.bangbang93.com",
            modrinth_api_alt=None,
            curseforge_api_alt=None,
            cdn_alt=None,
            enable_mod_api_fallback=False,
            enable_cdn_fallback=False,
        )
        self.client = httpx.Client(
            timeout=httpx.Timeout(60.0, connect=15.0),
            headers={"User-Agent": user_agent},
            follow_redirects=True,
        )

    def close(self) -> None:
        self.client.close()

    def _api_url_candidates(self, url: str) -> list[str]:
        out = [url]
        if not self.mirror.enable_mod_api_fallback:
            return out
        if self.mirror.modrinth_api_alt and url.startswith("https://api.modrinth.com/"):
            alt = self.mirror.modrinth_api_alt.rstrip("/")
            out.append(url.replace("https://api.modrinth.com", alt, 1))
        if self.mirror.curseforge_api_alt and url.startswith("https://api.curseforge.com/"):
            alt = self.mirror.curseforge_api_alt.rstrip("/")
            out.append(url.replace("https://api.curseforge.com", alt, 1))
        return out

    def get_json(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        cache_key: str | None = None,
        use_cache: bool = True,
        max_retries: int = 5,
    ) -> Any:
        key = cache_key or url
        if use_cache:
            cached = self.cache.get(key)
            if cached is not None:
                return cached

        urls = self._api_url_candidates(url)
        last_err: Exception | None = None
        for api_url in urls:
            for attempt in range(max_retries):
                try:
                    resp = self.client.get(api_url, headers=headers)
                    if resp.status_code in (429, 500, 502, 503, 504):
                        raise httpx.HTTPStatusError(
                            f"retryable {resp.status_code}",
                            request=resp.request,
                            response=resp,
                        )
                    resp.raise_for_status()
                    data = resp.json()
                    if use_cache:
                        self.cache.set(key, data)
                    if api_url != url:
                        host = urlparse(api_url).netloc
                        if host:
                            pass  # mirrored fetch succeeded
                    return data
                except (httpx.HTTPError, httpx.TimeoutException) as e:
                    last_err = e
                    delay = min(2**attempt, 30)
                    time.sleep(delay)
                    if attempt == max_retries - 1:
                        break
        assert last_err is not None
        raise last_err

    def download_bytes(self, url: str, *, max_retries: int = 5) -> bytes:
        candidates = list(download_url_candidates(url, self.mirror))
        last_err: Exception | None = None
        for candidate in candidates:
            for attempt in range(max_retries):
                try:
                    resp = self.client.get(candidate)
                    if resp.status_code in (429, 500, 502, 503, 504):
                        raise httpx.HTTPStatusError(
                            f"retryable {resp.status_code}",
                            request=resp.request,
                            response=resp,
                        )
                    resp.raise_for_status()
                    if len(resp.content) < 1024 and b"Not Found" in resp.content[:200]:
                        raise httpx.HTTPError("mirror returned error body")
                    return resp.content
                except (httpx.HTTPError, httpx.TimeoutException) as e:
                    last_err = e
                    time.sleep(min(2**attempt, 30))
                    if attempt == max_retries - 1:
                        break
        assert last_err is not None
        raise last_err

    @staticmethod
    def github_headers() -> dict[str, str]:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if token:
            return {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
        return {"Accept": "application/vnd.github+json"}