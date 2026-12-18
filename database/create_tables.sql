CREATE TABLE IF NOT EXISTS raw_weekly_deaths (
    nuts_code text NOT NULL,
    age_code text NOT NULL,
    iso_year smallint NOT NULL,
    iso_week smallint NOT NULL,
    deaths integer,
    flag text,
    loaded_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (nuts_code, age_code, iso_year, iso_week),
    CHECK (iso_week BETWEEN 1 AND 53),
    CHECK (deaths >= 0)
);
CREATE TABLE IF NOT EXISTS raw_population (
    nuts_code text NOT NULL,
    age_code text NOT NULL,
    year smallint NOT NULL,
    population integer,
    flag text,
    loaded_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (nuts_code, age_code, year),
    CHECK (population >= 0)
);
CREATE TABLE IF NOT EXISTS population_clean (
    nuts_code text NOT NULL,
    age_group text NOT NULL,
    year smallint NOT NULL,
    population integer NOT NULL,
    PRIMARY KEY (nuts_code, age_group, year),
    CHECK (age_group IN ('Y_LT20', 'Y20-39', 'Y40-59', 'Y60-79', 'Y_GE80')),
    CHECK (population > 0)
);
CREATE TABLE IF NOT EXISTS weekly_deaths_clean (
    nuts_code text NOT NULL,
    age_group text NOT NULL,
    iso_year smallint NOT NULL,
    iso_week smallint NOT NULL,
    week_start date NOT NULL,
    deaths integer NOT NULL,
    population integer NOT NULL,
    rate_per_100k double precision NOT NULL,
    temp_max double precision,
    temp_mean double precision,
    temp_min double precision,
    feels_like_max double precision,
    humidity_mean double precision,
    hot_day_count integer,
    heatwave_length integer,
    temp_max_lag1 double precision,
    temp_max_lag2 double precision,
    temp_max_lag3 double precision,
    covid_period boolean NOT NULL,
    provisional boolean NOT NULL DEFAULT false,
    PRIMARY KEY (nuts_code, age_group, iso_year, iso_week),
    CHECK (iso_week BETWEEN 1 AND 53),
    CHECK (age_group IN ('Y_LT20', 'Y20-39', 'Y40-59', 'Y60-79', 'Y_GE80')),
    CHECK (deaths >= 0 AND population > 0),
    CHECK (hot_day_count BETWEEN 0 AND 7),
    CHECK (heatwave_length BETWEEN 0 AND 7)
);
CREATE TABLE IF NOT EXISTS model_metrics (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id text NOT NULL,
    model_name text NOT NULL,
    test_name text NOT NULL,
    metric_name text NOT NULL,
    subset_name text NOT NULL,
    value double precision NOT NULL,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (run_id, model_name, test_name, metric_name, subset_name)
);