import pandas as pd
import streamlit as st
from load import AGE_LABELS, card, load_documents, load_scores, load_weekly, show_numbers

quality = load_documents("data_quality")
weekly = load_weekly()
problems = (quality["saved_rows"] != quality["expected_rows"]).sum()
problems += quality["duplicate_rows"].sum() + quality["empty_values"].sum()
whole = st.column_config.NumberColumn(format="localized")
number = st.column_config.NumberColumn(format="%.1f")
left, right = st.columns([5, 1], vertical_alignment="center")
left.title("Data and quality")
if right.button("Reload the data", width="stretch"):
    st.cache_data.clear()
    st.rerun()
show_numbers({
    "Raw death records": "302,760",
    "Days of weather": "107,310",
    "Clean weekly records": f"{len(weekly):,}",
    "Problems found in the clean data": int(problems),
})
if problems > 0:
    st.error("There is a problem in the clean data. Run python src/clean.py again.")
sources_tab, quality_tab, data_tab, runs_tab = st.tabs([
    "Sources", "Quality check", "Look at the data", "Last runs",
])
with sources_tab:
    with card("The four datasets"):
        st.dataframe(pd.DataFrame([
            ["Weekly deaths", "Eurostat", "demo_r_mwk3_20", "9 Dec 2026", 302760,
             "Eurostat reuse policy"],
            ["Population", "Eurostat", "demo_r_pjangrp3", "9 Dec 2026", 17820,
             "Eurostat reuse policy"],
            ["Region maps", "Eurostat GISCO", "NUTS 2021", "9 Dec 2026", 80, "© EuroGeographics"],
            ["Daily weather", "Open-Meteo", "Historical weather", "13 Dec 2026", 107310,
             "CC BY 4.0"],
        ], columns=["Dataset", "Source", "Name", "Downloaded", "Records", "Licence"]),
            hide_index=True, column_config={"Records": whole})
    left, right = st.columns(2, gap="medium")
    with left:
        with card("PostgreSQL: deaths and population"):
            st.markdown(
                "- Every row has the same columns, so a table fits best.\n"
                "- The database checks every row and refuses doubles."
            )
    with right:
        with card("MongoDB (NoSQL): weather and maps"):
            st.markdown(
                "- The data comes as JSON, with lists inside.\n"
                "- Each answer is saved as one document, without changes."
            )
with quality_tab:
    with card("Is the clean data complete?"):
        quality.columns = ["Table", "Expected rows", "Saved rows", "Duplicate rows", "Empty values"]
        st.dataframe(quality, hide_index=True, column_config={
            "Expected rows": whole, "Saved rows": whole,
        })
with data_tab:
    with card("Look at the clean data"):
        names = load_scores().drop_duplicates("nuts_code").set_index("region")["nuts_code"]
        left, right = st.columns(2)
        code = names[left.selectbox("Region", sorted(names.index))]
        age = right.selectbox("Age group", list(AGE_LABELS), format_func=AGE_LABELS.get,
                              key="data_age")
        rows = weekly[(weekly["nuts_code"] == code) & (weekly["age_group"] == age)]
        rows = rows[["iso_year", "iso_week", "deaths", "population", "rate_per_100k", "temp_max",
                     "hot_day_count", "hot", "provisional"]].sort_values(["iso_year", "iso_week"])
        rows.columns = ["Year", "Week", "Deaths", "Population", "Deaths per 100,000",
                        "Highest temperature (°C)", "Hot days", "Hot week", "Provisional"]
        st.dataframe(rows, hide_index=True, height=420, column_config={
            "Deaths per 100,000": number, "Highest temperature (°C)": number, "Population": whole,
        })
        st.download_button("Download these rows", rows.to_csv(index=False), f"{code}_{age}.csv")
with runs_tab:
    log = load_documents("pipeline_log").sort_values("started_at", ascending=False)
    log = log.drop(columns="_id").head(10)
    log.columns = ["Part", "Started", "Finished", "Rows", "Status", "Error"]
    with card("Last 10 runs of the pipeline"):
        st.dataframe(log, hide_index=True, column_config={"Rows": whole})