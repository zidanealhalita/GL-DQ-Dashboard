"""Page 2 - DQ Scorecard."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import ui
from gldq.config import (CUTOFF_GRACE_DAYS, LATE_POSTING_DAYS, OUTLIER_RATIO, RULES, SEVERITY_ORDER, SUGGEST_MIN_CONFIDENCE)
from ui import ACTION_COLOR, ACTION_LABEL, BRAND, MUTED, SEVERITY_COLOR, fint, fpct

D = ui.data()
DF, FIND, HELD = D["df"], D["findings"], D["held"]
PERIODS = sorted(DF["fiscal_period"].unique())
RULE_META = pd.DataFrame(RULES)
TREAT_LABEL = {"fixed": "Diperbaiki otomatis", "excluded": "Dikecualikan", "held": "Ditahan (tidak di total bersih)",
               "included": "Masuk total bersih + flag"}
ACTION_ORDER = ["AUTO_FIX", "RAISE_OWNER", "REVIEW"]
ACTION_BY_LABEL = {v: k for k, v in ACTION_LABEL.items()}

ui.header("DQ Scorecard", "14 rule check atas GL: duplikat, master data tidak valid, akun tidak ter-map, outlier, posting lintas periode, "
          "late posting dan lainnya. Tiap temuan punya severity dan rekomendasi: auto-fix, raise ke data owner, atau review.",
          badge="14 rule · 4 severity")

# ---- filters -------------------------------------------------------------- #
with st.container(border=True):
    f1, f2, f3 = st.columns([1, 1.3, 1.5])
    period = f1.selectbox("Periode fiskal", ["Semua periode"] + PERIODS, key="dq_period")
    sev = f2.multiselect("Severity", SEVERITY_ORDER, default=SEVERITY_ORDER, key="dq_sev")
    act_labels = f3.multiselect("Tindakan yang direkomendasikan", [ACTION_LABEL[a] for a in ACTION_ORDER],
                                default=[ACTION_LABEL[a] for a in ACTION_ORDER], key="dq_act")
act = [ACTION_BY_LABEL[l] for l in act_labels]
ALL = period == "Semua periode"

f = FIND[FIND["severity"].isin(sev) & FIND["action"].isin(act)]
df, h = DF, HELD
if not ALL:
    f = f[f["fiscal_period"] == period]
    df = DF[DF["fiscal_period"] == period]
    h = HELD[HELD["fiscal_period"] == period]

n = len(df)
flagged = int((df["n_flags"] > 0).sum())
pass_rate = 1 - flagged / n if n else np.nan
w = df["max_severity"].map({"Critical": 10, "High": 5, "Medium": 2, "Low": 1}).fillna(0)
index = 100 * (1 - w.sum() / (n * 10)) if n else np.nan
crit_src = FIND[FIND["severity"].isin(["Critical", "High"])]
if not ALL:
    crit_src = crit_src[crit_src["fiscal_period"] == period]
crit_high = int(crit_src["row_id"].nunique())
sel_rules = RULE_META[RULE_META["severity"].isin(sev) & RULE_META["action"].isin(act)]
rules_fail = int(f["rule_id"].nunique())

ui.kpis(
    ("Pass rate baris", fpct(pass_rate), f"{fint(n - flagged)} dari {fint(n)} baris tanpa temuan", "good" if pass_rate >= 0.9 else "warn"),
    ("Indeks DQ berbobot", f"{index:.1f}", "0-100, penalti per severity tertinggi", "brand"),
    ("Rule bermasalah", f"{rules_fail} / {len(sel_rules)}", "rule dengan >= 1 temuan (sesuai filter)", "warn"),
    ("Baris Critical + High", fint(crit_high), "butuh tindakan manusia", "bad"),
    ("Nilai ditahan (est.)", f"Rp {h['est_mn'].sum():,.0f} jt", f"{fint(len(h))} baris belum masuk total bersih", "bad",
     "Estimasi nilai wajar: outlier dibagi 100, DKK dikonversi indikatif lewat peg EUR/DKK."))

# ---- scorecard table ------------------------------------------------------ #
g = f.groupby("rule_id", observed=True).agg(rows=("doc_number", "size"), amt=("amount_idr_mn", "sum")).reset_index()
sc = sel_rules.merge(g, on="rule_id", how="left").fillna({"rows": 0, "amt": 0})
sc["rows"] = sc["rows"].astype(int)
sc["pct_rows"] = sc["rows"] / n if n else 0
sc = sc.merge(D["backtest"][["rule_id", "injected", "recall", "precision"]], on="rule_id", how="left")
if not ALL:
    sc[["recall", "precision", "injected"]] = np.nan
sc["sev_rank"] = sc["severity"].map({s: i for i, s in enumerate(SEVERITY_ORDER)})
sc = sc.sort_values(["sev_rank", "rule_id"])
sc["action_label"] = sc["action"].map(ACTION_LABEL)
sc["treatment_label"] = sc["treatment"].map(TREAT_LABEL)

ui.card_title("Scorecard per rule", "Baris = jumlah baris GL yang terkena rule (satu baris bisa terkena beberapa rule). "
              "Recall/presisi = backtest terhadap injected_issues.csv (hanya untuk 'Semua periode').")


def score_style(d):
    sty = ui.sev_style(d, "severity")
    amap = {ACTION_LABEL[k]: v for k, v in ACTION_COLOR.items()}
    sty = sty.map(lambda v: f"color:{amap.get(v, '')};font-weight:600" if v in amap else "", subset=["action_label"])
    return sty.format({"pct_rows": "{:.1%}", "recall": "{:.0%}", "precision": "{:.0%}", "amt": "{:,.1f}"}, na_rep="-")


ui.table(sc, {"rule_id": ("Rule", "text"), "name": ("Pemeriksaan", "text", "large"), "severity": ("Severity", "text"),
              "action_label": ("Tindakan", "text", "medium"), "owner": ("Owner", "text", "medium"), "rows": ("Baris", "int"),
              "pct_rows": ("% baris", "num"), "amt": ("Nominal tercatat (IDR jt)", "num"),
              "treatment_label": ("Perlakuan di data bersih", "text", "medium"), "recall": ("Recall", "num"),
              "precision": ("Presisi", "num"), "recommendation": ("Rekomendasi", "text", "large")},
         key="dq_score_tbl", styler_fn=score_style, rows=14)

# ---- charts ---------------------------------------------------------------- #
st.write("")
c1, c2 = st.columns([1.5, 1])
if sc["rows"].sum() == 0:
    with c1:
        ui.plot(ui.empty_fig(), "dq_bar_e")
    with c2:
        ui.plot(ui.empty_fig(), "dq_donut_e")
else:
    b = sc.sort_values("rows")
    bar = go.Figure(go.Bar(x=b["rows"], y=b["rule_id"] + " · " + b["name"].str.slice(0, 44), orientation="h",
                           marker_color=b["severity"].map(SEVERITY_COLOR), text=b["rows"].map(fint), textposition="outside", cliponaxis=False,
                           customdata=b[["severity", "action_label"]], hovertemplate="%{y}<br>%{x:,} baris · %{customdata[0]} · %{customdata[1]}<extra></extra>"))
    bar.update_xaxes(title="Jumlah baris", range=[0, max(b["rows"]) * 1.15])
    with c1:
        ui.card_title("Baris terkena rule", "Warna = severity.")
        ui.plot(ui.style_fig(bar, height=440, legend=False, margin=dict(l=8, r=36, t=8, b=36)), "dq_bar")
    am = sc.groupby("action", as_index=False)["rows"].sum()
    am = am[am["rows"] > 0]
    donut = go.Figure(go.Pie(labels=am["action"].map(ACTION_LABEL), values=am["rows"], hole=.62, sort=False,
                             marker=dict(colors=[ACTION_COLOR[a] for a in am["action"]], line=dict(color="white", width=2)),
                             textinfo="label+percent", textposition="outside", hovertemplate="%{label}: %{value:,} temuan<extra></extra>"))
    donut.add_annotation(text=f"<b>{fint(am['rows'].sum())}</b><br><span style='font-size:11px;color:{MUTED}'>temuan</span>", showarrow=False, font=dict(size=22))
    with c2:
        ui.card_title("Komposisi tindakan", "Berapa banyak temuan yang bisa otomatis vs butuh manusia.")
        ui.plot(ui.style_fig(donut, height=440, legend=False, margin=dict(l=40, r=40, t=24, b=24)), "dq_donut")

    t1, t2 = st.columns(2)
    t = f.groupby(["fiscal_period", "severity"], observed=True)["row_id"].nunique().reset_index(name="rows")
    trend = go.Figure()
    for s in reversed(SEVERITY_ORDER):
        d = t[t["severity"] == s]
        trend.add_bar(x=d["fiscal_period"], y=d["rows"], name=s, marker_color=SEVERITY_COLOR[s], hovertemplate=f"{s}: %{{y:,}} baris<extra></extra>")
    trend.update_layout(barmode="stack")
    trend.update_yaxes(title="Baris terkena rule")
    with t1:
        ui.card_title("Tren temuan per periode", "Baris terkena rule per fiscal period, ditumpuk per severity.")
        ui.plot(ui.style_fig(trend, height=330), "dq_trend")
    hm = f.pivot_table(index="rule_id", columns="fiscal_period", values="doc_number", aggfunc="size").fillna(0)
    hm = hm.reindex([r for r in RULE_META["rule_id"] if r in hm.index])
    heat = go.Figure(go.Heatmap(z=hm.values, x=hm.columns, y=hm.index, colorscale=[[0, "#f8fafc"], [1, BRAND]], text=hm.values.astype(int),
                                texttemplate="%{text}", textfont=dict(size=10), hovertemplate="%{y} · %{x}: %{z:.0f} baris<extra></extra>", showscale=False))
    heat.update_yaxes(autorange="reversed")
    with t2:
        ui.card_title("Peta rule x periode", "Mendeteksi lonjakan masalah pada periode tertentu.")
        ui.plot(ui.style_fig(heat, height=330, legend=False, margin=dict(l=48, r=8, t=8, b=40)), "dq_heat")

# ---- owners ---------------------------------------------------------------- #
ui.section("Antrian tindakan per data owner")
o = f[f["action"].isin(["RAISE_OWNER", "REVIEW"])].merge(RULE_META[["rule_id", "owner"]], on="rule_id")
if len(o):
    og = o.groupby("owner").agg(rows=("doc_number", "size"), rules=("rule_id", lambda s: ", ".join(sorted(set(s)))),
                                amt=("amount_idr_mn", "sum"), oldest=("fiscal_period", "min")).reset_index().sort_values("rows", ascending=False)
    ui.table(og, {"owner": ("Owner", "text", "medium"), "rules": ("Rule", "text"), "rows": ("Temuan", "int"),
                  "amt": ("Nominal tercatat (IDR jt)", "num", "%.1f"), "oldest": ("Periode tertua", "text")}, key="dq_owner_tbl", rows=10)
    st.caption("Temuan yang tidak bisa di-auto-fix dikelompokkan ke pemilik tindakannya. Nominal outlier adalah nilai tercatat (belum dikoreksi /100).")
else:
    st.info("Tidak ada temuan yang perlu owner untuk filter ini.")

# ---- drill-down ------------------------------------------------------------ #
ui.section("Drill-down temuan")
rule_opts = {"Semua rule": "ALL"} | {f"{r['rule_id']} · {r['name']}": r["rule_id"] for r in RULES}
rule_label = st.selectbox("Rule", list(rule_opts), key="dq_rule")
fd = f if rule_opts[rule_label] == "ALL" else f[f["rule_id"] == rule_opts[rule_label]]
fd = fd.copy()
fd["action_label"] = fd["action"].map(ACTION_LABEL)
fd["severity"] = fd["severity"].astype(str)
fd["status_baris"] = np.where(fd["treatment"] == "held", "Ditahan", np.where(fd["treatment"] == "excluded", "Dikecualikan", "Masuk"))
fd["doc_number"] = fd["doc_number"].astype(str)
fd["gl_raw"] = fd["gl_raw"].astype(str)
st.caption(f"{fint(len(fd))} temuan. Klik judul kolom untuk mengurutkan; ikon kaca pembesar untuk mencari; ikon unduh untuk ekspor CSV ke data owner.")
ui.table(fd, {"severity": ("Severity", "text"), "rule_id": ("Rule", "text"), "doc_number": ("Doc number", "text"),
              "fiscal_period": ("Periode", "text"), "cost_center_raw": ("CC (raw)", "text"), "gl_raw": ("GL (raw)", "text"),
              "vendor_name": ("Vendor", "text", "medium"), "source_system": ("Source", "text"), "amount_idr_mn": ("IDR jt", "num", "%.2f"),
              "detail": ("Detail", "text", "large"), "action_label": ("Tindakan", "text", "medium"), "status_baris": ("Status baris", "text"),
              "recommendation": ("Rekomendasi", "text", "large")},
         key="dq_find_tbl", styler_fn=lambda d: ui.sev_style(d, "severity"), rows=12, height=470)

# ---- validation ------------------------------------------------------------ #
ui.section("Validasi & catatan metodologi")
v1, v2 = st.columns([1.25, 1])
with v1:
    ui.card_title("Backtest rule vs answer key", "Rule dijalankan tanpa melihat answer key, lalu dicocokkan ke injected_issues.csv.")
    ui.table(D["backtest"], {"rule_id": ("Rule", "text"), "rule_name": ("Pemeriksaan", "text", "large"), "injected": ("Injected", "int"),
                             "detected": ("Terdeteksi", "int"), "true_positive": ("Benar", "int"), "missed": ("Terlewat", "int"),
                             "extra": ("Ekstra", "int"), "recall": ("Recall", "pct"), "precision": ("Presisi", "pct")},
             key="dq_bt_tbl", rows=14)
with v2:
    ui.card_title("Ambang & asumsi rule")
    st.markdown(
        f"- Late posting: tanggal entry > **{LATE_POSTING_DAYS} hari** setelah akhir fiscal period.\n"
        f"- Outlier: nominal IDR >= **{OUTLIER_RATIO}x** median grup (GL x cost center x source system). Non-injected tertinggi hanya ~8x, injected terendah ~33x.\n"
        f"- Cross-period: tanggal posting di luar fiscal period **dan** lebih baru dari tanggal entry. Toleransi cut-off {CUTOFF_GRACE_DAYS} hari.\n"
        "- Duplikat: doc_number yang sama; kemunculan pertama dipertahankan.\n"
        f"- Saran cost center dari histori vendor+GL hanya ditampilkan bila >= {int(SUGGEST_MIN_CONFIDENCE * 100)}% konsisten.")
    ui.note(f"<b>{D['cutoff_spill']} baris tidak di-flag sebagai cross-period:</b> diposting 2 Maret untuk periode Februari dan di-key-in pada/setelah tanggal posting, "
            "pola cut-off hari kerja pertama yang wajar. Bila kebijakan lebih ketat, kecilkan CUTOFF_GRACE_DAYS di gldq/config.py.")
    ui.note("<b>Cara membaca skor:</b> pass rate = baris tanpa satu pun temuan / seluruh baris. Indeks berbobot memberi penalti per baris sesuai severity "
            "tertinggi (Critical 10, High 5, Medium 2, Low 1) dari maksimum 10.")
