"""Page 3 - Reconciliation: clean data vs control totals."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import ui
from gldq import recon as R
from gldq.config import RECON_TOLERANCE_MN
from ui import AMBER, BAD, BLUE, BRAND, GOOD, GRID, SLATE, fint, fpct

D = ui.data()
CELL, HELD, BRIDGE = D["cell"], D["held"], D["bridge"]
PERIODS = sorted(CELL["fiscal_period"].unique())
CCS = sorted(CELL["cost_center"].unique())
GLS = sorted(CELL["gl_account"].unique())
CC_NAME = CELL.drop_duplicates("cost_center").set_index("cost_center")["cost_center_name"].to_dict()
GL_NAME = CELL.drop_duplicates("gl_account").set_index("gl_account")["account_name"].to_dict()
REASON_COLORS = dict(zip(R.REASON_ORDER, ["#7c3aed", "#991b1b", AMBER, "#c2410c", SLATE, BLUE]))
STATUSES = ["Tied", "Dijelaskan baris ter-flag", "Belum dijelaskan"]
STATUS_COLOR = {"Tied": GOOD, "Dijelaskan baris ter-flag": BLUE, "Belum dijelaskan": BAD}

tot_ref, tot_clean = BRIDGE["reference_mn"].sum(), BRIDGE["clean_mn"].sum()
tot_var, tot_expl = tot_clean - tot_ref, BRIDGE["explained_total_mn"].sum()
n_cells = len(CELL)
n_tied = int((CELL["status"] == "Tied").sum())
n_expl = int((CELL["status"] == "Dijelaskan baris ter-flag").sum())
n_unexp = int((CELL["status"] == "Belum dijelaskan").sum())

ui.header("Reconciliation", "Hasil data bersih vs control totals (reference_actuals_opex) per periode x cost center x GL. "
          "Selisih dijelaskan oleh baris yang di-flag dan ditahan, bukan oleh plug angka.",
          badge=f"{fint(n_cells)} sel · {n_tied} tied · {n_expl} dijelaskan")
ui.kpis(
    ("Control total", f"Rp {tot_ref / 1000:,.1f} M", f"10 periode, {n_cells} sel", "neutral"),
    ("Total data bersih", f"Rp {tot_clean / 1000:,.1f} M", f"selisih {tot_var:,.0f} jt ({tot_var / tot_ref:.1%})", "warn"),
    ("Dijelaskan baris ter-flag", f"Rp {tot_expl:,.0f} jt", f"{fpct(tot_expl / abs(tot_var))} dari selisih total", "good"),
    ("Sel tied (|selisih| <= 0,5 jt)", fint(n_tied), f"{fpct(n_tied / n_cells)} dari sel", "brand"),
    ("Sel dijelaskan / belum", f"{n_expl} / {n_unexp}", "selisih dikaitkan ke baris ter-flag", "good" if n_unexp == 0 else "bad"))
ui.note("<b>Cara membaca:</b> total bersih selalu lebih kecil dari control total karena baris bermasalah ditahan (cost center kosong/tidak valid/blocked, "
        "GL tidak ter-map, DKK tanpa kurs, outlier x100). Setiap sel yang selisih dicocokkan ke baris-baris ditahan yang dimensinya mungkin dan "
        "nominalnya pas. Setelah owner memperbaiki baris itu, selisih akan hilang.")

# ---- filters --------------------------------------------------------------- #
with st.container(border=True):
    a, b, c, d = st.columns([1, 1.4, 1.4, 1.5])
    period = a.selectbox("Periode fiskal", ["Semua periode"] + PERIODS, key="rc_period")
    cc = b.selectbox("Cost center", ["Semua cost center"] + CCS, format_func=lambda x: x if x.startswith("Semua") else f"{x} · {CC_NAME[x]}", key="rc_cc")
    gl = c.selectbox("GL account", ["Semua GL"] + GLS, format_func=lambda x: x if isinstance(x, str) else f"{x} · {GL_NAME[x]}", key="rc_gl")
    status = d.multiselect("Status sel", STATUSES, default=STATUSES, key="rc_status")

allc = CELL
if period != "Semua periode":
    allc = allc[allc["fiscal_period"] == period]
if cc != "Semua cost center":
    allc = allc[allc["cost_center"] == cc]
if gl != "Semua GL":
    allc = allc[allc["gl_account"] == int(gl)]
c_sel = allc[allc["status"].isin(status)]

ref, clean, var, expl = allc["reference_mn"].sum(), allc["clean_mn"].sum(), allc["variance_mn"].sum(), allc["explained_mn"].sum()
resid = var + expl
ui.kpis(
    ("Control total (seleksi)", f"{ref:,.1f} jt", f"{len(allc)} sel", "neutral"),
    ("Data bersih (seleksi)", f"{clean:,.1f} jt", None, "brand"),
    ("Selisih", f"{var:,.1f} jt", fpct(var / ref) if ref else "-", "warn" if abs(var) > RECON_TOLERANCE_MN else "good"),
    ("Dijelaskan baris ter-flag", f"{expl:,.1f} jt", f"{fpct(expl / abs(var)) if var else '-'} dari selisih", "good"),
    ("Sisa tak terjelaskan", f"{resid:,.1f} jt", "setelah penjelasan", "good" if abs(resid) < 25 else "bad"))

if allc.empty:
    st.info("Tidak ada sel untuk kombinasi filter ini.")
    st.stop()

# ---- bridge charts --------------------------------------------------------- #
hsel = HELD
if period != "Semua periode":
    hsel = hsel[hsel["fiscal_period"] == period]
if cc != "Semua cost center":
    hsel = hsel[hsel["matched_cost_center"] == cc]
if gl != "Semua GL":
    hsel = hsel[hsel["matched_gl"].astype("float") == float(gl)]
by_reason = hsel.groupby("held_reason")["est_mn"].sum().reindex(R.REASON_ORDER).fillna(0)
by_reason = by_reason[by_reason > 0.05]
resid_wf = ref - clean - by_reason.sum()
x = ["Data bersih"] + list(by_reason.index) + ["Sisa tak terjelaskan", "Control total"]
y = [clean] + list(by_reason.values) + [resid_wf, 0]
measure = ["absolute"] + ["relative"] * (len(by_reason) + 1) + ["total"]
wf = go.Figure(go.Waterfall(x=x, y=y, measure=measure, connector=dict(line=dict(color=GRID)), increasing=dict(marker_color=AMBER),
                            decreasing=dict(marker_color=BAD), totals=dict(marker_color=BRAND),
                            text=[f"{v:,.0f}" for v in y[:-1]] + [f"{ref:,.0f}"], textposition="outside", hovertemplate="%{x}: %{y:,.1f} jt<extra></extra>"))
wf.update_yaxes(range=[min(clean, ref) * 0.97, max(clean, ref) * 1.01], title="IDR juta")
wf.update_xaxes(tickangle=-25)

bsel = BRIDGE if period == "Semua periode" else BRIDGE[BRIDGE["fiscal_period"] == period]
pb = go.Figure()
for r in R.REASON_ORDER:
    pb.add_bar(x=bsel["fiscal_period"], y=bsel[r], name=r, marker_color=REASON_COLORS[r], hovertemplate=f"{r}: %{{y:,.1f}} jt<extra></extra>")
pb.add_trace(go.Scatter(x=bsel["fiscal_period"], y=-bsel["variance_mn"], name="Selisih bersih vs control (dibalik)", mode="lines+markers",
                        line=dict(color="#0f172a", width=2), marker=dict(size=7), hovertemplate="Selisih (dibalik): %{y:,.1f} jt<extra></extra>"))
pb.update_layout(barmode="stack")
pb.update_yaxes(title="IDR juta")

l, r_ = st.columns(2)
with l:
    ui.card_title("Jembatan rekonsiliasi", "Data bersih → + nilai wajar baris ditahan per penyebab → control total. Sisa kecil = selisih yang belum bisa dikaitkan.")
    ui.plot(ui.style_fig(wf, height=380, legend=False, margin=dict(l=64, r=16, t=16, b=100)), "rc_wf")
with r_:
    ui.card_title("Selisih per periode dan penyebabnya", "Batang = nilai wajar baris ditahan menurut alasan; garis = selisih bersih vs control total (tandanya dibalik).")
    ui.plot(ui.style_fig(pb, height=380), "rc_pb")

hp = CELL if period == "Semua periode" else CELL[CELL["fiscal_period"] == period]
hp = hp[hp["cost_center"].isin(allc["cost_center"].unique())]
pv = hp.pivot_table(index="cost_center", columns="fiscal_period", values="variance_mn", aggfunc="sum").fillna(0)
mx = max(abs(pv.values).max(), 1)
heat = go.Figure(go.Heatmap(z=pv.values, x=pv.columns, y=pv.index, zmin=-mx, zmax=mx, colorscale=[[0, "#1e3a8a"], [.5, "#f8fafc"], [1, "#b45309"]],
                            text=np.round(pv.values, 0).astype(int), texttemplate="%{text}", textfont=dict(size=10),
                            hovertemplate="%{y} · %{x}: %{z:,.1f} jt<extra></extra>", colorbar=dict(title="jt", thickness=10)))
heat.update_yaxes(autorange="reversed")
gg = allc.groupby("gl_account").agg(var=("variance_mn", "sum"), expl=("explained_mn", "sum")).reset_index()
gg["resid"] = gg["var"] + gg["expl"]
glb = go.Figure()
glb.add_bar(x=gg["gl_account"].astype(str), y=gg["var"], name="Selisih sebelum penjelasan", marker_color=BAD)
glb.add_bar(x=gg["gl_account"].astype(str), y=gg["resid"], name="Sisa setelah penjelasan", marker_color=BRAND)
glb.update_layout(barmode="group")
glb.update_xaxes(title="GL account", type="category")
glb.update_yaxes(title="IDR juta")

l, r_ = st.columns([1.2, 1])
with l:
    ui.card_title("Peta selisih: cost center x periode", "Selisih (IDR jt) data bersih - control total. Biru tua = nilai tertahan lebih besar.")
    ui.plot(ui.style_fig(heat, height=380, legend=False, margin=dict(l=60, r=8, t=8, b=40)), "rc_heat")
with r_:
    ui.card_title("Selisih per GL account", "Total selisih sebelum dan sesudah penjelasan dari baris ter-flag.")
    ui.plot(ui.style_fig(glb, height=380), "rc_gl")

# ---- cell table ------------------------------------------------------------ #
ui.section("Detail sel: periode x cost center x GL")
ui.card_title("Detail sel", "Kolom 'Dokumen ter-flag' berisi doc_number baris ditahan yang menjelaskan selisih sel tersebut.")
cd = c_sel.copy()
cd["gl_str"] = cd["gl_account"].astype(str)
cd["variance_pct"] = cd["variance_pct"] * 100
order = {"Belum dijelaskan": 0, "Dijelaskan baris ter-flag": 1, "Tied": 2}
cd = cd.assign(_o=cd["status"].map(order)).sort_values(["_o", "variance_mn"])
st.caption(f"{fint(len(cd))} sel sesuai filter. Urut: belum dijelaskan, dijelaskan, tied; lalu selisih terbesar.")
ui.table(cd, {"fiscal_period": ("Periode", "text"), "cost_center": ("CC", "text"), "cost_center_name": ("Nama CC", "text", "medium"),
              "gl_str": ("GL", "text"), "account_name": ("Akun", "text", "medium"), "reference_mn": ("Control (jt)", "num", "%.2f"),
              "clean_mn": ("Bersih (jt)", "num", "%.2f"), "variance_mn": ("Selisih (jt)", "num", "%.2f"),
              "variance_pct": ("Selisih %", "num", "%.1f%%"), "explained_mn": ("Dijelaskan (jt)", "num", "%.2f"),
              "residual_mn": ("Sisa (jt)", "num", "%.2f"), "n_flagged": ("# baris ter-flag", "int"),
              "flagged_docs": ("Dokumen ter-flag", "text", "large"), "status": ("Status", "text", "medium")},
         key="rc_cell_tbl", styler_fn=lambda d: ui.colour_map(d, "status", STATUS_COLOR), rows=12, height=470)

# ---- held table ------------------------------------------------------------ #
ui.section("Baris ditahan dan alokasi yang disarankan")
ui.card_title("Baris ditahan", "Setiap baris ditahan dengan sel tujuan yang paling mungkin. Ini saran analis untuk dikonfirmasi data owner, bukan posting otomatis.")
h = HELD.copy()
if period != "Semua periode":
    h = h[h["fiscal_period"] == period]
if cc != "Semua cost center":
    h = h[(h["matched_cost_center"] == cc) | (h["cc_known"] == cc)]
if gl != "Semua GL":
    h = h[(h["gl_known"] == str(gl)) | (h["matched_gl"].astype("float") == float(gl))]
h = h.assign(doc=h["doc_number"].astype(str), match=h["matched_cost_center"].fillna(""),
             mgl=h["matched_gl"].astype(object).where(h["matched_gl"].notna(), "").astype(str).str.replace(".0", "", regex=False))
st.caption(f"{fint(len(h))} baris ditahan sesuai filter.")
ui.table(h, {"doc": ("Doc number", "text"), "fiscal_period": ("Periode", "text"), "held_reason": ("Alasan ditahan", "text", "medium"),
             "cost_center_raw": ("CC (raw)", "text"), "gl_raw": ("GL (raw)", "text"), "vendor_name": ("Vendor", "text", "medium"),
             "booked_mn": ("Tercatat (IDR jt)", "num", "%.2f"), "est_mn": ("Nilai wajar (IDR jt)", "num", "%.2f"),
             "match": ("Saran CC", "text"), "mgl": ("Saran GL", "text"), "match_type": ("Dasar pencocokan", "text", "medium"),
             "owner_role": ("Owner", "text", "medium")}, key="rc_held_tbl", rows=10, height=400)

# ---- validation ------------------------------------------------------------ #
ui.section("Validasi")
v1, v2 = st.columns([1.2, 1])
with v1:
    ui.card_title("Akurasi alokasi vs answer key", "Seberapa sering sel tujuan yang ditebak sama dengan cost center / GL asli sebelum dirusak.")
    ui.table(D["match_bt"], {"held_reason": ("Alasan ditahan", "text", "medium"), "rows": ("Baris", "int"), "correct": ("Tepat", "int"),
                             "accuracy": ("Akurasi", "pct")}, key="rc_bt_tbl", rows=6)
with v2:
    ui.note("<b>Sudah dikontrol:</b> uji identitas raw = duplikat + ditahan + bersih untuk setiap periode (selisih 0,0 jt). Angka kredit akuntansi dalam kurung "
            "dibaca sebagai negatif, bila tidak 6 baris akan hilang dan 3 sel menunjukkan selisih positif palsu.", "good")
    ui.note("<b>Asumsi DKK:</b> tabel FX tidak punya DKK sehingga 15 baris ditahan. Untuk menjelaskan selisih, nilainya dihitung indikatif memakai peg EUR/DKK 7,46 "
            "(toleransi 12%). Angka ini hanya untuk rekonsiliasi; tidak masuk total bersih sampai Treasury menetapkan kurs resmi.", "warn")
    ui.note("<b>Batas metode:</b> pencocokan memakai dimensi yang diketahui + nominal. Untuk cost center kosong, kecocokan nominal pada sel-sel kecil bisa "
            "kebetulan, sehingga konfirmasi owner tetap wajib.", "info")
