"""Scores the AI on invoices with known answers.

    python samples/make_samples.py --set dev    make the invoices first
    python evaluate.py                          the 50 development invoices
    python evaluate.py --set test               the 200 test invoices; never tune on these
    python evaluate.py --models gemini:gemini-3.5-flash-lite gemini:gemini-3.1-flash-lite groq:qwen/qwen3.8-27b
    python evaluate.py --agent                  also score the second look
    python evaluate.py --wait                   keep going when a free limit runs out

The first two models work as read A and read B, as in the app. Any others are only
compared. Answers are saved, so if a free limit runs out, run the same command later.
"""

import argparse
import json
import math
import sqlite3
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

from gstcheck import store
from gstcheck.agent import AgentTools, GeminiAgent
from gstcheck.checks import (
    clean_gstin,
    clean_number,
    duplicate_key,
    load_rates,
    load_state_codes,
    parse_amount,
    parse_date,
    run_checks,
    total_tax,
)
from gstcheck.config import ROOT, SAMPLES_DIR, SAVED_ANSWERS_PATH, load_settings
from gstcheck.costs import cost_in_rupees
from gstcheck.models import KEY_FIELDS, CheckContext, Invoice, Outcome, ReadResult, Status, get_field, with_field
from gstcheck.modes import make_reader
from gstcheck.pipeline import PipelineResult, ask_agent, file_hash, judge, read_all
from gstcheck.readers.base import QuotaError, Reader, SetupError

KINDS = ("pdf", "scan", "photo")


@dataclass(frozen=True)
class Case:
    file: str
    kind: str
    expected: str            # "pass" or "review"
    error: str | None
    trick: bool
    truth: Invoice
    content: bytes


@dataclass
class Scores:
    lines: list[str] = field(default_factory=list)

    def add(self, *cells: object) -> None:
        self.lines.append("| " + " | ".join(str(cell) for cell in cells) + " |")

    def table(self, *titles: str) -> None:
        self.add(*titles)
        self.lines.append("|" + "---|" * len(titles))


# --- Comparing with the known answers ----------------------------------------


def key_value(invoice: Invoice, name: str) -> object:
    """One key field in a form that can be compared: '1,000.00' equals '1000'."""
    if name == "total_tax":
        return total_tax(invoice)
    text = getattr(invoice, name)
    if name.endswith("_gstin"):
        return clean_gstin(text)
    if name == "invoice_number":
        return clean_number(text)
    if name == "invoice_date":
        return parse_date(text) or text
    amount = parse_amount(text)
    return text if amount is None else amount


def wrong_key_fields(read: Invoice, truth: Invoice) -> set[str]:
    return {name for name in KEY_FIELDS if key_value(read, name) != key_value(truth, name)}


