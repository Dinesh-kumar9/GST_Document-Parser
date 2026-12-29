"""Scores the AI on invoices with known answers. (Phase 5)

    python evaluate.py              the 50 development invoices
    python evaluate.py --set test   the 200 test invoices; never tune on these

Reports, for each model and for PDFs, scans and photos separately:
- key fields read correctly
- invoices with errors sent to review
- correct invoices passed without review
- times both reads agreed on a wrong value
- time and estimated cost per invoice
"""

import argparse


def evaluate(set_name: str) -> None:
    raise NotImplementedError("Phase 5")


def main() -> None:
    parser = argparse.ArgumentParser(description="Score the AI on invoices with known answers.")
    parser.add_argument("--set", dest="set_name", choices=["dev", "test"], default="dev")
    arguments = parser.parse_args()
    try:
        evaluate(arguments.set_name)
    except NotImplementedError as error:
        parser.exit(1, f"Not built yet: {error}\n")


if __name__ == "__main__":
    main()
