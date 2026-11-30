"""Command-line entry point: ``fieldcheck <command>``."""

from __future__ import annotations

import argparse
import sys
from collections import Counter

from fieldcheck.items import load_items
from fieldcheck.metrics import POSITIVE
from fieldcheck.splits import stratified_split

CASE_STUDY_REVIEWS = [
    "Butink_2023",
    "Filges_2018",
    "Mejean_2024",
    "Sanchez-Gomez_2024",
    "van_der_Valk_2021",
]


def cmd_validate(args: argparse.Namespace) -> int:
    result = load_items(args.items)
    for e in result.errors:
        print(f"error: {e}")
    for w in result.warnings:
        print(f"warning: {w}")
    if not result.ok:
        print(f"\n{len(result.errors)} problem(s) found. Fix them and run validate again.")
        return 1
    counts = Counter(i.label for i in result.items)
    dev, test = stratified_split(result.items, args.dev_fraction)
    n = len(result.items)
    print(f"{n} items: {counts[POSITIVE]} include, {n - counts[POSITIVE]} exclude")
    print(f"inclusion rate: {counts[POSITIVE] / n:.1%}")
    print(
        f"split: dev {len(dev)} ({sum(i.label == POSITIVE for i in dev)} include), "
        f"test {len(test)} ({sum(i.label == POSITIVE for i in test)} include)"
    )
    dual = sum(i.label_rater2 is not None for i in result.items)
    print(f"second-rater labels: {dual or 'none'}")
    return 0


def cmd_data_synergy(args: argparse.Namespace) -> int:
    from fieldcheck.datasets.synergy import export_review

    names = args.reviews or CASE_STUDY_REVIEWS
    print(f"{'review':24} {'items':>6} {'abs inc':>8} {'ft inc':>7} {'skipped':>8}")
    for name in names:
        s = export_review(name, args.out)
        print(
            f"{s['review']:24} {s['items']:>6} {s['abstract_includes']:>8} "
            f"{s['fulltext_includes']:>7} {s['skipped_unlabelled']:>8}"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fieldcheck",
        description="Check how well Claude agrees with your own expert labels before you rely on it.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("validate", help="check an items.csv and show how it will be split")
    p.add_argument("items", help="path to items.csv (columns: id, text, label[, label_rater2])")
    p.add_argument("--dev-fraction", type=float, default=0.3)
    p.set_defaults(func=cmd_validate)

    data = sub.add_parser("data", help="prepare public datasets for case studies")
    data_sub = data.add_subparsers(dest="source", required=True)
    s = data_sub.add_parser("synergy", help="export SYNERGY+ reviews to items.csv")
    s.add_argument("reviews", nargs="*", help=f"review names (default: {' '.join(CASE_STUDY_REVIEWS)})")
    s.add_argument("--out", default="data/cases", help="output directory")
    s.set_defaults(func=cmd_data_synergy)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
