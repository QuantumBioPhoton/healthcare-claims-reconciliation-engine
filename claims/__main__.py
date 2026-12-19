import argparse
import csv
import json
import sys
from pathlib import Path

from .reconcile import reconcile
from .x12 import parse_837, parse_835


def main() -> int:
    p = argparse.ArgumentParser(description="Reconcile synthetic claim and remittance transactions")
    p.add_argument("--claims", nargs="+", required=True)
    p.add_argument("--remits", nargs="+", required=True)
    p.add_argument("--output", type=Path)
    p.add_argument("--exceptions", type=Path)
    p.add_argument("--strict", action="store_true", help="Exit 1 if claims require review")
    args = p.parse_args()
    try:
        submissions = [c for name in args.claims for c in parse_837(Path(name).read_text(encoding="utf-8"))]
        remittances = [r for name in args.remits for r in parse_835(Path(name).read_text(encoding="utf-8"))]
        report = reconcile(submissions, remittances)
        result = json.dumps(report, indent=2) + "\n"
        if args.output:
            args.output.write_text(result, encoding="utf-8")
        else:
            print(result, end="")
        if args.exceptions:
            with args.exceptions.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["claim_control", "code", "line_reference", "detail"])
                for claim in report["claims"]:
                    for finding in claim["findings"]:
                        writer.writerow([claim["claim_control"], finding["code"], finding["line"], finding["detail"]])
    except (OSError, ValueError, IndexError) as exc:
        print(f"Input rejected: {exc}", file=sys.stderr)
        return 2
    return int(args.strict and report["summary"]["review"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
