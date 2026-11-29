"""GL Data Quality & Close Monitor - Streamlit entry point.

Run locally :  streamlit run app.py
Deploy      :  Streamlit Community Cloud (main file = app.py) or Render (see render.yaml)
"""
import streamlit as st

st.set_page_config(page_title="GL Data Quality & Close Monitor", page_icon=":material/fact_check:", layout="wide",
                   initial_sidebar_state="expanded")

import ui  # noqa: E402
from gldq.config import AUTHOR, AUTHOR_ROLE  # noqa: E402

ui.setup("GL Quality Monitor")
ui.data()  # build + cache all datasets once per server process

pages = [
    st.Page("pages/1_cleaning_pipeline.py", title="Cleaning Pipeline", icon=":material/cleaning_services:", default=True),
    st.Page("pages/2_dq_scorecard.py", title="DQ Scorecard", icon=":material/rule:", url_path="dq-scorecard"),
    st.Page("pages/3_reconciliation.py", title="Reconciliation", icon=":material/balance:", url_path="reconciliation"),
    st.Page("pages/4_close_tracker.py", title="Close Tracker", icon=":material/event_available:", url_path="close-tracker"),
    st.Page("pages/5_automation_health.py", title="Automation Health", icon=":material/monitor_heart:", url_path="automation-health"),
]

with st.sidebar:
    st.markdown('<div class="gl-brand"><div class="gl-brand__mark">GL</div><div><div class="gl-brand__name">GL Quality &amp; Close Monitor</div>'
                '<div class="gl-brand__sub">Pharma Finance Analytics</div></div></div>', unsafe_allow_html=True)

nav = st.navigation(pages)

with st.sidebar:
    st.markdown(f'<div class="gl-foot"><b>{AUTHOR}</b>{AUTHOR_ROLE}<div style="margin-top:8px;font-size:11px;color:#7f93a3">'
                'Data: Jan-Okt 2026 (GL), Jan 2025-Okt 2026 (close), log automation 31 Ags-27 Nov 2026.</div></div>', unsafe_allow_html=True)

nav.run()
ui.footer()
