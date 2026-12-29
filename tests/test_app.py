"""Tests of the screens in demo mode, from upload to decision."""

import pytest
from streamlit.testing.v1 import AppTest

from gstcheck.config import ROOT


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "on")
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception
    return app


def press(app, label):
    next(button for button in app.button if button.label == label).click()
    app.run()
    assert not app.exception
    return app


def go_to(app, page):
    app.sidebar.radio[0].set_value(page).run()
    assert not app.exception
    return app


def test_from_upload_to_result(app):
    press(app, "Read and check")
    go_to(app, "Review")
    assert app.header[0].value == "Needs review (9)"
    assert any("Tax looks wrong" in error.value for error in app.error)

    press(app, "Approve")
    assert app.header[0].value == "Needs review (8)"
    press(app, "Reject")
    assert app.header[0].value == "Needs review (7)"

    go_to(app, "Results")
    assert {metric.label: metric.value for metric in app.metric} == {
        "Passed": "3", "Needs review": "7", "Approved": "1", "Corrected and approved": "0", "Rejected": "1"}


def test_correcting_a_value(app):
    press(app, "Read and check")
    go_to(app, "Review")
    box = next(item for item in app.selectbox if item.label == "Invoice")
    box.set_value(5).run()  # the fifth sample has a wrong GSTIN
    field = next(item for item in app.text_input if "Supplier GSTIN" in item.label)
    assert field.label.startswith("⚠️")
    field.set_value("bad")
    press(app, "Check my changes")
    assert any("has 3 characters" in warning.value.replace("\\", "") for warning in app.warning)
    press(app, "Approve")
    assert "Corrected and approved" in app.success[0].value


def test_a_decision_needs_a_name(app):
    press(app, "Read and check")
    go_to(app, "Review")
    app.sidebar.text_input[-1].set_value("").run()
    press(app, "Approve")
    assert app.header[0].value == "Needs review (9)"


def test_same_files_are_not_added_twice(app):
    press(app, "Read and check")
    press(app, "Read and check")
    go_to(app, "Results")
    assert sum(int(metric.value) for metric in app.metric) == 12
