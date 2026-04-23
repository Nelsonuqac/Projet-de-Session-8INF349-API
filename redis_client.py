def create_redis_client(redis_url: str):
    import redis

    # Keep raw bytes in Redis so RQ can safely read job payloads.
    return redis.Redis.from_url(redis_url, decode_responses=False)
