#!/usr/bin/env python3
"""Entry point: python3 main.py /input /app/output /app/work

No shell features are required: the execution image often has `sh` and no
`bash`, and an entry point that needs bash fails before it can report why.
Exit code 0 means "result.json was written", which is the contract; whether the
run was a success is in result.json's status, not in the exit code.
"""

import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
RESOURCES = os.path.join(HERE, "resources")
if RESOURCES not in sys.path:
    sys.path.insert(0, RESOURCES)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    input_dir = argv[0] if len(argv) > 0 else "/input"
    out_dir = argv[1] if len(argv) > 1 else "/app/output"
    work_dir = argv[2] if len(argv) > 2 else "/app/work"
    input_dir = os.path.abspath(input_dir)
    out_dir = os.path.abspath(out_dir)
    work_dir = os.path.abspath(work_dir)
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(work_dir, exist_ok=True)

    try:
        import talk_compile
        result = talk_compile.run(input_dir, out_dir, work_dir)
    except Exception as error:                     # noqa: BLE001 - reported, not hidden
        traceback.print_exc()
        import talk_compile
        result = talk_compile.fallback(input_dir, out_dir, work_dir, error)

    summary = {
        "status": (result or {}).get("status"),
        "slides": (result or {}).get("slide_count"),
        "case_id": (result or {}).get("case_id"),
        "checks": ((result or {}).get("checks") or {}).get("editorial"),
        "preview": ((result or {}).get("preview") or {}).get("mode"),
        "out": out_dir,
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
