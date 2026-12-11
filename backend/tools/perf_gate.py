"""CI performance gate for perf_check.py output.

Usage:
    python backend/tools/perf_gate.py \
        --json docs/evidence/p95-8.json \
        --max-p95-ms 300 \
        --max-errors 0

For the nightly soak job, also pass:
    --soak-json docs/evidence/soak.json --max-rss-growth-mb 50
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def load(path: Path) -> dict:
    if not path.is_file():
        raise SystemExit(f"missing file: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit(f"invalid JSON {path}: {exc}") from exc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", required=True, help="p95 JSON produced by perf_check.py")
    ap.add_argument("--max-p95-ms", type=float, default=300.0)
    ap.add_argument("--max-errors", type=int, default=0)
    ap.add_argument("--soak-json", help="optional soak JSON")
    ap.add_argument("--max-rss-growth-mb", type=float, default=50.0)
    args = ap.parse_args()

    payload = load(Path(args.json))
    rows = [
        row
        for rounds in (payload.get("endpoints") or {}).values()
        for row in rounds
    ]
    if not rows:
        print("FAIL: no P95 rows")
        return 1

    worst_p95 = max(float(r["p95_ms"]) for r in rows)
    total_errors = sum(int(r.get("errors", 0)) for r in rows)
    concurrency = payload.get("concurrency", "?")

    print(f"CI perf gate: concurrency={concurrency}, rows={len(rows)}")
    for r in rows:
        print(f"  {r['endpoint']:8s} round={r['round']} p95={r['p95_ms']:.1f}ms errors={r['errors']}")

    failed = False
    if worst_p95 > args.max_p95_ms:
        print(f"FAIL: worst P95 {worst_p95:.1f}ms > {args.max_p95_ms:.1f}ms")
        failed = True
    if total_errors > args.max_errors:
        print(f"FAIL: {total_errors} request errors > {args.max_errors}")
        failed = True

    if args.soak_json:
        soak = load(Path(args.soak_json))
        soak_errors = int(soak.get("errors", 0))
        rss_growth = float(soak.get("rss_growth_mb", 0))
        print(
            f"CI soak gate: samples={soak.get('samples')} errors={soak_errors} "
            f"rss_growth={rss_growth:.1f}MB"
        )
        if soak_errors > 0:
            print(f"FAIL: soak errors={soak_errors}")
            failed = True
        if rss_growth > args.max_rss_growth_mb:
            print(
                f"FAIL: soak RSS growth {rss_growth:.1f}MB > "
                f"{args.max_rss_growth_mb:.1f}MB"
            )
            failed = True

    if failed:
        return 1
    print(f"PASS: worst P95={worst_p95:.1f}ms, errors={total_errors}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
