# Heat Ready Europe
We built Heat Ready Europe to answer one question: which regions of Greece, Spain, France and Italy
have the biggest rise in deaths in hot weeks, and can a model estimate this better than a simple
average? We combine weekly deaths and population from Eurostat with daily weather from Open-Meteo
for 73 regions and the summers of 2015 to 2024. We store the data in PostgreSQL and MongoDB, train
a gradient boosting model, and show the results in a Streamlit dashboard.

H9PAI Programming for Artificial Intelligence, National College of Ireland.
Team: Karan Ray (26132338), Merve Kara (25275852), Srinibas (25261941).

## 1. What you need
- Python 3.12 and Docker Desktop, open and running
- Our data files in data/raw/. They are in this repository, so you get exactly the data we used and the same numbers. Without them, the pipeline downloads everything again (about 2 hours).

Run all commands from the project folder.

## 2. Setup
```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```
On Windows, use `py -3.12 -m venv .venv`, `.venv\Scripts\activate` and `copy .env.example .env`.

Fill in the four blanks in `.env` (a user name and a password for each database, letters and
numbers only) before you start the databases for the first time. If port 55433 or 57018 is
already used, change `PGPORT` or `MONGO_PORT` there.
```bash
docker compose up -d --wait
python src/db.py
```
You should see `PostgreSQL version: 17...` and `MongoDB version: 8...`

## 3. Load our saved weather
```bash
docker compose exec -T mongodb sh -c 'mongorestore -u "$MONGO_INITDB_ROOT_USERNAME" -p "$MONGO_INITDB_ROOT_PASSWORD" --authenticationDatabase admin --archive --gzip' < data/raw/raw_weather.archive.gz
```
Run the command above in Bash or Git Bash on Windows. Restore the archive once for a
fresh database. Keep `MONGO_DB=heatready` to match the database name in the archive.

For Windows PowerShell, use these two commands instead of the Bash command above.

```powershell
docker compose cp .\data\raw\raw_weather.archive.gz mongodb:/tmp/raw_weather.archive.gz
docker compose exec -T mongodb sh -c 'mongorestore -u $MONGO_INITDB_ROOT_USERNAME -p $MONGO_INITDB_ROOT_PASSWORD --authenticationDatabase admin --archive=/tmp/raw_weather.archive.gz --gzip'
```

Expect 730 documents in `raw_weather`, one per region and year.

## 4. Run the pipeline
```bash
python run_pipeline.py
```
It takes about 2 minutes. It creates the tables, runs our four steps in order and stops at the
first error.

| Step | Command | Expected output |
|---|---|---|
| 1 | `python src/ingest.py` | `Regions saved: 80`, `Regions used: 73`, `Deaths rows: 302760`, `Population rows: 17820`, `Weather already saved: 730 of 730` |
| 2 | `python src/clean.py` | `population_clean rows: 3650`, `weather_weekly records: 13140`, `weekly_deaths_clean rows: 65700`, then the data quality check |
| 3 | `python src/model.py` | `Cross-validation MAE: 3.693`, `Heat scores: 365`, EL54 first for 80+ |
| 4 | `python src/evaluate.py` | our results below, and two charts in `results/` |

Each part can also run alone, for example `python src/ingest.py regions` or
`python src/clean.py quality`.
### Refresh the E6 results

The pipeline runs E1–E5. To update the population analysis after each successful run, use
the saved predictions from that run. This step does not retrain the model.

```bash
python src/population_evaluation.py
```

The script saves a summary in MongoDB and writes 15 rows to
`results/population_evaluation.csv`. The dashboard reads this file. If you skip this step,
it may still show results from an earlier run.

## 5. Dashboard and tests
```bash
python -m streamlit run src/app.py
```
The dashboard opens at http://localhost:8501, where you can select **Model results → Population size**
to explore E6 by age group. Refresh the page after updating the CSV.

Run the tests in a second terminal with the virtual environment active, or stop Streamlit
with Ctrl+C first.

```bash
python -m pytest -q
```
Expect `33 passed` without running either database. Tests cover ingestion, cleaning,
pipeline failures, modelling, the dashboard and E6. They include missing weeks,
duplicate age bands and mismatched prediction keys.

