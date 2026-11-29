"""Page 5 - Automation Health."""
import html

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import ui
from ui import AMBER, BAD, BLUE, BRAND, GOOD, STATUS_COLOR, e, fint, fpct

D = ui.data()
R, LATEST, ERR, CAS, STREAK = D["runs"], D["latest"], D["errors"], D["cascade"], D["streaks"]
FLOW_NAMES = sorted(R["flow_name"].unique())
MIN_D, MAX_D = R["run_date"].min().date(), R["run_date"].max().date()
ACTIVE = R[R["is_active"]]
CAT_COLORS = {"Autentikasi": "#7c3aed", "Konektivitas / vendor": "#2563eb", "Infrastruktur": "#c2410c", "Data / skema": "#be123c",
              "Volume data": "#d97706", "Upstream (berantai)": "#64748b"}
SB_CLASS = {"Succeeded": "ok", "Succeeded with warnings": "warn", "Failed": "bad"}

succ = (ACTIVE["status"] == "Succeeded").mean()
casc = int(R["cascade"].sum())
partial = int((CAS["type"] == "Refresh di atas data parsial").sum()) if len(CAS) else 0

ui.header("Automation Health", "Log run flow bergaya Power Automate / Power BI Service: success rate, durasi, error terbanyak, dan kegagalan berantai dari upstream.",
          badge=f"{fint(len(R))} run · {MIN_D:%d %b} - {MAX_D:%d %b %Y}")
ui.kpis(
    ("Success rate", fpct(succ), f"{fint(len(ACTIVE))} run aktif (weekend dilewati tidak dihitung)", "good" if succ >= 0.9 else "warn"),
    ("Run gagal", fint(ACTIVE["is_failed"].sum()), f"{fint(ACTIVE['is_warn'].sum())} run dengan warning", "bad"),
    ("Kegagalan berantai", fint(casc), "refresh PBI gagal karena extract GL gagal", "warn", "Run PBI dengan pesan 'Upstream flow failed: PA-GL-Extract-Daily'."),
    ("Refresh di atas data parsial", fint(partial), "extract kurang baris, refresh tetap 'Succeeded'", "bad"),
    ("Rata-rata durasi", f"{ACTIVE['duration_sec'].mean():.0f} dtk", f"p95 {ACTIVE['duration_sec'].quantile(.95):.0f} dtk", "brand"))

# ---- status board ---------------------------------------------------------- #
ui.card_title("Status terakhir per flow", f"Per {MAX_D:%d %b %Y}.")
cards = []
for _, r in LATEST.iterrows():
    meta = f"Run {r['run_timestamp']:%d %b %H:%M} · {int(r['rows_processed']):,} baris · {int(r['duration_sec'])} dtk"
    if r["error_message"]:
        meta += f" · {r['error_message']}"
    ls = f"Sukses terakhir: {r['last_success']:%d %b %H:%M}" if pd.notna(r["last_success"]) else ""
    color = STATUS_COLOR.get(r["status"], "#0f172a")
    cards.append(f'<div class="gl-sbc gl-sbc--{SB_CLASS.get(r["status"], "")}"><div class="gl-sbc__n">{e(r["flow_name"])}</div>'
                 f'<div class="gl-sbc__p">{e(r["platform"])}</div><div class="gl-sbc__s" style="color:{color}">{e(r["status"])}</div>'
                 f'<div class="gl-sbc__m">{e(meta)}</div><div class="gl-sbc__m">{e(ls)}</div></div>')
st.markdown(f'<div class="gl-sb">{"".join(cards)}</div>', unsafe_allow_html=True)

# ---- filters ---------------------------------------------------------------- #
st.write("")
with st.container(border=True):
    a, b = st.columns([2, 1])
    flows = a.multiselect("Flow", FLOW_NAMES, default=FLOW_NAMES, key="au_flow")
    dr = b.date_input("Rentang tanggal", value=(MIN_D, MAX_D), min_value=MIN_D, max_value=MAX_D, key="au_date")
start, end = (dr[0], dr[1]) if isinstance(dr, (list, tuple)) and len(dr) == 2 else (MIN_D, MAX_D)

r = R[R["flow_name"].isin(flows) & (R["run_date"] >= pd.Timestamp(start)) & (R["run_date"] <= pd.Timestamp(end))]
if r.empty:
    st.info("Tidak ada run untuk filter ini.")
    st.stop()
a_ = r[r["is_active"]]
ui.kpis(
    ("Run aktif (seleksi)", fint(len(a_)), f"{fint(len(r) - len(a_))} dilewati", "neutral"),
    ("Success rate (seleksi)", fpct((a_["status"] == "Succeeded").mean()) if len(a_) else "-", None, "good"),
    ("Gagal / warning", f"{int(a_['is_failed'].sum())} / {int(a_['is_warn'].sum())}", None, "bad"),
    ("Retry total", fint(a_["retry_count"].sum()), f"{int((a_['retry_count'] > 0).sum())} run memakai retry", "warn"))

