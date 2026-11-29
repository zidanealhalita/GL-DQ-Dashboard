"""Reconciliation of cleaned GL data vs control totals (reference_actuals_opex).

Grain: fiscal period x cost center x GL account, in IDR million.

* clean total  = rows that passed all blocking rules (duplicates excluded, held rows quarantined)
* variance     = clean - reference.  A negative variance means value is sitting in quarantine.
* explanation  = held rows are matched back to the cell(s) they most plausibly belong to using the
                 dimensions that ARE known (e.g. missing cost center -> same period + GL account)
                 and the amount. Matching is an analyst aid, not a posting - owners confirm the fix.
"""
from __future__ import annotations

import itertools

import numpy as np
import pandas as pd

from .config import RAW_DIR, RECON_TOLERANCE_MN

# DKK is pegged to EUR (ERM II central rate 7.46038). Used ONLY to size DKK rows in the
# reconciliation as an indicative value; they stay out of the clean totals until Treasury
# provides an official rate.
DKK_PER_EUR_PEG = 7.46038
DKK_TOLERANCE = 0.12          # relative tolerance when a match includes an indicative DKK value

HELD_REASON_PRIORITY = [
    ("f_unsupported_currency", "Mata uang tanpa kurs (DKK)"),
    ("f_amount_outlier_x100", "Outlier nominal (koreksi /100)"),
    ("f_missing_cost_center", "Cost center kosong"),
    ("f_invalid_cost_center", "Cost center tidak valid"),
    ("f_blocked_cost_center", "Cost center blocked"),
    ("f_unmapped_gl_account", "GL tidak ter-map"),
]
REASON_ORDER = [r for _, r in HELD_REASON_PRIORITY]


def load_reference() -> pd.DataFrame:
    ref = pd.read_csv(RAW_DIR / "reference_actuals_opex.csv")
    ref["gl_account"] = ref["gl_account"].astype(int)
    return ref.rename(columns={"cost_center_id": "cost_center", "reference_cost_idr_mn": "reference_mn"})


def _held_rows(df: pd.DataFrame) -> pd.DataFrame:
    fx = pd.read_csv(RAW_DIR / "fx_rates.csv")
    eur = fx[fx["currency"] == "EUR"].set_index("fiscal_period")["avg_rate_idr"]
    h = df[df["is_held"]].copy()
    reasons = np.full(len(h), "Lainnya", dtype=object)
    for col, label in reversed(HELD_REASON_PRIORITY):
        reasons = np.where(h[col].to_numpy(), label, reasons)
    h["held_reason"] = reasons
    booked = h["amount_idr_mn"].fillna(0.0)
    est = np.where(h["f_amount_outlier_x100"], booked / 100.0, booked)
    dkk = h["f_unsupported_currency"]
    dkk_est = h["amount_local"] * h["fiscal_period"].map(eur) / DKK_PER_EUR_PEG / 1e6
    h["booked_mn"] = booked
    h["est_mn"] = np.where(dkk, dkk_est, est)
    h["est_is_indicative"] = dkk
    h["cc_known"] = np.where(h["cc_status"] == "Valid", h["cost_center"], "")
    h["gl_known"] = np.where(h["gl_status"] == "Mapped", h["gl_account"].astype("Int64").astype(str), "")
    return h


def _match(neg_cells: pd.DataFrame, held: pd.DataFrame) -> dict:
    """Greedy, unique assignment of held rows to cells with negative variance."""
    assigned: dict[int, tuple] = {}          # row_id -> (cell_key, match_type)
    cell_match: dict[tuple, dict] = {}
    cand_by_cell = {}
    for rec in neg_cells.itertuples(index=False):
        key = (rec.fiscal_period, rec.cost_center, int(rec.gl_account))
        sub = held[(held["fiscal_period"] == rec.fiscal_period)
                   & ((held["cc_known"] == "") | (held["cc_known"] == rec.cost_center))
                   & ((held["gl_known"] == "") | (held["gl_known"] == str(int(rec.gl_account))))]
        cand_by_cell[key] = (rec.variance_mn, sub)
    order = sorted(cand_by_cell, key=lambda k: (len(cand_by_cell[k][1]), cand_by_cell[k][0]))
    for key in order:
        var, sub = cand_by_cell[key]
        sub = sub[~sub["row_id"].isin(assigned)]
        if sub.empty:
            continue
        best = None
        rows = list(sub.sort_values('est_mn', ascending=False).head(14).itertuples(index=False))
        for size in (1, 2, 3, 4):
            if size > len(rows):
                break
            for combo in itertools.combinations(rows, size):
                total = sum(r.est_mn for r in combo)
                err = abs(var + total)
                tol = DKK_TOLERANCE * total if any(r.est_is_indicative for r in combo) else max(0.02, 0.0005 * total)
                if err <= max(tol, RECON_TOLERANCE_MN) and (best is None or err < best[0]):
                    best = (err, combo)
            if best is not None and best[0] <= 0.02:
                break
        if best is None:
            continue
        for r in best[1]:
            full = (r.cc_known != "") and (r.gl_known != "")
            assigned[r.row_id] = (key, "Dimensi lengkap" if full else "Cocok nominal + dimensi parsial")
        cell_match[key] = dict(explained_mn=sum(r.est_mn for r in best[1]), docs=[r.doc_number for r in best[1]])
    return assigned, cell_match


