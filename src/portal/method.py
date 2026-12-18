import pandas as pd
import streamlit as st
from load import average_error, card, load_metrics, load_scores, show_numbers
from score_steps import show_score_steps

settings = load_scores()["model_settings"].iloc[0]
metrics = load_metrics().set_index(["test_name", "subset_name", "metric_name"])["value"]
new_heat = average_error("weeks hotter than 2015-2019")
final = average_error("final numbers only")
st.title("Method and limits")
steps_tab, score_tab, model_tab, limits_tab = st.tabs([
    "The flow", "The heat score", "The model and the tests", "Limits",
])
with steps_tab:
    with card("From raw data to model results"):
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
                    "Gradient boosting"; "Pipeline E1–E5"; "E6 (separate)"
                }
                subgraph cluster_6 {
                    label="6. Result"; style="rounded,filled"; color="#fde3d5"
                    "Heat score"; "Dashboard"
                }
                {"Weekly deaths" "Population"} -> "PostgreSQL" -> "Deaths per 100,000"
                {"Daily weather" "Region maps"} -> "MongoDB" -> "Weekly heat"
                {"Deaths per 100,000" "Weekly heat"} -> "Quality check"
                "Quality check" -> "Gradient boosting" -> "Heat score"
                "Gradient boosting" -> "Pipeline E1–E5" [constraint=false]
                "Pipeline E1–E5" -> "E6 (separate)" [style=dashed, constraint=false]
                "E6 (separate)" -> "Dashboard" [style=dashed]
                "Heat score" -> "Dashboard" [constraint=false]
                "Pipeline E1–E5" -> "Dashboard"
            }
        """)
        st.caption("The dashed path shows E6. It reuses saved predictions after the pipeline "
                   "finishes. Run `python src/population_evaluation.py` after each new run "
                   "to refresh the CSV under Model results → Population size.")
    show_numbers({
        "Collected": "4 datasets",
        "Stored in": "2 databases",
        "Clean weekly records": "65,700",
        "Evaluations": "5 + 1 optional",
        "Heat scores": f"{len(load_scores())}",
    })
with score_tab:
    show_score_steps()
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
                "- **E1:** error across summer weeks in 2023 and 2024\n"
                "- **E2:** error in hot weeks, with and without the weather data\n"
                "- **E3:** ranking stability when one training year is left out\n"
                "- **E4:** heat score and real deaths in the July 2023 heatwave\n"
                "- **E5:** the weather values that the model uses most\n"
                "- **E6:** prediction errors for small, medium and large populations "
                "within each age group"
            )
    with card("E6 · Does prediction error vary with population size?"):
        st.write("For each age group, we split the 73 regions into thirds by their average "
                 "January population in 2023 and 2024. We calculate MAE and RMSE for each "
                 "third and compare model MAE with the 2015–2019 baseline.")
        st.write("Spearman’s correlation uses one population and one MAE per region, "
                 "giving 73 pairs per age group. Rates can fluctuate more in smaller "
                 "populations because each death changes the rate by a larger amount.")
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