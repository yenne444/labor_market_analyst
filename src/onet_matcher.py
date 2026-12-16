
import re
import sqlite3

from pathlib import Path

import pandas as pd


ROOT_DIR = Path(__file__).resolve().parents[1]

ONET_DIR = ROOT_DIR / "data" / "reference" / "onet"

PROCESSED_DIR = ROOT_DIR / "data" / "processed"

DATABASE_PATH = PROCESSED_DIR / "labor_market.db"


PROFESSION_MAPPING = {
    "Data Analyst": "15-2051.01",
    "BI Analyst": "15-2051.01",
    "Data Engineer": "15-1243.01",
    "Data Scientist": "15-2051.00",
    "Product Analyst": "13-1161.00",
    "Business Analyst": "13-1111.00",
    "System Analyst": "15-1211.00",
}


TECHNOLOGY_ALIASES = {
    "python": ["python"],
    "sql": ["sql", "structured query language"],
    "excel": ["excel"],
    "power bi": ["power bi", "powerbi"],
    "tableau": ["tableau"],
    "postgresql": ["postgresql", "postgres"],
    "clickhouse": ["clickhouse"],
    "apache airflow": ["airflow"],
    "apache spark": ["spark"],
    "airflow": ["airflow"],
    "spark": ["spark"],
    "pandas": ["pandas"],
    "numpy": ["numpy"],
    "docker": ["docker"],
    "kubernetes": ["kubernetes"],
}


def normalize_text(text):
    """Нормализация текста для сравнения."""

    return " ".join(str(text).lower().strip().split())


def technology_matches(skill, technology):
    """Проверка соответствия навыка технологии O*NET."""

    skill = normalize_text(skill)
    technology = normalize_text(technology)

    if not skill:
        return False

    aliases = TECHNOLOGY_ALIASES.get(skill, [skill])

    for alias in aliases:

        pattern = r"(?<!\w)" + re.escape(alias) + r"(?!\w)"

        if re.search(pattern, technology):
            return True

    return False


def load_onet_data():
    """Загрузка четырёх справочников O*NET."""

    occupations = pd.read_csv(
        ONET_DIR / "occupation_data.csv"
    )

    software = pd.read_csv(
        ONET_DIR / "software_skills.csv"
    )

    essential = pd.read_csv(
        ONET_DIR / "essential_skills.csv"
    )

    transferable = pd.read_csv(
        ONET_DIR / "transferable_skills.csv"
    )

    print("O*NET data loaded successfully")
    print(f"Occupations: {len(occupations)}")
    print(f"Software records: {len(software)}")
    print(f"Essential skill records: {len(essential)}")
    print(f"Transferable skill records: {len(transferable)}")

    return occupations, software, essential, transferable


