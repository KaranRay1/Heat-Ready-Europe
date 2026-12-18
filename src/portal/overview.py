import plotly.express as px
import streamlit as st
from load import (AGE_LABELS, AVERAGE, BLUE, average_error, card, improvement, load_metrics,
                  load_scores, load_weekly, show_chart, show_numbers)

ORANGE = "#f47230"
scores = load_scores()
weekly = load_weekly()
weekly = weekly[weekly["age_group"] == "Y_GE80"]
old = scores[scores["age_group"] == "Y_GE80"]
best = old.iloc[0]
top = old.head(10)
hot = average_error("hot weeks")
stability = load_metrics().set_index(["test_name", "subset_name"])["value"]["E3", "80+"]
days = weekly[~weekly["iso_year"].isin([2020, 2021, 2022])].copy()
days["rise"] = (days["Real deaths"] / days[AVERAGE] - 1) * 100
days = days.groupby("hot_day_count", as_index=False)["rise"].mean()
st.title("Which regions of southern Europe have the biggest rise in deaths in hot weeks?")
st.write("Weekly deaths and weather in 73 regions of Greece, Spain, France and Italy, in the "
         "summers of 2015 to 2024.")
show_numbers({
    "Regions": len(old),
    "Hot weeks, 2015-2024": f"{weekly['hot'].sum():,}",
    f"Highest heat score: {best['region_name']}": f"{best['pct_effect']:+.1f}%",
    "Model error in hot weeks, against average": f"{-improvement('hot weeks'):.0f}%",
})
found, days_tab, top_tab, years_tab, ages_tab = st.tabs([
    "Main results", "Hot days and deaths", "Top 10 regions", "Hot weeks by year", "Age groups",
])
with found:
    with card("Main results"):
        st.markdown(
            f"1. **Where:** the 10 most sensitive regions are in "
            f"{' and '.join(sorted(top['country'].unique()))}. {best['region_name']} is first.\n"
            f"2. **Real deaths rise with the heat:** {days['rise'].iloc[-1]:+.0f}% in weeks with 7 "
            "hot days, for people aged 80+.\n"
            f"3. **The model is better than a simple average:** its error in hot weeks is "
            f"{improvement('hot weeks'):.0f}% smaller.\n"
            f"4. **The weather data makes the difference:** the error is "
            f"{hot['Model without weather']:.2f} without it and {hot['Model']:.2f} with it.\n"
            f"5. **The ranking for 80+ is stable:** {stability:.2f}, where 1 is the same order."
        )
with days_tab:
    fig = px.bar(days, x="hot_day_count", y="rise", text_auto="+.1f",
                 labels={"hot_day_count": "Hot days in the week", "rise": "Change in deaths (%)"})
    fig.update_traces(marker_color=ORANGE, width=0.6, textposition="outside")
    fig.update_xaxes(dtick=1)
    show_chart("Real deaths by number of hot days, 80+ (compared with 2015-2019)", fig)
with top_tab:
    fig = px.bar(top, x="pct_effect", y="region", text_auto=".1f", hover_data=["country", "rank"],
                 range_x=[0, best["pct_effect"] * 1.1],
                 labels={"region": "", "pct_effect": "Heat score (%)"})
    fig.update_traces(marker_color=BLUE, width=0.6, textposition="outside")
    fig.update_yaxes(autorange="reversed")
    show_chart("The 10 most sensitive regions, 80+", fig)
with years_tab:
    years = weekly.groupby("iso_year", as_index=False)["hot"].sum()
    fig = px.bar(years, x="iso_year", y="hot", text_auto=True,
                 labels={"iso_year": "", "hot": "Hot weeks"})
    fig.update_traces(marker_color=ORANGE, width=0.6, textposition="outside")
    fig.update_xaxes(dtick=1)
    show_chart("Hot weeks in each summer, all 73 regions", fig)
with ages_tab:
    ages = scores.groupby("age_group", as_index=False)["pct_effect"].median()
    ages["age"] = ages["age_group"].map(AGE_LABELS)
    fig = px.bar(ages, x="age", y="pct_effect", text_auto=".1f",
                 category_orders={"age": list(AGE_LABELS.values())[::-1]},
                 labels={"age": "Age group", "pct_effect": "Heat score (%)"})
    fig.update_traces(marker_color=BLUE, width=0.55, textposition="outside")
    show_chart("Median heat score of each age group", fig)