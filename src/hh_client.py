
import os

import requests
from dotenv import load_dotenv, set_key

load_dotenv()

BASE_URL = "https://api.hh.ru"

CLIENT_ID = os.getenv("HH_CLIENT_ID")
CLIENT_SECRET = os.getenv("HH_CLIENT_SECRET")
USER_AGENT = os.getenv("HH_USER_AGENT")
ACCESS_TOKEN = os.getenv("HH_ACCESS_TOKEN")


def get_access_token():
    """Получение токена приложения HeadHunter."""

    global ACCESS_TOKEN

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

    # Сохраняем токен в файле .env
    set_key(".env", "HH_ACCESS_TOKEN", token)

    # Сохраняем токен в памяти программы
    ACCESS_TOKEN = token

    return token


def get_vacancies(text="Data Analyst", per_page=10, page=0):
    """Получение списка вакансий с поддержкой пагинации."""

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
            "page": page,
        },
        timeout=30,
    )

    response.raise_for_status()

    return response.json()

def get_vacancy_details(vacancy_id):
    """Получение подробной информации о вакансии."""

    token = get_access_token()

    response = requests.get(
        f"{BASE_URL}/vacancies/{vacancy_id}",
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": USER_AGENT,
        },
        timeout=30,
    )

    response.raise_for_status()

    return response.json()

if __name__ == "__main__":
    data = get_vacancies()

    print("Connection successful!")
    print(f"Total vacancies found: {data['found']}")
    print(f"Total pages: {data['pages']}")
    print(f"Current page: {data['page']}")
    print(f"Vacancies received: {len(data['items'])}")

    for index, vacancy in enumerate(data["items"], start=1):
        print(f"{index}. {vacancy['name']}")