# ---- timeline + per flow ------------------------------------------------------ #
tl = go.Figure()
for stt in ["Skipped", "Succeeded", "Succeeded with warnings", "Failed"]:
    d = r[r["status"] == stt]
    tl.add_trace(go.Scatter(x=d["run_date"], y=d["flow_name"], mode="markers", name=stt,
                            marker=dict(symbol="square", size=11, color=STATUS_COLOR[stt], line=dict(color="white", width=1)),
                            customdata=np.stack([d["status"], d["error_message"].replace("", "-"), d["rows_processed"], d["duration_sec"]], axis=-1),
                            hovertemplate="%{y}<br>%{x|%d %b %Y}<br>%{customdata[0]} · %{customdata[1]}<br>%{customdata[2]:,} baris · %{customdata[3]} dtk<extra></extra>"))
tl.update_yaxes(categoryorder="array", categoryarray=sorted(r["flow_name"].unique(), reverse=True))

fb = a_.groupby("flow_name").agg(ok=("status", lambda s: (s == "Succeeded").mean()), n=("run_id", "size")).reset_index().sort_values("ok")
fbar = go.Figure(go.Bar(x=fb["ok"], y=fb["flow_name"], orientation="h", marker_color=[GOOD if v >= .9 else AMBER for v in fb["ok"]],
                        text=[f"{v:.0%}  (n={n})" for v, n in zip(fb["ok"], fb["n"])], textposition="outside", cliponaxis=False,
                        hovertemplate="%{y}: %{x:.1%}<extra></extra>"))
fbar.update_xaxes(tickformat=".0%", range=[0, 1.3])

l, rr = st.columns([1.7, 1])
with l:
    ui.card_title("Linimasa status harian", "Setiap kotak = satu run. Merah = gagal, kuning = warning, abu = dilewati (weekend).")
    ui.plot(ui.style_fig(tl, height=320, margin=dict(l=200, r=16, t=50, b=40)), "au_tl")
with rr:
    ui.card_title("Success rate per flow", "Succeeded / run aktif.")
    ui.plot(ui.style_fig(fbar, height=320, legend=False, margin=dict(l=8, r=30, t=8, b=36)), "au_fb")

# ---- errors + duration -------------------------------------------------------- #
er = r[(r["error_message"] != "") & r["is_active"]].groupby(["error_message", "error_category"]).size().reset_index(name="n").sort_values("n")
if er.empty:
    efig = ui.empty_fig("Tidak ada error pada filter ini")
else:
    efig = go.Figure(go.Bar(x=er["n"], y=er["error_message"].str.slice(0, 52), orientation="h", marker_color=er["error_category"].map(CAT_COLORS),
                            text=er["n"], textposition="outside", cliponaxis=False, customdata=er["error_category"],
                            hovertemplate="%{y}<br>%{x} kali · %{customdata}<extra></extra>"))
    efig.update_xaxes(range=[0, er["n"].max() * 1.2], title="Jumlah kejadian")
    efig = ui.style_fig(efig, height=360, legend=False, margin=dict(l=8, r=30, t=8, b=36))
dur = go.Figure()
for i, f in enumerate(sorted(a_["flow_name"].unique())):
    dd = a_[a_["flow_name"] == f]
    dur.add_trace(go.Box(y=dd["duration_sec"], name=f, boxpoints="outliers", marker_color=[BRAND, BLUE, AMBER, "#7c3aed"][i % 4], hovertemplate="%{y} dtk<extra></extra>"))
dur.update_yaxes(title="Detik")
dur.update_xaxes(tickangle=-15)

l, rr = st.columns([1.3, 1])
with l:
    ui.card_title("Error terbanyak", "Warna = kategori akar masalah.")
    ui.plot(efig, "au_err")
with rr:
    ui.card_title("Distribusi durasi", "Detik per run (hanya run aktif).")
    ui.plot(ui.style_fig(dur, height=360, legend=False, margin=dict(l=48, r=8, t=8, b=90)), "au_dur")

# ---- weekly + category ---------------------------------------------------------- #
w = a_.copy()
w["week"] = w["run_date"].dt.to_period("W-SUN").dt.start_time
wk = w.groupby("week").agg(n=("run_id", "size"), ok=("status", lambda s: (s == "Succeeded").sum()), bad=("is_failed", "sum")).reset_index()
wk["rate"] = wk["ok"] / wk["n"]
wfig = go.Figure()
wfig.add_bar(x=wk["week"], y=wk["bad"], name="Run gagal", marker_color=BAD, yaxis="y2", opacity=.35, hovertemplate="%{y} gagal<extra></extra>")
wfig.add_trace(go.Scatter(x=wk["week"], y=wk["rate"], name="Success rate", mode="lines+markers", line=dict(color=BRAND, width=2.5), hovertemplate="%{y:.0%}<extra></extra>"))
wfig.update_layout(yaxis=dict(tickformat=".0%", range=[0, 1.05], title="Success rate"),
                   yaxis2=dict(overlaying="y", side="right", showgrid=False, title="Run gagal", rangemode="tozero"))
