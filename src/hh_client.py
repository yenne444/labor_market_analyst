
import os

import requests
from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://api.hh.ru"

CLIENT_ID = os.getenv("HH_CLIENT_ID")
CLIENT_SECRET = os.getenv("HH_CLIENT_SECRET")
USER_AGENT = os.getenv("HH_USER_AGENT")
ACCESS_TOKEN = os.getenv("HH_ACCESS_TOKEN")


def get_access_token():
    """Получение токена приложения HeadHunter."""

    if ACCESS_TOKEN:
        return ACCESS_TOKEN

    if not CLIENT_ID or not CLIENT_SECRET:
        raise ValueError("HeadHunter credentials are missing")

    response = requests.post(
        f"{BASE_URL}/token",
        data={
            "grant_type": "client_credentials",
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
        },
        headers={"User-Agent": USER_AGENT},
        timeout=30,
    )

    response.raise_for_status()

    token = response.json()["access_token"]

    # Сохраняем токен локально для повторного использования
    from dotenv import set_key

    set_key(".env", "HH_ACCESS_TOKEN", token)

    return token


def get_vacancies(text="Data Analyst", per_page=10):
    """Получение списка вакансий."""

    token = get_access_token()

    response = requests.get(
        f"{BASE_URL}/vacancies",
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": USER_AGENT,
        },
        params={
            "text": text,
            "per_page": per_page,
            "page": 0,
        },
        timeout=30,
    )

    response.raise_for_status()

    return response.json()


if __name__ == "__main__":
    data = get_vacancies()

    print("Connection successful!")
    print(f"Total vacancies found: {data['found']}")
    print(f"Vacancies received: {len(data['items'])}")

    for index, vacancy in enumerate(data["items"], start=1):
        print(f"{index}. {vacancy['name']}")
