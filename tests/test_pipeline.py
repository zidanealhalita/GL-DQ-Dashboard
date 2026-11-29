"""Regression tests (analytics layer): rule outputs vs injected_issues.csv, reconciliation identity, parser edge cases."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gldq import cleaning, dq  # noqa: E402
from gldq.loader import get_data  # noqa: E402


@pytest.fixture(scope="module")
def data():
    return get_data()


def test_every_rule_matches_answer_key(data):
    bt = data["backtest"]
    assert len(bt) == 14
    assert (bt["recall"] == 1.0).all(), bt[bt["recall"] < 1]
    assert (bt["precision"] == 1.0).all(), bt[bt["precision"] < 1]


def test_flagged_rows_equal_injected_rows(data):
    key = dq.load_answer_key()
    assert data["kpi"]["flagged_rows"] == key["doc_number"].nunique()
    assert set(data["findings"]["doc_number"]) == set(key["doc_number"])


def test_row_accounting_identity(data):
    df = data["df"]
    assert len(df) == 4875
    assert df["is_duplicate"].sum() == 60
    assert (df["in_clean"].sum() + df["is_held"].sum() + df["is_duplicate"].sum()) == len(df)
    assert data["bridge"]["raw_check_mn"].abs().max() < 1e-6


def test_no_unparsed_amounts_or_dates(data):
    df = data["df"]
    assert df["amount_local"].notna().all()
    assert df["posting_date"].notna().all()
    assert (df["amount_idr"].isna() == df["fx_unsupported"]).all()


def test_reconciliation_fully_explained(data):
    cell = data["cell"]
    assert (cell["status"] != "Belum dijelaskan").all()
    assert abs(data["bridge"]["residual_mn"]).max() < 50   # IDR million, residual after explanation


def test_parsers():
    assert cleaning.clean_amount(pd.Series(["5,208,000", "27359000.00", "(4,184,900)", "(22.01)"])).tolist() == \
        [5208000.0, 27359000.0, -4184900.0, -22.01]
    cc = cleaning.standardize_cost_center(pd.Series(["cc1003", "CC1003 ", "CC-1003", "1003", "CC1003", ""]))
    assert list(cc) == ["CC1003"] * 5 + [""]
    assert cleaning.standardize_gl(pd.Series(["6150.0", " 6150", "6150"])).tolist() == [6150] * 3
    d = cleaning.parse_mixed_dates(pd.Series(["2026-01-05", "05/01/2026", "05.01.2026", "05-Jan-2026", "2026/01/05",
                                              "30/02/2026", "00/04/2026", "2026-13-05"]))
    assert d.iloc[:5].eq(pd.Timestamp("2026-01-05")).all()
    assert d.iloc[5:].isna().all()
