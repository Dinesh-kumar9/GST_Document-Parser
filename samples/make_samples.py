"""Makes made-up invoices and their known answers. (Phase 2, extended in Phase 5)

Output: files in samples/invoices/ and the true values in samples/answers.json.
Every name, GSTIN and address must be invented.
"""


def make_samples() -> None:
    raise NotImplementedError("Phase 2")


if __name__ == "__main__":
    try:
        make_samples()
    except NotImplementedError as error:
        raise SystemExit(f"Not built yet: {error}")
