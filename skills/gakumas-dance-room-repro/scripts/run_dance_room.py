"""Portable CLI wrapper to enter the 3-person Dance Practice Room (pure stdlib)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _locate_gaku_python() -> Path:
    env_p = os.environ.get("GAKU_AUTOTOOLS_PYTHON", "").strip()
    if env_p and Path(env_p).is_dir():
        return Path(env_p)
    cur = HERE
    for _ in range(6):
        for rel in ("python", "git-work/GakuAutoTools/python", "GakuAutoTools/python"):
            cand = cur / rel
            if (cand / "flow_runner.py").is_file():
                return cand
        if cur.parent == cur:
            break
        cur = cur.parent
    raise FileNotFoundError("Could not locate GakuAutoTools/python; set GAKU_AUTOTOOLS_PYTHON")


GAKU_PY = _locate_gaku_python()
if str(GAKU_PY) not in sys.path:
    sys.path.insert(0, str(GAKU_PY))

from client import GakuAutoToolsClient  # noqa: E402
from flow_runner import run_flow  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Enter 3-person Dance Practice Room from Home")
    ap.add_argument("--url", default=None)
    ap.add_argument("--token", default=None)
    ap.add_argument("--repro", action="store_true", help="Collect repro_bundle after reaching Dance Room")
    ap.add_argument("--name", default="dance_room_check", help="Bundle name when --repro is set")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    res = run_flow(
        GakuAutoToolsClient(base_url=args.url, token=args.token),
        "home_to_dance_room",
        params={"run_repro": args.repro, "repro_name": args.name},
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
