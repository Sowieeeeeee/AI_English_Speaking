"""Offline dry run and report validation. No transport, credentials or device I/O."""

import argparse
import json
import sys

from pydantic import TypeAdapter

from .measure import Budget, Trial, summarize
from .samples import simulate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--simulate", type=int, choices=(10, 100))
    mode.add_argument("--recompute", action="store_true", help="read a JSON trial array on stdin")
    parser.add_argument("--units", type=int, help="limit simulated attempts")
    parser.add_argument("--raw", action="store_true", help="print only the sanitized array")
    args = parser.parse_args()
    if args.units is not None and (args.recompute or args.units < 0):
        parser.error("--units must be non-negative and is only for simulation")
    try:
        if args.recompute:
            trials = TypeAdapter(list[Trial]).validate_json(sys.stdin.buffer.read())
        else:
            size = args.simulate or 10
            trials = simulate(size, Budget(size, size if args.units is None else args.units))
        if not trials and not args.recompute:
            print("[]" if args.raw else '{"source":"synthetic","attempted":0,"budget_stop":true}')
            return
        report = summarize(trials)
    except ValueError:
        parser.error("invalid benchmark data, check fields, source, sample IDs and times")
    if args.raw:
        print(json.dumps([t.model_dump(exclude_none=True) for t in trials]))
    else:
        if not args.recompute:
            report["budget_stop"] = len(trials) < size
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
