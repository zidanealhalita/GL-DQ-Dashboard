"""Monthly close tracker: SLA, delay trend and link to automation incidents."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import RAW_DIR, SLA_TARGET


def load_close() -> pd.DataFrame:
    c = pd.read_csv(RAW_DIR / "close_calendar.csv", parse_dates=["due_date", "completed_date"])
    c["on_time"] = c["status"].eq("On time")
    c["late_days"] = c["delay_working_days"].clip(lower=0)
    c["early_days"] = (-c["delay_working_days"]).clip(lower=0)
    c["period_end"] = pd.to_datetime(c["fiscal_period"] + "-01") + pd.offsets.MonthEnd(0)
    c["task_label"] = c["task_no"].astype(str) + ". " + c["task_name"]
    return c


def consistency_check(c: pd.DataFrame) -> dict:
    """The log's own status must agree with its delay column."""
    mismatch = c[(c["delay_working_days"] > 0) == c["on_time"]]
    return dict(rows=len(c), mismatches=len(mismatch))


def period_summary(c: pd.DataFrame) -> pd.DataFrame:
    g = c.groupby("fiscal_period").agg(
        tasks=("task_no", "size"), on_time=("on_time", "sum"), late_tasks=("on_time", lambda s: (~s).sum()),
        total_late_days=("late_days", "sum"), max_delay=("delay_working_days", "max"),
        final_completed=("completed_date", "max"), period_end=("period_end", "first")).reset_index()
    g["on_time_pct"] = g["on_time"] / g["tasks"]
    g["working_days_to_close"] = [
        int(np.busday_count(pe.date() + pd.Timedelta(days=1), fc.date() + pd.Timedelta(days=1)))
        for pe, fc in zip(g["period_end"], g["final_completed"])]
    g["on_time_3m"] = g["on_time"].rolling(3, min_periods=1).sum() / g["tasks"].rolling(3, min_periods=1).sum()
    g["late_days_3m"] = g["total_late_days"].rolling(3, min_periods=1).mean()
    return g


def task_summary(c: pd.DataFrame) -> pd.DataFrame:
    g = c.groupby(["task_no", "task_name", "owner_team"]).agg(
        runs=("on_time", "size"), on_time=("on_time", "sum"), avg_late_days=("late_days", "mean"),
        max_delay=("delay_working_days", "max")).reset_index()
    g["on_time_pct"] = g["on_time"] / g["runs"]
    g["task_label"] = g["task_no"].astype(str) + ". " + g["task_name"]
    return g


def team_summary(c: pd.DataFrame) -> pd.DataFrame:
    g = c.groupby("owner_team").agg(runs=("on_time", "size"), on_time=("on_time", "sum"),
                                    total_late_days=("late_days", "sum")).reset_index()
    g["on_time_pct"] = g["on_time"] / g["runs"]
    return g.sort_values("on_time_pct")


def sla_halves(ps: pd.DataFrame, n: int = 6) -> dict:
    """Compare the latest n closes with the n before (trend direction)."""
    last, prev = ps.tail(n), ps.iloc[-2 * n:-n]
    f = lambda d: d["on_time"].sum() / d["tasks"].sum() if len(d) else np.nan
    return dict(last=f(last), prev=f(prev), n=n)


def incidents_in_close_window(c: pd.DataFrame, runs: pd.DataFrame) -> pd.DataFrame:
    """For each close that overlaps the automation log, count failed/partial runs inside the window
    (day after period end -> last task completion)."""
    out = []
    lo, hi = runs["run_date"].min(), runs["run_date"].max()
    for p, g in c.groupby("fiscal_period"):
        start = g["period_end"].iloc[0] + pd.Timedelta(days=1)
        end = g["completed_date"].max()
        if end < lo or start > hi:
            continue
        w = runs[(runs["run_date"] >= start) & (runs["run_date"] <= end)]
        bad = w[w["status"].isin(["Failed", "Succeeded with warnings"])]
        gl_bad = bad[bad["flow_name"].isin(["PA-GL-Extract-Daily", "PBI-Dataset-Refresh"])]
        out.append(dict(fiscal_period=p, window=f"{start:%d %b} - {end:%d %b}", failed_runs=int((w["status"] == "Failed").sum()),
                        warning_runs=int((w["status"] == "Succeeded with warnings").sum()),
                        gl_or_pbi_incidents=len(gl_bad), late_tasks=int((~g["on_time"]).sum()),
                        total_late_days=int(g["late_days"].sum())))
    return pd.DataFrame(out)


def sla_status(pct: float) -> str:
    return "On target" if pct >= SLA_TARGET else "Below target"
