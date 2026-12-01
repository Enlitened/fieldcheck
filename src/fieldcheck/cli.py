"""Command-line entry point: ``fieldcheck <command>``."""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from pathlib import Path

from fieldcheck.config import EFFORTS, MODES, SPLITS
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


def _friendly(command):
    """Show a plain error, not a traceback, for a missing file or a bad setting."""

    def wrapped(args: argparse.Namespace) -> int:
        try:
            return command(args)
        except (OSError, ValueError) as err:
            print(f"error: {err}")
            return 1

    return wrapped


@_friendly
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
    print(f"{n:,} items: {counts[POSITIVE]:,} include, {n - counts[POSITIVE]:,} exclude")
    print(f"inclusion rate: {counts[POSITIVE] / n:.1%}")
    print(
        f"split: dev {len(dev)} ({sum(i.label == POSITIVE for i in dev)} include), "
        f"test {len(test)} ({sum(i.label == POSITIVE for i in test)} include)"
    )
    dual = sum(i.label_rater2 is not None for i in result.items)
    print(f"second-rater labels: {dual or 'none'}")
    print(describe_power(sum(i.label == POSITIVE for i in test), args.recall_target))
    return 0


def describe_power(test_positives: int, target: float = 0.95) -> str:
    """What the test split could show at best, before anyone spends anything."""
    from fieldcheck.verdict import best_low_end, pct_against, pct_bar, positives_needed

    need0, need1 = positives_needed(target), positives_needed(target, 1)
    if test_positives == 0:
        return "the test split has no includes, so recall can't be measured on it"
    best, misses = best_low_end(test_positives, target)
    head = (
        f"what the test split could show: {test_positives} include{'s' if test_positives != 1 else ''}, "
        "so at best a recall low end of "
        f"{pct_against(best, target)[0]} (none missed)."
    )
    if misses < 0:
        return (
            f"{head} That can't reach {pct_bar(target)}: it takes {need0} includes with none missed "
            f"({need1} with one missed)."
        )
    allowed = "none" if misses == 0 else f"at most {misses}"
    return f"{head} It can show {pct_bar(target)} if Claude misses {allowed}."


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


