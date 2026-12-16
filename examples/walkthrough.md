Here is how one request travels through the service.

```walkthrough images/architecture.png
This is the whole request path.
[2, 36, 22, 24] The client sends a request to the load balancer.
[28, 36, 23, 24] The load balancer picks one of the app servers, round robin.
[55, 14, 22, 68] Any app server can answer, because none of them keeps state.
[80, 22, 18, 56] Each server checks the cache first and only reads the database on a miss.
```

Now the same idea in code.

```walkthrough python
def get(key):
    value = cache.get(key)
    if value is not None:
        return value
    value = db.read(key)
    cache.set(key, value, ttl=300)
    return value
---
[2-4] A hit is served straight from memory.
[5] A miss goes to the database.
[6] The answer is cached for five minutes, so the next read is a hit.
```
