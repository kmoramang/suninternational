from __future__ import annotations

import argparse
import asyncio
import json
import urllib.error
import urllib.request

from load_test import monitor_get_availability, run_phase, seed_customers


def request(method: str, url: str, payload: dict[str, object] | None = None) -> tuple[int, bytes]:
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    operation = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(operation, timeout=5) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


async def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inject consent latency and observe safe failure and recovery."
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--consent-admin-url", default="http://127.0.0.1:8081")
    parser.add_argument("--rate", type=int, default=400)
    parser.add_argument("--duration-seconds", type=int, default=300)
    parser.add_argument("--delay-seconds", type=float, default=1.0)
    args = parser.parse_args()
    if min(args.rate, args.duration_seconds) <= 0 or args.delay_seconds <= 0:
        parser.error("rate, duration, and delay must be positive")

    await seed_customers(args.base_url, 1)
    admin = f"{args.consent_admin_url}/admin/fault"
    status, body = request("PUT", admin, {"delay_seconds": args.delay_seconds})
    if status != 200:
        details = body.decode(errors="replace")
        raise RuntimeError(f"Could not enable the consent fault ({status}): {details}")
    print(f"Consent delay enabled: {body.decode()}", flush=True)
    tasks = [
        asyncio.create_task(
            run_phase(
                "consent dependency fault",
                args.rate,
                args.duration_seconds,
                args.base_url,
                max(args.rate, 1),
                seeded_customers=1,
                put_percent=100,
            )
        ),
        asyncio.create_task(
            monitor_get_availability(
                args.base_url,
                args.duration_seconds,
                customer_id="load-0",
            )
        ),
    ]
    try:
        results, get_results = await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        status, body = request("PUT", admin, {"delay_seconds": 0})
        if status != 200:
            details = body.decode(errors="replace")
            raise RuntimeError(f"Could not reset the consent fault ({status}): {details}")
        print("Consent delay reset to zero.", flush=True)

    print(
        "Fault phase HTTP results: "
        + ", ".join(f"{code}={count}" for code, count in sorted(results.items())),
        flush=True,
    )
    get_total = sum(get_results.values())
    print(
        f"Fault phase results: {results[503]} PUT requests returned 503; "
        f"GET availability probes succeeded {get_results[200]}/{get_total} times.",
        flush=True,
    )
    print(
        "Inspect http://127.0.0.1:9090/alerts and Grafana at http://127.0.0.1:3000",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