def _confirm(prompt: str) -> bool:
    try:
        return input(f"{prompt} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


@_friendly
def cmd_run(args: argparse.Namespace) -> int:
    import anthropic

    from fieldcheck import runner
    from fieldcheck.config import load_config

    if bool(args.config) == bool(args.resume):
        print("error: give a config file, or --resume RUN_FOLDER")
        return 2
    sys.stdout.reconfigure(line_buffering=True)  # show batch progress as it happens, even when piped
    client = anthropic.Anthropic(max_retries=5)
    endpoint = str(client.base_url)

    if args.resume:
        if args.dry_run:
            print("error: --dry-run can't be used with --resume (a resumed run may send requests)")
            return 2
        run, prepared = runner.load_run(args.resume, endpoint=endpoint)
        print(f"Resuming {run.path}")
    else:
        overrides = {
            "model": args.model,
            "effort": args.effort,
            "split": args.split,
            "limit": args.limit,
            "mode": args.mode,
            "purpose": "stability" if args.stability else None,
        }
        cfg = load_config(args.config, overrides)
        prepared = runner.prepare(cfg)
        if args.dry_run:
            estimate = runner.estimate_cost_offline(prepared)
            print(runner.describe_estimate(prepared, estimate, endpoint, offline=True))
            print(
                "\nDry run: nothing left this machine. A real run counts tokens exactly first, "
                f"sending the text of up to {runner.ESTIMATE_SAMPLE} records to the free token counter "
                "after asking you."
            )
            return 0
        print(runner.describe_preflight(prepared, endpoint))
        if not (args.yes or _confirm("Send them for counting?")):
            print("Cancelled. Nothing was sent.")
            return 1
        estimate = runner.estimate_cost(client, prepared)
        print(runner.describe_estimate(prepared, estimate, endpoint))
        overlap, reused = runner.earlier_exposure(prepared)
        if cfg.purpose == "stability":
            print(
                f"\nThis is a stability rerun: it scores the same fixed {len(prepared.plan):,} records again "
                "to measure how often answers change. It is reported apart from the main results."
            )
        elif reused:
            print(
                f"\nwarning: {len(reused):,} records in this test split were already scored in an earlier "
                "test run of this review. Score the test split once: a second score is not a fresh test, "
                "and the report will say so."
            )
        if overlap:
            print(
                f"\nwarning: {len(overlap):,} records in this test split were already used in an earlier dev "
                "run of this review (the items file or split settings have changed). Their results are not "
                "a clean test, and the report will say so."
            )
        if cfg.split != "dev" and cfg.purpose == "main":
            print(
                f"\nwarning: this run includes the {cfg.split} split. Score the test split once, "
                "after the prompt is final, or the test result no longer means anything."
            )
        if not (args.yes or _confirm(f"\nSend {estimate.n_items:,} records to Claude?")):
            print("Cancelled. Nothing was sent for answering (only the token-count sample above).")
            return 1
        sampled = min(runner.ESTIMATE_SAMPLE, len(prepared.texts))
        run = runner.RunDir.create(
            prepared,
            endpoint,
            preflight_records=sampled,
            dev_overlap=len(overlap),
            test_reused=len(reused),
        )
        print(f"Run folder: {run.path}")

    try:
        confirm = None
        if args.resume and not args.yes:
            confirm = lambda n: _confirm(f"Send {n:,} records that have no answer yet?")  # noqa: E731
        summary = runner.execute(client, run, prepared, confirm=confirm)
    except KeyboardInterrupt:
        print(
            "\nStopped waiting. A submitted batch keeps running on Anthropic's side; "
            f"collect it with: fieldcheck run --resume {run.path}"
        )
        return 130
    print()
    print(runner.describe_summary(run, summary))
    return 0


def _fraction(value: str) -> float:
    """Accept 0.95, 95 or 95%. "1%" means one percent, not 100%."""
    value = value.strip()
    if value.endswith("%"):
        return float(value[:-1]) / 100
    x = float(value)
    return x / 100 if x > 1 else x


def cmd_report(args: argparse.Namespace) -> int:
    from fieldcheck import report

    try:
        path, data = report.write_report(
            args.run_folder,
            out=args.out,
            recall_target=args.recall_target,
            second_screener_recall=args.second_screener_recall,
            redact=args.redact,
        )
    except (OSError, ValueError) as err:
        print(f"error: {err}")
        return 1
    print(report.describe(data, path))
    return 0


def cmd_table(args: argparse.Namespace) -> int:
    from fieldcheck import report

    try:
        rows = [report.table_row(report.build(folder)) for folder in args.run_folders]
    except (OSError, ValueError) as err:
        print(f"error: {err}")
        return 1
    print(report.markdown_table(rows))
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    from fieldcheck import comparison

    try:
        path, c = comparison.write_comparison(
            args.run_folders,
            out=args.out,
            codes_path=args.codes,
            redact=args.redact,
            second_pass_path=args.second_pass,
        )
    except (OSError, ValueError) as err:
        print(f"error: {err}")
        return 1
    print(f"Compared {len(c.models)} models on {len(c.reviews)} reviews ({len(c.results)} main runs).")
    for t in c.totals:
        print(
            f"  {t.model}: kept {t.recall.successes}/{t.recall.total} includes with unsure checked, "
            f"${t.cost_per_1000:.2f} per 1,000 records"
        )
    if c.coverage and not c.coverage.complete:
        print(f"warning: {len(c.coverage.uncoded)} missed includes have no failure code")
    for note in c.notes:
        print(f"note: {note}")
    print(f"Page: {path}")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    from fieldcheck import runner

    try:
        out = runner.export_run(args.run_folder, args.out)
    except (OSError, ValueError) as err:
        print(f"error: {err}")
        return 1
    print(
        f"Wrote {out}: settings, prompt, plan, summary and predictions, "
        "without Claude's reasons or the raw responses."
    )
    print(f"Rebuild its report with: fieldcheck report {out}")
    return 0


@_friendly
def cmd_governance(args: argparse.Namespace) -> int:
    from fieldcheck import governance

    path = Path(args.run_folder)
    if path.is_file() and path.suffix in (".yaml", ".yml"):
        from fieldcheck import runner
        from fieldcheck.config import load_config
        from fieldcheck.screening import prompt_sha256

        cfg = load_config(path, {})
        prepared = runner.prepare(cfg)
        endpoint = os.environ.get("ANTHROPIC_BASE_URL") or "https://api.anthropic.com"
        facts = governance.planned_facts(
            cfg.to_dict(),
            cfg.prompt_version,
            prompt_sha256(prepared.system_prompt),
            prepared.items_sha256,
            len(prepared.plan),
            endpoint,
        )
    else:
        facts = governance.load_facts(path)
    text = governance.render_markdown(facts)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"Wrote {args.out}. Paste it into section 7 of docs/GOVERNANCE.md.")
    else:
        print(text, end="")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fieldcheck",
        description="Check how well Claude agrees with your own expert labels before you rely on it.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("validate", help="check an items.csv and show how it will be split")
    p.add_argument("items", help="path to items.csv (columns: id, text, label[, label_rater2])")
    p.add_argument(
        "--dev-fraction",
        type=float,
        default=0.3,
        help="share of records kept for tuning (dev); the rest are the test split (default 0.3)",
    )
    p.add_argument("--recall-target", type=_fraction, default=0.95, help="recall to aim for (default 95%%)")
    p.set_defaults(func=cmd_validate)

    r = sub.add_parser("run", help="run Claude on a split and save every answer (asks before spending)")
    r.add_argument(
        "config", nargs="?", help="run config (YAML), e.g. cases/systematic-review/Filges_2018/config.yaml"
    )
    r.add_argument("--resume", metavar="RUN_FOLDER", help="collect or retry an earlier run")
    r.add_argument("--model", help="override the config's model")
    r.add_argument("--effort", choices=EFFORTS, help="override the config's effort")
    r.add_argument("--split", choices=SPLITS, help="dev (default), test or all")
    r.add_argument("--limit", type=int, help="send only this many items (a trial run)")
    r.add_argument("--mode", choices=MODES, help="batch (half price, default) or sync (direct calls)")
    r.add_argument(
        "--stability",
        action="store_true",
        help="re-score a fixed 10%% of the split (stratified by label) to measure how often answers change",
    )
    r.add_argument(
        "--dry-run",
        action="store_true",
        help="show a rough cost estimate made offline, and stop (sends nothing)",
    )
    r.add_argument("--yes", action="store_true", help="don't ask before counting tokens or sending")
    r.set_defaults(func=cmd_run)

    rep = sub.add_parser("report", help="write report.html for a finished run, with a verdict")
    rep.add_argument("run_folder", help="a run folder, e.g. runs/20261130-154938-Filges_2018-haiku-5-5-dev")
    rep.add_argument(
        "--recall-target",
        type=_fraction,
        help="recall Claude must reach to be the sole screener, e.g. 0.95 or 95%% (default: the run "
        "config's recall_target, normally 95%%)",
    )
    rep.add_argument(
        "--second-screener-recall",
        type=_fraction,
        help="recall Claude must reach to be a second screener (default 87%%, one human screener's recall in "
        "Gartlehner et al. 2020, or the recall target "
        "if that is lower)",
    )
    rep.add_argument(
        "--redact",
        action="store_true",
        default=None,  # not given: on for an exported copy, off otherwise
        help="leave out abstracts and Claude's written reasons (which quote them), for a copy to share",
    )
    rep.add_argument("--out", help="where to write the report (default: report.html in the run folder)")
    rep.set_defaults(func=cmd_report)

    tab = sub.add_parser("table", help="print a markdown table of headline results across run folders")
    tab.add_argument("run_folders", nargs="+", help="one or more run folders")
    tab.set_defaults(func=cmd_table)

    cmp = sub.add_parser("compare", help="one page comparing models across reviews, from finished runs")
    cmp.add_argument("run_folders", nargs="+", help="main test runs, plus any --stability reruns")
    cmp.add_argument("--codes", help="failure codes CSV for the missed includes (see docs/TAXONOMY.md)")
    cmp.add_argument(
        "--second-pass", help="a second coder's blind codes for a sample of records, to show agreement"
    )
    cmp.add_argument("--out", default="compare.html", help="where to write the page (default compare.html)")
    cmp.add_argument(
        "--redact",
        action="store_true",
        default=None,
        help="leave out Claude's written reasons (on by default for exported copies)",
    )
    cmp.set_defaults(func=cmd_compare)

    exp = sub.add_parser("export", help="copy a run to share, without anything that quotes record text")
    exp.add_argument("run_folder")
    exp.add_argument("out", help="a new folder for the copy")
    exp.set_defaults(func=cmd_export)

    gov = sub.add_parser(
        "governance",
        help="print what a run sends or sent, where, and how to delete it, for docs/GOVERNANCE.md",
    )
    gov.add_argument(
        "run_folder", help="a run folder or an exported copy, or a config.yaml for a run not made yet"
    )
    gov.add_argument("--out", help="write the Markdown to this file instead of printing it")
    gov.set_defaults(func=cmd_governance)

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