## 6. Results

For the 80+ age group, EL54 (Ipeiros, Greece) has the highest estimated heat score
(+22.0%). This association does not establish that heat caused the deaths.

| Test | Question | Result |
|---|---|---|
| E1 | Error in all weeks of 2023 and 2024 (MAE, deaths per 100,000) | baseline 4.905, model without weather 4.717, model 4.214 |
| E2 | Error in hot weeks only (MAE) | baseline 6.690, model without weather 6.676, model 5.376 |
| E3 | Is the ranking stable when one training year is left out? (Spearman) | 80+ 0.92, 60-79 0.83, 40-59 0.68, 20-39 0.62, under 20 0.53 |
| E4 | Did regions with a high score have more deaths in the July 2023 heatwave? (Spearman, 80+) | 0.43 for 52 regions, but only 0.19 with a fully separate score from 2015-2019 |
| E5 | Which weather values does the model use most in hot weeks? (rise in MAE when one is mixed up) | warm nights 0.40, heat 1 week before 0.23, average temperature 0.17 |
| E6 | Does prediction error vary with age-group population size? | For ages 80+, MAE was 23.31 in small cohorts and 11.23 in large cohorts. |

## 7. E6 method and interpretation

E6 joins PostgreSQL population and death counts to MongoDB `test_predictions` by region,
age, ISO year and week. It requires the complete 2023-2024 panel (13,140 unique keys).
Use both databases from the same pipeline run. The original prediction records lack a run ID,
so matching keys alone cannot detect stale predictions. E6 never retrains the model.

- **E6.1** Within each age group, split the 73 regions at the 1/3 and 2/3 quantiles of
  their mean January population for that age group over the two years. Ties stay together.
  Calculate MAE and RMSE over all 36 weeks per region in each band, in deaths per 100,000.
- **E6.2** Spearman rho relates mean population to regional MAE across 73 regions per age
  group. Each age group has one rho, repeated across its three CSV rows. A constant series
  gives a blank result. Small denominators can make rates more variable. This is descriptive.
- **E6.3** Improvement is 100 × (1 − model MAE / historical baseline MAE). Positive values
  favour the model. A zero baseline MAE gives a blank percentage.

Only `population_evaluation` is written in MongoDB. A unique experiment and input SHA-256
index keeps reruns of unchanged inputs together. Aggregation expands the stored results into
15 rows in `results/population_evaluation.csv`, replacing the previous local export.
The database-free tests use 12 saved rows from this run (see `tests/e6_sample.csv`).

For the included snapshot, model MAE was lower than the historical baseline in all
15 bands. Among people aged 80+, small and large cohorts had MAEs of 23.31 and 11.23
deaths per 100,000 respectively. Both improved on the baseline (14.93% and 16.34%).
The regional correlation was −0.786 for this age group. Differences in the variability of
rates and country composition can contribute to this pattern.

To inspect the stored summary in mongosh after selecting the project database:

```javascript
db.population_evaluation.find({experiment: "E6"}, {_id: 0, input_sha256: 1, observations: 1, "ages.age_group": 1, "ages.spearman_rho": 1})
```

## 8. Stop the databases
```bash
docker compose stop
```
This keeps the data. `docker compose down -v` deletes it.

## 9. Datasets

