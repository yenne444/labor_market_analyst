
import json
import time

from pathlib import Path
from datetime import datetime, timezone

from src.hh_client import get_vacancies


RAW_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"

MAX_RESULTS = 2000
REQUEST_DELAY = 1


def collect_vacancies(text="Data Analyst", per_page=100):
    """Сбор вакансий с поддержкой пагинации."""

    if not 1 <= per_page <= 100:
        raise ValueError("per_page must be between 1 and 100")

    RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)

    all_vacancies = []
    seen_ids = set()

    collected_at = datetime.now(timezone.utc)

    first_page = get_vacancies(
        text=text,
        per_page=per_page,
        page=0,
    )

    total_found = first_page["found"]

    total_pages = min(
        first_page["pages"],
        MAX_RESULTS // per_page,
    )

    print(f"Total vacancies found: {total_found}")
    print(f"Pages to collect: {total_pages}")

    for page in range(total_pages):

        if page == 0:
            data = first_page
        else:
            time.sleep(REQUEST_DELAY)

            data = get_vacancies(
                text=text,
                per_page=per_page,
                page=page,
            )

        if not data["items"]:
            break

        for vacancy in data["items"]:

            vacancy_id = vacancy["id"]

            if vacancy_id not in seen_ids:
                seen_ids.add(vacancy_id)
                all_vacancies.append(vacancy)

        print(
            f"Page {page + 1}/{total_pages} | "
            f"Collected: {len(all_vacancies)}"
        )

    timestamp = collected_at.strftime("%Y%m%d_%H%M%S_%f")

    file_path = RAW_DATA_DIR / f"hh_vacancies_{timestamp}.json"

    result = {
        "source": "HeadHunter",
        "search_query": text,
        "collected_at": collected_at.isoformat(),
        "found": total_found,
        "collected": len(all_vacancies),
        "items": all_vacancies,
    }

    with file_path.open("w", encoding="utf-8") as file:
        json.dump(
            result,
            file,
            ensure_ascii=False,
            indent=4,
        )

    print(f"\nTotal unique vacancies: {len(all_vacancies)}")
    print(f"Data saved to: {file_path}")

    return file_path


if __name__ == "__main__":
    collect_vacancies()
