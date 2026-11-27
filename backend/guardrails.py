"""Shared, bounded resource admission. In-memory state is development-only."""

import hashlib
import json
import secrets
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager

from redis import Redis, RedisError

from .config import settings


class ResourceBusy(Exception):
    def __init__(self, retry_after=30, reason="budget_exhausted"):
        self.retry_after = max(1, int(retry_after))
        self.reason = reason
        super().__init__("RESOURCE_BUSY")


class GuardUnavailable(Exception):
    pass


_lock = threading.RLock()
_memory = OrderedDict()
MAX_LOCAL_KEYS = 4096
COUNTER = """
local n = tonumber(redis.call('GET', KEYS[1]) or '0')
if n >= tonumber(ARGV[1]) then return math.max(1, redis.call('TTL', KEYS[1])) end
n = redis.call('INCR', KEYS[1])
if n == 1 then redis.call('EXPIRE', KEYS[1], ARGV[2]) end
return -1
"""
LEASE = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[1])
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[2]) then return 0 end
redis.call('ZADD', KEYS[1], ARGV[3], ARGV[4])
redis.call('EXPIRE', KEYS[1], ARGV[5])
return 1
"""


def reset_local():
    with _lock:
        _memory.clear()


def _key(kind, scope):
    return "ss:guard:" + kind + ":" + hashlib.sha256(scope.encode()).hexdigest()


def _client():
    return Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2)


def _entry(key, ttl, initial):
    now = time.time()
    for stale in [k for k, (end, _) in _memory.items() if end <= now]:
        del _memory[stale]
    if key not in _memory:
        if len(_memory) >= MAX_LOCAL_KEYS:
            # Never evict a live limiter/lease and accidentally reset its allowance.
            raise GuardUnavailable("Local guard capacity exceeded")
        _memory[key] = (now + ttl, initial)
    _memory.move_to_end(key)
    return _memory[key]


def take(scope, limit, seconds):
    key = _key("rate", scope)
    if settings.rate_limit_backend == "redis":
        try:
            with _client() as client:
                retry = int(client.eval(COUNTER, 1, key, limit, seconds))
        except RedisError as exc:
            raise GuardUnavailable() from exc
        if retry != -1:
            raise ResourceBusy(retry)
    else:
        with _lock:
            end, count = _entry(key, seconds, 0)
            if count >= limit:
                raise ResourceBusy(end - time.time() + 1)
            _memory[key] = (end, count + 1)


@contextmanager
def lease(scope, capacity, seconds=120):
    key, token = _key("lease", scope), secrets.token_hex(16)
    if settings.rate_limit_backend == "redis":
        try:
            with _client() as client:
                accepted = client.eval(
                    LEASE, 1, key, time.time(), capacity, time.time() + seconds, token, seconds + 1
                )
        except RedisError as exc:
            raise GuardUnavailable() from exc
        if not accepted:
            raise ResourceBusy(5, "lease_busy")
    else:
        with _lock:
            _, slots = _entry(key, seconds + 1, {})
            for expired in [k for k, end in slots.items() if end <= time.time()]:
                del slots[expired]
            if len(slots) >= capacity:
                raise ResourceBusy(5, "lease_busy")
            slots[token] = time.time() + seconds
            _memory[key] = (time.time() + seconds + 1, slots)
    try:
        yield
    finally:
        if settings.rate_limit_backend == "redis":
            try:
                with _client() as client:
                    client.zrem(key, token)
            except RedisError:
                pass  # The owned lease expires; never remove another owner's lock.
        else:
            with _lock:
                if key in _memory:
                    _memory[key][1].pop(token, None)


def cache_get(scope):
    key = _key("prediction", scope)
    if settings.rate_limit_backend == "redis":
        try:
            with _client() as client:
                value = client.get(key)
            return json.loads(value) if value else None
        except (RedisError, ValueError, TypeError) as exc:
            raise GuardUnavailable() from exc
    with _lock:
        entry = _memory.get(key)
        return json.loads(entry[1]) if entry and entry[0] > time.time() else None


def cache_put(scope, value):
    key = _key("prediction", scope)
    value = json.dumps(value)
    if settings.rate_limit_backend == "redis":
        try:
            with _client() as client:
                client.set(key, value, ex=settings.prediction_cache_seconds)
        except RedisError as exc:
            raise GuardUnavailable() from exc
    else:
        with _lock:
            end, _ = _entry(key, settings.prediction_cache_seconds, value)
            _memory[key] = (end, value)
