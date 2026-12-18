import pandas as pd
import plotly.express as px
import streamlit as st
from load import (BLUE, COLOURS, average_error, card, load_documents, load_metrics, load_scores,
                  load_weekly, show_chart, show_numbers)

LIGHT_BLUE = COLOURS["Model without weather"]
ORANGE = COLOURS["Real deaths"]

settings = load_scores()["model_settings"].iloc[0]
metrics = load_metrics().set_index(["test_name", "subset_name", "metric_name"])["value"]
new_heat = average_error("weeks hotter than 2015-2019")
final = average_error("final numbers only")
st.title("Method and limits")
steps_tab, score_tab, model_tab, limits_tab = st.tabs([
    "The flow", "The heat score", "The model and the tests", "Limits",
])
with steps_tab:
    with card("From raw data to the heat score"):
        st.graphviz_chart("""
            digraph {
                rankdir=LR
                nodesep=0.25
                ranksep=0.5
                fontname="Arial"
                node [shape=box, style="rounded,filled", fillcolor=white, color="#8fa3b8",
                      fontname="Arial", fontsize=12, width=1.7, height=0.5]
                edge [color="#5a6775", penwidth=1.6]
                subgraph cluster_1 {
                    label="1. Collect"; style="rounded,filled"; color="#e4effb"
                    "Weekly deaths"; "Population"; "Daily weather"; "Region maps"
                }
                subgraph cluster_2 {
                    label="2. Store"; style="rounded,filled"; color="#e4effb"
                    "PostgreSQL"; "MongoDB"
                }
                subgraph cluster_3 {
                    label="3. Clean"; style="rounded,filled"; color="#e4effb"
                    "Deaths per 100,000"; "Weekly heat"
                }
                subgraph cluster_4 {
                    label="4. Join"; style="rounded,filled"; color="#e4effb"
                    "Quality check"
                }
                subgraph cluster_5 {
                    label="5. Learn and test"; style="rounded,filled"; color="#e4effb"
                    "Gradient boosting"; "Tests E1 to E5"
                }
                subgraph cluster_6 {
                    label="6. Result"; style="rounded,filled"; color="#fde3d5"
                    "Heat score"; "Dashboard"
                }
                {"Weekly deaths" "Population"} -> "PostgreSQL" -> "Deaths per 100,000"
                {"Daily weather" "Region maps"} -> "MongoDB" -> "Weekly heat"
                {"Deaths per 100,000" "Weekly heat"} -> "Quality check"
                "Quality check" -> "Gradient boosting" -> "Heat score"
                "Gradient boosting" -> "Tests E1 to E5" [constraint=false]
                "Heat score" -> "Dashboard" [constraint=false]
                "Tests E1 to E5" -> "Dashboard"
            }
        """)
    show_numbers({
        "Collected": "4 datasets",
        "Stored in": "2 databases",
        "Clean weekly records": "65,700",
        "Tests of the model": "5 tests",
        "Heat scores": f"{len(load_scores())}",
    })
with score_tab:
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
        example = pd.DataFrame({"weather": ["Typical weather", "Real hot weather"],
                                "deaths": [100, 120]})
        fig = px.bar(example, x="weather", y="deaths", color="weather", text_auto=True,
                     color_discrete_sequence=[LIGHT_BLUE, BLUE],
                     labels={"weather": "", "deaths": "Deaths the model expects"})
        fig.update_traces(width=0.45, textposition="outside", textfont_size=20)
        fig.update_layout(showlegend=False)
        show_chart("Simple example: (120 - 100) / 100 = heat score of +20%", fig)
    elif step == "1. Find the hot weeks":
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
    elif step == "2. Ask the model twice":
        answers = hot.rename(columns={"typical_rate": "With typical weather",
                                      "real_rate": "With the real weather"})
        fig = px.bar(answers, x="week", y=["With typical weather", "With the real weather"],
                     barmode="group", color_discrete_sequence=[LIGHT_BLUE, BLUE],
                     labels={"week": "", "value": "Deaths per 100,000", "variable": ""})
        fig.update_traces(hovertemplate="%{y:.1f}")
        fig.update_layout(hovermode="x unified")
        show_chart(f"2. Ask the model twice about every hot week, {place}, 80+", fig)
    else:
        fig = px.bar(hot, x="week", y="pct_effect", text_auto="+.0f",
                     labels={"week": "", "pct_effect": "Difference (%)"})
        fig.update_traces(marker_color=BLUE, textposition="outside")
        fig.add_hline(y=score["pct_effect"], line_color="#d9381e", line_width=2)
        show_chart(f"3. The average of all hot weeks (red line) is the heat score of {place}: "
                   f"{score['pct_effect']:+.1f}%", fig)
with model_tab:
    left, right = st.columns(2, gap="medium")
    with left:
        with card("The model"):
            st.markdown(
                "- **Type:** gradient boosting, many small decision trees\n"
                "- **Input:** region, age group, year, week and 10 weather values\n"
                "- **Output:** weekly deaths per 100,000 people\n"
                "- **Learned from:** 2015-2019, without the COVID-19 years\n"
                f"- **Settings:** {settings['max_iter']} trees, {settings['max_leaf_nodes']} "
                f"leaves, learning rate {settings['learning_rate']}, {settings['loss']} loss, the "
                "best of 16 combinations"
            )
    with right:
        with card("The tests"):
            st.markdown(
                "- **E1:** error in all weeks of 2023 and 2024\n"
                "- **E2:** error in hot weeks, with and without the weather data\n"
                "- **E3:** ranking stability when one training year is left out\n"
                "- **E4:** heat score and real deaths in the July 2023 heatwave\n"
                "- **E5:** the weather values that the model uses most"
            )
with limits_tab:
    e3 = {name: metrics["E3", name, "Spearman"] for name in ["80+", "under 20"]}
    e4 = metrics["E4", "80+, July 2023", "Spearman"]
    separate = metrics["E4", "80+, July 2023, separate score", "Spearman"]
    with card("Limits and how we handled them"):
        st.table(pd.DataFrame([
            ["A link is not a cause",
             "We call the score an estimate, and we also looked at real deaths.",
             "Real deaths rise with the number of hot days too."],
            ["Few deaths under 60",
             "We measured how stable each ranking is and show it next to the ranking.",
             f"Stability {e3['80+']:.2f} for 80+, but {e3['under 20']:.2f} for under 20."],
            ["Weeks hotter than 2015-2019",
             "We tested the model on only these weeks.",
             f"Error {new_heat['Model']:.2f}, simple average "
             f"{new_heat['Average 2015-2019']:.2f}."],
            ["Some deaths are provisional",
             "We tested again with only the final numbers.",
             f"Error {final['Model']:.2f}, simple average {final['Average 2015-2019']:.2f}."],
            ["The score uses the weather of July 2023",
             "We made a second score from 2015-2019 only and repeated test E4.",
             f"The link is weaker: {separate:.2f} in place of {e4:.2f}."],
            ["One weather point for each region",
             "We used the same official point in all years, so the years can be compared.",
             "Next step: more weather points for each region."],
        ], columns=["Limit", "What we did", "Result"]).set_index("Limit"))