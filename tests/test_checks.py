"""Tests for C1 to C13. Each check needs a pass, a fail and an edge case."""

import pytest

from gstcheck.checks import ALL_CHECKS

pytestmark = pytest.mark.skip(reason="Phase 1")


@pytest.mark.parametrize("check_id", ALL_CHECKS)
def test_check(check_id):
    raise NotImplementedError


def test_parse_amount():
    raise NotImplementedError


def test_parse_date():
    raise NotImplementedError


def test_any_doubt_means_needs_review():
    raise NotImplementedError
