
import sqlite3

from pathlib import Path
from contextlib import closing

import pandas as pd


ROOT_DIR = Path(__file__).resolve().parents[1]
PROCESSED_DIR = ROOT_DIR / "data" / "processed"
DATABASE_PATH = PROCESSED_DIR / "labor_market.db"


def load_data():
    """Загрузка аналитических данных из SQLite."""

    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            "Database not found. Run src.cleaner first."
        )

    with closing(sqlite3.connect(DATABASE_PATH)) as connection:

        vacancies = pd.read_sql_query(
            "SELECT * FROM vacancies",
            connection,
        )

        skills = pd.read_sql_query(
            "SELECT * FROM skills",
            connection,
        )

        mapping = pd.read_sql_query(
            "SELECT * FROM vacancy_onet_mapping",
            connection,
        )

        matches = pd.read_sql_query(
            "SELECT * FROM onet_skill_matches",
            connection,
        )

    return vacancies, skills, mapping, matches


def filter_skills(vacancies, skills):
    """Отбор навыков для выбранных вакансий."""

    return skills[
        skills["vacancy_id"].isin(vacancies["id"])
    ].copy()


def get_summary(vacancies, skills, mapping, matches):
    """Расчёт основных показателей проекта."""

    total = vacancies["id"].nunique()

    skills = filter_skills(vacancies, skills)

    mapping = mapping[
        mapping["id"].isin(vacancies["id"])
    ]

    matches = matches[
        matches["vacancy_id"].isin(vacancies["id"])
    ]

    mapped = mapping.loc[
        mapping["onet_code"].notna(), "id"
    ].nunique()

    with_skills = skills["vacancy_id"].nunique()

    salary_from = pd.to_numeric(
        vacancies["salary_from"],
        errors="coerce",
    )

    salary_to = pd.to_numeric(
        vacancies["salary_to"],
        errors="coerce",
    )

    salary_mask = (
        salary_from.notna()
        | salary_to.notna()
    )

    with_salary = int(salary_mask.sum())

    monthly_salary_count = len(
        prepare_salary_data(vacancies)
    )

    return {
        "total_vacancies": int(total),

        "unique_skills": int(
            skills["skill"].nunique()
        ),

        "skill_records": int(len(skills)),

        "unique_employers": int(
            vacancies["employer"].nunique()
        ),

        "unique_cities": int(
            vacancies["city"].nunique()
        ),

        "vacancies_with_skills": int(with_skills),

        "vacancies_with_salary": with_salary,

        "vacancies_with_monthly_salary":
            int(monthly_salary_count),

        "mapped_vacancies": int(mapped),

        "technology_matches": int(len(matches)),

        "mapping_rate": round(
            mapped / total * 100, 2
        ) if total else 0,

        "skill_coverage": round(
            with_skills / total * 100, 2
        ) if total else 0,

        "salary_coverage": round(
            with_salary / total * 100, 2
        ) if total else 0,
    }


def top_skills(vacancies, skills, limit=20):
    """Рейтинг профессиональных навыков."""

    selected = filter_skills(vacancies, skills)

    result = (
        selected.groupby("skill")["vacancy_id"]
        .nunique()
        .reset_index(name="vacancy_count")
        .sort_values(
            ["vacancy_count", "skill"],
            ascending=[False, True],
        )
        .head(limit)
        .reset_index(drop=True)
    )

    total = vacancies["id"].nunique()

    result["demand_pct"] = (
        result["vacancy_count"] / total * 100
    ).round(2) if total else 0

    return result


def profession_distribution(vacancies):
    """Распределение вакансий по профессиям."""

    return (
        vacancies.groupby("profession")["id"]
        .nunique()
        .reset_index(name="vacancy_count")
        .sort_values(
            "vacancy_count",
            ascending=False,
        )
        .reset_index(drop=True)
    )


def experience_distribution(vacancies):
    """Распределение требований к опыту работы."""

    data = vacancies.copy()

    data["experience"] = data["experience"].fillna(
        "Not specified"
    )

    return (
        data.groupby("experience")["id"]
        .nunique()
        .reset_index(name="vacancy_count")
        .sort_values(
            "vacancy_count",
            ascending=False,
        )
        .reset_index(drop=True)
    )


def city_distribution(vacancies, limit=15):
    """Географическое распределение вакансий."""

    return (
        vacancies.groupby("city")["id"]
        .nunique()
        .reset_index(name="vacancy_count")
        .sort_values(
            "vacancy_count",
            ascending=False,
        )
        .head(limit)
        .reset_index(drop=True)
    )


def prepare_salary_data(vacancies):
    """Подготовка корректных месячных зарплат."""

    data = vacancies.copy()

    data["salary_from"] = pd.to_numeric(
        data["salary_from"],
        errors="coerce",
    )

    data["salary_to"] = pd.to_numeric(
        data["salary_to"],
        errors="coerce",
    )

    # Исключаем немесячные зарплаты
    # и зарплаты с неизвестным периодом оплаты.

    data = data[
        data["salary_mode"] == "MONTH"
    ].copy()

    # Отрицательные и нулевые значения
    # не используем в расчётах.

    data["salary_from"] = data["salary_from"].where(
        data["salary_from"] > 0
    )

    data["salary_to"] = data["salary_to"].where(
        data["salary_to"] > 0
    )

    # Исключаем некорректные диапазоны.

    invalid_range = (
        data["salary_from"].notna()
        & data["salary_to"].notna()
        & (data["salary_from"] > data["salary_to"])
    )

    data = data[~invalid_range].copy()

    # Если указаны обе границы,
    # рассчитываем среднее значение.
    # Если указана одна — используем её.

    data["salary_estimate"] = data[
        ["salary_from", "salary_to"]
    ].mean(axis=1)

    data = data.dropna(
        subset=[
            "salary_estimate",
            "currency",
        ]
    )

    data = data[
        data["salary_estimate"] > 0
    ].copy()

    # Отдельно анализируем зарплаты
    # до и после вычета налогов.

    data["salary_type"] = (
        data["salary_gross"]
        .map({
            1: "Gross",
            0: "Net",
        })
        .fillna("Unknown")
    )

    return data


