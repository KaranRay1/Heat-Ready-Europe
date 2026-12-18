import pandas as pd
import plotly.express as px
import streamlit as st
from load import BLUE, COLOURS, load_documents, load_scores, load_weekly, show_chart, show_numbers

LIGHT_BLUE = COLOURS["Model without weather"]
ORANGE = COLOURS["Real deaths"]

def example_chart():
    example = pd.DataFrame({"weather": ["Typical weather", "Real hot weather"],
                            "deaths": [100, 120]})
    fig = px.bar(example, x="weather", y="deaths", color="weather", text_auto=True,
                 color_discrete_sequence=[LIGHT_BLUE, BLUE],
                 labels={"weather": "", "deaths": "Deaths the model expects"})
    fig.update_traces(width=0.45, textposition="outside", textfont_size=20)
    fig.update_layout(showlegend=False)
    show_chart("Simple example: (120 - 100) / 100 = heat score of +20%", fig)

def hot_weeks_chart(weeks, limit, place):
    weeks = weeks[~weeks["iso_year"].isin([2020, 2021, 2022])].copy()
    weeks["kind"] = weeks["hot"].map({True: "Hot week", False: "Other week"})
    weeks["year"] = weeks["iso_year"].astype(str)
    fig = px.strip(weeks, x="year", y="temp_max", color="kind", stripmode="overlay",
                   hover_data=["iso_week"],
                   color_discrete_map={"Hot week": ORANGE, "Other week": "#9c9c9c"},
                   labels={"year": "", "temp_max": "Highest temperature (°C)", "kind": "",
                           "iso_week": "Week"})
    fig.update_traces(marker_size=10)
    fig.update_xaxes(type="category", categoryorder="category ascending")
    fig.add_hline(y=limit, line_color="#d9381e", line_width=2,
                  annotation_text=f"limit {limit:.1f} °C", annotation_position="top left")
    show_chart(f"1. Find the hot weeks of {place} (one dot is one summer week)", fig)

def ask_twice_chart(hot, place):
    answers = hot.rename(columns={"typical_rate": "With typical weather",
                                  "real_rate": "With the real weather"})
    fig = px.bar(answers, x="week", y=["With typical weather", "With the real weather"],
                 barmode="group", color_discrete_sequence=[LIGHT_BLUE, BLUE],
                 labels={"week": "", "value": "Deaths per 100,000", "variable": ""})
    fig.update_traces(hovertemplate="%{y:.1f}")
    fig.update_layout(hovermode="x unified")
    show_chart(f"2. Ask the model twice about every hot week, {place}, 80+", fig)

def average_chart(hot, score, place):
    fig = px.bar(hot, x="week", y="pct_effect", text_auto="+.0f",
                 labels={"week": "", "pct_effect": "Difference (%)"})
    fig.update_traces(marker_color=BLUE, textposition="outside")
    fig.add_hline(y=score["pct_effect"], line_color="#d9381e", line_width=2)
    show_chart(f"3. The average of all hot weeks (red line) is the heat score of {place}: "
               f"{score['pct_effect']:+.1f}%", fig)

def show_score_steps():
    scores = load_scores()
    scores = scores[scores["age_group"] == "Y_GE80"].sort_values("region")
    left, right = st.columns([2, 5])
    name = left.selectbox("Region", scores["region"], index=list(scores["rank"]).index(1))
    step = right.radio("Graph", [
        "Simple example", "1. Find the hot weeks", "2. Ask the model twice", "3. Take the average",
    ], horizontal=True)
    score = scores[scores["region"] == name].iloc[0]
    place = score["region_name"]
    weeks = load_weekly()
    weeks = weeks[(weeks["nuts_code"] == score["nuts_code"]) & (weeks["age_group"] == "Y_GE80")]
    limit = weeks[weeks["iso_year"] <= 2019]["temp_max"].quantile(0.9)
    hot = load_documents("hot_weeks")
    hot = hot[(hot["nuts_code"] == score["nuts_code"]) & (hot["age_group"] == "Y_GE80")]
    hot = hot.sort_values(["iso_year", "iso_week"])
    hot["week"] = hot["iso_year"].astype(str) + " week " + hot["iso_week"].astype(str)
    show_numbers({
        "Limit for a hot week": f"{limit:.1f} °C",
        "Hot weeks studied": len(hot),
        "Heat score, 80+": f"{score['pct_effect']:+.1f}%",
        "Rank": f"{score['rank']} of {len(scores)}",
    })
    if step == "Simple example":
        example_chart()
    elif step == "1. Find the hot weeks":
        hot_weeks_chart(weeks, limit, place)
    elif step == "2. Ask the model twice":
        ask_twice_chart(hot, place)
    else:
        average_chart(hot, score, place)