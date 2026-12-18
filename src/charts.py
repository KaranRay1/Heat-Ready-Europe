from pathlib import Path
import matplotlib
import matplotlib.pyplot as plt
from db import COUNTRY_NAMES

matplotlib.use("Agg")
RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"

def heatwave_chart(table):
    fig, ax = plt.subplots(layout="constrained")
    for code, name in COUNTRY_NAMES.items():
        part = table[table["nuts_code"].str.startswith(code)]
        ax.scatter(part["pct_effect"], part["rise"], label=name)
    ax.axhline(0, color="grey")
    ax.set_xlabel("Heat score, 80+ (%)")
    ax.set_ylabel("Rise in death rate, July 2023 vs 2015-2019 (%)")
    ax.set_title("E4: July 2023 heatwave")
    ax.legend()
    fig.savefig(RESULTS_DIR / "e4_heatwave.png", dpi=150)
    plt.close(fig)

def error_chart(table):
    mae = table[(table["metric_name"] == "MAE") & table["test_name"].isin(["E1", "E2"])]
    names = {"baseline": "Average 2015-2019", "no_weather": "Model without weather",
             "gradient_boosting": "Model"}
    heights = {}
    for name, label in names.items():
        heights[label] = list(mae[mae["model_name"] == name]["value"])
    fig, ax = plt.subplots(layout="constrained")
    bars = ax.grouped_bar(heights, tick_labels=list(mae["subset_name"].unique()),
                          colors=["#9c9c9c", "#84b9f3", "#257de0"])
    for container in bars.bar_containers:
        ax.bar_label(container, fmt="%.1f", padding=3)
    ax.margins(y=0.1)
    ax.set_ylabel("MAE (weekly deaths per 100,000)")
    ax.set_title("E1 and E2: error in 2023 and 2024")
    ax.legend()
    fig.savefig(RESULTS_DIR / "e1_e2_errors.png", dpi=150)
    plt.close(fig)

def save_charts(heatwave, table):
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    heatwave_chart(heatwave)
    error_chart(table)