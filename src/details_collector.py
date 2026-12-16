import argparse
import json
import random
import time

from pathlib import Path
from datetime import datetime, timezone

import requests

from src.hh_client import get_vacancy_details


RAW_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"

REQUEST_DELAY = 1


def collect_details(limit=50):
    """Сбор подробных данных о вакансиях."""

    files = sorted(RAW_DATA_DIR.glob("hh_vacancies_*.json"))

    if not files:
        raise FileNotFoundError("No vacancy files found")

    source_file = files[-1]

    with source_file.open("r", encoding="utf-8") as file:
        data = json.load(file)

    vacancies = data["items"]

    # Воспроизводимая случайная выборка
    selected = random.Random(42).sample(
        vacancies,
        min(limit, len(vacancies)),
    )

    timestamp = datetime.now(timezone.utc).strftime(
        "%Y%m%d_%H%M%S_%f"
    )

    file_path = RAW_DATA_DIR / f"hh_details_{timestamp}.jsonl"

    collected = 0

    print(f"Source: {source_file.name}")
    print(f"Vacancies to process: {len(selected)}")

    with file_path.open("w", encoding="utf-8") as file:

        for index, vacancy in enumerate(selected, start=1):

            vacancy_id = vacancy["id"]

            try:
                details = get_vacancy_details(vacancy_id)

                record = {
                    "source_file": source_file.name,
                    "collected_at": datetime.now(
                        timezone.utc
                    ).isoformat(),
                    "vacancy": details,
                }

                file.write(
                    json.dumps(record, ensure_ascii=False) + "\n"
                )

                file.flush()

                collected += 1

                print(
                    f"[{index}/{len(selected)}] "
                    f"{details['name']} | OK"
                )

            except requests.exceptions.HTTPError as error:

                status = error.response.status_code

                print(f"Vacancy {vacancy_id}: HTTP {status}")

                if status in (401, 403, 429):
                    print("Access restriction. Collection stopped.")
                    break

            except requests.exceptions.RequestException:
                print("Network error. Collection stopped.")
                break

            time.sleep(REQUEST_DELAY)

    print(f"\nSuccessfully collected: {collected}")
    print(f"Data saved to: {file_path}")

    return file_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument("--limit", type=int, default=50)

    args = parser.parse_args()

    if args.limit < 1:
        parser.error("--limit must be positive")

    collect_details(limit=args.limit)
