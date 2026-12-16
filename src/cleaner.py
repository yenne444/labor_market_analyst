
import json
import re
import sqlite3

from pathlib import Path
from html import unescape

import pandas as pd


ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DATA_DIR = ROOT_DIR / "data" / "raw"
PROCESSED_DATA_DIR = ROOT_DIR / "data" / "processed"

DATABASE_PATH = PROCESSED_DATA_DIR / "labor_market.db"


def clean_html(text):
    """Удаление HTML-тегов из описания вакансии."""

    text = re.sub(r"<[^>]+>", " ", text or "")
    text = unescape(text)

    return " ".join(text.split())


def classify_profession(title):
    """Классификация вакансий по названию."""

    title = title.lower()

    patterns = {
        "Data Engineer": [
            r"data engineer",
            r"инженер данных",
        ],
        "Data Scientist": [
            r"data scientist",
            r"ml.engineer",
            r"ml.инженер",
        ],
        "BI Analyst": [
            r"\bbi.аналитик",
            r"bi analyst",
            r"power bi",
        ],
        "Product Analyst": [
            r"product analyst",
            r"продуктовый аналитик",
        ],
        "Business Analyst": [
            r"business analyst",
            r"бизнес.аналитик",
        ],
        "System Analyst": [
            r"system analyst",
            r"системный аналитик",
        ],
        "Data Analyst": [
            r"data analyst",
            r"аналитик данных",
            r"data аналитик",
            r"дата.аналитик",
        ],
    }

    for profession, expressions in patterns.items():
        if any(re.search(p, title) for p in expressions):
            return profession

    return "Other"


def normalize_skill(skill):
    """Нормализация названий навыков."""

    skill = " ".join(skill.strip().lower().split())

    aliases = {
        "ms excel": "excel",
        "microsoft excel": "excel",
        "ms power bi": "power bi",
        "microsoft power bi": "power bi",
        "python 3": "python",
        "python3": "python",
        "postgres": "postgresql",
    }

    return aliases.get(skill, skill)


def process_data():
    """Обработка вакансий и загрузка в SQLite."""

    PROCESSED_DATA_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    files = sorted(
        RAW_DATA_DIR.glob("hh_details_*.jsonl")
    )

    if not files:
        raise FileNotFoundError(
            "No detailed vacancy files found"
        )

    source_file = files[-1]

    vacancies = []
    skills = []

    with source_file.open("r", encoding="utf-8") as file:

        for line in file:

            if not line.strip():
                continue

            record = json.loads(line)
            vacancy = record["vacancy"]

            salary = vacancy.get("salary") or {}
            employer = vacancy.get("employer") or {}
            area = vacancy.get("area") or {}
            experience = vacancy.get("experience") or {}

            vacancy_id = vacancy["id"]
            title = vacancy["name"]

            vacancies.append({
                "id": vacancy_id,
                "title": title,
                "profession": classify_profession(title),
                "employer": employer.get("name"),
                "city": area.get("name"),
                "experience": experience.get("name"),
                "salary_from": salary.get("from"),
                "salary_to": salary.get("to"),
                "currency": salary.get("currency"),
                "salary_gross": salary.get("gross"),
                "description": clean_html(
                    vacancy.get("description")
                ),
                "published_at": vacancy.get("published_at"),
                "collected_at": record["collected_at"],
                "url": vacancy.get("alternate_url"),
            })

            for skill in vacancy.get("key_skills") or []:

                skill_name = normalize_skill(skill["name"])

                if skill_name:
                    skills.append({
                        "vacancy_id": vacancy_id,
                        "skill": skill_name,
                    })

    vacancies_df = pd.DataFrame(vacancies)

    if vacancies_df.empty:
        raise ValueError("No vacancies to process")

    skills_df = pd.DataFrame(
        skills,
        columns=["vacancy_id", "skill"],
    )

    vacancies_df = vacancies_df.drop_duplicates(
        subset=["id"]
    )

    skills_df = skills_df.drop_duplicates(
        subset=["vacancy_id", "skill"]
    )

    vacancies_df.to_csv(
        PROCESSED_DATA_DIR / "vacancies.csv",
        index=False,
        encoding="utf-8-sig",
    )

    skills_df.to_csv(
        PROCESSED_DATA_DIR / "skills.csv",
        index=False,
        encoding="utf-8-sig",
    )

    with sqlite3.connect(DATABASE_PATH) as connection:

        vacancies_df.to_sql(
            "vacancies",
            connection,
            if_exists="replace",
            index=False,
        )

        skills_df.to_sql(
            "skills",
            connection,
            if_exists="replace",
            index=False,
        )

    print(f"Source: {source_file.name}")
    print(f"Vacancies processed: {len(vacancies_df)}")
    print(f"Skill records: {len(skills_df)}")
    print(f"Unique skills: {skills_df['skill'].nunique()}")
    print(f"Database saved to: {DATABASE_PATH}")

    print("\nProfessions:")
    print(vacancies_df["profession"].value_counts())

    print("\nTop 10 skills:")
    print(skills_df["skill"].value_counts().head(10))


if __name__ == "__main__":
    process_data()
