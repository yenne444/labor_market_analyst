
import json
from pathlib import Path
from datetime import datetime, timezone

from src.hh_client import get_vacancies


RAW_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"


def collect_vacancies(text="Data Analyst", per_page=100):
    """Сбор и сохранение вакансий HeadHunter."""

    RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)

    data = get_vacancies(
        text=text,
        per_page=per_page,
    )

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    file_path = RAW_DATA_DIR / f"hh_vacancies_{timestamp}.json"

    with file_path.open("w", encoding="utf-8") as file:
        json.dump(
            data,
            file,
            ensure_ascii=False,
            indent=4,
        )

    print(f"Total vacancies found: {data['found']}")
    print(f"Vacancies collected: {len(data['items'])}")
    print(f"Data saved to: {file_path}")

    return file_path


if __name__ == "__main__":
    collect_vacancies()
