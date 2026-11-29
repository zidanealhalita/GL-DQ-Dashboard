"""Smoke test: every Streamlit page renders without exceptions and shows its main widgets."""
import sys
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PAGES = ["pages/1_cleaning_pipeline.py", "pages/2_dq_scorecard.py", "pages/3_reconciliation.py",
         "pages/4_close_tracker.py", "pages/5_automation_health.py"]


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(page):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    at.switch_page(page)
    at.run()
    assert not at.exception, [e.message for e in at.exception]
    assert len(at.markdown) > 3


def test_dq_filter_changes_kpis():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120)
    at.run()
    at.switch_page("pages/2_dq_scorecard.py")
    at.run()
    all_html = " ".join(m.value for m in at.markdown)
    at.selectbox(key="dq_period").select("2026-05")
    at.run()
    assert not at.exception
    assert " ".join(m.value for m in at.markdown) != all_html
