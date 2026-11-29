"""Page 1 - Cleaning Pipeline."""
import re

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import ui
from gldq.config import AUTHOR
from ui import AMBER, BAD, BLUE, BRAND, GRID, SLATE, e, fint, fpct

D = ui.data()
DF, STEPS, KPI = D["df"], D["steps"], D["kpi"]


# --------------------------------------------------------------------------- #
def cc_format_class(raw: str) -> str:
    if raw == "":
        return "Kosong"
    if re.fullmatch(r"CC\d{4}", raw):
        return "CCnnnn (standar)"
    if raw != raw.strip():
        return "Spasi di awal/akhir"
    if re.fullmatch(r"cc\d{4}", raw):
        return "Huruf kecil (cc1003)"
    if re.fullmatch(r"CC-\d{4}", raw):
        return "Pakai strip (CC-1003)"
    if re.fullmatch(r"\d{4}", raw):
        return "Angka saja (1003)"
    return "Lainnya"


@st.cache_data
def format_counts():
    return dict(
        date=DF["posting_date_format"].value_counts().sort_values(),
        ccy=DF["currency_raw"].map(lambda v: f"'{v}'").value_counts().sort_values(),
        cc=DF["cost_center_raw"].map(cc_format_class).value_counts().sort_values())


def bar_counts(vc: pd.Series, std_label=None):
    colors = [BRAND if (std_label and k == std_label) else SLATE for k in vc.index]
    fig = go.Figure(go.Bar(x=vc.values, y=vc.index, orientation="h", marker_color=colors, text=[fint(v) for v in vc.values],
                           textposition="outside", cliponaxis=False, hovertemplate="%{y}: %{x:,} baris<extra></extra>"))
    fig.update_xaxes(title="Jumlah baris", range=[0, vc.max() * 1.25])
    return ui.style_fig(fig, height=250, legend=False, margin=dict(l=8, r=30, t=8, b=36))


def rows_waterfall():
    n, dup, held, clean = len(DF), KPI["duplicates"], KPI["held"], KPI["in_clean"]
    fig = go.Figure(go.Waterfall(
        orientation="v", measure=["absolute", "relative", "relative", "total"],
        x=["Baris mentah", "Duplikat dikecualikan", "Ditahan untuk data owner", "Baris bersih"],
        y=[n, -dup, -held, 0], text=[fint(n), f"-{dup}", f"-{held}", fint(clean)], textposition="outside",
        connector=dict(line=dict(color=GRID)), increasing=dict(marker_color=BRAND), decreasing=dict(marker_color=BAD),
        totals=dict(marker_color=BRAND), hovertemplate="%{x}: %{y:,}<extra></extra>"))
    fig.update_yaxes(range=[4000, n * 1.04], title="Jumlah baris")
    return ui.style_fig(fig, height=300, legend=False, margin=dict(l=56, r=16, t=16, b=40))


def clean_composition():
    c = DF[DF["in_clean"]]["row_status"].value_counts()
    spec = [("Bersih", "Tanpa perubahan", BRAND), ("Bersih - auto-fixed", "Diperbaiki otomatis", BLUE),
            ("Bersih - flag review", "Masuk, tetapi di-flag review", AMBER)]
    fig = go.Figure()
    for k, label, color in spec:
        v = int(c.get(k, 0))
        fig.add_bar(x=[v], y=["Baris bersih"], orientation="h", name=label, marker_color=color, text=fint(v),
                    textposition="inside", insidetextanchor="middle", hovertemplate=f"{label}: %{{x:,}} baris<extra></extra>")
    fig.update_layout(barmode="stack")
    fig.update_yaxes(visible=False)
    fig.update_xaxes(title="Jumlah baris")
    return ui.style_fig(fig, height=190, margin=dict(l=8, r=16, t=40, b=36))


# --------------------------------------------------------------------------- #
# hero + header
# --------------------------------------------------------------------------- #
chips = "".join(f"<span>{s}</span>" for s in ("Data-quality checks", "Validasi multi-sumber", "Otomasi pelaporan", "Troubleshooting"))
st.markdown(
    '<div class="gl-hero"><div><div class="tag">Finance Data Quality · Pharma</div>'
    '<h2>Pipeline pembersihan data GL, kontrol kualitas, dan monitor monthly close, plus kesehatan automation.</h2>'
    f'<p>Dibangun oleh {e(AUTHOR)} sebagai analis keuangan. Mengubah ekspor GL mentah yang kotor menjadi data siap laporan, '
    f'dengan jejak audit untuk setiap perubahan.</p><div class="gl-chips">{chips}</div></div>'
    '<div><h4>Masalah bisnis</h4><ul><li>Waktu analis habis menyiapkan data sebelum sempat menganalisis.</li>'
    '<li>Masalah di sumber data baru ketahuan setelah laporan terbit.</li></ul></div>'
    '<div><h4>Yang dilakukan dashboard ini</h4><ul>'
    f'<li>{fint(len(DF))} baris GL mentah &rarr; {fint(KPI["in_clean"])} baris bersih, setiap langkah terlog.</li>'
    f'<li>{fint(KPI["flagged_rows"])} baris bermasalah ditandai dengan 14 rule, severity &amp; tindakan.</li>'
    '<li>Hasil bersih direkonsiliasi ke control total; log automation dipantau.</li></ul></div></div>', unsafe_allow_html=True)

ui.header("Cleaning Pipeline", "Transformasi pandas yang meniru langkah Power Query: parse tanggal campur-campur, bersihkan angka teks, "
          "standarisasi cost center & GL, konversi FX, dan dedup. Pilih sebuah langkah untuk melihat sebelum → sesudah.",
          badge=f"{len(STEPS)} langkah terlog")

