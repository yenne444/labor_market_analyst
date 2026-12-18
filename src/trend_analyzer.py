"""Сравнение сопоставимых ежедневных выборок подробных вакансий HH."""

import argparse
import json
import sqlite3

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from src.cleaner import classify_profession, normalize_skill


ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT_DIR / "data" / "raw"
PROCESSED_DIR = ROOT_DIR / "data" / "processed"
DATABASE_PATH = PROCESSED_DIR / "labor_market.db"

BASELINE = "hh_details_20261216_134101_198600.jsonl"
SAMPLE_SIZE = 200

SNAPSHOT_COLUMNS = [
    "snapshot_date", "source_file", "details_file", "search_query", "vacancy_count",
]
VACANCY_COLUMNS = [
    "snapshot_date", "vacancy_id", "profession", "city", "experience",
]
SKILL_COLUMNS = ["snapshot_date", "vacancy_id", "skill"]


def read_snapshot(path, sample_size=SAMPLE_SIZE):
    """Проверка полноты снимка и подготовка записей для сравнения."""
    with path.open(encoding="utf-8") as file:
        records = [json.loads(line) for line in file if line.strip()]

    ids = {str(record["vacancy"]["id"]) for record in records}

    if len(records) != sample_size or len(ids) != sample_size:
        raise ValueError(f"Expected {sample_size} unique vacancies, got {len(ids)}")

    sources = {record["source_file"] for record in records}
    if len(sources) != 1:
        raise ValueError("Mixed source files")

    source_name = next(iter(sources))
    with (RAW_DIR / Path(source_name).name).open(encoding="utf-8") as file:
        source = json.load(file)

    query = source.get("search_query")
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Missing search query metadata")

    source_ids = {str(item["id"]) for item in source["items"]}
    if not ids.issubset(source_ids):
        raise ValueError("Details do not belong to source snapshot")

    times = [
        datetime.fromisoformat(record["collected_at"]).astimezone(timezone.utc)
        for record in records
    ]
    dates = {value.date().isoformat() for value in times}
    if len(dates) != 1:
        raise ValueError("Collection spans more than one UTC date")

    date = next(iter(dates))

    # Снимок поисковой выдачи и подробности должны быть собраны в один день.
    source_date = datetime.fromisoformat(source["collected_at"]).astimezone(
        timezone.utc
    ).date().isoformat()

    if date != source_date:
        raise ValueError("Search snapshot and details have different UTC dates")

    vacancies = []
    skills = []

    for record in records:
        vacancy = record["vacancy"]
        vacancy_id = str(vacancy["id"])
        vacancies.append({
            "snapshot_date": date,
            "vacancy_id": vacancy_id,
            "profession": classify_profession(vacancy["name"]),
            "city": (vacancy.get("area") or {}).get("name"),
            "experience": (vacancy.get("experience") or {}).get("name"),
        })

        names = {
            normalize_skill(skill["name"])
            for skill in vacancy.get("key_skills") or []
            if skill.get("name")
        }
        skills.extend({
            "snapshot_date": date,
            "vacancy_id": vacancy_id,
            "skill": name,
        } for name in sorted(names) if name)

    metadata = {
        "snapshot_date": date,
        "source_file": source_name,
        "details_file": path.name,
        "search_query": query,
        "vacancy_count": len(vacancies),
    }

    return metadata, vacancies, skills


def load_history():
    """Чтение исторических данных из SQLite без изменения базы."""
    if not DATABASE_PATH.exists():
        raise FileNotFoundError("Run src.trend_analyzer first")

    with closing(sqlite3.connect(DATABASE_PATH)) as connection:
        required = {"trend_snapshots", "trend_vacancies", "trend_skills"}
        existing = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if not required.issubset(existing):
            raise FileNotFoundError("Run src.trend_analyzer first")

        return tuple(
            pd.read_sql_query(f"SELECT * FROM {name}", connection)
            for name in ("trend_snapshots", "trend_vacancies", "trend_skills")
        )


