"""Read-only client for the VetOne partner API."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from datetime import date, datetime
from typing import Any

import requests

log = logging.getLogger(__name__)

# The server caps pages at 500 rows whatever `limit` says.
PAGE_SIZE = 500
MAX_ATTEMPTS = 6
# The API scales to zero when idle; the first call can take ~20 s.
TIMEOUT_SECONDS = 60


class VetOneError(RuntimeError):
    pass


def _backoff(attempt: int) -> float:
    return min(2 ** attempt, 30)


def _retry_after(response: requests.Response, attempt: int) -> float:
    try:
        return float(response.headers["Retry-After"])
    except (KeyError, ValueError):
        return _backoff(attempt)


def _param(value: date | datetime | str | None) -> str | None:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


class VetOneClient:
    def __init__(
        self,
        base_url: str,
        client_id: str,
        client_secret: str,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._credentials = {"client_id": client_id, "client_secret": client_secret}
        self._session = session or requests.Session()
        self._sleep = sleep
        self._token: str | None = None

    def clinics(self) -> list[dict[str, Any]]:
        return self._request("GET", "/v1/clinics")["data"]

    def appointment_pages(
        self,
        *,
        date_from: date | str | None = None,
        date_to: date | str | None = None,
        updated_since: datetime | str | None = None,
        include_deleted: bool = True,
    ) -> Iterator[list[dict[str, Any]]]:
        """Yield appointments page by page, following the cursor to the end.

        Pass a date range or `updated_since`: without filters the API silently
        returns only the last 7 days. Deleted appointments are included by default
        so that deletions reach our copy of the data.
        """
        params = {
            "from": _param(date_from),
            "to": _param(date_to),
            "updated_since": _param(updated_since),
            "include_deleted": "true" if include_deleted else None,
            "limit": PAGE_SIZE,
        }
        params = {k: v for k, v in params.items() if v is not None}
        while True:
            body = self._request("GET", "/v1/appointments", params=params)
            yield body["data"]
            cursor = body.get("next_cursor")
            if not cursor:
                return
            params = {**params, "cursor": cursor}

    def _authenticate(self) -> None:
        body = self._request("POST", "/auth/token", json=self._credentials, authenticated=False)
        self._token = body["access_token"]

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        authenticated: bool = True,
    ) -> dict[str, Any]:
        url = self.base_url + path
        for attempt in range(1, MAX_ATTEMPTS + 1):
            headers = {}
            if authenticated:
                if self._token is None:
                    self._authenticate()
                headers["Authorization"] = f"Bearer {self._token}"

            try:
                response = self._session.request(
                    method, url, params=params, json=json, headers=headers, timeout=TIMEOUT_SECONDS
                )
            except (requests.ConnectionError, requests.Timeout) as exc:
                wait = _backoff(attempt)
                log.warning("%s %s failed (%s), retrying in %.0fs", method, path, exc, wait)
                self._sleep(wait)
                continue

            status = response.status_code
            if status == 401 and authenticated:
                # Token lifetime is undocumented: on expiry, fetch a new one and retry.
                log.info("Access token rejected, re-authenticating")
                self._token = None
                continue
            if status == 429:
                wait = _retry_after(response, attempt)
                log.warning("Rate limited on %s, waiting %.0fs", path, wait)
                self._sleep(wait)
                continue
            if status >= 500:
                wait = _backoff(attempt)
                log.warning("%s %s returned %s, retrying in %.0fs", method, path, status, wait)
                self._sleep(wait)
                continue
            if not response.ok:
                raise VetOneError(f"{method} {path} returned {status}: {response.text[:200]}")
            return response.json()

        raise VetOneError(f"{method} {path} failed after {MAX_ATTEMPTS} attempts")
