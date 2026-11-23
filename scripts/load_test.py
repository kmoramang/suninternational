from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections import Counter

import httpx

PREFERENCES = json.dumps(
    {
        "email": True,
        "sms": False,
        "push": True,
        "marketing_consent": True,
        "language": "en-ZA",
    }
).encode("utf-8")


def is_write_request(index: int, put_percent: int) -> bool:
    return index % 100 < put_percent


async def seed_customers(base_url: str, count: int) -> None:
    if count < 1:
        raise ValueError("at least one seeded customer is required")
    async with httpx.AsyncClient(base_url=base_url, timeout=5) as client:
        for index in range(count):
            response = await client.put(
                f"/customers/load-{index}/preferences",
                content=PREFERENCES,
                headers={"Content-Type": "application/json"},
            )
            if response.status_code != 200:
                raise RuntimeError(
                    f"Could not seed customer load-{index}: "
                    f"HTTP {response.status_code} {response.text}"
                )
    print(f"Seeded {count} customers before the measured phases.", flush=True)


async def run_phase(
    name: str,
    rate: int,
    duration_seconds: int,
    base_url: str,
    concurrency: int,
    seeded_customers: int = 100,
    put_percent: int = 10,
) -> Counter[int]:
    if seeded_customers < 1:
        raise ValueError("at least one seeded customer is required")
    if not 0 <= put_percent <= 100:
        raise ValueError("PUT percentage must be between 0 and 100")
    print(
        f"{name}: {rate} requests/s for {duration_seconds}s "
        f"({100 - put_percent}% GET / {put_percent}% PUT)",
        flush=True,
    )
    results: Counter[int] = Counter()
    started = time.monotonic()
    total = rate * duration_seconds
    queue: asyncio.Queue[tuple[int, float] | None] = asyncio.Queue(maxsize=concurrency * 2)

    async with httpx.AsyncClient(
        base_url=base_url,
        timeout=5,
        limits=httpx.Limits(
            max_connections=concurrency,
            max_keepalive_connections=concurrency,
        ),
    ) as client:

        async def worker() -> None:
            while True:
                item = await queue.get()
                try:
                    if item is None:
                        return
                    index, scheduled_at = item
                    await asyncio.sleep(max(0, scheduled_at - time.monotonic()))
                    customer_path = f"/customers/load-{index % seeded_customers}/preferences"
                    try:
                        if is_write_request(index, put_percent):
                            response = await client.put(
                                customer_path,
                                content=PREFERENCES,
                                headers={"Content-Type": "application/json"},
                            )
                        else:
                            response = await client.get(customer_path)
                        results[response.status_code] += 1
                    except httpx.HTTPError:
                        results[0] += 1
                finally:
                    queue.task_done()

        workers = [asyncio.create_task(worker()) for _ in range(concurrency)]
        try:
            for index in range(total):
                await queue.put((index, started + index / rate))
            await queue.join()
        finally:
            for _ in workers:
                await queue.put(None)
            await asyncio.gather(*workers)
    elapsed = time.monotonic() - started
    summary = ", ".join(
        f"{status or 'network-error'}={count}" for status, count in sorted(results.items())
    )
    print(
        f"{name}: completed {sum(results.values())} requests in {elapsed:.1f}s ({summary})",
        flush=True,
    )
    return results


async def monitor_get_availability(
    base_url: str,
    duration_seconds: int,
    customer_id: str = "load-0",
    interval_seconds: float = 1.0,
) -> Counter[int]:
    results: Counter[int] = Counter()
    async with httpx.AsyncClient(base_url=base_url, timeout=5) as client:
        started = time.monotonic()
        while time.monotonic() - started < duration_seconds:
            probe_started = time.monotonic()
            try:
                response = await client.get(f"/customers/{customer_id}/preferences")
                results[response.status_code] += 1
            except httpx.HTTPError:
                results[0] += 1
            await asyncio.sleep(max(0, interval_seconds - (time.monotonic() - probe_started)))
    total = sum(results.values())
    available = results[200]
    percentage = 100 * available / total if total else 0
    print(
        f"GET availability probe: {available}/{total} successful "
        f"({percentage:.2f}%); statuses "
        + ", ".join(
            f"{code or 'network-error'}={count}" for code, count in sorted(results.items())
        ),
        flush=True,
    )
    return results


async def wait_until(peak_at: str | None, baseline_seconds: int) -> None:
    if peak_at is None:
        return
    from datetime import datetime

    scheduled = datetime.fromisoformat(peak_at)
    if scheduled.tzinfo is None:
        raise ValueError("--start-at must include a timezone offset")
    baseline_start = scheduled.timestamp() - baseline_seconds
    delay = baseline_start - time.time()
    if delay < 0:
        raise ValueError("--start-at must allow the full baseline phase before the peak")
    baseline_time = datetime.fromtimestamp(baseline_start, scheduled.tzinfo)
    print(
        f"Waiting until {baseline_time.isoformat()} for the baseline; "
        f"peak starts at {scheduled.isoformat()}",
        flush=True,
    )
    await asyncio.sleep(delay)


async def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run the brief's baseline and peak API traffic profile."
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--baseline-rps", type=int, default=25)
    parser.add_argument("--baseline-seconds", type=int, default=900)
    parser.add_argument("--peak-rps", type=int, default=400)
    parser.add_argument("--peak-seconds", type=int, default=900)
    parser.add_argument("--concurrency", type=int, default=512)
    parser.add_argument("--seed-customers", type=int, default=100)
    parser.add_argument("--put-percent", type=int, default=10)
    parser.add_argument(
        "--start-at",
        help="peak start as a timezone-aware ISO timestamp; use Wednesday 10:00 local time",
    )
    args = parser.parse_args()
    if min(args.baseline_rps, args.peak_rps, args.baseline_seconds, args.peak_seconds) <= 0:
        parser.error("rates and phase durations must be positive")
    if args.concurrency < 1:
        parser.error("--concurrency must be positive")
    if args.seed_customers < 1 or not 0 <= args.put_percent <= 100:
        parser.error("--seed-customers must be positive and --put-percent must be 0-100")
    try:
        await seed_customers(args.base_url, args.seed_customers)
        await wait_until(args.start_at, args.baseline_seconds)
        await run_phase(
            "baseline",
            args.baseline_rps,
            args.baseline_seconds,
            args.base_url,
            args.concurrency,
            args.seed_customers,
            args.put_percent,
        )
        await run_phase(
            "Wednesday peak",
            args.peak_rps,
            args.peak_seconds,
            args.base_url,
            args.concurrency,
            args.seed_customers,
            args.put_percent,
        )
    except ValueError as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
