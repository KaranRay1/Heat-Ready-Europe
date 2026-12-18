import json
import time
from datetime import date, datetime, timezone
from requests import Session
from requests.adapters import HTTPAdapter
from urllib3.util import Retry
from db import COUNTRIES, EXCLUDED_REGIONS, RAW_DIR, YEARS

BOUNDARY_FILE = "NUTS_RG_20M_2021_4326.geojson"
LABEL_FILE = "NUTS_LB_2021_4326.geojson"
WEATHER_URL = "https://archive-api.open-meteo.com/v1/archive"
WEATHER_VARIABLES = [
    "temperature_2m_max",
    "temperature_2m_min",
    "temperature_2m_mean",
    "apparent_temperature_max",
    "relative_humidity_2m_mean",
]
session = Session()
retries = Retry(total=5, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
session.mount("https://", HTTPAdapter(max_retries=retries))

def read_map(name):
    with open(RAW_DIR / name, encoding="utf-8") as file:
        data = json.load(file)
    return data["features"]

def load_regions(mongo):
    points = {}
    for item in read_map(LABEL_FILE):
        code = item["properties"]["NUTS_ID"]
        points[code] = item["geometry"]
    saved = 0
    used = 0
    for item in read_map(BOUNDARY_FILE):
        code = item["properties"]["NUTS_ID"]
        level = item["properties"]["LEVL_CODE"]
        country = item["properties"]["CNTR_CODE"]
        if level != 2 or country not in COUNTRIES:
            continue
        region = {
            "_id": code,
            "name": item["properties"]["NAME_LATN"],
            "country": country,
            "boundary": item["geometry"],
            "point": points[code],
            "in_scope": code not in EXCLUDED_REGIONS,
        }
        mongo["regions"].replace_one({"_id": code}, region, upsert=True)
        saved += 1
        used += region["in_scope"]
    mongo["regions"].create_index([("point", "2dsphere")])
    print("Regions saved:", saved)
    print("Regions used:", used)
    return saved

def download_weather(region, year):
    longitude, latitude = region["point"]["coordinates"]
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "start_date": date.fromisocalendar(year, 19, 1).isoformat(),
        "end_date": date.fromisocalendar(year, 39, 7).isoformat(),
        "daily": ",".join(WEATHER_VARIABLES),
        "timezone": "auto",
    }
    response = session.get(WEATHER_URL, params=params, timeout=30)
    response.raise_for_status()
    return response.json()

def load_weather(mongo):
    regions = list(mongo["regions"].find({"in_scope": True}).sort("_id"))
    saved = mongo["raw_weather"].distinct("_id")
    print("Weather already saved:", len(saved), "of", len(regions) * len(YEARS))
    for region in regions:
        for year in YEARS:
            key = f"{region['_id']}_{year}"
            if key in saved:
                continue
            mongo["raw_weather"].insert_one({
                "_id": key,
                "nuts_code": region["_id"],
                "year": year,
                "downloaded_at": datetime.now(timezone.utc),
                "response": download_weather(region, year),
            })
            print("Weather saved:", key)
            time.sleep(8)
    return mongo["raw_weather"].count_documents({}) 