def calculate_trends(snapshots, vacancies, skills, limit=10):
    """Доли вакансий с указанными навыками и изменение в п. п.

    Идентификаторы вакансий учитываются отдельно в каждом снимке.
    Отсутствие key_skills не трактуется как доказательство отсутствия навыка.
    """
    dates = sorted(snapshots["snapshot_date"].unique())
    vacancies = vacancies.drop_duplicates(["snapshot_date", "vacancy_id"])
    valid_skills = skills.merge(
        vacancies[["snapshot_date", "vacancy_id"]],
        on=["snapshot_date", "vacancy_id"],
        how="inner",
    ).drop_duplicates(["snapshot_date", "vacancy_id", "skill"])

    coverage = pd.DataFrame({"snapshot_date": dates})
    totals = vacancies.groupby("snapshot_date")["vacancy_id"].nunique()
    with_skills = valid_skills.groupby("snapshot_date")["vacancy_id"].nunique()
    coverage["vacancy_count"] = coverage["snapshot_date"].map(totals).fillna(0).astype(int)
    coverage["with_skills"] = coverage["snapshot_date"].map(with_skills).fillna(0).astype(int)
    coverage["skill_coverage"] = (
        100 * coverage["with_skills"] / coverage["vacancy_count"].replace(0, float("nan"))
    ).round(2)

    trend_columns = ["snapshot_date", "skill", "vacancy_count", "total_vacancies", "demand_pct"]
    change_columns = [
        "skill", "baseline_count", "latest_count",
        "baseline_pct", "latest_pct", "change_pp",
    ]

    if len(dates) < 2 or valid_skills.empty:
        return coverage, pd.DataFrame(columns=trend_columns), pd.DataFrame(columns=change_columns)

    counts = valid_skills.groupby(["skill", "snapshot_date"])["vacancy_id"].nunique().unstack(fill_value=0)
    counts = counts.reindex(columns=dates, fill_value=0)
    denominators = totals.reindex(dates).astype(float).replace(0, float("nan"))
    shares = counts.div(denominators, axis="columns") * 100

    # Выбор навыков по максимальной доле в любом из сравниваемых снимков.
    # Так новые и исчезающие навыки не теряются из-за отбора по одной дате.
    ranked = shares.max(axis=1).sort_index().sort_values(
        ascending=False, kind="stable"
    ).head(limit).index

    rows = []
    for skill in ranked:
        for date in dates:
            rows.append({
                "snapshot_date": date,
                "skill": skill,
                "vacancy_count": int(counts.loc[skill, date]),
                "total_vacancies": int(totals.get(date, 0)),
                "demand_pct": round(float(shares.loc[skill, date]), 2),
            })

    changes = pd.DataFrame({
        "skill": ranked,
        "baseline_count": counts.loc[ranked, dates[0]].to_numpy(),
        "latest_count": counts.loc[ranked, dates[-1]].to_numpy(),
        "baseline_pct": shares.loc[ranked, dates[0]].to_numpy(),
        "latest_pct": shares.loc[ranked, dates[-1]].to_numpy(),
        "change_pp": (
            shares.loc[ranked, dates[-1]] - shares.loc[ranked, dates[0]]
        ).to_numpy(),
    }).round(2)

    return coverage, pd.DataFrame(rows, columns=trend_columns), changes


def build_history(baseline=BASELINE, sample_size=SAMPLE_SIZE):
    if not DATABASE_PATH.exists():
        raise FileNotFoundError("Run src.cleaner first")

    baseline_path = RAW_DIR / baseline
    first = read_snapshot(baseline_path, sample_size)
    first_date = first[0]["snapshot_date"]
    query = first[0]["search_query"].strip().casefold()

    by_date = {first_date: first}

    for path in sorted(RAW_DIR.glob("hh_details_*.jsonl")):
        if path == baseline_path:
            continue
        try:
            snapshot = read_snapshot(path, sample_size)
            meta = snapshot[0]
            if meta["search_query"].strip().casefold() != query:
                raise ValueError("Different search query")
            if meta["snapshot_date"] <= first_date:
                continue
            # При нескольких сборах за дату берём последний полный снимок.
            by_date[meta["snapshot_date"]] = snapshot
        except (ValueError, KeyError, TypeError, OSError) as exc:
            print(f"Skipped {path.name}: {exc}")

    if len(by_date) < 2:
        raise ValueError(
            "Need a second complete snapshot of the same search query "
            "on a different UTC date. Existing history has not been changed."
        )

    selected = [by_date[date] for date in sorted(by_date)]
    snapshots = pd.DataFrame([s[0] for s in selected], columns=SNAPSHOT_COLUMNS)
    vacancies = pd.DataFrame(
        [row for s in selected for row in s[1]], columns=VACANCY_COLUMNS,
    )
    skills = pd.DataFrame(
        [row for s in selected for row in s[2]], columns=SKILL_COLUMNS,
    )

    coverage, trends, changes = calculate_trends(
        snapshots, vacancies, skills, limit=max(1, skills["skill"].nunique()),
    )

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATABASE_PATH)) as connection:
        for name, data in (
            ("trend_snapshots", snapshots),
            ("trend_vacancies", vacancies),
            ("trend_skills", skills),
        ):
            data.to_sql(name, connection, if_exists="replace", index=False)
        connection.commit()

    coverage.to_csv(PROCESSED_DIR / "trend_coverage.csv", index=False, encoding="utf-8-sig")
    trends.to_csv(PROCESSED_DIR / "trend_skill_demand.csv", index=False, encoding="utf-8-sig")
    changes.to_csv(PROCESSED_DIR / "trend_skill_changes.csv", index=False, encoding="utf-8-sig")

    print("\nHistory built successfully!")
    print(f"Search query: {first[0]['search_query']}")
    print(f"Snapshots: {len(snapshots)}")
    print(f"Vacancy observations: {len(vacancies)}")
    print("\nCoverage by snapshot:")
    print(coverage.to_string(index=False))
    print("\nLargest observed changes (percentage points):")
    print(changes.loc[changes["change_pp"].abs().nlargest(10).index].to_string(index=False))
    print(f"Database: {DATABASE_PATH}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", default=BASELINE)
    parser.add_argument("--sample-size", type=int, default=SAMPLE_SIZE)
    args = parser.parse_args()
    if args.sample_size < 1:
        parser.error("--sample-size must be positive")
    build_history(args.baseline, args.sample_size)
