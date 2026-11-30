"""检测服务自检：注入故障作为 Ground Truth，检测器只读快照。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.detection import DetectionService  # noqa: E402
from app.kernel.simulator import Simulator  # noqa: E402
from app.kernel.store import EventStore  # noqa: E402


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    store = EventStore(":memory:")
    sim = Simulator(store)
    detector = DetectionService(sim, store, interval=0.01,
                                confirm_samples=2, clear_samples=3)
    sim.detector = detector

    sim.inject_anomaly("bess.over_temp", duration_s=3600)
    for _ in range(120):
        sim.step(30)
        detector.scan()

    detected = [e for e in store.since(0, 10000) if e.type == "anomaly.detected"]
    active = detector.to_list()
    print("=" * 60)
    print("PVSC-Agent detection check")
    print("=" * 60)
    print("detected events:", len(detected))
    print("active detections:", [(d["id"], d["kind"], d["confidence"]) for d in active])
    ok = bool(detected) and any(d["kind"] == "bess.over_temp" for d in active)
    print("RESULT:", "ALL PASS" if ok else "FAIL")
    store.close()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
