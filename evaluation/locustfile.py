"""Low risk routing smoke load against a disposable local SafeSpace instance.

Run explicitly with Locust, for example:
locust -f evaluation/locustfile.py --host http://localhost:8000 --users 5 --spawn-rate 1 --run-time 60s
"""

import random
import string
import uuid

from locust import HttpUser, between, task


def random_comment():
    suffix = "".join(random.choices(string.ascii_lowercase, k=20))
    return "Local routing evaluation " + suffix


class ModeratorLoadUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        suffix = "".join(random.choices(string.ascii_lowercase + string.digits, k=10))
        self.email = f"load_{suffix}@test.local"
        self.password = "LoadTest-Pass1234"
        self.client.post(
            "/api/auth/register",
            json={"email": self.email, "password": self.password, "name": "Load User"},
        )
        self.client.post("/api/auth/login", json={"email": self.email, "password": self.password})

    @task(5)
    def submit_comment(self):
        with self.client.post(
            "/api/comments",
            json={"text": random_comment(), "language": "en"},
            headers={"Idempotency-Key": uuid.uuid4().hex},
            name="/api/comments [submit]",
            catch_response=True,
        ) as response:
            if response.status_code in (201, 429, 503):
                response.success()
            else:
                response.failure(f"Unexpected HTTP {response.status_code}")

    @task(2)
    def view_feed(self):
        self.client.get("/api/comments", name="/api/comments [feed]")

