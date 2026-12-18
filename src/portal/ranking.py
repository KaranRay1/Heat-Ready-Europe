import streamlit as st
from load import (AGE_LABELS, card, choose_age, load_scores, make_map, ranking_stability,
                  show_chart, show_numbers)

st.title("Map and ranking")
left, right = st.columns([1, 3])
age_group = choose_age(left)
scores = load_scores()
scores = scores[scores["age_group"] == age_group]
countries = sorted(scores["country"].unique())
chosen = scores[scores["country"].isin(right.multiselect("Countries", countries, countries))]
if chosen.empty:
    st.info("Choose at least one country.")
    st.stop()
first = chosen.iloc[0]
last = chosen.iloc[-1]
show_numbers({
    f"Highest: {first['region_name']}": f"{first['pct_effect']:+.1f}%",
    "Median score": f"{chosen['pct_effect'].median():+.1f}%",
    f"Lowest: {last['region_name']}": f"{last['pct_effect']:+.1f}%",
    "Ranking stability (1 is perfect)": ranking_stability(age_group),
})
map_tab, table_tab = st.tabs(["Map", "Ranking table"])
with map_tab:
    fig = make_map(chosen, "pct_effect", "Heat score (%)", color_continuous_scale="OrRd",
                   range_color=[0, scores["pct_effect"].max()])
    show_chart(f"Heat score by region, {AGE_LABELS[age_group]}", fig, 560)
with table_tab:
    table = chosen[["rank", "region", "country", "pct_effect", "extra_deaths_per_hot_week",
                    "hot_weeks"]]
    table.columns = ["Rank", "Region", "Country", "Heat score (%)", "Extra deaths per hot week",
                     "Hot weeks studied"]
    number = st.column_config.NumberColumn(format="%.1f")
    with card(f"Ranking, {AGE_LABELS[age_group]}"):
        st.dataframe(table, hide_index=True, height=500, column_config={
            "Heat score (%)": number, "Extra deaths per hot week": number,
        })
        st.download_button("Download this table", table.to_csv(index=False), "heat_scores.csv")