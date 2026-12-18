from pathlib import Path
import streamlit as st
from load import load_metrics, load_scores, load_weekly

SRC = Path(__file__).resolve().parent
st.set_page_config(page_title="Heat Ready Europe", layout="wide")
st.html(SRC / "style.css")
st.logo(str(SRC / "logo.svg"), size="large")
if "age_group" in st.session_state:
    st.session_state["age_group"] = st.session_state["age_group"]
page = st.navigation({
    "Research": [
        st.Page("portal/overview.py", title="Overview", icon=":material/home:"),
        st.Page("portal/method.py", title="Method and limits", icon=":material/menu_book:"),
        st.Page("portal/data.py", title="Data and quality", icon=":material/database:"),
    ],
    "Results": [
        st.Page("portal/ranking.py", title="Map and ranking", icon=":material/map:"),
        st.Page("portal/region.py", title="One region", icon=":material/location_on:"),
        st.Page("portal/countries.py", title="Compare countries", icon=":material/compare:"),
        st.Page("portal/results.py", title="Model results", icon=":material/analytics:"),
    ],
}, position="top")
try:
    load_scores()
    load_weekly()
    load_metrics()
except Exception as error:
    st.error("Can't load the results. Check Docker and .env, then run python run_pipeline.py.")
    st.write(str(error)[:200])
    st.stop()
page.run()
st.caption("Data: Eurostat (demo_r_mwk3_20, demo_r_pjangrp3), Eurostat GISCO and Open-Meteo. "
           "Licences are on the page Data and quality.")