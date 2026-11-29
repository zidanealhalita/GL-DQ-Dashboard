"""Builds every dataset the dashboard needs once at start-up and caches it in memory."""
from __future__ import annotations

from functools import lru_cache

import pandas as pd

from . import automation as au
from . import close as cl
from . import dq, recon
from .cleaning import run_cleaning
from .config import OUT_DIR


@lru_cache(maxsize=1)
def get_data() -> dict:
    df, log = run_cleaning()
    df = dq.apply_rules(df)
    findings = dq.build_findings(df)
    backtest = dq.score_against_answer_key(findings)
    score = dq.scorecard(df, findings, backtest)
    kpi = dq.dq_index(df)
    cell, held, bridge = recon.build_recon(df)
    match_bt = recon.backtest_matching(held, dq.load_answer_key())

    close = cl.load_close()
    period = cl.period_summary(close)
    runs = au.load_runs()

    return dict(
        df=df, log=log, steps=log.frame(), samples=log.samples, findings=findings, backtest=backtest,
        score=score, kpi=kpi, cell=cell, held=held, bridge=bridge, match_bt=match_bt,
        cutoff_spill=int(df["cutoff_spill_ok"].sum()),
        close=close, close_period=period, close_task=cl.task_summary(close), close_team=cl.team_summary(close),
        close_halves=cl.sla_halves(period), close_incidents=cl.incidents_in_close_window(close, runs),
        close_check=cl.consistency_check(close),
        runs=runs, flows=au.flow_summary(runs), latest=au.latest_status(runs), errors=au.error_table(runs),
        cascade=au.cascade_table(runs), streaks=au.failure_streaks(runs), matrix=au.daily_status_matrix(runs),
        weekly=au.weekly_success(runs),
    )


def export_outputs(out_dir=OUT_DIR) -> list:
    """Write the cleaned datasets to CSV (used by scripts/run_pipeline.py and the download buttons)."""
    d = get_data()
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "gl_clean.csv": d["df"][d["df"]["in_clean"]],
        "gl_held_for_owner.csv": d["held"],
        "gl_all_rows_with_flags.csv": d["df"],
        "dq_findings.csv": d["findings"],
        "dq_scorecard.csv": d["score"],
        "reconciliation_cells.csv": d["cell"],
        "reconciliation_bridge.csv": d["bridge"],
    }
    written = []
    for name, frame in files.items():
        frame.to_csv(out_dir / name, index=False)
        written.append(out_dir / name)
    return written
