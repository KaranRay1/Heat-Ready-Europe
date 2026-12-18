import plotly.express as px
import streamlit as st
from load import (AGE_LABELS, AVERAGE, COLOURS, card, choose_age, load_documents, load_scores,
                  load_weekly, ranking_stability, show_chart, show_numbers)

st.title("One region")
left, middle, right = st.columns([1, 2, 1])
age_group = choose_age(left)
scores = load_scores()
scores = scores[scores["age_group"] == age_group]
weekly = load_weekly()
name = middle.selectbox("Region", sorted(scores["region"]))
year = right.selectbox("Year", sorted(weekly["iso_year"].unique(), reverse=True), index=1)
score = scores[scores["region"] == name].iloc[0]
rows = weekly[(weekly["nuts_code"] == score["nuts_code"]) & (weekly["age_group"] == age_group)]
rows = rows.sort_values(["iso_year", "iso_week"])
one_year = rows[rows["iso_year"] == year]
hot = one_year[one_year["hot"]]
show_numbers({
    f"Heat score, {AGE_LABELS[age_group]}": f"{score['pct_effect']:+.1f}%",
    f"Rank (stability {ranking_stability(age_group)})": f"{score['rank']} of {len(scores)}",
    "Extra deaths per hot week": f"{score['extra_deaths_per_hot_week']:+.1f}",
    f"Hot weeks in {year}": len(hot),
})
briefings = load_documents("ai_briefings")
if not briefings.empty:
    for briefing in briefings[briefings["_id"] == score["_id"]].to_dict("records"):
        st.info(f"{briefing['text']} *(Written by {briefing['source']}, numbers checked.)*")

def make_lines(columns, colours, y_title):
    fig = px.line(one_year, x="iso_week", y=columns, markers=True, color_discrete_map=colours,
                  labels={"iso_week": "Week", "value": y_title, "variable": ""})
    for week in hot["iso_week"]:
        fig.add_vrect(x0=week - 0.5, x1=week + 0.5, fillcolor="#fbb315", opacity=0.2,
                      line_width=0)
    fig.update_layout(hovermode="x unified", showlegend=len(columns) > 1)
    fig.update_xaxes(dtick=1)
    fig.update_traces(hovertemplate="%{y:.1f}")
    return fig

lines = ["Real deaths", AVERAGE]
if one_year["Model"].notna().all():
    lines.append("Model")
place = f"{score['region_name']}, {year}"
if year in [2020, 2021, 2022]:
    place += " (COVID-19 year)"
number = st.column_config.NumberColumn(format="%.1f")
deaths_tab, heat_tab, years_tab, weeks_tab = st.tabs([
    "Deaths", "Temperature", "Year by year", "Week by week",
])
with deaths_tab:
    show_chart(f"Weekly deaths per 100,000 people, {place} (yellow: hot weeks)",
               make_lines(lines, COLOURS, "Deaths per 100,000"))
with heat_tab:
    show_chart(f"Highest temperature of each week, {place} (yellow: hot weeks)",
               make_lines(["Highest temperature"], {"Highest temperature": "#ec4647"}, "°C"))
with years_tab:
    years = rows.groupby("iso_year", as_index=False).agg(
        hot_weeks=("hot", "sum"), temp_max=("temp_max", "max"), deaths=("deaths", "sum"),
        real=("Real deaths", "mean"), average=(AVERAGE, "mean"),
        provisional=("provisional", "max"))
    years["change"] = (years["real"] / years["average"] - 1) * 100
    years = years[["iso_year", "hot_weeks", "temp_max", "deaths", "change", "provisional"]]
    years.columns = ["Year", "Hot weeks", "Highest temperature (°C)", "Deaths, weeks 22-39",
                     "Against average (%)", "Provisional"]
    with card(f"Year by year, {score['region_name']}"):
        st.dataframe(years, hide_index=True, column_config={
            "Highest temperature (°C)": number, "Against average (%)": number,
            "Deaths, weeks 22-39": st.column_config.NumberColumn(format="localized"),
        })
with weeks_tab:
    weeks = one_year[["iso_week", "deaths", *lines, "Highest temperature", "hot_day_count", "hot"]]
    weeks = weeks.rename(columns={"iso_week": "Week", "deaths": "Number of deaths",
                                  "Real deaths": "Deaths per 100,000", "hot": "Hot week",
                                  "hot_day_count": "Hot days"})
    with card(f"Week by week, {place}"):
        st.dataframe(weeks, hide_index=True, height=500, column_config={
            name: number for name in ["Deaths per 100,000", *lines, "Highest temperature"]
        })