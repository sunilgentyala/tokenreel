"""Small HTTPS client for the cloud voices, built on the standard library only.

Hardening, in the same spirit as safe_ffmpeg.py:
- https only, fixed endpoints chosen by the provider, never by the script text;
- redirects are refused, so an API key header is never replayed to another host;
- every request has a timeout and a response size cap;
- error messages carry the HTTP status and a short slice of the body, never headers or keys.
"""
from __future__ import annotations

import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

TIMEOUT = 60.0
MAX_RESPONSE = 25 * 1024 * 1024  # 25 MB is minutes of 24 kHz PCM, far more than one scene
RETRY_STATUS = {429, 500, 502, 503, 504}
RETRIES = 2


class CloudTTSError(RuntimeError):
    """A cloud voice is misconfigured, refused the request or returned unusable audio."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise CloudTTSError(f"refusing HTTP {code} redirect from {urlsplit(req.full_url).hostname}")


_opener = urllib.request.build_opener(_NoRedirect)


def _send(req: urllib.request.Request, timeout: float):
    """The one place a request leaves the machine. Tests replace this function."""
    return _opener.open(req, timeout=timeout)


def _retry_after(err: urllib.error.HTTPError, attempt: int) -> float:
    value = err.headers.get("Retry-After") if err.headers else None
    try:
        return min(10.0, max(0.0, float(value)))
    except (TypeError, ValueError):
        return float(2 ** attempt)


def post(provider: str, url: str, headers: dict[str, str], body: bytes, timeout: float = TIMEOUT) -> bytes:
    """POST body to url and return the response bytes, with bounded retries on 429 and 5xx."""
    if urlsplit(url).scheme != "https":
        raise CloudTTSError(f"{provider}: endpoint must use https")
    for attempt in range(RETRIES + 1):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with _send(req, timeout) as resp:
                data = resp.read(MAX_RESPONSE + 1)
            if len(data) > MAX_RESPONSE:
                raise CloudTTSError(f"{provider}: response larger than {MAX_RESPONSE // (1024 * 1024)} MB")
            return data
        except urllib.error.HTTPError as err:
            if err.code in RETRY_STATUS and attempt < RETRIES:
                time.sleep(_retry_after(err, attempt))
                continue
            try:
                detail = err.read(300).decode("utf-8", "replace")
            except Exception:  # noqa: BLE001 - the status code alone is still useful
                detail = ""
            detail = " ".join(detail.split())[:200]
            raise CloudTTSError(f"{provider}: HTTP {err.code}" + (f": {detail}" if detail else "")) from None
        except urllib.error.URLError as err:
            if attempt < RETRIES:
                time.sleep(float(2 ** attempt))
                continue
            raise CloudTTSError(f"{provider}: could not reach the service ({err.reason})") from None
        except TimeoutError:
            if attempt < RETRIES:
                continue
            raise CloudTTSError(f"{provider}: request timed out after {timeout:.0f} s") from None
    raise CloudTTSError(f"{provider}: request failed")  # pragma: no cover - loop always returns or raises
