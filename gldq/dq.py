"""Data-quality rules, severity / action assignment and row-level treatment."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import (CUTOFF_GRACE_DAYS, LATE_POSTING_DAYS, SUGGEST_MIN_CONFIDENCE, OUTLIER_MIN_GROUP, OUTLIER_RATIO, RAW_DIR, RULES,
                     RULE_BY_TYPE, SEVERITY_ORDER, SEVERITY_WEIGHT)

RULE_FLAG_COLUMN = {
    "duplicate_row": "f_duplicate_row",
    "cc_format_variant": "f_cc_format_variant",
    "gl_format_variant": "f_gl_format_variant",
    "currency_variant": "f_currency_variant",
    "invalid_posting_date": "f_invalid_posting_date",
    "missing_cost_center": "f_missing_cost_center",
    "invalid_cost_center": "f_invalid_cost_center",
    "blocked_cost_center": "f_blocked_cost_center",
    "unmapped_gl_account": "f_unmapped_gl_account",
    "unsupported_currency": "f_unsupported_currency",
    "amount_outlier_x100": "f_amount_outlier_x100",
    "cross_period_posting": "f_cross_period_posting",
    "late_posting": "f_late_posting",
    "missing_vendor": "f_missing_vendor",
}


def _outlier_ratio(df: pd.DataFrame) -> pd.Series:
    """Amount / median(amount) inside comparable rows (GL x CC x source).

    Only rows with a valid, mapped CC & GL, a usable FX rate and that are not
    duplicates take part in the benchmark. Small groups fall back to GL x source."""
    base = df[(~df["is_duplicate"]) & (df["cc_status"] == "Valid") & (df["gl_status"] == "Mapped")
              & (~df["fx_unsupported"]) & (df["amount_idr"] > 0)].copy()
    keys_fine = ["gl_account", "cost_center", "source_system"]
    keys_coarse = ["gl_account", "source_system"]
    base["_med_f"] = base.groupby(keys_fine)["amount_idr"].transform("median")
    base["_n_f"] = base.groupby(keys_fine)["amount_idr"].transform("size")
    base["_med_c"] = base.groupby(keys_coarse)["amount_idr"].transform("median")
    med = np.where(base["_n_f"] >= OUTLIER_MIN_GROUP, base["_med_f"], base["_med_c"])
    ratio = pd.Series(base["amount_idr"].to_numpy() / med, index=base.index)
    return ratio.reindex(df.index)


def apply_rules(df: pd.DataFrame) -> pd.DataFrame:
    """Add boolean f_* columns, ratio, suggestions, treatment and row status."""
    df = df.copy()

    df["f_duplicate_row"] = df["is_duplicate"]
    df["f_cc_format_variant"] = df["cc_format_variant"]
    df["f_gl_format_variant"] = df["gl_format_variant"]
    df["f_currency_variant"] = df["currency_variant"] & ~df["fx_unsupported"]
    df["f_invalid_posting_date"] = df["posting_date_invalid"]
    df["f_missing_cost_center"] = df["cc_status"] == "Missing"
    df["f_invalid_cost_center"] = df["cc_status"] == "Invalid"
    df["f_blocked_cost_center"] = df["cc_status"] == "Blocked"
    df["f_unmapped_gl_account"] = df["gl_status"] == "Unmapped"
    df["f_unsupported_currency"] = df["fx_unsupported"]

    df["outlier_ratio"] = _outlier_ratio(df)
    df["f_amount_outlier_x100"] = df["outlier_ratio"] >= OUTLIER_RATIO

    posting_period = df["posting_date"].dt.strftime("%Y-%m")
    outside = (posting_period != df["fiscal_period"]) & ~df["posting_date_invalid"]
    spill_ok = (df["posting_date"] <= df["period_end"] + pd.Timedelta(days=CUTOFF_GRACE_DAYS)) \
        & (df["entry_date"] >= df["posting_date"])
    df["cutoff_spill_ok"] = outside & spill_ok          # informational, not a finding
    df["f_cross_period_posting"] = outside & ~spill_ok
    df["days_after_close"] = (df["entry_date"] - df["period_end"]).dt.days
    df["f_late_posting"] = df["days_after_close"] > LATE_POSTING_DAYS
    df["f_missing_vendor"] = df["vendor_name"].str.strip() == ""

    flag_cols = list(RULE_FLAG_COLUMN.values())
    df["n_flags"] = df[flag_cols].sum(axis=1)

    # suggestion for rows whose cost center needs data-owner action
    df = _suggest_cost_center(df)

    # ---- row treatment -------------------------------------------------------
    held_types = [t for t, r in RULE_BY_TYPE.items() if r["treatment"] == "held"]
    held_cols = [RULE_FLAG_COLUMN[t] for t in held_types]
    df["is_held"] = df[held_cols].any(axis=1) & ~df["is_duplicate"]
    df["in_clean"] = ~df["is_duplicate"] & ~df["is_held"]
    fixed_cols = [RULE_FLAG_COLUMN[t] for t, r in RULE_BY_TYPE.items() if r["treatment"] == "fixed"]
    incl_cols = [RULE_FLAG_COLUMN[t] for t, r in RULE_BY_TYPE.items() if r["treatment"] == "included"]
    df["row_status"] = np.select(
        [df["is_duplicate"], df["is_held"], df["in_clean"] & df[incl_cols].any(axis=1),
         df["in_clean"] & df[fixed_cols].any(axis=1)],
        ["Dikecualikan (duplikat)", "Ditahan (butuh tindakan)", "Bersih - flag review", "Bersih - auto-fixed"],
        default="Bersih")

    # severity of a row = most severe rule hit
    sev_rank = {s: i for i, s in enumerate(SEVERITY_ORDER)}
    best = pd.Series(len(SEVERITY_ORDER), index=df.index)
    for t, col in RULE_FLAG_COLUMN.items():
        r = sev_rank[RULE_BY_TYPE[t]["severity"]]
        best = best.where(~df[col] | (best <= r), r)
    df["max_severity"] = best.map(lambda i: SEVERITY_ORDER[i] if i < len(SEVERITY_ORDER) else "None")
    return df


def _suggest_cost_center(df: pd.DataFrame) -> pd.DataFrame:
    """Most frequent valid cost center for the same vendor x GL, only when confident."""
    good = df[(df["cc_status"] == "Valid") & (~df["is_duplicate"]) & (df["vendor_name"].str.strip() != "")]
    by_vg = good.groupby(["vendor_name", "gl_account"])["cost_center"].agg(lambda s: s.value_counts().index[0])
    share_vg = good.groupby(["vendor_name", "gl_account"])["cost_center"].agg(
        lambda s: s.value_counts(normalize=True).iloc[0])

    need = df["cc_status"].isin(["Missing", "Invalid", "Blocked"])
    keys = list(zip(df["vendor_name"], df["gl_account"]))
    sug, conf = [], []
    for need_i, k in zip(need, keys):
        # vendor x GL history is only a hint: shown when >= SUGGEST_MIN_CONFIDENCE of past
        # postings agree. Backtest vs answer key: weaker suggestions are mostly wrong.
        if need_i and k in by_vg.index and float(share_vg[k]) >= SUGGEST_MIN_CONFIDENCE:
            sug.append(by_vg[k]); conf.append(float(share_vg[k]))
        else:
            sug.append(""); conf.append(np.nan)
    df["suggested_cost_center"] = sug
    df["suggestion_confidence"] = conf
    return df


# --------------------------------------------------------------------------- #
# findings (long format) & scorecard
# --------------------------------------------------------------------------- #
def _detail(row, issue_type):
    if issue_type == "cc_format_variant":
        return f"'{row['cost_center_raw']}' -> {row['cost_center']}"
    if issue_type == "gl_format_variant":
        return f"'{row['gl_raw']}' -> {row['gl_account']}"
    if issue_type == "currency_variant":
        return f"'{row['currency_raw']}' -> {row['currency']}"
    if issue_type == "invalid_posting_date":
        return f"'{row['posting_date_raw']}' tidak valid -> {row['posting_date']:%Y-%m-%d}"
    if issue_type == "missing_cost_center":
        s = row["suggested_cost_center"]
        return "Cost center kosong" + (f"; saran {s} (vendor+GL)" if s else "")
    if issue_type == "invalid_cost_center":
        s = row["suggested_cost_center"]
        return f"'{row['cost_center']}' tidak ada di master" + (f"; saran {s}" if s else "")
    if issue_type == "blocked_cost_center":
        s = row["suggested_cost_center"]
        return f"{row['cost_center']} berstatus Blocked" + (f"; saran {s}" if s else "")
    if issue_type == "unmapped_gl_account":
        return f"GL {row['gl_account']} tidak ada di master akun"
    if issue_type == "unsupported_currency":
        return f"{row['currency']} {row['amount_local']:,.2f} - kurs tidak tersedia"
    if issue_type == "amount_outlier_x100":
        return f"{row['outlier_ratio']:.0f}x median grup (IDR {row['amount_idr']/1e6:,.1f} jt)"
    if issue_type == "cross_period_posting":
        return f"Posting {row['posting_date']:%Y-%m-%d} vs periode {row['fiscal_period']}"
    if issue_type == "late_posting":
        return f"Entry {row['entry_date']:%Y-%m-%d}, {int(row['days_after_close'])} hari setelah tutup periode"
    if issue_type == "missing_vendor":
        return "Vendor kosong"
    if issue_type == "duplicate_row":
        return "Salinan identik dari doc_number yang sama"
    return ""


def build_findings(df: pd.DataFrame) -> pd.DataFrame:
    recs = []
    cols_needed = ["doc_number", "row_id", "fiscal_period", "cost_center", "cost_center_raw", "gl_account", "gl_raw",
                   "currency", "currency_raw", "amount_local", "amount_idr", "vendor_name", "source_system",
                   "posting_date", "posting_date_raw", "entry_date", "days_after_close", "outlier_ratio",
                   "suggested_cost_center", "owner_role", "function", "in_clean"]
    for t, col in RULE_FLAG_COLUMN.items():
        sub = df[df[col]]
        if sub.empty:
            continue
        r = RULE_BY_TYPE[t]
        out = sub[cols_needed].copy()
        out["rule_id"] = r["rule_id"]
        out["issue_type"] = t
        out["rule_name"] = r["name"]
        out["severity"] = r["severity"]
        out["action"] = r["action"]
        out["treatment"] = r["treatment"]
        out["recommendation"] = r["recommendation"]
        out["detail"] = [_detail(row, t) for _, row in sub.iterrows()]
        recs.append(out)
    f = pd.concat(recs, ignore_index=True)
    f["amount_idr_mn"] = f["amount_idr"] / 1e6
    f["severity"] = pd.Categorical(f["severity"], SEVERITY_ORDER, ordered=True)
    return f.sort_values(["severity", "rule_id", "doc_number"]).reset_index(drop=True)


def load_answer_key() -> pd.DataFrame:
    k = pd.read_csv(RAW_DIR / "injected_issues.csv", dtype=str, keep_default_na=False)
    k["doc_number"] = k["doc_number"].astype("int64")
    return k


def score_against_answer_key(findings: pd.DataFrame) -> pd.DataFrame:
    """Backtest each rule against the injected_issues.csv answer key."""
    key = load_answer_key()
    rows = []
    for r in RULES:
        t = r["issue_type"]
        truth = set(key.loc[key["issue_type"] == t, "doc_number"])
        pred = set(findings.loc[findings["issue_type"] == t, "doc_number"])
        tp = len(truth & pred)
        rows.append(dict(rule_id=r["rule_id"], issue_type=t, rule_name=r["name"], injected=len(truth),
                         detected=len(pred), true_positive=tp, missed=len(truth - pred),
                         extra=len(pred - truth),
                         recall=tp / len(truth) if truth else np.nan,
                         precision=tp / len(pred) if pred else np.nan))
    return pd.DataFrame(rows)


def scorecard(df: pd.DataFrame, findings: pd.DataFrame, backtest: pd.DataFrame) -> pd.DataFrame:
    n_rows = len(df)
    g = findings.groupby("issue_type", observed=True).agg(
        rows=("doc_number", "size"), amount_idr_mn=("amount_idr_mn", "sum")).reset_index()
    sc = pd.DataFrame(RULES).merge(g, on="issue_type", how="left").fillna({"rows": 0, "amount_idr_mn": 0})
    sc["rows"] = sc["rows"].astype(int)
    sc["pct_rows"] = sc["rows"] / n_rows
    sc = sc.merge(backtest[["issue_type", "injected", "recall", "precision"]], on="issue_type", how="left")
    sc["severity"] = pd.Categorical(sc["severity"], SEVERITY_ORDER, ordered=True)
    sc["status"] = np.where(sc["rows"] == 0, "Pass", "Fail")
    return sc.sort_values(["severity", "rule_id"]).reset_index(drop=True)


def dq_index(df: pd.DataFrame) -> dict:
    """Headline numbers for the scorecard."""
    n = len(df)
    clean_first_pass = int((df["n_flags"] == 0).sum())
    w = df["max_severity"].map(SEVERITY_WEIGHT).fillna(0)
    weighted = 100 * (1 - w.sum() / (n * max(SEVERITY_WEIGHT.values())))
    return dict(
        total_rows=n,
        clean_first_pass=clean_first_pass,
        pass_rate=clean_first_pass / n,
        weighted_index=weighted,
        flagged_rows=int((df["n_flags"] > 0).sum()),
        in_clean=int(df["in_clean"].sum()),
        held=int(df["is_held"].sum()),
        duplicates=int(df["is_duplicate"].sum()),
        auto_fixable=int(df.loc[~df["is_duplicate"], ["f_cc_format_variant", "f_gl_format_variant",
                                                      "f_currency_variant", "f_invalid_posting_date"]].any(axis=1).sum()),
    )
