#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="ArchServer privileged helper (runs only when explicitly invoked)")
    parser.add_argument("--apply", action="store_true", help="Apply the plan received on stdin")
    args = parser.parse_args()

    payload = sys.stdin.read().strip()
    if not payload:
        print("No plan received", file=sys.stderr)
        return 2
    try:
        plan = json.loads(payload)
    except Exception as e:
        print(f"Invalid plan: {e}", file=sys.stderr)
        return 2

    # Safety: skeleton does not apply changes yet.
    print("ArchServer helper received plan:")
    print(json.dumps(plan, indent=2, ensure_ascii=False))
    if args.apply:
        print("MVP skeleton: nenhuma alteração foi aplicada. Implementação das ações virá nas próximas etapas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
