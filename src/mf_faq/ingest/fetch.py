"""Fetches approved pages gently: one at a time, with a delay and limited retries."""

import time
from collections.abc import Callable
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from mf_faq.ingest.errors import SourceError

MAX_BYTES = 10_000_000
RETRY_STATUSES = {429, 500, 502, 503, 504}


class Fetcher:
    def __init__(
        self,
        client: httpx.Client,
        *,
        delay: float = 2.0,
        attempts: int = 3,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = client
        self._delay = delay
        self._attempts = attempts
        self._sleep = sleep
        self._robots: dict[str, RobotFileParser] = {}
        self._started = False

    def get_page(self, url: str) -> bytes:
        """Return an HTML page, or raise SourceError."""
        if not self._robots_for(url).can_fetch("*", url):
            raise SourceError(f"{url}: robots.txt does not allow this page")
        status, content_type, body = self._request(url)
        # Redirects are errors: a moved page could be a different scheme or site.
        if status != 200:
            raise SourceError(f"{url}: HTTP {status}")
        if "html" not in content_type:
            raise SourceError(f"{url}: expected HTML but got {content_type or 'no content type'}")
        return body

    def _robots_for(self, url: str) -> RobotFileParser:
        host = urlsplit(url).netloc
        if host not in self._robots:
            robots_url = f"https://{host}/robots.txt"
            status, _, body = self._request(robots_url)
            if status != 200 and not 400 <= status < 500:
                raise SourceError(f"{robots_url}: HTTP {status}")
            parser = RobotFileParser()
            # A missing robots.txt means there are no restrictions.
            parser.parse(body.decode("utf-8", "replace").splitlines() if status == 200 else [])
            self._robots[host] = parser
        return self._robots[host]

    def _request(self, url: str) -> tuple[int, str, bytes]:
        problem = ""
        for attempt in range(self._attempts):
            if self._started:
                self._sleep(self._delay * 2**attempt)
            self._started = True
            try:
                with self._client.stream("GET", url, follow_redirects=False) as response:
                    if response.status_code in RETRY_STATUSES:
                        problem = f"HTTP {response.status_code}"
                        continue
                    body = bytearray()
                    for part in response.iter_bytes():
                        body += part
                        if len(body) > MAX_BYTES:
                            raise SourceError(f"{url}: larger than {MAX_BYTES} bytes")
                    return (
                        response.status_code,
                        response.headers.get("content-type", ""),
                        bytes(body),
                    )
            except httpx.TransportError as error:
                problem = type(error).__name__
        raise SourceError(f"{url}: {problem} after {self._attempts} attempts")