def salary_statistics(vacancies):
    """Статистика месячных зарплат по профессиям."""

    data = prepare_salary_data(vacancies)

    result = (
        data.groupby(
            [
                "profession",
                "currency",
                "salary_type",
            ]
        )["salary_estimate"]
        .agg(
            vacancy_count="count",
            mean_salary="mean",
            median_salary="median",
            min_salary="min",
            max_salary="max",
        )
        .reset_index()
    )

    salary_columns = [
        "mean_salary",
        "median_salary",
        "min_salary",
        "max_salary",
    ]

    result[salary_columns] = (
        result[salary_columns].round(2)
    )

    return result.sort_values(
        "vacancy_count",
        ascending=False,
    ).reset_index(drop=True)


def skills_by_profession(vacancies, skills, limit=10):
    """Наиболее востребованные навыки каждой профессии."""

    results = []

    for profession, group in vacancies.groupby(
        "profession"
    ):

        ranking = top_skills(
            group,
            skills,
            limit=limit,
        )

        ranking.insert(
            0,
            "profession",
            profession,
        )

        results.append(ranking)

    if not results:

        return pd.DataFrame(
            columns=[
                "profession",
                "skill",
                "vacancy_count",
                "demand_pct",
            ]
        )

    return pd.concat(
        results,
        ignore_index=True,
    )


def onet_comparison(vacancies, skills, mapping, matches):
    """Сравнение навыков HH с технологиями O*NET."""

    mapped_ids = mapping.loc[
        mapping["onet_code"].notna(), "id"
    ]

    mapped_vacancies = vacancies[
        vacancies["id"].isin(mapped_ids)
    ]

    selected_skills = filter_skills(
        mapped_vacancies,
        skills,
    )

    selected_matches = matches[
        matches["vacancy_id"].isin(
            mapped_vacancies["id"]
        )
    ]

    hh_counts = (
        selected_skills.groupby("skill")["vacancy_id"]
        .nunique()
        .reset_index(name="hh_vacancies")
    )

    match_counts = (
        selected_matches.groupby("hh_skill")["vacancy_id"]
        .nunique()
        .reset_index(name="matched_vacancies")
        .rename(columns={"hh_skill": "skill"})
    )

    result = hh_counts.merge(
        match_counts,
        on="skill",
        how="left",
    )

    result["matched_vacancies"] = (
        result["matched_vacancies"]
        .fillna(0)
        .astype(int)
    )

    result["match_pct"] = (
        result["matched_vacancies"]
        / result["hh_vacancies"]
        * 100
    ).round(2)

    return result.sort_values(
        ["hh_vacancies", "matched_vacancies"],
        ascending=False,
    ).reset_index(drop=True)


def run_analysis():
    """Выполнение и сохранение результатов анализа."""

    vacancies, skills, mapping, matches = load_data()

    summary = get_summary(
        vacancies,
        skills,
        mapping,
        matches,
    )

    reports = {
        "analytics_summary": pd.DataFrame(
            [summary]
        ),

        "analytics_top_skills": top_skills(
            vacancies,
            skills,
        ),

        "analytics_professions": profession_distribution(
            vacancies
        ),

        "analytics_experience": experience_distribution(
            vacancies
        ),

        "analytics_cities": city_distribution(
            vacancies
        ),

        "analytics_salaries": salary_statistics(
            vacancies
        ),

        "analytics_skills_by_profession":
            skills_by_profession(
                vacancies,
                skills,
            ),

        "analytics_onet_comparison": onet_comparison(
            vacancies,
            skills,
            mapping,
            matches,
        ),
    }

    with closing(sqlite3.connect(DATABASE_PATH)) as connection:

        for name, dataframe in reports.items():

            dataframe.to_sql(
                name,
                connection,
                if_exists="replace",
                index=False,
            )

            dataframe.to_csv(
                PROCESSED_DIR / f"{name}.csv",
                index=False,
                encoding="utf-8-sig",
            )

        connection.commit()

    print("Analytics completed successfully!")

    print("\nSUMMARY")

    for key, value in summary.items():
        print(f"{key}: {value}")

    print("\nTOP 10 SKILLS")

    print(
        reports["analytics_top_skills"]
        .head(10)
        .to_string(index=False)
    )

    print("\nPROFESSIONS")

    print(
        reports["analytics_professions"]
        .to_string(index=False)
    )

    print("\nSALARY STATISTICS")

    if reports["analytics_salaries"].empty:

        print(
            "No valid monthly salary data available."
        )

    else:

        print(
            reports["analytics_salaries"]
            .to_string(index=False)
        )

        print(
            "\nVacancies included in salary analysis:",
            reports["analytics_salaries"][
                "vacancy_count"
            ].sum(),
        )

    print("\nO*NET COMPARISON")

    print(
        reports["analytics_onet_comparison"]
        .head(10)
        .to_string(index=False)
    )

    print(f"\nReports generated: {len(reports)}")
    print(f"Database: {DATABASE_PATH}")


if __name__ == "__main__":
    run_analysis()