def integrate_onet():
    """Интеграция данных HeadHunter и O*NET."""

    if not DATABASE_PATH.exists():
        raise FileNotFoundError(
            "Database not found. Run src.cleaner first."
        )

    occupations, software, essential, transferable = (
        load_onet_data()
    )

    code_column = "O*NET-SOC Code"

    mapping = pd.DataFrame(
        list(PROFESSION_MAPPING.items()),
        columns=["profession", "onet_code"],
    )

    # Проверяем наличие кодов в скачанном справочнике
    missing_codes = set(mapping["onet_code"]) - set(
        occupations[code_column]
    )

    if missing_codes:
        raise ValueError(f"Unknown O*NET codes: {missing_codes}")

    occupation_reference = occupations[
        [code_column, "Title", "Description"]
    ].rename(columns={
        code_column: "onet_code",
        "Title": "onet_title",
        "Description": "onet_description",
    })

    mapping = mapping.merge(
        occupation_reference,
        on="onet_code",
        how="left",
    )

    codes = mapping["onet_code"].unique()

    # Отбираем технологии соответствующих профессий
    software = software[
        software[code_column].isin(codes)
    ].copy()

    software = software.rename(columns={
        code_column: "onet_code",
        "Title": "onet_title",
        "Workplace Example": "technology",
        "Element Name": "category",
        "Hot Technology": "hot_technology",
        "In Demand": "in_demand",
    })

    software = software[[
        "onet_code",
        "onet_title",
        "technology",
        "category",
        "hot_technology",
        "in_demand",
    ]].dropna(subset=["technology"]).drop_duplicates()

    # Объединяем общие профессиональные навыки
    essential["skill_type"] = "Essential"
    transferable["skill_type"] = "Transferable"

    reference_skills = pd.concat(
        [essential, transferable],
        ignore_index=True,
    )

    reference_skills = reference_skills[
        reference_skills[code_column].isin(codes)
    ].copy()

    reference_skills = reference_skills.rename(columns={
        code_column: "onet_code",
        "Title": "onet_title",
        "Element Name": "skill",
        "Scale ID": "scale_id",
        "Scale Name": "scale_name",
        "Data Value": "value",
        "Recommend Suppress": "recommend_suppress",
        "Not Relevant": "not_relevant",
    })

    reference_skills = reference_skills[[
        "onet_code",
        "onet_title",
        "skill",
        "skill_type",
        "scale_id",
        "scale_name",
        "value",
        "recommend_suppress",
        "not_relevant",
    ]].drop_duplicates()

    with sqlite3.connect(DATABASE_PATH) as connection:

        vacancies = pd.read_sql_query(
            "SELECT * FROM vacancies",
            connection,
        )

        hh_skills = pd.read_sql_query(
            "SELECT * FROM skills",
            connection,
        )

        # Сопоставляем вакансии с профессиями O*NET
        mapped_vacancies = vacancies[
            ["id", "title", "profession"]
        ].merge(
            mapping,
            on="profession",
            how="left",
        )

        # Добавляем к навыкам коды профессий
        vacancy_skills = hh_skills.merge(
            mapped_vacancies[["id", "onet_code"]],
            left_on="vacancy_id",
            right_on="id",
            how="inner",
        )

        vacancy_skills = vacancy_skills.dropna(
            subset=["onet_code"]
        )

        matches = []

        # Сравниваем навыки только внутри соответствующей профессии
        for row in vacancy_skills.itertuples(index=False):

            candidates = software[
                software["onet_code"] == row.onet_code
            ]

            for technology in candidates.itertuples(index=False):

                if technology_matches(
                    row.skill,
                    technology.technology,
                ):

                    matches.append({
                        "vacancy_id": row.vacancy_id,
                        "onet_code": row.onet_code,
                        "hh_skill": row.skill,
                        "onet_technology": technology.technology,
                        "match_method": "rule_based",
                    })

        matches_df = pd.DataFrame(
            matches,
            columns=[
                "vacancy_id",
                "onet_code",
                "hh_skill",
                "onet_technology",
                "match_method",
            ],
        ).drop_duplicates()

        tables = {
            "onet_occupations": occupation_reference,
            "onet_profession_mapping": mapping,
            "onet_software": software,
            "onet_skills": reference_skills,
            "vacancy_onet_mapping": mapped_vacancies,
            "onet_skill_matches": matches_df,
        }

        for table_name, dataframe in tables.items():

            dataframe.to_sql(
                table_name,
                connection,
                if_exists="replace",
                index=False,
            )

    matches_df.to_csv(
        PROCESSED_DIR / "onet_skill_matches.csv",
        index=False,
        encoding="utf-8-sig",
    )

    matched_count = mapped_vacancies["onet_code"].notna().sum()

    print("\nIntegration completed!")
    print(f"Total vacancies: {len(vacancies)}")
    print(f"Mapped vacancies: {matched_count}")
    print(f"Unmapped vacancies: {len(vacancies) - matched_count}")
    print(f"O*NET software records: {len(software)}")
    print(f"O*NET skill records: {len(reference_skills)}")
    print(f"Technology matches: {len(matches_df)}")

    print("\nProfession mapping:")

    print(
        mapping[
            ["profession", "onet_code", "onet_title"]
        ].to_string(index=False)
    )

    if not matches_df.empty:

        print("\nTop matched skills:")

        print(
            matches_df[
                ["vacancy_id", "hh_skill"]
            ].drop_duplicates()["hh_skill"]
            .value_counts()
            .head(10)
        )

    print(f"\nDatabase: {DATABASE_PATH}")


if __name__ == "__main__":
    integrate_onet()
