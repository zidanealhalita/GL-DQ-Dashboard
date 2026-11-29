"""Page 4 - Close Tracker."""
import plotly.graph_objects as go
import streamlit as st

import ui
from gldq.config import SLA_TARGET
from ui import AMBER, BAD, BRAND, GOOD, MUTED, fint, fpct

D = ui.data()
C, PS, HALF = D["close"], D["close_period"], D["close_halves"]
PERIODS = list(PS["fiscal_period"])
TEAMS = sorted(C["owner_team"].unique())

overall = C["on_time"].mean()
last = PS.iloc[-1]
delta = HALF["last"] - HALF["prev"]

ui.header("Close Tracker", "7 task closing per bulan: due vs completed date, SLA on-time %, dan tren keterlambatan. Keterlambatan dihitung dalam hari kerja.",
          badge=f"{len(PS)} periode · {len(C)} task")
ui.kpis(
    ("SLA on-time (seluruh periode)", fpct(overall), f"target {fpct(SLA_TARGET, 0)}", "good" if overall >= SLA_TARGET else "warn"),
    (f"SLA on-time {last['fiscal_period']}", fpct(last["on_time_pct"]), f"{int(last['late_tasks'])} dari {int(last['tasks'])} task terlambat",
     "good" if last["on_time_pct"] >= SLA_TARGET else "bad"),
    ("6 close terakhir vs 6 sebelumnya", fpct(HALF["last"], 0), f"{delta * 100:+.1f} poin vs {fpct(HALF['prev'], 0)}", "good" if delta >= 0 else "bad"),
    ("Rata-rata hari kerja ke close selesai", f"{PS['working_days_to_close'].mean():.1f}", f"terakhir {int(last['working_days_to_close'])} hari kerja", "brand"),
    ("Total hari keterlambatan", fint(PS["total_late_days"].sum()), "jumlah hari kerja telat, semua task", "warn"))

with st.container(border=True):
    a, b = st.columns([1.2, 1])
    p_from, p_to = a.select_slider("Rentang periode", options=PERIODS, value=(PERIODS[0], PERIODS[-1]), key="cl_range")
    teams = b.multiselect("Tim owner", TEAMS, default=TEAMS, key="cl_team")

sel_p = PERIODS[PERIODS.index(p_from):PERIODS.index(p_to) + 1]
c = C[C["fiscal_period"].isin(sel_p) & C["owner_team"].isin(teams)]
if c.empty:
    st.info("Tidak ada data untuk filter ini.")
    st.stop()

ps = c.groupby("fiscal_period").agg(tasks=("task_no", "size"), on_time=("on_time", "sum"), late_days=("late_days", "sum")).reset_index()
ps["pct"] = ps["on_time"] / ps["tasks"]
ps["ma3"] = ps["on_time"].rolling(3, min_periods=1).sum() / ps["tasks"].rolling(3, min_periods=1).sum()
worst_row = c.loc[c["delay_working_days"].idxmax()]
ui.kpis(
    ("SLA di rentang terpilih", fpct(c["on_time"].mean()), f"{int((~c['on_time']).sum())} dari {len(c)} task terlambat", "good" if c["on_time"].mean() >= SLA_TARGET else "warn"),
    ("Periode di bawah target", f"{int((ps['pct'] < SLA_TARGET).sum())} / {len(ps)}", f"target {fpct(SLA_TARGET, 0)}", "bad"),
    ("Keterlambatan terparah", f"{int(c['delay_working_days'].max())} hari kerja", worst_row["task_name"][:34], "warn"),
    ("Rata-rata telat (task telat)", f"{c.loc[~c['on_time'], 'late_days'].mean():.1f} hari" if (~c["on_time"]).any() else "-", "hanya task yang terlambat", "neutral"))

# ---- SLA + late days ------------------------------------------------------- #
sla = go.Figure()
sla.add_bar(x=ps["fiscal_period"], y=ps["pct"], name="On-time %", marker_color=[BRAND if v >= SLA_TARGET else AMBER for v in ps["pct"]],
            hovertemplate="%{x}: %{y:.0%}<extra></extra>")
sla.add_trace(go.Scatter(x=ps["fiscal_period"], y=ps["ma3"], name="Rata-rata bergerak 3 bulan", mode="lines+markers",
                         line=dict(color="#0f172a", width=2), marker=dict(size=5), hovertemplate="MA3 %{y:.0%}<extra></extra>"))
sla.add_hline(y=SLA_TARGET, line_dash="dash", line_color=BAD, annotation_text=f"target {SLA_TARGET:.0%}", annotation_position="top left")
sla.update_yaxes(tickformat=".0%", range=[0, 1.05])

lt = c.groupby(["fiscal_period", "task_label"])["late_days"].sum().reset_index()
late = go.Figure()
for t in sorted(lt["task_label"].unique()):
    d = lt[lt["task_label"] == t]
    late.add_bar(x=d["fiscal_period"], y=d["late_days"], name=t[:30], hovertemplate=f"{t}: %{{y}} hari<extra></extra>")
late.update_layout(barmode="stack")
late.update_yaxes(title="Hari kerja telat")

l, r = st.columns([1.2, 1])
with l:
    ui.card_title("SLA on-time per periode", "Batang = % task selesai tepat waktu; garis = rata-rata bergerak 3 bulan; garis putus = target SLA.")
    ui.plot(ui.style_fig(sla, height=360), "cl_sla")
with r:
    ui.card_title("Hari keterlambatan per periode", "Jumlah hari kerja telat semua task, ditumpuk per task.")
    ui.plot(ui.style_fig(late, height=360, margin=dict(l=48, r=16, t=70, b=40)), "cl_late")

