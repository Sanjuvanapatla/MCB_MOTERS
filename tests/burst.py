"""Small synchronized HTTPS shift change in a temporary database, using public camera samples."""

import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from threading import Barrier

import httpx

from shiftpin.core import now_ms
from shiftpin.vision import Vision

from .browser import OWNER, PIN, local_server
from .media import encode, frames

PEOPLE = 8


def post(client, route, **body):
    response = client.post("/api/" + route, json=body)
    if response.status_code != 200:
        raise AssertionError((route, response.status_code, response.json().get("code")))
    return response.json()


def point():
    return dict(lat=PIN["latitude"], lon=PIN["longitude"], accuracy=4.0, measured_at=now_ms())


def main():
    vision = Vision(2)
    samples = {n: encode(f) for n, f in frames(vision).items()}
    with local_server(vision) as (origin, app):

        def connection():
            # Only the isolated localhost server with a one-hour self-signed certificate.
            return httpx.Client(
                base_url=origin,
                headers={"Origin": origin, "X-ShiftPin": "1"},
                trust_env=False,
                verify=False,
                timeout=15,
            )

        with connection() as manager:
            post(manager, "login", login="MGR-01", password=OWNER)
            store = post(
                manager,
                "stores",
                name="Load test",
                address="Temporary",
                lat=PIN["latitude"],
                lon=PIN["longitude"],
                radius=100,
            )
            invites = [
                post(
                    manager,
                    "employees",
                    login=f"staff{i}",
                    name=f"Test worker {i}",
                    store_id=store["id"],
                )
                for i in range(PEOPLE)
            ]
            barrier = Barrier(PEOPLE, timeout=30)

            def worker(invite):
                timings = []
                with connection() as client:
                    post(client, "login", login=invite["login"], password=invite["temporary"])
                    post(
                        client,
                        "password",
                        current=invite["temporary"],
                        password=secrets.token_urlsafe(16),
                    )
                    for action, poses in [
                        ("enroll", (306, 441, 510)),
                        ("in", (315, 438, 513)),
                        ("out", (309, 483, 501)),
                    ]:
                        barrier.wait()
                        start = post(
                            client,
                            "challenges",
                            action=action,
                            position=point(),
                            consent=action == "enroll",
                        )

                        def frame(index, token=start["token"]):
                            before = time.perf_counter()
                            result = post(
                                client,
                                "frame",
                                token=token,
                                image=samples[index],
                                position=point(),
                            )
                            timings.append(1000 * (time.perf_counter() - before))
                            return result

                        first = frame(poses[0])
                        assert first["stage"] == "turn"
                        time.sleep(0.6)
                        second = frame(poses[1] if first["direction"] == "right" else -poses[1])
                        assert second["stage"] == "return", second
                        time.sleep(0.6)
                        done = frame(poses[2])
                        assert done["complete"] and done["action"] == action
                    state = client.get("/api/state").json()
                    assert len(state["shifts"]) == 1 and state["shifts"][0]["ended"]
                return timings

            with ThreadPoolExecutor(PEOPLE) as pool:
                timings = [ms for result in pool.map(worker, invites) for ms in result]
            with app.state.db.connection() as c:
                assert c.execute("SELECT count(*) FROM shifts").fetchone()[0] == PEOPLE
                assert c.execute("SELECT count(DISTINCT person) FROM shifts").fetchone()[0] == PEOPLE
            assert len(manager.get("/api/state").json()["events"]) == PEOPLE * 3
            print(
                f"{PEOPLE} simultaneous accounts, {len(timings)} verified frames, {PEOPLE} complete shifts."
            )
            print(f"Local request times (ms), median {median(timings):.0f}, maximum {max(timings):.0f}.")


if __name__ == "__main__":
    main()
