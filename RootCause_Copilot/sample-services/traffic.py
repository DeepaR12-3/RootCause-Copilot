"""Steady sample traffic against the storefront. Standard library only, to stay small."""
import json
import os
import random
import time
import urllib.error
import urllib.request

BASE = os.environ.get("STOREFRONT_URL", "http://127.0.0.1:8101")
INTERVAL = float(os.environ.get("TRAFFIC_INTERVAL_SECONDS", "0.5"))


def send(path: str, body: dict | None = None) -> None:
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    request = urllib.request.Request(BASE + path, data=data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            response.read()
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        pass  # Failures are what the platform observes; the generator keeps going.


while True:
    if random.random() < 0.6:
        send("/products")
    else:
        send("/checkout", {"product_id": random.randint(1, 3), "amount": random.randint(100, 5000)})
    time.sleep(INTERVAL)
