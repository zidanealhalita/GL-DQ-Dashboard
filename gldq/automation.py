"""Automation health: Power Automate / Power BI Service style run log analytics."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import RAW_DIR, UPSTREAM_OF

STATUS_ORDER = ["Succeeded", "Succeeded with warnings", "Failed", "Skipped"]

# error -> (category, runbook action)
ERROR_RUNBOOK = {
    "HTTP 503 from rate provider": ("Konektivitas / vendor", "Retry dengan exponential backoff; sediakan kurs fallback (hari sebelumnya) + alert ke Treasury bila gagal > 1 hari."),
    "Timeout connecting to SQL source": ("Konektivitas / vendor", "Cek beban & window maintenance SQL source; naikkan timeout, tambahkan retry 3x dengan jeda."),
    "Gateway offline": ("Infrastruktur", "Cek service on-premises data gateway di host; aktifkan gateway cluster (HA) dan alert status gateway."),
    "Authentication token expired": ("Autentikasi", "Perbarui koneksi/service account; pakai service principal dengan alert 14 hari sebelum kedaluwarsa."),
    "Credentials invalid for data source": ("Autentikasi", "Update kredensial data source di Power BI Service; pindahkan ke managed identity / rotasi terjadwal."),
    "Schema change: column 'cost_center' missing": ("Data / skema", "Tambahkan schema contract test di awal flow; koordinasi perubahan kolom dengan owner sumber sebelum rilis."),
    "Duplicate key in master list": ("Data / skema", "Dedup di sumber master (Table.Distinct) dan validasi unik key sebelum sinkronisasi; raise ke Master Data Owner."),
    "Row count below threshold (possible partial extract)": ("Volume data", "Jadikan gate: tahan Power BI refresh bila row count < ambang; re-run extract dan verifikasi dengan control total."),
}


def load_runs() -> pd.DataFrame:
    r = pd.read_csv(RAW_DIR / "automation_run_log.csv", parse_dates=["run_timestamp"])
    r["run_date"] = r["run_timestamp"].dt.normalize()
    r["error_message"] = r["error_message"].fillna("")
    r["is_failed"] = r["status"].eq("Failed")
    r["is_warn"] = r["status"].eq("Succeeded with warnings")
    r["is_skipped"] = r["status"].eq("Skipped")
    r["is_active"] = ~r["is_skipped"]
    r["cascade"] = r["error_message"].str.startswith("Upstream flow failed")
    r["error_category"] = r["error_message"].map(lambda m: ERROR_RUNBOOK.get(m, ("Upstream (berantai)" if m.startswith("Upstream") else "Lainnya", ""))[0] if m else "")
    return r


def flow_summary(r: pd.DataFrame) -> pd.DataFrame:
    a = r[r["is_active"]]
    g = a.groupby(["flow_name", "platform"]).agg(
        runs=("run_id", "size"), succeeded=("status", lambda s: (s == "Succeeded").sum()),
        warnings=("is_warn", "sum"), failed=("is_failed", "sum"),
        avg_duration=("duration_sec", "mean"), p95_duration=("duration_sec", lambda s: s.quantile(0.95)),
        avg_rows=("rows_processed", "mean"), retries=("retry_count", "sum")).reset_index()
    g["success_rate"] = g["succeeded"] / g["runs"]
    g["success_incl_warn"] = (g["succeeded"] + g["warnings"]) / g["runs"]
    g["skipped"] = g["flow_name"].map(r[r["is_skipped"]].groupby("flow_name").size()).fillna(0).astype(int)
    return g.sort_values("success_rate")


def latest_status(r: pd.DataFrame) -> pd.DataFrame:
    a = r[r["is_active"]].sort_values("run_timestamp")
    last = a.groupby("flow_name").tail(1).copy()
    last["since_success"] = np.nan
    ok = a[a["status"] == "Succeeded"].groupby("flow_name")["run_timestamp"].max()
    last["last_success"] = last["flow_name"].map(ok)
    return last.sort_values("flow_name")


def error_table(r: pd.DataFrame) -> pd.DataFrame:
    e = r[r["error_message"] != ""]
    e = e[~e["is_skipped"]]
    g = e.groupby("error_message").agg(
        occurrences=("run_id", "size"), flows=("flow_name", lambda s: ", ".join(sorted(set(s)))),
        failed=("is_failed", "sum"), warnings=("is_warn", "sum"),
        avg_retry=("retry_count", "mean"), last_seen=("run_timestamp", "max")).reset_index()
    g["category"] = g["error_message"].map(lambda m: ERROR_RUNBOOK.get(m, ("Upstream (berantai)", ""))[0] if not m.startswith("Upstream") else "Upstream (berantai)")
    g["runbook"] = g["error_message"].map(lambda m: ERROR_RUNBOOK.get(
        m, ("", "Perbaiki flow hulu; flow ini pulih otomatis setelah upstream sukses. Tambahkan dependency check agar tidak ikut dijalankan.") if m.startswith("Upstream") else ("", ""))[1])
    return g.sort_values("occurrences", ascending=False).reset_index(drop=True)


def cascade_table(r: pd.DataFrame) -> pd.DataFrame:
    """PBI failures that are a consequence of an upstream failure on the same day, and refreshes that
    ran successfully on partial upstream data."""
    rows = []
    for down, up in UPSTREAM_OF.items():
        d = r[r["flow_name"] == down].set_index("run_date")
        u = r[r["flow_name"] == up].set_index("run_date")
        for date, row in d.iterrows():
            if date not in u.index:
                continue
            upr = u.loc[date]
            if row["cascade"] and upr["status"] == "Failed":
                rows.append(dict(date=date, type="Kegagalan berantai", upstream=up, upstream_status="Failed",
                                 upstream_error=upr["error_message"], downstream=down, downstream_status=row["status"],
                                 downstream_rows=int(row["rows_processed"]),
                                 note="Refresh gagal karena extract GL gagal; laporan tetap memakai data hari sebelumnya."))
            elif upr["status"] == "Succeeded with warnings" and row["status"] == "Succeeded":
                rows.append(dict(date=date, type="Refresh di atas data parsial", upstream=up,
                                 upstream_status=upr["status"], upstream_error=upr["error_message"], downstream=down,
                                 downstream_status=row["status"], downstream_rows=int(row["rows_processed"]),
                                 note=f"Extract hanya {int(upr['rows_processed'])} baris tetapi refresh tetap sukses: "
                                      "risiko laporan terbit dengan data tidak lengkap."))
            elif row["cascade"]:
                rows.append(dict(date=date, type="Berantai tanpa upstream gagal", upstream=up, upstream_status=upr["status"],
                                 upstream_error=upr["error_message"], downstream=down, downstream_status=row["status"],
                                 downstream_rows=int(row["rows_processed"]), note="Periksa log dependency."))
    return pd.DataFrame(rows).sort_values("date").reset_index(drop=True) if rows else pd.DataFrame()


def failure_streaks(r: pd.DataFrame) -> pd.DataFrame:
    """Consecutive failed (active) runs per flow and time-to-recover."""
    out = []
    a = r[r["is_active"]].sort_values(["flow_name", "run_timestamp"])
    for flow, g in a.groupby("flow_name"):
        g = g.reset_index(drop=True)
        i = 0
        while i < len(g):
            if g.loc[i, "is_failed"]:
                j = i
                while j + 1 < len(g) and g.loc[j + 1, "is_failed"]:
                    j += 1
                nxt = g.loc[j + 1, "run_timestamp"] if j + 1 < len(g) else pd.NaT
                recover_h = (nxt - g.loc[i, "run_timestamp"]).total_seconds() / 3600 if pd.notna(nxt) else np.nan
                out.append(dict(flow_name=flow, first_failure=g.loc[i, "run_timestamp"], failed_runs=j - i + 1,
                                errors=" -> ".join(dict.fromkeys(g.loc[i:j, "error_message"])),
                                time_to_recover_hours=recover_h))
                i = j + 1
            else:
                i += 1
    s = pd.DataFrame(out)
    return s.sort_values("first_failure").reset_index(drop=True) if len(s) else s


def daily_status_matrix(r: pd.DataFrame) -> pd.DataFrame:
    code = {"Succeeded": 1, "Succeeded with warnings": 2, "Failed": 3, "Skipped": 0}
    m = r.assign(code=r["status"].map(code)).pivot_table(index="flow_name", columns="run_date", values="code", aggfunc="max")
    return m


def weekly_success(r: pd.DataFrame) -> pd.DataFrame:
    a = r[r["is_active"]].copy()
    a["week"] = a["run_date"].dt.to_period("W-SUN").dt.start_time
    g = a.groupby("week").agg(runs=("run_id", "size"), ok=("status", lambda s: (s == "Succeeded").sum()),
                              failed=("is_failed", "sum")).reset_index()
    g["success_rate"] = g["ok"] / g["runs"]
    return g