cf = a_[a_["is_failed"]].groupby(["error_category", "flow_name"]).size().reset_index(name="n")
cfig = go.Figure()
for f in sorted(cf["flow_name"].unique()):
    dd = cf[cf["flow_name"] == f]
    cfig.add_bar(y=dd["error_category"], x=dd["n"], name=f, orientation="h", hovertemplate=f"{f}: %{{x}}<extra></extra>")
cfig.update_layout(barmode="stack")
cfig.update_yaxes(categoryorder="total ascending")

l, rr = st.columns(2)
with l:
    ui.card_title("Tren success rate mingguan", "Minggu dimulai Senin.")
    ui.plot(ui.style_fig(wfig, height=340), "au_wk")
with rr:
    ui.card_title("Run gagal per kategori dan flow", "Mana yang platform-nya paling rapuh.")
    ui.plot(ui.style_fig(cfig, height=340, margin=dict(l=8, r=16, t=70, b=36)) if len(cf) else ui.empty_fig(), "au_cat")

# ---- cascade ---------------------------------------------------------------------- #
ui.section("Kegagalan berantai dan data parsial")
ui.note("<b>Risiko utama:</b> PBI-Dataset-Refresh bergantung pada PA-GL-Extract-Daily. Saat extract gagal, refresh ikut gagal (berantai). Yang lebih berbahaya adalah "
        "saat extract 'Succeeded with warnings' karena row count di bawah ambang: refresh tetap sukses dan laporan terbit dengan data tidak lengkap, "
        "tanpa ada alarm merah.", "bad")
ui.card_title("Rantai ketergantungan upstream → downstream", "Pasangan run pada tanggal yang sama untuk PA-GL-Extract-Daily → PBI-Dataset-Refresh.")
cs = CAS.copy()
if len(cs):
    cs = cs[(cs["date"] >= pd.Timestamp(start)) & (cs["date"] <= pd.Timestamp(end))]
    cs["date"] = cs["date"].dt.strftime("%Y-%m-%d")
if len(cs):
    ui.table(cs, {"date": ("Tanggal", "text"), "type": ("Jenis", "text", "medium"), "upstream": ("Upstream", "text", "medium"),
                  "upstream_status": ("Status upstream", "text", "medium"), "upstream_error": ("Error upstream", "text", "large"),
                  "downstream_status": ("Status PBI", "text"), "downstream_rows": ("Baris PBI", "int"), "note": ("Catatan", "text", "large")},
             key="au_cas_tbl", rows=8, styler_fn=lambda d: ui.colour_map(d, "type", {"Kegagalan berantai": BAD, "Refresh di atas data parsial": "#b45309"}))
else:
    st.caption("Tidak ada pada filter ini.")

ui.section("Runbook dan rentetan kegagalan")
ui.card_title("Runbook: error → tindakan", "Rekomendasi troubleshooting per jenis error.")
eb = ERR.copy()
eb["last_seen"] = eb["last_seen"].dt.strftime("%Y-%m-%d")
ui.table(eb, {"error_message": ("Error", "text", 280), "occurrences": ("Kejadian", "int"), "category": ("Kategori", "text", 150),
              "flows": ("Flow terdampak", "text", 260), "last_seen": ("Terakhir", "text"), "runbook": ("Tindakan troubleshooting", "text", 620)},
         key="au_rb_tbl", rows=9)
st.write("")
ui.card_title("Rentetan kegagalan beruntun", "Kegagalan berurutan pada flow yang sama dan waktu pulih.")
st_ = STREAK[STREAK["flow_name"].isin(flows)].copy()
if len(st_):
    st_["first_failure"] = st_["first_failure"].dt.strftime("%Y-%m-%d %H:%M")
    st_ = st_.sort_values(["failed_runs", "time_to_recover_hours"], ascending=False).head(15)
    ui.table(st_, {"flow_name": ("Flow", "text", 220), "first_failure": ("Gagal pertama", "text", 150), "failed_runs": ("Run gagal", "int"),
                   "time_to_recover_hours": ("Pulih (jam)", "num", "%.0f"), "errors": ("Error", "text", 520)}, key="au_sk_tbl", rows=9)

# ---- log --------------------------------------------------------------------------- #
ui.section("Log run")
lg = r.sort_values("run_timestamp", ascending=False)
st.caption(f"{fint(len(lg))} run sesuai filter.")
ui.table(lg, {"run_id": ("Run", "text"), "flow_name": ("Flow", "text", "medium"), "platform": ("Platform", "text", "medium"), "run_timestamp": ("Waktu", "text"),
              "status": ("Status", "text", "medium"), "duration_sec": ("Durasi (dtk)", "int"), "rows_processed": ("Baris", "int"),
              "error_message": ("Error", "text", "large"), "retry_count": ("Retry", "int")},
         key="au_log_tbl", rows=12, height=470, styler_fn=lambda d: ui.colour_map(d, "status", STATUS_COLOR))
