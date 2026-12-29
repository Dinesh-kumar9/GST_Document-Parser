"""What an AI call would cost on a paid plan. Free tiers charge nothing."""

import csv
from decimal import Decimal
from functools import cache

from gstcheck.config import REFERENCE_DIR

RUPEES_PER_DOLLAR = Decimal("92.4")  # late December 2026


@cache
def _prices() -> dict[str, tuple[Decimal, Decimal]]:
    with open(REFERENCE_DIR / "model_prices.csv", encoding="utf-8", newline="") as file:
        return {
            row["model"]: (Decimal(row["input_usd_per_million"]), Decimal(row["output_usd_per_million"]))
            for row in csv.DictReader(file)
        }


def cost_in_rupees(model: str, input_tokens: int, output_tokens: int) -> Decimal | None:
    """None if the model's price is not in the table."""
    if model not in _prices():
        return None
    input_price, output_price = _prices()[model]
    return (input_tokens * input_price + output_tokens * output_price) / 1_000_000 * RUPEES_PER_DOLLAR