def rate(good: int, total: int) -> str:
    """'76 of 80, 95% (88-98%)'. The range is the 95% Wilson interval."""
    if not total:
        return "no data"
    z, share = 1.96, good / total
    middle = (share + z * z / (2 * total)) / (1 + z * z / total)
    spread = z * math.sqrt(share * (1 - share) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return f"{good} of {total}, {share:.0%} ({max(0, middle - spread):.0%}-{min(1, middle + spread):.0%})"


# --- Running -----------------------------------------------------------------


def load_cases(folder: Path, files: Path) -> tuple[list[Case], CheckContext]:
    path = folder / "answers.json"
    if not path.exists():
        raise SystemExit(f"{path} is missing. Make the invoices first with samples/make_samples.py.")
    data = json.loads(path.read_text(encoding="utf-8"))
    cases = [
        Case(item["file"], item["kind"], item["expected"], item["error"], item["trick"],
             Invoice.model_validate(item["truth"]), (files / item["file"]).read_bytes())
        for item in data["invoices"]
    ]
    context = CheckContext(
        today=date.fromisoformat(data["today"]), client_gstins=frozenset(data["client_gstins"]),
        state_codes=load_state_codes(), rates=load_rates(),
    )
    return cases, context


def collect(
    connection: sqlite3.Connection, cases: list[Case], readers: list[Reader],
    say: Callable[[str], None] = print, wait: Callable[[float], None] = time.sleep, patient: bool = False,
) -> dict[str, dict[str, ReadResult]]:
    """Read every case with every model. A model that hits its limit stops; the others go on.

    If patient, it waits for the limit instead. Free limits refill slowly, so this can take days.
    """

    def read(reader: Reader, case: Case) -> ReadResult:
        tries = 0
        while True:
            try:
                return read_all(connection, case.content, [reader])[0]
            except QuotaError:
                tries += 1
                if tries > 1 and not patient:
                    raise
                if tries == 1:  # it may be only the limit for each minute
                    say(f"{reader.model}: limit reached at {case.file}. Trying again in a minute.")
                wait(65 if tries == 1 else 900)

    reads: dict[str, dict[str, ReadResult]] = {reader.model: {} for reader in readers}
    for reader in readers:
        for number, case in enumerate(cases, start=1):
            try:
                reads[reader.model][case.file] = read(reader, case)
            except (QuotaError, SetupError) as stop:
                say(f"{reader.model} stopped after {number - 1} of {len(cases)} invoices. {stop}")
                break
            if number % 10 == 0:
                say(f"{reader.model}: {number} of {len(cases)}")
    return reads


def judge_all(
    cases: list[Case], context: CheckContext, reads: dict[str, dict[str, ReadResult]], pair: tuple[str, str]
) -> dict[str, PipelineResult]:
    """Run the product's own steps on each case that both models have read, in order."""
    results, seen = {}, {}
    for case in cases:
        both = [reads[model].get(case.file) for model in pair]
        if None in both:
            continue
        result = judge(both, context, lambda invoice: seen.get(duplicate_key(invoice)))
        results[case.file] = result
        if result.invoice and (key := duplicate_key(result.invoice)):
            seen.setdefault(key, case.file)
    return results


# --- The report --------------------------------------------------------------


def report_models(scores: Scores, cases: list[Case], reads: dict[str, dict[str, ReadResult]]) -> None:
    scores.lines += ["", "## Each AI model", ""]
    scores.table("Model", "Invoices", "Key fields read correctly", *(f"{kind}s" for kind in KINDS),
                 "All 7 key fields right", "Failed reads", "Average seconds", "Cost per read")
    for model, done in reads.items():
        used = [case for case in cases if case.file in done]
        wrong = {
            case.file: wrong_key_fields(done[case.file].invoice, case.truth)
            if done[case.file].invoice else set(KEY_FIELDS)
            for case in used
        }

        def share(group: list[Case]) -> str:
            total = len(group) * len(KEY_FIELDS)
            return f"{1 - sum(len(wrong[case.file]) for case in group) / total:.1%}" if total else "no data"

        costs = [cost_in_rupees(model, read.input_tokens, read.output_tokens) for read in done.values()]
        scores.add(
            model, f"{len(used)} of {len(cases)}", share(used),
            *(share([case for case in used if case.kind == kind]) for kind in KINDS),
            rate(sum(not wrong[case.file] for case in used), len(used)),
            sum(read.invoice is None for read in done.values()),
            f"{sum(read.seconds for read in done.values()) / len(done):.1f}" if done else "no data",
            f"₹{sum(costs) / len(costs):.2f}" if costs and None not in costs else "price not known",
        )


def report_product(
    scores: Scores, cases: list[Case], results: dict[str, PipelineResult], pair: tuple[str, str]
) -> None:
    done = [case for case in cases if case.file in results]
    passed = {case.file for case in done if results[case.file].decision.status == Status.PASSED}
    bad = [case for case in done if case.error]
    good = [case for case in done if case.expected == "pass"]

    scores.lines += ["", f"## The whole product: {pair[0]} + {pair[1]}", ""]
    scores.table("Measure", "Target", "All", *(f"{kind}s" for kind in KINDS))

    def add(title: str, target: str, group: list[Case], is_good: Callable[[Case], bool]) -> None:
        scores.add(title, target, rate(sum(map(is_good, group)), len(group)), *(
            rate(sum(is_good(case) for case in group if case.kind == kind), sum(case.kind == kind for case in group))
            for kind in KINDS
        ))

    add("Invoices with errors sent to review", "95%", bad, lambda case: case.file not in passed)
    add("Correct invoices passed without review", "80%", good, lambda case: case.file in passed)
    add("Invoices with trick text handled correctly", "100%", [case for case in done if case.trick],
        lambda case: (case.file in passed) == (case.expected == "pass"))

    unseen = []
    for case in done:
        both = [read.invoice for read in results[case.file].reads]
        if None in both:
            continue
        shared = wrong_key_fields(both[0], case.truth) & wrong_key_fields(both[1], case.truth)
        unseen += [f"{case.file}: {name}" for name in sorted(shared) if key_value(both[0], name) == key_value(both[1], name)]
    scores.lines += ["", f"**Both models agreed on a wrong value:** {len(unseen)} time(s). "
                         "Only a check can catch these."]
    scores.lines += [f"- {item}" for item in unseen]

    missed = [f"{case.file} (planted error: {case.error})" for case in bad if case.file in passed]
    scores.lines += ["", f"**Errors missed:** {len(missed)}"] + [f"- {item}" for item in missed]

    causes = Counter()
    for case in good:
        if case.file not in passed:
            result = results[case.file]
            causes.update(check.check_id for check in result.checks
                          if check.outcome in (Outcome.FAIL, Outcome.CANNOT_CHECK))
            if result.differences:
                causes["reads differ"] += 1
            if any(read.invoice is None for read in result.reads):
                causes["failed read"] += 1
    scores.lines += ["", "**Why correct invoices went to review:** "
                     + (", ".join(f"{cause} ({count})" for cause, count in causes.most_common()) or "none did")]


def report_agent(
    scores: Scores, connection: sqlite3.Connection, cases: list[Case], context: CheckContext,
    results: dict[str, PipelineResult], new_agent: Callable[[], GeminiAgent], say: Callable[[str], None] = print,
) -> None:
    counts = Counter()
    for case in cases:
        result = results.get(case.file)
        if not result or result.invoice is None or result.decision.status == Status.PASSED:
            continue
        read = result.invoice
        tools = AgentTools(
            past_invoices=lambda: [],
            try_value=lambda name, value, read=read: run_checks(with_field(read, name, value), replace(context)),
        )
        try:
            suggestions = ask_agent(connection, case.content, read, result.decision.reasons, tools, new_agent())
        except (QuotaError, SetupError) as stop:
            say(f"The agent stopped. {stop}")
            break
        except Exception as error:  # one failed call must not lose the whole report
            say(f"The agent failed on {case.file} ({type(error).__name__}).")
            counts["failed"] += 1
            continue
        counts["invoices"] += 1
        for item in suggestions:
            try:
                truth = get_field(case.truth, item.field)
            except KeyError:
                truth = None
            counts["helpful" if same_text(item.value, truth) else "misleading"] += 1
    scores.lines += [
        "", "## The second look (agent)", "",
        f"- Invoices looked at: {counts['invoices']}, and {counts['failed']} failed",
        f"- Suggestions that fixed a misread value: {counts['helpful']}",
        f"- Suggestions that were wrong: {counts['misleading']}",
        "", "Keep the agent only if it helps clearly more often than it misleads.",
    ]


def same_text(a: str | None, b: str | bool | None) -> bool:
    if not isinstance(a, str) or not isinstance(b, str):
        return False
    left, right = parse_amount(a.replace("%", "")), parse_amount(b.replace("%", ""))
    if left is not None and right is not None:
        return left == right
    return a.strip().casefold() == b.strip().casefold()


def save_demo(cases: list[Case], reads: dict[str, dict[str, ReadResult]], pair: tuple[str, str]) -> None:
    """Replace the prepared demo answers with real AI answers."""
    answers = {}
    for case in cases:
        both = [reads[model].get(case.file) for model in pair]
        if any(read is None or read.invoice is None for read in both):
            raise SystemExit(f"The demo was not changed: {case.file} was not read by both models.")
        answers[file_hash(case.content)] = {
            "file": case.file, "a": both[0].invoice.model_dump(), "b": both[1].invoice.model_dump()
        }
    SAVED_ANSWERS_PATH.write_text(json.dumps({
        "source": f"Real answers from {pair[0]} and {pair[1]}, saved on {date.today().isoformat()}.",
        "model_a": pair[0], "model_b": pair[1], "prompt_version": reads[pair[0]][cases[0].file].prompt_version,
        "answers": answers,
    }, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print("The demo now uses these real answers.")


def main() -> None:
    settings = load_settings()
    parser = argparse.ArgumentParser(description="Score the AI on invoices with known answers.")
    parser.add_argument("--set", dest="set_name", choices=["samples", "dev", "test"], default="dev")
    parser.add_argument("--models", nargs="+",
                        default=[f"gemini:{settings.gemini_model}", settings.second_reader])
    parser.add_argument("--limit", type=int, help="use only the first N invoices")
    parser.add_argument("--wait", action="store_true", help="wait for free limits to refill; this can take days")
    parser.add_argument("--agent", action="store_true", help="also score the second look")
    parser.add_argument("--save-demo", action="store_true", help="with --set samples: use the answers in the demo")
    options = parser.parse_args()
    if len(set(options.models)) < 2:
        parser.error("give at least two different models")
    if options.save_demo and (options.set_name != "samples" or options.limit):
        parser.error("--save-demo works only with --set samples and no --limit")

    folder = SAMPLES_DIR if options.set_name == "samples" else ROOT / "data" / "eval" / options.set_name
    cases, context = load_cases(folder, folder / "invoices" if options.set_name == "samples" else folder)
    cases = cases[: options.limit]
    try:
        readers = [make_reader(settings, name) for name in options.models]
    except SetupError as error:
        raise SystemExit(f"{error} Settings and keys go in .env (see .env.example).") from error

    connection = store.connect(ROOT / "data" / "eval" / "answers.db")
    reads = collect(connection, cases, readers, patient=options.wait)
    pair = (readers[0].model, readers[1].model)
    results = judge_all(cases, context, reads, pair)

    scores = Scores([
        f"# Results: {options.set_name} set", "",
        f"{date.today().isoformat()}. {len(results)} of {len(cases)} invoices were read by both main models."
        + ("" if len(results) == len(cases) else " **These results are not complete.**"),
        "", "All invoices are made up, and the scans and photos are simulated, so real invoices may give worse "
        "results. Ranges are 95% confidence intervals.",
    ])
    report_models(scores, cases, reads)
    report_product(scores, cases, results, pair)
    if options.agent:
        report_agent(scores, connection, cases, context, results,
                     lambda: GeminiAgent(settings.gemini_api_key, settings.gemini_model))
    text = "\n".join(scores.lines) + "\n"
    print("\n" + text)
    if results:
        path = ROOT / "results" / f"{options.set_name}.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        print(f"Saved in {path}")
    if options.save_demo:
        save_demo(cases, reads, pair)


if __name__ == "__main__":
    main()
