"""Shared Streamlit UI helpers: palette, CSS, KPI cards, plotly styling, table helpers, cached data."""
from __future__ import annotations

import html
from typing import Iterable

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from gldq.loader import get_data

# --------------------------------------------------------------------------- #
# palette
# --------------------------------------------------------------------------- #
INK, MUTED, GRID = "#0f172a", "#64748b", "#e8ecf1"
BRAND, BLUE, AMBER, VIOLET, ROSE, SLATE = "#0f766e", "#2563eb", "#d97706", "#7c3aed", "#be123c", "#475569"
GOOD, BAD = "#15803d", "#b91c1c"
SEVERITY_COLOR = {"Critical": "#991b1b", "High": "#c2410c", "Medium": "#d97706", "Low": "#94a3b8"}
ACTION_COLOR = {"AUTO_FIX": "#0f766e", "RAISE_OWNER": "#c2410c", "REVIEW": "#2563eb"}
ACTION_LABEL = {"AUTO_FIX": "Auto-fix", "RAISE_OWNER": "Raise ke data owner", "REVIEW": "Review"}
STATUS_COLOR = {"Succeeded": "#15803d", "Succeeded with warnings": "#d97706", "Failed": "#b91c1c", "Skipped": "#cbd5e1"}
CATEGORICAL = [BRAND, BLUE, AMBER, VIOLET, ROSE, SLATE, "#0891b2", "#65a30d"]
FONT = "Inter, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html, body, [class*="css"], .stMarkdown, .stDataFrame { font-family: Inter, -apple-system, "Segoe UI", Roboto, sans-serif; }
.block-container { padding-top: 1.6rem; padding-bottom: 3rem; max-width: 1500px; }
[data-testid="stSidebar"] { background: linear-gradient(180deg, #0c1f2b 0%, #091822 100%); }
[data-testid="stSidebar"] * { color: #cbd5e1; }
[data-testid="stSidebarNav"] a { border-radius: 8px; }
[data-testid="stSidebarNav"] a[aria-current="page"] { background: #0f766e; }
[data-testid="stSidebarNav"] a[aria-current="page"] * { color: #fff !important; }
.gl-brand { display:flex; gap:10px; align-items:center; padding: 4px 2px 10px; }
.gl-brand__mark { width:34px; height:34px; border-radius:9px; background:#0f766e; display:grid; place-items:center; color:#fff; font-weight:700; }
.gl-brand__name { color:#fff !important; font-weight:650; font-size:14.5px; line-height:1.2; }
.gl-brand__sub { color:#7f93a3 !important; font-size:11.5px; }
.gl-foot { padding:12px; border-radius:10px; background:#12303f; font-size:12px; line-height:1.5; color:#9fb2c1; margin-top:10px; }
.gl-foot b { color:#fff !important; display:block; font-size:12.5px; }
.gl-head { display:flex; justify-content:space-between; gap:20px; align-items:flex-start; margin: 0 0 14px; }
.gl-head h1 { font-size:23px; font-weight:700; letter-spacing:-.3px; margin:0; padding:0; }
.gl-head p { color:#64748b; margin:5px 0 0; max-width:780px; line-height:1.5; font-size:14px; }
.gl-badge { background:#ccfbf1; color:#0b4f4a; padding:5px 10px; border-radius:99px; font-size:11.5px; font-weight:600; white-space:nowrap; }
.gl-hero { background: linear-gradient(120deg, #0c1f2b 0%, #0f4c4a 100%); color:#fff; border-radius:14px; padding:24px 26px; margin-bottom:16px;
  display:grid; grid-template-columns: 1.15fr 1fr 1fr; gap:26px; }
.gl-hero h2 { font-size:19px; font-weight:700; line-height:1.3; margin:0; padding:0; color:#fff; }
.gl-hero .tag { color:#99f6e4; font-size:11px; font-weight:650; letter-spacing:1.2px; text-transform:uppercase; margin-bottom:8px; }
.gl-hero p { color:#cde3e1; line-height:1.55; font-size:13px; margin:8px 0 0; }
.gl-hero h4 { margin:0 0 6px; font-size:11px; letter-spacing:1.1px; text-transform:uppercase; color:#5eead4; font-weight:650; padding:0; }
.gl-hero ul { margin:0; padding-left:16px; color:#e2f2f0; line-height:1.6; font-size:13px; }
.gl-chips { display:flex; flex-wrap:wrap; gap:6px; margin-top:12px; }
.gl-chips span { background:rgba(255,255,255,.1); padding:3px 9px; border-radius:99px; font-size:11.5px; color:#d9f3ef; }
.gl-kpis { display:grid; grid-template-columns: repeat(auto-fit, minmax(176px, 1fr)); gap:12px; margin: 0 0 14px; }
.gl-kpi { background:#fff; border:1px solid #e5e9ef; border-radius:12px; padding:14px 16px; border-top:3px solid #cbd5e1; }
.gl-kpi--good{border-top-color:#15803d} .gl-kpi--bad{border-top-color:#b91c1c} .gl-kpi--warn{border-top-color:#d97706}
.gl-kpi--brand{border-top-color:#0f766e} .gl-kpi--blue{border-top-color:#2563eb}
.gl-kpi__label { color:#64748b; font-size:12px; font-weight:500; }
.gl-kpi__value { font-size:25px; font-weight:700; letter-spacing:-.5px; margin-top:4px; color:#0f172a; }
.gl-kpi__sub { color:#64748b; font-size:12px; margin-top:2px; min-height:16px; }
.gl-note { border-radius:10px; padding:11px 14px; font-size:12.5px; line-height:1.55; margin: 0 0 12px; border:1px solid; }
.gl-note--info{background:#f0f9ff;border-color:#bae6fd;color:#0c4a6e} .gl-note--warn{background:#fffbeb;border-color:#fde68a;color:#78350f}
.gl-note--bad{background:#fef2f2;border-color:#fecaca;color:#7f1d1d} .gl-note--good{background:#f0fdf4;border-color:#bbf7d0;color:#14532d}
.gl-title { font-size:12px; letter-spacing:1.1px; text-transform:uppercase; color:#64748b; font-weight:650; margin:22px 0 8px; }
.gl-ctitle { font-size:14px; font-weight:650; margin:0; color:#0f172a; }
.gl-csub { color:#64748b; font-size:12px; margin:2px 0 6px; line-height:1.45; }
.gl-steps { display:grid; grid-template-columns: repeat(auto-fill, minmax(176px, 1fr)); gap:10px; margin: 6px 0 10px; }
.gl-step { background:#fff; border:1px solid #e5e9ef; border-radius:10px; padding:10px 12px; }
.gl-step--on { border-color:#0f766e; box-shadow:0 0 0 2px #ccfbf1; background:#f6fffd; }
.gl-step__n { font-size:10.5px; font-weight:700; color:#0f766e; letter-spacing:.6px; }
.gl-step__t { font-weight:600; font-size:13px; margin:3px 0 6px; line-height:1.3; min-height:34px; color:#0f172a; }
.gl-step__c { font-size:11.5px; color:#64748b; } .gl-step__c b { color:#0f172a; font-size:13px; }
.gl-kv { display:grid; grid-template-columns: 150px 1fr; gap:6px 12px; font-size:12.5px; line-height:1.5; margin-bottom:8px; }
.gl-kv dt { color:#64748b; font-weight:600; } .gl-kv dd { margin:0; }
.gl-code { background:#0f172a; color:#e2e8f0; padding:2px 8px; border-radius:6px; font-family: ui-monospace, Menlo, Consolas, monospace; font-size:12px; }
.gl-sb { display:grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap:10px; }
.gl-sbc { border:1px solid #e5e9ef; border-radius:10px; padding:11px 13px; background:#fff; border-left:4px solid #cbd5e1; }
.gl-sbc--ok{border-left-color:#15803d} .gl-sbc--warn{border-left-color:#d97706} .gl-sbc--bad{border-left-color:#b91c1c}
.gl-sbc__n { font-weight:650; font-size:12.5px; color:#0f172a; } .gl-sbc__p { color:#64748b; font-size:11px; }
.gl-sbc__s { font-size:13px; font-weight:650; margin-top:7px; } .gl-sbc__m { color:#64748b; font-size:11.5px; margin-top:3px; line-height:1.45; }
.gl-footer { color:#64748b; font-size:11.5px; margin-top:30px; text-align:center; }
@media (max-width: 1000px) { .gl-hero { grid-template-columns: 1fr; } }
</style>
"""


def setup(title: str):
    """Common per-page setup. page_config is set once in app.py; here only CSS."""
    st.markdown(CSS, unsafe_allow_html=True)


@st.cache_resource(show_spinner="Membangun pipeline data...")
def data() -> dict:
    return get_data()


# --------------------------------------------------------------------------- #
# formatting
# --------------------------------------------------------------------------- #
def fint(x) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{int(round(x)):,}"


def fmn(x, d=1) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:,.{d}f}"


def fpct(x, d=1) -> str:
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x * 100:.{d}f}%"


# --------------------------------------------------------------------------- #
# layout blocks (all HTML is built on ONE line: indented lines would be rendered as code by markdown)
# --------------------------------------------------------------------------- #
def e(x) -> str:
    return html.escape(str(x))


def header(title: str, subtitle: str, badge: str | None = None):
    b = f'<span class="gl-badge">{e(badge)}</span>' if badge else ""
    st.markdown(f'<div class="gl-head"><div><h1>{e(title)}</h1><p>{e(subtitle)}</p></div>{b}</div>', unsafe_allow_html=True)


def kpis(*cards):
    """cards: (label, value, sub, tone[, help])"""
    parts = []
    for c in cards:
        label, value, sub, tone = c[:4]
        tip = f' title="{e(c[4])}"' if len(c) > 4 and c[4] else ""
        parts.append(f'<div class="gl-kpi gl-kpi--{tone}"{tip}><div class="gl-kpi__label">{e(label)}</div>'
                     f'<div class="gl-kpi__value">{e(value)}</div><div class="gl-kpi__sub">{e(sub) if sub else "&nbsp;"}</div></div>')
    st.markdown(f'<div class="gl-kpis">{"".join(parts)}</div>', unsafe_allow_html=True)


def note(text_html: str, tone: str = "info"):
    """text_html may contain <b>/<code>; callers pass trusted strings only."""
    st.markdown(f'<div class="gl-note gl-note--{tone}">{text_html}</div>', unsafe_allow_html=True)


def section(text: str):
    st.markdown(f'<div class="gl-title">{e(text)}</div>', unsafe_allow_html=True)


def card_title(title: str, subtitle: str | None = None):
    sub = f'<div class="gl-csub">{e(subtitle)}</div>' if subtitle else ""
    st.markdown(f'<div class="gl-ctitle">{e(title)}</div>{sub}', unsafe_allow_html=True)


def footer():
    from gldq.config import AUTHOR
    st.markdown(f'<div class="gl-footer">{e(AUTHOR)} · Data Analyst · GL Data Quality &amp; Close Monitor</div>', unsafe_allow_html=True)


# --------------------------------------------------------------------------- #
# plotly
# --------------------------------------------------------------------------- #
def style_fig(fig: go.Figure, height: int = 340, legend: bool = True, margin=None) -> go.Figure:
    fig.update_layout(
        height=height, template="plotly_white", font=dict(family=FONT, size=12, color=INK),
        margin=margin or dict(l=48, r=16, t=28, b=40), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        showlegend=legend, legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font=dict(size=11)),
        hoverlabel=dict(font_family=FONT, font_size=12, bgcolor="white", bordercolor=GRID), colorway=CATEGORICAL, title=None)
    fig.update_xaxes(gridcolor=GRID, zeroline=False, linecolor=GRID, ticks="outside", tickcolor=GRID)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, linecolor=GRID)
    return fig


def empty_fig(msg="Tidak ada data untuk filter ini", height=300) -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(text=msg, showarrow=False, font=dict(size=14, color=MUTED))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return style_fig(fig, height=height, legend=False)


def plot(fig: go.Figure, key: str):
    st.plotly_chart(fig, width="stretch", key=f"chart_{key}", config={"displaylogo": False, "responsive": True,
                    "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"]})


# --------------------------------------------------------------------------- #
# tables
# --------------------------------------------------------------------------- #
def _clean_for_display(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    for c in d.columns:
        if isinstance(d[c].dtype, pd.CategoricalDtype):
            d[c] = d[c].astype(object)
        elif pd.api.types.is_datetime64_any_dtype(d[c]):
            d[c] = d[c].dt.strftime("%Y-%m-%d %H:%M").str.replace(" 00:00", "", regex=False)
    return d


def table(df: pd.DataFrame, columns: dict, key: str, height: int | None = None, styler_fn=None, rows: int = 12):
    """columns: {col_id: (label, kind[, fmt])}; kind in {'text','num','pct','int'}; fmt = printf string.
    Column order follows `columns`. Height defaults to ~ `rows` rows."""
    ids = list(columns)
    d = _clean_for_display(df[ids])
    cfg = {}
    for cid, spec in columns.items():
        label, kind = spec[0], spec[1]
        fmt = spec[2] if len(spec) > 2 else None
        if kind == "num":
            cfg[cid] = st.column_config.NumberColumn(label, format=fmt or "localized")
        elif kind == "int":
            cfg[cid] = st.column_config.NumberColumn(label, format="%d")
        elif kind == "pct":
            cfg[cid] = st.column_config.NumberColumn(label, format=fmt or "percent")
        else:
            cfg[cid] = st.column_config.TextColumn(label, width=fmt)
    h = height or min(38 + 35 * min(len(d), rows), 38 + 35 * rows)
    obj = styler_fn(d) if styler_fn else d
    st.dataframe(obj, column_config=cfg, hide_index=True, width="stretch", height=h, key=key)


def sev_style(d: pd.DataFrame, col: str = "severity"):
    def f(v):
        c = SEVERITY_COLOR.get(v)
        return f"background-color:{c};color:white;font-weight:600;text-align:center" if c else ""
    return d.style.map(f, subset=[col])


def colour_map(d: pd.DataFrame, col: str, mapping: dict, bold=True):
    def f(v):
        c = mapping.get(v)
        return f"color:{c};font-weight:{'700' if bold else '400'}" if c else ""
    return d.style.map(f, subset=[col])


def csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8")