ui.kpis(("Baris mentah", fint(len(DF)), "raw_gl_export.csv", "neutral"),
        ("Baris bersih", fint(KPI["in_clean"]), f"{fpct(KPI['in_clean'] / len(DF))} dari total", "good"),
        ("Diperbaiki otomatis", fint(KPI["auto_fixable"]), "format CC / GL / mata uang / tanggal", "brand"),
        ("Duplikat dikecualikan", fint(KPI["duplicates"]), "doc_number ganda", "warn"),
        ("Ditahan untuk data owner", fint(KPI["held"]), "belum masuk total bersih", "bad"))

# --------------------------------------------------------------------------- #
# stepper
# --------------------------------------------------------------------------- #
ui.card_title("Alur pembersihan", f"{len(STEPS)} langkah berurutan. Angka = jumlah baris yang disentuh langkah tersebut.")
labels = {f"{int(s.step):02d} · {s.title}": s.key for s in STEPS.itertuples()}
keys = list(STEPS["key"])
default_label = next(l for l, k in labels.items() if k == "date")
choice = st.pills("Langkah", list(labels), default=default_label, selection_mode="single", label_visibility="collapsed", key="pl_step")
selected = labels.get(choice, "date")

cards = []
for s in STEPS.itertuples():
    touched = "-" if s.key == "load" else fint(s.rows_touched)
    unit = "" if s.key == "load" else " baris"
    on = " gl-step--on" if s.key == selected else ""
    cards.append(f'<div class="gl-step{on}"><div class="gl-step__n">STEP {int(s.step):02d}</div><div class="gl-step__t">{e(s.title)}</div>'
                 f'<div class="gl-step__c"><b>{touched}</b>{unit} terdampak</div></div>')
st.markdown(f'<div class="gl-steps">{"".join(cards)}</div>', unsafe_allow_html=True)

s = STEPS[STEPS["key"] == selected].iloc[0]
with st.container(border=True):
    st.markdown(
        f'<dl class="gl-kv"><dt>Setara Power Query</dt><dd>{e(s["power_query"])}</dd>'
        f'<dt>Implementasi pandas</dt><dd><span class="gl-code">{e(s["pandas"])}</span></dd>'
        f'<dt>Baris masuk → keluar</dt><dd>{fint(s["rows_in"])} → {fint(s["rows_out"])} · {fint(s["rows_touched"])} baris terdampak</dd>'
        f'<dt>Catatan</dt><dd>{e(s["note"])}</dd></dl>', unsafe_allow_html=True)
    sample = D["samples"].get(selected)
    if sample is not None and len(sample):
        sdf = sample.copy()
        for c in sdf.columns:
            if pd.api.types.is_float_dtype(sdf[c]):
                sdf[c] = sdf[c].map(lambda v: "" if pd.isna(v) else f"{v:,.2f}")
        ui.section("Contoh sebelum → sesudah")
        st.dataframe(sdf.astype(str), hide_index=True, width="stretch", height=38 + 35 * min(len(sdf), 8))

# --------------------------------------------------------------------------- #
ui.section("Dampak pada data")
c1, c2 = st.columns([1.2, 1])
with c1:
    ui.card_title("Dari baris mentah ke baris bersih", "Duplikat dikecualikan; baris dengan masalah master data / mata uang / outlier ditahan (tidak ditebak).")
    ui.plot(rows_waterfall(), "pl_wf")
with c2:
    ui.card_title("Komposisi baris bersih", "Sebagian besar baris lolos tanpa perubahan; sisanya diperbaiki atau tetap masuk dengan flag review.")
    ui.plot(clean_composition(), "pl_comp")

ui.section("Anatomi data mentah yang dibersihkan")
fc = format_counts()
a, b, c = st.columns(3)
with a:
    ui.card_title("Notasi tanggal posting", "5 notasi dalam satu kolom.")
    ui.plot(bar_counts(fc["date"], "yyyy-mm-dd"), "pl_fd")
with b:
    ui.card_title("Kode mata uang (raw)", "Termasuk DKK yang tidak punya kurs.")
    ui.plot(bar_counts(fc["ccy"], "'IDR'"), "pl_fc")
with c:
    ui.card_title("Format cost center (raw)", "Variasi penulisan + baris kosong.")
    ui.plot(bar_counts(fc["cc"], "CCnnnn (standar)"), "pl_fcc")

ui.note("<b>Prinsip:</b> pipeline hanya memperbaiki yang pasti (format, tanggal dari fiscal period). Master data kosong/tidak valid, akun tidak ter-map, "
        "mata uang tanpa kurs, dan outlier ditahan dan diteruskan ke data owner, bukan ditebak. Nominal kredit akuntansi seperti "
        "<code>(4,184,900)</code> dibaca sebagai negatif (credit note).")

ui.section("Unduh hasil")
d1, d2, d3, d4 = st.columns(4)
d1.download_button("Data bersih (CSV)", ui.csv_bytes(DF[DF["in_clean"]]), "gl_clean.csv", "text/csv", type="primary", width="stretch")
d2.download_button("Baris ditahan + saran alokasi (CSV)", ui.csv_bytes(D["held"]), "gl_held_for_owner.csv", "text/csv", width="stretch")
d3.download_button("Seluruh temuan DQ (CSV)", ui.csv_bytes(D["findings"]), "dq_findings.csv", "text/csv", width="stretch")
d4.download_button("Seluruh baris + flag (CSV)", ui.csv_bytes(DF), "gl_all_rows_with_flags.csv", "text/csv", width="stretch")
st.caption("Kolom *_raw tetap disertakan agar setiap perubahan bisa diaudit.")
