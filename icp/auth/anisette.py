"""Anisette client."""

from __future__ import annotations

import os
import time
from urllib.parse import urlsplit

import requests

from ..errors import AppleError


class AnisetteError(AppleError):
    pass


class Anisette:
    # keychain-anisette-mac's /v3/client_info reports its provisioning user
    # agent. The pinned provider uses a different one for AuthKit sign-in.
    # See cameroncooper/keychain docs/APPLE-AUTH-COMPATIBILITY.md (2026-11-06).
    _MAC_LOGIN_AGENT = "akd/1.0 CFNetwork/978.0.7 Darwin/18.7.0"
    _KEYS = (
        "X-Apple-I-MD",
        "X-Apple-I-MD-M",
        "X-Apple-I-MD-RINFO",
        "X-Apple-I-MD-LU",
        "X-Apple-I-SRL-NO",
        "X-Mme-Device-Id",
        "X-Apple-I-Client-Time",
        "X-Apple-I-TimeZone",
        "X-Apple-Locale",
    )
    _REUSE_SECONDS = 20.0

    def __init__(self, url: str | None = None, *, timeout: int = 20, local_http=None):
        configured = (url or os.environ.get("ICP_ANISETTE_URL") or "").strip().rstrip("/")
        if not configured:
            raise AnisetteError(
                "no anisette server URL configured; pass --anisette URL or set "
                "ICP_ANISETTE_URL"
            )
        parts = urlsplit(configured)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise AnisetteError(f"invalid anisette server URL: {configured}")
        self.url = configured
        self._local_http = local_http
        self.timeout = timeout
        self._client_info: dict[str, str] | None = None
        self._headers: dict[str, str] | None = None
        self._headers_at = 0.0

    def _get(self, url):
        if self._local_http is None:
            return requests.get(url, timeout=self.timeout)
        response = self._local_http.get(url, timeout=self.timeout, allow_redirects=False)
        if response.status_code != 200:
            raise AnisetteError(f"local helper returned HTTP {response.status_code}")
        return response

    @property
    def client_info(self) -> str:
        return self._identity()["client_info"]

    @property
    def user_agent(self) -> str:
        return self._identity()["user_agent"]

    @property
    def platform(self) -> str:
        platform, marker, _ = self.client_info.partition(" <com.apple.")
        if not marker:
            raise AnisetteError("anisette client info has no service identity")
        return platform

    def _identity(self) -> dict[str, str]:
        if self._client_info is not None:
            return self._client_info
        url = f"{self.url}/v3/client_info"
        try:
            response = self._get(url)
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as e:
            raise AnisetteError(f"could not fetch anisette client info from {url}: {e}") from e
        if not isinstance(data, dict) or any(
            not isinstance(data.get(key), str) or not data[key]
            for key in ("client_info", "user_agent")
        ):
            raise AnisetteError(f"anisette server at {url} returned invalid client info")
        managed_mac = self._local_http is not None and data.get("provider") == "macos-coreadi"
        client_info = data["client_info"]
        if managed_mac:
            # AuthKit's wire spelling for the Mac OS field (SideStore #1745).
            # Preserve the helper's model, version, build and service tuple.
            client_info = client_info.replace("> <macOS;", "> <Mac OS X;", 1)
        self._client_info = {
            "client_info": client_info,
            "user_agent": self._MAC_LOGIN_AGENT if managed_mac else data["user_agent"],
        }
        return self._client_info

    def headers(self) -> dict:
        if self._headers is not None and time.monotonic() - self._headers_at < self._REUSE_SECONDS:
            return dict(self._headers)
        try:
            response = self._get(self.url)
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError) as e:
            raise AnisetteError(f"could not fetch anisette data from {self.url}: {e}") from e

        if not isinstance(data, dict):
            raise AnisetteError(f"anisette server at {self.url} returned invalid JSON")
        headers = {key: data[key] for key in self._KEYS if key in data}
        if any(not isinstance(value, str) or not value for value in headers.values()):
            raise AnisetteError(f"anisette server at {self.url} returned invalid header values")
        if "X-Apple-I-MD" not in headers or "X-Apple-I-MD-M" not in headers:
            raise AnisetteError(
                f"anisette server at {self.url} did not return X-Apple-I-MD / X-Apple-I-MD-M"
            )
        self._headers, self._headers_at = headers, time.monotonic()
        return dict(headers)
