"""Tests for the whole flow, using a fake AI so no quota is used."""

import pytest


@pytest.mark.skip(reason="Phase 2")
def test_failed_read_means_needs_review():
    raise NotImplementedError


@pytest.mark.skip(reason="Phase 2")
def test_different_reads_mean_needs_review():
    raise NotImplementedError


@pytest.mark.skip(reason="Phase 3")
def test_corrected_values_are_checked_again():
    raise NotImplementedError


@pytest.mark.skip(reason="Phase 3")
def test_audit_keeps_old_and_new_values():
    raise NotImplementedError


@pytest.mark.skip(reason="Phase 4")
def test_supplier_text_cannot_become_an_excel_formula():
    raise NotImplementedError
