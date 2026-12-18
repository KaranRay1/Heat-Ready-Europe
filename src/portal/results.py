from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st
from db import WEATHER_NAMES
from load import (AGE_LABELS, AVERAGE, BLUE, COLOURS, DOTS, card, choose_age, error_bars,
                  improvement, load_documents, load_errors, load_metrics, load_scores, make_map,
                  show_chart, show_numbers)

METHODS = [AVERAGE, "Model"]
metrics = load_metrics()
spearman = metrics[metrics["metric_name"] == "Spearman"].set_index("subset_name")["value"]
errors = load_errors()
regions = errors[errors["age_group"] == "Y_GE80"].groupby("nuts_code")[METHODS].mean()
st.title("Model results")
st.write("The model learned from 2015-2019 and was tested on 2023 and 2024.")
show_numbers({
    "Error in all weeks, against average": f"{-improvement('all weeks'):.0f}%",
    "Error in hot weeks, against average": f"{-improvement('hot weeks'):.0f}%",
    "Model is better in, 80+": f"{(regions['Model'] < regions[AVERAGE]).sum()} of 73 regions",
    "Ranking stability, 80+ (1 is perfect)": f"{spearman['80+']:.2f}",
})
accuracy, hard, where, stable, july, weather, population, numbers = st.tabs([
    "Accuracy", "Difficult cases", "Where is it better?", "Ranking stability", "July 2023",
    "Weather values", "Population size", "All numbers",
])
with accuracy:
    measure = st.radio("Measure", ["MAE", "RMSE"], horizontal=True)
    rows = metrics[(metrics["metric_name"] == measure) & metrics["test_name"].isin(["E1", "E2"])]
    show_chart(f"E1 and E2: error of the three methods ({measure}, lower is better)",
               error_bars(rows))
with hard:
    rows = metrics[(metrics["metric_name"] == "MAE") & (metrics["test_name"] == "Extra")]
    show_chart("Error in difficult cases (MAE, lower is better)", error_bars(rows))
with where:
    left, middle, right = st.columns([2, 2, 3])
    age_group = choose_age(left)
    weeks = middle.radio("Weeks", ["All weeks", "Hot weeks"], horizontal=True)
    view = right.radio("Show", ["Map", "By country", "Week by week"], horizontal=True)
    chosen = f"{AGE_LABELS[age_group]}, {weeks.lower()}"
    errors = errors[errors["age_group"] == age_group]
    if weeks == "Hot weeks":
        errors = errors[errors["hot"]]
    labels = {"value": "Error (MAE)", "variable": "", "country": "", "iso_week": "Week"}
    if view == "Map":
        rows = errors.groupby("nuts_code", as_index=False)[METHODS].mean()
        rows["change"] = (rows["Model"] / rows[AVERAGE] - 1) * 100
        names = load_scores().drop_duplicates("nuts_code")[["nuts_code", "region"]]
        fig = make_map(rows.merge(names, on="nuts_code"), "change", "Change in error (%)",
                       range_color=[-50, 50],
                       color_continuous_scale=["#257de0", "#efefef", "#dc3c3d"])
        show_chart(f"Model against average, {chosen} (blue: the model is better)", fig, 560)
    elif view == "By country":
        rows = errors.groupby("country", as_index=False)[METHODS].mean()
        fig = px.bar(rows, x="country", y=METHODS, barmode="group", text_auto=".1f",
                     color_discrete_map=COLOURS, labels=labels)
        fig.update_traces(textposition="outside")
        show_chart(f"Error by country, {chosen} (lower is better)", fig)
    else:
        rows = errors.groupby("iso_week", as_index=False)[METHODS].mean()
        fig = px.line(rows, x="iso_week", y=METHODS, markers=True, labels=labels,
                      color_discrete_map=COLOURS)
        fig.update_layout(hovermode="x unified")
        fig.update_xaxes(dtick=1)
        fig.update_traces(hovertemplate="%{y:.1f}")
        show_chart(f"Error week by week, {chosen} (lower is better)", fig)
with stable:
    rows = metrics[metrics["test_name"] == "E3"]
    fig = px.bar(rows, x="subset_name", y="value", text_auto=".2f", range_y=[0, 1.1],
                 color_discrete_sequence=[BLUE],
                 labels={"subset_name": "Age group", "value": "Spearman (1 is the same order)"})
    fig.update_traces(textposition="outside", width=0.55)
    show_chart("E3: ranking stability when one training year is left out", fig)