| Dataset | Source and access date | Licence | Structure | Records and filtering |
|---|---|---|---|---|
| Weekly deaths | Eurostat [demo_r_mwk3_20](https://ec.europa.eu/eurostat/databrowser/view/demo_r_mwk3_20/default/table), 9 Dec 2026 | Eurostat reuse policy | TSV, one column per week, values like `412 p` | 302,760 loaded (both sexes, 4 countries, 2015-2024); 65,700 used (73 regions, 5 age groups, weeks 22-39) |
| Population | Eurostat [demo_r_pjangrp3](https://ec.europa.eu/eurostat/databrowser/view/demo_r_pjangrp3/default/table), 9 Dec 2026 | Eurostat reuse policy | TSV, one column per year | 17,820 loaded; 19 age bands added into 5 groups: 3,650 |
| Region maps | Eurostat [GISCO NUTS 2021](https://gisco-services.ec.europa.eu/distribution/v2/nuts/), 9 Dec 2026 | © EuroGeographics for the administrative boundaries | GeoJSON | 80 regions loaded, 73 used (without FRY1-FRY5, ES63, ES64) |
| Daily weather | [Open-Meteo](https://open-meteo.com/en/docs/historical-weather-api), 13 Dec 2026 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | JSON, one document per region and year | 730 documents containing 107,310 daily observations, aggregated into 13,140 region-week records |

## 10. Code sources
We adapted our code from the examples on these pages and changed the names, data and settings.

| File | Pages |
|---|---|
| `compose.yaml` | lecturer's CA file; [Docker Hub mongo](https://hub.docker.com/_/mongo); [Docker healthcheck](https://docs.docker.com/reference/compose-file/services/); [MongoDB ping](https://www.mongodb.com/docs/manual/reference/command/ping/) |
| `.gitignore`, `.env.example` | [GitHub Python template](https://github.com/github/gitignore/blob/main/Python.gitignore); [python-dotenv](https://pypi.org/project/python-dotenv/) |
| `create_tables.sql` | [GfG CREATE TABLE](https://www.geeksforgeeks.org/postgresql/postgresql-create-table/); [W3Schools CHECK](https://www.w3schools.com/sql/sql_check.asp); PostgreSQL [constraints](https://www.postgresql.org/docs/current/ddl-constraints.html) and [identity](https://www.postgresql.org/docs/current/ddl-identity-columns.html) |
| `db.py` | [GfG getenv](https://www.geeksforgeeks.org/python/python-os-getenv-method/); [psycopg](https://www.psycopg.org/psycopg3/docs/basic/usage.html); [PyMongo login](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/security/authentication/scram/); [W3Schools insert](https://www.w3schools.com/python/python_mongodb_insert.asp); [pandas where](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.where.html); GfG [sys.argv](https://www.geeksforgeeks.org/python/command-line-arguments-in-python/), [exceptions](https://www.geeksforgeeks.org/python/python-exception-handling/) and [\_\_main\_\_](https://www.geeksforgeeks.org/python/what-does-the-if-__name__-__main__-do/); [Python pathlib](https://docs.python.org/3/library/pathlib.html) |
| `ingest.py`, `ingest_weather.py` | GfG [download](https://www.geeksforgeeks.org/python/downloading-files-web-using-python/), [read JSON](https://www.geeksforgeeks.org/python/read-json-file-using-python/), [GET request](https://www.geeksforgeeks.org/python/get-post-requests-using-python/), [sleep](https://www.geeksforgeeks.org/python/sleep-in-python/), [read TSV](https://www.geeksforgeeks.org/python/simple-ways-to-read-tsv-files-in-python/), [split a column](https://www.geeksforgeeks.org/python/split-a-text-column-into-two-columns-in-pandas-dataframe/), [melt](https://www.geeksforgeeks.org/python/python-pandas-melt/) and [itertuples](https://www.geeksforgeeks.org/pandas/different-ways-to-iterate-over-rows-in-pandas-dataframe/); [Requests retries](https://requests.readthedocs.io/en/latest/user/advanced/); PyMongo [replace](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/crud/replace/), [distinct](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/crud/query/distinct/) and [2dsphere](https://www.mongodb.com/docs/languages/python/pymongo-driver/current/indexes/geospatial-index/); [PostgreSQL ON CONFLICT](https://www.postgresql.org/docs/current/sql-insert.html); [Python date](https://docs.python.org/3/library/datetime.html) |
| `clean.py`, `clean_weather.py` | GfG [select rows](https://www.geeksforgeeks.org/python/selecting-rows-in-pandas-dataframe-based-on-conditions/), [groupby](https://www.geeksforgeeks.org/pandas/python-pandas-dataframe-groupby/), [consecutive ones](https://www.geeksforgeeks.org/dsa/maximum-consecutive-ones-or-zeros-in-a-binary-array/) and [count missing values](https://www.geeksforgeeks.org/python/count-nan-or-missing-values-in-pandas-dataframe/); pandas [map](https://pandas.pydata.org/docs/reference/api/pandas.Series.map.html), [concat](https://pandas.pydata.org/docs/reference/api/pandas.concat.html), [isocalendar](https://pandas.pydata.org/docs/reference/api/pandas.Series.dt.isocalendar.html), [quantile](https://pandas.pydata.org/docs/reference/api/pandas.api.typing.DataFrameGroupBy.quantile.html), [shift](https://pandas.pydata.org/docs/reference/api/pandas.api.typing.DataFrameGroupBy.shift.html), [merge](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.merge.html) and [duplicated](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.duplicated.html); [W3Schools delete](https://www.w3schools.com/python/python_mongodb_delete.asp) |
| `model.py` | scikit-learn [categories](https://scikit-learn.org/stable/auto_examples/ensemble/plot_gradient_boosting_categorical.html), [gradient boosting](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.HistGradientBoostingRegressor.html), [GridSearchCV](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.GridSearchCV.html) and [LeaveOneGroupOut](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.LeaveOneGroupOut.html); pandas [drop_duplicates](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.drop_duplicates.html) and [rank](https://pandas.pydata.org/docs/reference/api/pandas.api.typing.DataFrameGroupBy.rank.html) |
| `evaluate.py`, `charts.py` | scikit-learn [MAE](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.mean_absolute_error.html), [RMSE](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.root_mean_squared_error.html) and [clone](https://scikit-learn.org/stable/modules/generated/sklearn.base.clone.html) and [permutation importance](https://scikit-learn.org/stable/modules/generated/sklearn.inspection.permutation_importance.html); [SciPy Spearman](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.spearmanr.html); Matplotlib [bar chart](https://matplotlib.org/stable/gallery/lines_bars_and_markers/barchart.html) and [scatter](https://matplotlib.org/stable/gallery/lines_bars_and_markers/scatter_with_legend.html) |
| `app.py`, `load.py`, `score_steps.py`, `style.css`, `portal/` | Streamlit [html](https://docs.streamlit.io/develop/api-reference/utilities/st.html), [navigation](https://docs.streamlit.io/develop/api-reference/navigation/st.navigation), [page](https://docs.streamlit.io/develop/api-reference/navigation/st.page), [cache](https://docs.streamlit.io/develop/api-reference/caching-and-state/st.cache_data), [selectbox](https://docs.streamlit.io/develop/api-reference/widgets/st.selectbox), [multiselect](https://docs.streamlit.io/develop/api-reference/widgets/st.multiselect), [metric](https://docs.streamlit.io/develop/api-reference/data/st.metric), [dataframe](https://docs.streamlit.io/develop/api-reference/data/st.dataframe), [download button](https://docs.streamlit.io/develop/api-reference/widgets/st.download_button), [graphviz](https://docs.streamlit.io/develop/api-reference/charts/st.graphviz_chart) and [stop](https://docs.streamlit.io/develop/api-reference/execution-flow/st.stop); Plotly [map](https://plotly.com/python/choropleth-maps/), [line](https://plotly.com/python/line-charts/), [bar](https://plotly.com/python/bar-charts/), [scatter](https://plotly.com/python/line-and-scatter/), [strip](https://plotly.com/python/strip-charts/), [heatmap](https://plotly.com/python/heatmaps/) and [shapes](https://plotly.com/python/horizontal-vertical-shapes/) |
| `test_pipeline.py`, `conftest.py` | pytest [start](https://docs.pytest.org/en/stable/getting-started.html), [conftest](https://docs.pytest.org/en/stable/reference/fixtures.html#conftest-py-sharing-fixtures-across-multiple-files), [raises](https://docs.pytest.org/en/stable/how-to/assert.html), [tmp_path](https://docs.pytest.org/en/stable/how-to/tmp_path.html), [fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html) and [monkeypatch](https://docs.pytest.org/en/stable/how-to/monkeypatch.html); [Streamlit AppTest](https://docs.streamlit.io/develop/api-reference/app-testing/st.testing.v1.apptest) |
| `config.toml` | Streamlit [config.toml](https://docs.streamlit.io/develop/api-reference/configuration/config.toml) |
| `run_pipeline.py` | [GfG subprocess](https://www.geeksforgeeks.org/python/python-subprocess-module/); [Python subprocess](https://docs.python.org/3/library/subprocess.html) |