def build_recon(df: pd.DataFrame):
    ref = load_reference()
    clean = (df[df["in_clean"]].groupby(["fiscal_period", "cost_center", "gl_account"], as_index=False)
             ["amount_idr_mn"].sum().rename(columns={"amount_idr_mn": "clean_mn"}))
    clean["gl_account"] = clean["gl_account"].astype(int)
    cell = ref.merge(clean, on=["fiscal_period", "cost_center", "gl_account"], how="outer")
    cell[["reference_mn", "clean_mn"]] = cell[["reference_mn", "clean_mn"]].fillna(0.0)
    cell["variance_mn"] = cell["clean_mn"] - cell["reference_mn"]
    cell["variance_pct"] = np.where(cell["reference_mn"] != 0, cell["variance_mn"] / cell["reference_mn"], np.nan)

    held = _held_rows(df)
    neg = cell[cell["variance_mn"] < -RECON_TOLERANCE_MN]
    assigned, cell_match = _match(neg, held)

    keys = list(zip(cell["fiscal_period"], cell["cost_center"], cell["gl_account"]))
    cell["explained_mn"] = [cell_match.get(k, {}).get("explained_mn", 0.0) for k in keys]
    cell["flagged_docs"] = [", ".join(str(d) for d in cell_match.get(k, {}).get("docs", [])) for k in keys]
    cell["n_flagged"] = [len(cell_match.get(k, {}).get("docs", [])) for k in keys]
    cell["residual_mn"] = cell["variance_mn"] + cell["explained_mn"]
    tied = cell["variance_mn"].abs() <= RECON_TOLERANCE_MN
    explained = ~tied & (cell["n_flagged"] > 0) & (cell["residual_mn"].abs() <= np.maximum(
        RECON_TOLERANCE_MN, DKK_TOLERANCE * cell["explained_mn"]))
    cell["status"] = np.select([tied, explained], ["Tied", "Dijelaskan baris ter-flag"], default="Belum dijelaskan")

    # enrich
    names = df.drop_duplicates("cost_center").set_index("cost_center")["cost_center_name"]
    gl_names = df.drop_duplicates("gl_account").set_index("gl_account")["account_name"]
    cell["cost_center_name"] = cell["cost_center"].map(names)
    cell["account_name"] = cell["gl_account"].map(gl_names)
    cell = cell.sort_values(["fiscal_period", "cost_center", "gl_account"]).reset_index(drop=True)

    # held allocation table
    held["matched_cell"] = held["row_id"].map(lambda r: assigned.get(r, (None, None))[0])
    held["match_type"] = held["row_id"].map(lambda r: assigned.get(r, (None, "Belum ter-match"))[1])
    held["matched_cost_center"] = held["matched_cell"].map(lambda k: k[1] if k else "")
    held["matched_gl"] = held["matched_cell"].map(lambda k: k[2] if k else pd.NA)

    bridge = build_bridge(df, ref, held)
    return cell, held, bridge


def build_bridge(df: pd.DataFrame, ref: pd.DataFrame, held: pd.DataFrame) -> pd.DataFrame:
    """Per-period walk: raw export -> clean -> + corrected value of held rows -> reference."""
    p = pd.DataFrame({"fiscal_period": sorted(df["fiscal_period"].unique())}).set_index("fiscal_period")
    p["raw_mn"] = df.groupby("fiscal_period")["amount_idr_mn"].sum()
    p["dup_mn"] = df[df["is_duplicate"]].groupby("fiscal_period")["amount_idr_mn"].sum()
    p["held_booked_mn"] = df[df["is_held"]].groupby("fiscal_period")["amount_idr_mn"].sum()
    p["clean_mn"] = df[df["in_clean"]].groupby("fiscal_period")["amount_idr_mn"].sum()
    p["reference_mn"] = ref.groupby("fiscal_period")["reference_mn"].sum()
    corr = held.pivot_table(index="fiscal_period", columns="held_reason", values="est_mn", aggfunc="sum")
    for r in REASON_ORDER:
        p[r] = corr[r] if r in corr else 0.0
    p = p.fillna(0.0)
    p["explained_total_mn"] = p[REASON_ORDER].sum(axis=1)
    p["variance_mn"] = p["clean_mn"] - p["reference_mn"]
    p["residual_mn"] = p["variance_mn"] + p["explained_total_mn"]
    p["raw_check_mn"] = p["raw_mn"] - p["dup_mn"] - p["held_booked_mn"] - p["clean_mn"]   # must be ~0
    p["pct_explained"] = np.where(p["variance_mn"] != 0, 1 - p["residual_mn"].abs() / p["variance_mn"].abs(), 1.0)
    return p.reset_index()


def backtest_matching(held: pd.DataFrame, key: pd.DataFrame) -> pd.DataFrame:
    """How often the amount-based allocation lands on the true original cost center / GL?
    (Only possible here because injected_issues.csv records the original values.)"""
    ks = key[key["issue_type"].isin(["missing_cost_center", "invalid_cost_center", "blocked_cost_center",
                                      "unmapped_gl_account"])].drop_duplicates("doc_number").set_index("doc_number")
    h = held.drop_duplicates("doc_number").set_index("doc_number")
    rows = []
    for doc, k in ks.iterrows():
        if doc not in h.index:
            continue
        r = h.loc[doc]
        if k["issue_type"] == "unmapped_gl_account":
            ok = str(r["matched_gl"]) == k["original_value"]
        else:
            ok = r["matched_cost_center"] == k["original_value"]
        rows.append((r["held_reason"], bool(ok)))
    t = pd.DataFrame(rows, columns=["held_reason", "correct"])
    out = t.groupby("held_reason").agg(rows=("correct", "size"), correct=("correct", "sum")).reset_index()
    out["accuracy"] = out["correct"] / out["rows"]
    return out
