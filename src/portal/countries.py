import plotly.express as px
import streamlit as st
from load import AGE_LABELS, DOTS, card, choose_age, load_scores, load_weekly, show_chart

st.title("Compare countries")
age_group = choose_age(st.columns([1, 3])[0])
all_scores = load_scores()
scores = all_scores[all_scores["age_group"] == age_group]
countries = sorted(scores["country"].unique())
label = AGE_LABELS[age_group]
labels = {"country": "", "pct_effect": "Heat score (%)", "iso_year": "", "hot": "Hot weeks (%)",
          "extra_deaths_per_hot_week": "Extra deaths per hot week"}
hover = {"pct_effect": ":.1f", "extra_deaths_per_hot_week": ":.1f", "rank": True}
scores_tab, deaths_tab, ages_tab, weeks_tab, summary_tab = st.tabs([
    "Scores by country", "Scores and extra deaths", "Age and country", "Hot weeks", "Summary",
])
with scores_tab:
    fig = px.strip(scores, x="country", y="pct_effect", hover_name="region", hover_data=hover,
                   labels=labels, category_orders={"country": countries})
    fig.update_traces(marker=DOTS)
    show_chart(f"Heat scores in each country, {label} (one dot is one region)", fig)
with deaths_tab:
    top = scores.nlargest(3, "extra_deaths_per_hot_week")
    names = scores["region_name"].where(scores["nuts_code"].isin(top["nuts_code"]), "")
    fig = px.scatter(scores, x="pct_effect", y="extra_deaths_per_hot_week", text=names,
                     hover_name="region", hover_data=hover, labels=labels)
    fig.update_traces(marker=DOTS, textposition="top center")
    show_chart(f"Heat scores and extra deaths, {label} (one dot is one region)", fig)
with ages_tab:
    table = all_scores.pivot_table(index="age_group", columns="country", values="pct_effect",
                                   aggfunc="median").loc[list(AGE_LABELS)]
    table.index = list(AGE_LABELS.values())
    fig = px.imshow(table, text_auto=".1f", color_continuous_scale="OrRd", aspect="auto",
                    labels={"x": "", "y": "Age group", "color": "Score (%)"})
    show_chart("Median heat score by age and country", fig)
with weeks_tab:
    weeks = load_weekly()
    weeks = weeks[weeks["age_group"] == age_group]
    weeks = weeks.groupby(["country", "iso_year"], as_index=False)["hot"].mean()
    weeks["hot"] = weeks["hot"] * 100
    fig = px.bar(weeks, x="iso_year", y="hot", facet_col="country", labels=labels,
                 category_orders={"country": countries})
    fig.update_traces(marker_color="#f47230")
    fig.update_xaxes(tickvals=[2016, 2020, 2024])
    fig.for_each_annotation(lambda note: note.update(text=note.text.split("=")[-1]))
    show_chart("Share of summer weeks that were hot", fig)
with summary_tab:
    summary = scores.groupby("country", as_index=False).agg(
        regions=("region", "count"), middle=("pct_effect", "median"),
        lowest=("pct_effect", "min"), highest=("pct_effect", "max"), first=("region", "first"),
        deaths=("extra_deaths_per_hot_week", "mean"))
    summary.columns = ["Country", "Regions", "Median score (%)", "Lowest (%)", "Highest (%)",
                       "Most sensitive region", "Average extra deaths per hot week"]
    number = st.column_config.NumberColumn(format="%.1f")
    with card(f"Summary, {label}"):
        st.dataframe(summary, hide_index=True, column_config={
            name: number for name in summary.columns if "%" in name or "extra" in name
        })