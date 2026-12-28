#!/usr/bin/env python3
"""Patch pinned SeatFinder to honor provider Retry-After on HTTP 429.

The upstream HTTP layer already retains response headers, but its existing retry
loop ignores Retry-After and District showtime requests use no 429 rotation.
This runtime patch changes only the installed SeatFinder HTTP client.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path


def main() -> None:
    spec = importlib.util.find_spec("seatfinder.http")
    if spec is None or not spec.origin:
        raise SystemExit("Could not locate installed seatfinder.http")
    path = Path(spec.origin)
    source = path.read_text(encoding="utf-8")

    if "_dugout_retry_after_seconds" in source:
        print("SeatFinder Retry-After patch already present")
        return

    imports_anchor = "import json\nimport time\nimport uuid\n"
    imports_new = (
        "import json\nimport random\nimport sys\nimport time\nimport uuid\n"
        "from datetime import datetime, timezone\n"
        "from email.utils import parsedate_to_datetime\n"
    )
    if imports_anchor not in source:
        raise SystemExit("SeatFinder HTTP imports changed; refusing unsafe patch")
    source = source.replace(imports_anchor, imports_new, 1)

    helper_anchor = "@dataclass(slots=True)\nclass HttpResponse:"
    helper = '''def _dugout_retry_after_seconds(headers: Mapping[str, str]) -> float | None:
    """Parse Retry-After as delta-seconds or an HTTP date."""
    value = next(
        (str(v).strip() for k, v in headers.items()
         if str(k).casefold() == "retry-after" and str(v).strip()),
        "",
    )
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


'''
    if helper_anchor not in source:
        raise SystemExit("SeatFinder HTTP response anchor changed; refusing unsafe patch")
    source = source.replace(helper_anchor, helper + helper_anchor, 1)

    start = source.find("    def request(\n")
    end = source.find("    def get(self, url: str, **kwargs: Any) -> HttpResponse:\n", start)
    if start < 0 or end < 0:
        raise SystemExit("SeatFinder HttpClient.request anchor changed; refusing unsafe patch")

    replacement = '''    def request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        data: bytes | str | None = None,
        json_body: Any = None,
        max_attempts: int = 1,
        rotate_on: tuple[int, ...] = (403, 429),
        backoff: float = 2.0,
        allow_statuses: tuple[int, ...] = (),
    ) -> HttpResponse:
        merged_headers = {**self.headers, **(headers or {})}
        last_error: Exception | None = None
        response: HttpResponse | None = None
        attempt = 0
        attempt_limit = max(1, max_attempts)
        rate_limit_attempt_limit = max(attempt_limit, 2)

        while attempt < attempt_limit:
            attempt += 1
            try:
                raw = self._session.request(
                    method,
                    url,
                    params=dict(params or {}),
                    headers=merged_headers,
                    data=data,
                    json=json_body,
                    timeout=self.timeout,
                )
                response = HttpResponse(
                    status_code=raw.status_code,
                    text=raw.text,
                    headers=dict(raw.headers),
                    url=str(raw.url),
                )
            except Exception as exc:  # noqa: BLE001 - curl_cffi raises transport-specific errors
                last_error = exc
                if attempt < attempt_limit:
                    wait = min(60.0, backoff * attempt + random.uniform(0.0, 1.0))
                    print(
                        f"SeatFinder transport retry {attempt}/{attempt_limit} "
                        f"in {wait:.1f}s: {exc}",
                        file=sys.stderr,
                        flush=True,
                    )
                    time.sleep(wait)
                    continue
                break

            if response.status_code in allow_statuses:
                return response
            if 200 <= response.status_code < 300:
                return response

            if response.status_code == 429 and attempt < rate_limit_attempt_limit:
                attempt_limit = rate_limit_attempt_limit
                retry_after = _dugout_retry_after_seconds(response.headers)
                if retry_after is None:
                    wait = min(
                        120.0,
                        backoff * (2 ** (attempt - 1)) + random.uniform(0.0, 1.0),
                    )
                    wait_source = "exponential-backoff"
                else:
                    # Retry-After is authoritative; do not retry earlier than requested.
                    wait = retry_after
                    wait_source = "Retry-After"
                if 429 in rotate_on:
                    self.rotate()
                print(
                    f"SeatFinder HTTP 429; {wait_source}={wait:.1f}s; "
                    f"retry {attempt + 1}/{attempt_limit}",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(wait)
                continue

            if response.status_code in rotate_on and attempt < max_attempts:
                self.rotate()
                wait = min(60.0, backoff * attempt + random.uniform(0.0, 1.0))
                time.sleep(wait)
                continue
            break

        if response is None:
            raise UpstreamError(
                f"Request failed: {last_error}",
                hint="Check your network connection or proxy",
                detail=url,
            )
        if response.status_code in (403, 429):
            retry_after = next(
                (str(v) for k, v in response.headers.items()
                 if str(k).casefold() == "retry-after"),
                None,
            )
            detail = url
            if retry_after:
                detail += f"; Retry-After={retry_after}"
            raise BlockedError(
                f"Upstream blocked the request (HTTP {response.status_code})",
                hint="The provider rate-limited or blocked this request; retry policy exhausted",
                detail=detail,
            )
        raise UpstreamError(
            f"Unexpected upstream response: HTTP {response.status_code}",
            detail=url,
        )

'''
    source = source[:start] + replacement + source[end:]
    path.write_text(source, encoding="utf-8")
    compile(source, str(path), "exec")
    print(f"Applied SeatFinder Retry-After handling to {path}")


if __name__ == "__main__":
    main()
