import re
from datetime import datetime, timezone
import requests
from db import run_parts

OLLAMA_URL = "http://localhost:11434"
MODEL = "llama3.1:8b"
AGES = {"Y_GE80": "aged 80 and over", "Y60-79": "aged 60-79"}
WARNING = "This is an estimate, not proof that heat caused the deaths."
RULES = (
    "Write 3 short and simple sentences about one region for a health planner. "
    "Use only the facts you are given and copy every number and name exactly. "
    "Sentence 1: start with 'For people aged', then the age, then 'in' and the region, then "
    "'the model expects', then the number of extra deaths in a hot week, and then how many "
    "percent more that is than in a typical week. Always use both numbers. "
    "Sentence 2: say that the region ranks X of Y regions. Rank 1 is the most sensitive. "
    f"Sentence 3: write exactly '{WARNING}' "
    "Do not give advice. Do not use lists or headings."
)

def check_ollama():
    try:
        requests.get(OLLAMA_URL, timeout=5)
    except requests.ConnectionError:
        raise RuntimeError("Ollama is not running. Open the Ollama app first")

def region_facts(score, total):
    return {
        "region": score["region_name"].replace("’", "'"),
        "age group": "people " + AGES[score["age_group"]],
        "more deaths in a hot week than in a typical week": f"{round(score['pct_effect'], 1):g}%",
        "extra deaths in a hot week": f"{round(score['extra_deaths_per_hot_week'], 1):g}",
        "rank": f"{score['rank']} of {total} regions",
    }

def fixed_text(facts):
    region, people, percent, deaths, rank = facts.values()
    return (
        f"For {people} in {region}, the model expects {percent} more deaths in a hot week than "
        f"in a typical week, about {deaths} extra deaths. The region ranks {rank}. {WARNING}"
    )

def find_problem(text, facts):
    numbers = re.findall(r"\d+(?:\.\d+)?", str(facts))
    for number in re.findall(r"\d+(?:\.\d+)?", text):
        if number not in numbers:
            return f"the number {number} is not in the facts"
    region, people, percent, deaths, rank = facts.values()
    for words in [region, people[7:], percent, deaths, rank, "model expects", WARNING]:
        if words not in text:
            return f"the words '{words}' are missing"
    if "caus" in text.replace(WARNING, ""):
        return "it says that heat causes deaths"
    return None

def ask_model(facts, problem):
    messages = [
        {"role": "system", "content": RULES},
        {"role": "user", "content": str(facts)},
    ]
    if problem:
        messages.append({"role": "user", "content": f"Write it again, because {problem}."})
    response = requests.post(OLLAMA_URL + "/api/chat", timeout=120, json={
        "model": MODEL,
        "messages": messages,
        "stream": False,
        "options": {"temperature": 0, "seed": 42},
    })
    response.raise_for_status()
    text = response.json()["message"]["content"].replace("’", "'")
    return " ".join(text.split())

def write_text(facts):
    problem = None
    for attempt in range(2):
        text = ask_model(facts, problem)
        problem = find_problem(text, facts)
        if problem is None:
            return text, MODEL
    print("Fixed text used for", facts["region"], "because", problem)
    return fixed_text(facts), "fixed text"

def write_briefings(mongo):
    check_ollama()
    documents = []
    for age_group in AGES:
        scores = list(mongo["heat_sensitivity"].find({"age_group": age_group}).sort("rank"))
        for score in scores:
            facts = region_facts(score, len(scores))
            text, source = write_text(facts)
            documents.append({
                "_id": score["_id"],
                "text": text,
                "source": source,
                "facts": facts,
                "created_at": datetime.now(timezone.utc),
            })
        print("Briefings written:", len(documents))
    mongo["ai_briefings"].delete_many({})
    mongo["ai_briefings"].insert_many(documents)
    return len(documents)

if __name__ == "__main__":
    run_parts({"briefing": write_briefings})