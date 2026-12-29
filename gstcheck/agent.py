"""The second look: an AI agent that investigates a doubtful invoice. (Phase 6)

It runs only after Needs review is saved, takes at most MAX_AGENT_STEPS steps, and
returns suggestions. It must never import store.py, so it cannot change a status.
"""

from collections.abc import Callable
from dataclasses import dataclass

from gstcheck.files import PageImage
from gstcheck.models import CheckResult, Invoice, Suggestion


@dataclass(frozen=True)
class AgentTools:
    """The only things the agent can do. All of them are read-only."""

    zoom: Callable[[int, int, int, int, int], bytes]         # page, left, top, right, bottom
    past_invoices: Callable[[], list[Invoice]]               # same supplier and client only
    try_value: Callable[[str, str], list[CheckResult]]       # field, trial value


def second_look(
    pages: list[PageImage],
    invoice: Invoice,
    problems: list[CheckResult],
    tools: AgentTools,
) -> list[Suggestion]:
    raise NotImplementedError("Phase 6")