# ---- heatmap + per task ---------------------------------------------------- #
hm = c.pivot_table(index="task_label", columns="fiscal_period", values="delay_working_days", aggfunc="max")
heat = go.Figure(go.Heatmap(z=hm.values, x=hm.columns, y=hm.index, zmin=-3, zmax=3, colorscale=[[0, "#15803d"], [.5, "#f8fafc"], [1, "#b91c1c"]],
                            text=hm.values, texttemplate="%{text:.0f}", textfont=dict(size=9),
                            hovertemplate="%{y}<br>%{x}: %{z:.0f} hari kerja<extra></extra>", showscale=False))
heat.update_yaxes(autorange="reversed")
tk = c.groupby(["task_no", "task_label"]).agg(pct=("on_time", "mean")).reset_index().sort_values("task_no", ascending=False)
task = go.Figure(go.Bar(x=tk["pct"], y=tk["task_label"].str.slice(0, 36), orientation="h", marker_color=[BRAND if v >= SLA_TARGET else AMBER for v in tk["pct"]],
                        text=[f"{v:.0%}" for v in tk["pct"]], textposition="outside", cliponaxis=False, hovertemplate="%{y}: %{x:.0%}<extra></extra>"))
task.add_vline(x=SLA_TARGET, line_dash="dash", line_color=BAD)
task.update_xaxes(tickformat=".0%", range=[0, 1.12])

l, r = st.columns([1.5, 1])
with l:
    ui.card_title("Heatmap keterlambatan: task x periode", "Hari kerja terlambat (hijau = lebih awal / tepat waktu).")
    ui.plot(ui.style_fig(heat, height=360, legend=False, margin=dict(l=250, r=8, t=8, b=40)), "cl_heat")
with r:
    ui.card_title("SLA per task", "Task paling sering telat ada di FP&A (forecast & pack), bagian akhir rantai.")
    ui.plot(ui.style_fig(task, height=360, legend=False, margin=dict(l=8, r=30, t=8, b=36)), "cl_task")

# ---- team + incidents ------------------------------------------------------ #
tm = c.groupby("owner_team").agg(pct=("on_time", "mean"), n=("on_time", "size")).reset_index().sort_values("pct")
team = go.Figure(go.Bar(x=tm["pct"], y=tm["owner_team"], orientation="h", marker_color=[BRAND if v >= SLA_TARGET else AMBER for v in tm["pct"]],
                        text=[f"{v:.0%}  (n={n})" for v, n in zip(tm["pct"], tm["n"])], textposition="outside", cliponaxis=False,
                        hovertemplate="%{y}: %{x:.0%}<extra></extra>"))
team.add_vline(x=SLA_TARGET, line_dash="dash", line_color=BAD)
team.update_xaxes(tickformat=".0%", range=[0, 1.25])

l, r = st.columns([1, 1.2])
with l:
    ui.card_title("SLA per tim", "On-time % per tim owner dalam rentang terpilih.")
    ui.plot(ui.style_fig(team, height=280, legend=False, margin=dict(l=8, r=30, t=8, b=36)), "cl_team")
with r:
    ui.card_title("Hubungan dengan kegagalan automation", "Hanya periode yang tumpang tindih dengan log automation (Agu-Okt 2026).")
    ui.table(D["close_incidents"], {"fiscal_period": ("Periode", "text"), "window": ("Jendela close", "text"), "failed_runs": ("Run gagal", "int"),
                                    "warning_runs": ("Run warning", "int"), "gl_or_pbi_incidents": ("Insiden GL/PBI", "int"),
                                    "late_tasks": ("Task telat", "int"), "total_late_days": ("Hari telat", "int")}, key="cl_inc_tbl", rows=5)
    st.caption("Close 2026-09 (10 run gagal, 7 hari telat) dan 2026-10 punya insiden automation terbanyak. Agu 2026 punya 4 insiden tetapi tidak ada task telat, "
               "jadi korelasinya belum bisa disimpulkan dari 3 titik data.")

# ---- detail table ---------------------------------------------------------- #
ui.section("Rincian task")
t = c.copy()
for col in ("due_date", "completed_date"):
    t[col] = t[col].dt.strftime("%Y-%m-%d")
t = t.sort_values(["fiscal_period", "task_no"], ascending=[False, True])
st.caption("Due vs completed date per task per periode. Selisih negatif = selesai lebih awal dari due date.")
ui.table(t, {"fiscal_period": ("Periode", "text"), "task_no": ("#", "int"), "task_name": ("Task", "text", "large"), "owner_team": ("Tim", "text", "medium"),
             "due_date": ("Due", "text"), "completed_date": ("Selesai", "text"), "delay_working_days": ("Selisih (hari kerja)", "int"), "status": ("Status", "text")},
         key="cl_tbl", styler_fn=lambda d: ui.colour_map(d, "status", {"Late": BAD, "On time": GOOD}), rows=14, height=520)

worst = tk.sort_values("pct").iloc[0]
ui.note(f"<b>Temuan:</b> task paling sering terlambat adalah '{worst['task_label'][3:]}' ({worst['pct']:.0%} on-time). Dua task FP&A di ujung rantai "
        "(Forecast refresh dan Management pack) menanggung akumulasi keterlambatan dari hulu.", "warn")
ui.note(f"<b>Validasi data:</b> status 'Late'/'On time' konsisten dengan kolom selisih hari kerja pada seluruh {D['close_check']['rows']} baris "
        f"({D['close_check']['mismatches']} ketidaksesuaian).", "info")
