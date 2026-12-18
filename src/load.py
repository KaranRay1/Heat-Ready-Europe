import pandas as pd
import plotly.express as px
import streamlit as st
from db import AGE_LABELS, COUNTRY_NAMES, get_mongo_db, read_table
from model import baseline_predict, is_hot_week, training_rows

AVERAGE = "Average 2015-2019"
COLOURS = {"Real deaths": "#f47230", "Model": "#257de0", AVERAGE: "#9c9c9c",
           "Model without weather": "#84b9f3"}
BLUE = COLOURS["Model"]
DOTS = {"color": BLUE, "size": 9, "line": {"color": "white", "width": 1}}
KEYS = ["nuts_code", "age_group", "iso_year", "iso_week"]

@st.cache_data
def load_documents(name):
    return pd.DataFrame(list(get_mongo_db()[name].find()))

@st.cache_data
def load_scores():
    scores = load_documents("heat_sensitivity")
    scores["region"] = scores["nuts_code"] + " " + scores["region_name"]
    scores["country"] = scores["country"].map(COUNTRY_NAMES)
    return scores.sort_values("rank")

@st.cache_data
def load_weekly():
    weekly = read_table("weekly_deaths_clean", KEYS + [
        "rate_per_100k", "deaths", "population", "temp_max", "hot_day_count", "provisional",
    ])
    weekly["hot"] = is_hot_week(weekly, weekly)
    weekly["Real deaths"] = weekly["rate_per_100k"]
    weekly["Highest temperature"] = weekly["temp_max"]
    weekly[AVERAGE] = baseline_predict(training_rows(weekly), weekly)
    weekly["country"] = weekly["nuts_code"].str[:2].map(COUNTRY_NAMES)
    predictions = load_documents("test_predictions")[KEYS + ["gradient_boosting"]]
    predictions = predictions.rename(columns={"gradient_boosting": "Model"})
    return weekly.merge(predictions, how="left", on=KEYS)

@st.cache_data
def load_errors():
    weekly = load_weekly()
    errors = weekly[weekly["Model"].notna()].copy()
    for name in [AVERAGE, "Model"]:
        errors[name] = (errors[name] - errors["Real deaths"]).abs()
    return errors

@st.cache_data
def load_metrics():
    metrics = read_table("model_metrics", [
        "id", "run_id", "test_name", "subset_name", "metric_name", "model_name", "value",
    ]).sort_values("id")
    metrics = metrics[metrics["run_id"] == metrics["run_id"].iloc[-1]]
    names = {"baseline": AVERAGE, "no_weather": "Model without weather",
             "gradient_boosting": "Model"}
    metrics["model_name"] = metrics["model_name"].map(names)
    return metrics.drop(columns=["id", "run_id"])

def average_error(subset):
    metrics = load_metrics()
    rows = metrics[(metrics["metric_name"] == "MAE") & (metrics["subset_name"] == subset)]
    return rows.set_index("model_name")["value"]

def improvement(subset):
    mae = average_error(subset)
    return (1 - mae["Model"] / mae[AVERAGE]) * 100

def choose_age(place):
    return place.selectbox("Age group", list(AGE_LABELS), format_func=AGE_LABELS.get,
                           key="age_group")

def ranking_stability(age_group):
    metrics = load_metrics()
    rows = metrics[(metrics["test_name"] == "E3")
                   & (metrics["subset_name"] == AGE_LABELS[age_group])]
    return f"{rows['value'].iloc[0]:.2f}"

def show_numbers(numbers):
    for column, (label, value) in zip(st.columns(len(numbers)), numbers.items()):
        column.metric(label, value, border=True)

def card(title):
    place = st.container(border=True, key=f"card {title}", height="stretch")
    place.markdown(f"##### {title}")
    return place

def show_chart(title, fig, height=460):
    has_legend = len(fig.data) > 1 and fig.layout.showlegend is not False
    fig.update_layout(height=height, margin={"t": 35 if has_legend else 20, "b": 5, "l": 5, "r": 5},
                      legend={"orientation": "h", "y": 1.1, "title": ""}, bargroupgap=0.05)
    with card(title):
        st.plotly_chart(fig, key=f"chart {title}")

def error_bars(rows):
    fig = px.bar(rows, x="subset_name", y="value", color="model_name", barmode="group",
                 text_auto=".1f", color_discrete_map=COLOURS,
                 labels={"subset_name": "", "model_name": "", "value": "Deaths per 100,000"})
    fig.update_traces(textposition="outside")
    return fig

def make_map(rows, column, label, **colours):
    features = [
        {"type": "Feature", "id": region["_id"], "geometry": region["boundary"]}
        for region in load_documents("regions").to_dict("records")
    ]
    fig = px.choropleth(rows[rows["nuts_code"] != "ES70"], locations="nuts_code", color=column,
                        geojson={"type": "FeatureCollection", "features": features},
                        hover_name="region", labels={column: label},
                        hover_data={"nuts_code": False, column: ":.1f"}, **colours)
    fig.update_geos(fitbounds="locations", visible=False, bgcolor="rgba(0,0,0,0)")
    return fig