with july:
    choices = {"All hot weeks": ("pct_effect", "80+, July 2023"),
               "Only 2015-2019 (separate test)": ("separate_score",
                                                  "80+, July 2023, separate score")}
    column, subset = choices[st.radio("Heat score from", list(choices), horizontal=True)]
    heatwave = load_documents("heatwave_2023").merge(
        load_scores()[["nuts_code", "age_group", "region"]], on=["nuts_code", "age_group"])
    fig = px.scatter(heatwave, x=column, y="rise", hover_name="region",
                     hover_data={column: ":.1f", "rise": ":.1f"},
                     labels={column: "Heat score (%)", "rise": "Rise in death rate (%)"})
    fig.update_traces(marker=DOTS)
    fig.add_hline(y=0, line_color="#9c9c9c", line_width=1)
    show_chart(f"E4: heat score and real rise in July 2023, 80+ (Spearman {spearman[subset]:.2f})",
               fig)
    groups = heatwave.sort_values(column, ascending=False)["rise"]
    third = len(groups) // 3
    rows = pd.DataFrame({
        "group": ["Highest scores", "Middle scores", "Lowest scores"],
        "rise": [groups[:third].median(), groups[third:-third].median(), groups[-third:].median()],
    })
    fig = px.bar(rows, x="group", y="rise", text_auto="+.1f", color_discrete_sequence=[BLUE],
                 labels={"group": "", "rise": "Median rise in deaths (%)"})
    fig.update_traces(textposition="outside", width=0.5)
    show_chart("E4: real rise in three groups of regions", fig, 380)
with weather:
    use = metrics[metrics["subset_name"].isin(WEATHER_NAMES) & (metrics["test_name"] == "E5")]
    use = use.assign(name=use["subset_name"].map(WEATHER_NAMES)).sort_values("value")
    fig = px.bar(use, x="value", y="name", text_auto=".2f", color_discrete_sequence=[BLUE],
                 range_x=[0, use["value"].max() * 1.1],
                 labels={"name": "", "value": "Rise in error when the values are mixed up"})
    fig.update_traces(textposition="outside")
    show_chart("E5: weather values the model uses most in hot weeks", fig, 500)
with population:
    path = Path(__file__).resolve().parents[2] / "results" / "population_evaluation.csv"
    st.caption("E6 uses a saved export for summers 2023 and 2024. After a new pipeline run, "
               "run python src/population_evaluation.py and refresh this page.")
    age = st.selectbox("E6 age group", list(AGE_LABELS), format_func=AGE_LABELS.get)
    sizes = ["small", "medium", "large"]
    columns = ["regions", "mae", "baseline_mae", "rmse", "improvement_pct", "spearman_rho"]
    try:
        saved = pd.read_csv(path)
        rows = saved.loc[saved["age_group"] == age].set_index("size")
        if sorted(rows.index) != sorted(sizes):
            raise ValueError("Incomplete population groups")
        rows = rows.loc[sizes, columns].astype(float)
        if rows.isin([float("inf"), -float("inf")]).any().any() or rows.isna().any().any():
            raise ValueError("Invalid E6 metrics")
    except (OSError, KeyError, ValueError, TypeError):
        st.info("E6 export missing or incomplete. Run python src/population_evaluation.py.")
    else:
        st.write(f"Regions are grouped by their average population aged {AGE_LABELS[age]} "
                 "in 2023 and 2024. Lower error is better.")
        chart = rows.rename(columns={"mae": "Model", "baseline_mae": AVERAGE}).reset_index()
        fig = px.bar(chart, x="size", y=METHODS, barmode="group", text_auto=".2f",
                     color_discrete_map=COLOURS,
                     labels={"size": "Population group", "value": "MAE (deaths per 100,000)"})
        show_chart(f"E6: weekly prediction error by population size, {AGE_LABELS[age]}", fig)
        st.write(f"Spearman ρ = {rows['spearman_rho'].iloc[0]:.3f} across "
                 f"{int(rows['regions'].sum())} regions. A negative value means larger "
                 "age groups tend to have smaller prediction errors.")
        st.dataframe(rows.drop(columns="spearman_rho").reset_index().round(3).rename(columns={
            "size": "Size", "regions": "Regions", "mae": "Model MAE", "rmse": "Model RMSE",
            "baseline_mae": "Baseline MAE", "improvement_pct": "MAE reduction (%)",
        }), hide_index=True)
        st.download_button("Download E6 for all ages", saved.to_csv(index=False), path.name)
with numbers:
    table = metrics.rename(columns={
        "test_name": "Test", "subset_name": "Rows or column tested", "metric_name": "Measure",
        "model_name": "Method", "value": "Value",
    })
    with card("Pipeline results (E6 is available under Population size)"):
        st.dataframe(table, hide_index=True, height=500, column_config={
            "Value": st.column_config.NumberColumn(format="%.3f"),
        })
        st.download_button("Download pipeline results", table.to_csv(index=False), "results.csv")