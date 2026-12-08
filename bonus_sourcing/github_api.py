"""A small client for the official GitHub REST API (public data only), built to stay far under the documented limits.

Limits read from GitHub's docs on 2026-12-08 (see README.md): 60 core requests per hour unauthenticated (5,000 with a token),
search 10 per minute unauthenticated (30 with a token), secondary limits (no more than 100 concurrent requests; back off on 403/429).
This client is sequential, spaces its calls, keeps a hard call budget, caches every response on disk, and on a 403 or 429 stops
(never retries in a loop). A token is read from the GITHUB_TOKEN environment variable only if set, is never printed, logged or stored.
"""
import hashlib
import json
import os
import time

import requests

API = "https://api.github.com"
USER_AGENT = "jd-sourcing-research-prototype/1.0"


class ApiError(Exception):
    pass


class RateLimited(ApiError):
    pass


class BudgetExhausted(ApiError):
    pass


class Forbidden(ApiError):
    """A 403 that is not a rate limit (for example a contributor list that is too large): this resource is skipped, the run goes on."""


class GitHubClient:
    def __init__(self, token=None, session=None, cache_dir=None, call_budget=45, search_interval=None, core_interval=1.0, sleep=time.sleep, clock=time.monotonic):
        self.token = token
        self.session = session or requests.Session()
        self.cache_dir = cache_dir
        self.call_budget = call_budget
        self.search_interval = search_interval if search_interval is not None else (2.5 if token else 6.5)   # 30/min and 10/min, with margin
        self.core_interval = core_interval
        self.sleep, self.clock = sleep, clock
        self.calls, self.log, self.cached, self.last_limit = 0, [], 0, {}
        self._last = {"search": None, "core": None}

    def _headers(self):
        h = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}
        if self.token:
            h["Authorization"] = "Bearer " + self.token
        return h

    def _cache_path(self, url, params):
        if not self.cache_dir:
            return None
        key = hashlib.sha256((url + json.dumps(params or {}, sort_keys=True)).encode()).hexdigest()[:24]
        return os.path.join(self.cache_dir, key + ".json")

    def _pace(self, bucket):
        gap = self.search_interval if bucket == "search" else self.core_interval
        last = self._last[bucket]
        if last is not None:
            wait = gap - (self.clock() - last)
            if wait > 0:
                self.sleep(wait)
        self._last[bucket] = self.clock()

    def get(self, path, params=None):
        url = API + path
        cp = self._cache_path(url, params)
        if cp and os.path.isfile(cp):
            self.cached += 1
            with open(cp, encoding="utf-8") as handle:
                return json.load(handle)
        if self.calls >= self.call_budget:
            raise BudgetExhausted("call budget of %d requests reached" % self.call_budget)
        self._pace("search" if path.startswith("/search/") else "core")
        self.calls += 1
        resp = self.session.get(url, params=params, headers=self._headers(), timeout=20)
        remaining = resp.headers.get("x-ratelimit-remaining")
        self.last_limit = {"limit": resp.headers.get("x-ratelimit-limit"), "remaining": remaining, "reset": resp.headers.get("x-ratelimit-reset"),
                           "resource": resp.headers.get("x-ratelimit-resource")}
        self.log.append({"path": path, "status": resp.status_code, "remaining": remaining})
        if resp.status_code in (403, 429):
            try:
                message = str((resp.json() or {}).get("message", ""))
            except Exception:
                message = ""
            limited = (resp.status_code == 429 or remaining == "0" or resp.headers.get("retry-after") is not None
                       or "rate limit" in message.lower() or "abuse" in message.lower())
            if not limited:
                raise Forbidden("HTTP 403 for %s: %s" % (path, message[:120]))
            raise RateLimited("HTTP %d (remaining=%s, retry-after=%s, reset=%s): stopped, not retried" % (
                resp.status_code, remaining, resp.headers.get("retry-after"), resp.headers.get("x-ratelimit-reset")))
        if resp.status_code == 404:
            return None
        if resp.status_code != 200:
            raise ApiError("HTTP %d for %s" % (resp.status_code, path))
        data = resp.json()
        if cp:
            os.makedirs(self.cache_dir, exist_ok=True)
            with open(cp, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
        return data
