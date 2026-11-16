"""Atomic shared sliding-window rate limit for multiple API processes."""

import hashlib
import secrets
import time

from redis.asyncio import Redis

SCRIPT = """
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[1])
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[3]) then return 0 end
redis.call('ZADD', KEYS[1], ARGV[2], ARGV[4])
redis.call('EXPIRE', KEYS[1], 61)
return 1
"""


async def allowed(url, client_ip, path, limit):
    now = time.time()
    key = "ss:rate:" + hashlib.sha256((client_ip + ":" + path).encode()).hexdigest()
    async with Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2) as redis:
        return bool(await redis.eval(SCRIPT, 1, key, now - 60, now, limit, secrets.token_hex(16)))
