import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st


ROOT_DIR = Path(__file__).resolve().parents[1]

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.analyzer import (
    load_data,
    get_summary,
    top_skills,
    profession_distribution,
    experience_distribution,
    city_distribution,
    salary_statistics,
    skills_by_profession,
    onet_comparison,
)


from src.trend_analyzer import load_history, calculate_trends


st.set_page_config(
    page_title="Labor Market Analyst",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_data
def get_data():
    vacancies, skills, mapping, matches = load_data()

    # Совместимость с ранее созданной базой данных.
    vacancies = vacancies.copy()
    vacancies["currency"] = vacancies["currency"].replace({"RUR": "RUB"})

    return vacancies, skills, mapping, matches


st.title("Labor Market Analyst")
st.markdown(
    "Анализ и визуализация профессиональных требований рынка труда "
    "на основе данных HeadHunter и O*NET."
)

try:
    vacancies, skills, mapping, matches = get_data()
except Exception as error:
    st.error(f"Ошибка загрузки данных: {error}")
    st.info("Выполните src.cleaner, src.onet_matcher и src.analyzer перед запуском.")
    st.stop()


# Боковая панель и фильтры

st.sidebar.header("Фильтры")

selected_professions = st.sidebar.multiselect(
    "Профессия",
    options=sorted(vacancies["profession"].dropna().unique()),
    default=[],
    placeholder="Все профессии",
)

selected_cities = st.sidebar.multiselect(
    "Город / регион",
    options=sorted(vacancies["city"].dropna().unique()),
    default=[],
    placeholder="Все города",
)

selected_experience = st.sidebar.multiselect(
    "Опыт работы",
    options=sorted(vacancies["experience"].dropna().unique()),
    default=[],
    placeholder="Любой опыт",
)

exclude_other = st.sidebar.checkbox("Исключить категорию Other", value=False)

top_n = st.sidebar.slider(
    "Количество навыков в рейтинге",
    min_value=5,
    max_value=30,
    value=15,
    step=5,
)

if st.sidebar.button("Обновить данные"):
    st.cache_data.clear()
    st.rerun()

filtered = vacancies.copy()

if selected_professions:
    filtered = filtered[filtered["profession"].isin(selected_professions)]

if selected_cities:
    filtered = filtered[filtered["city"].isin(selected_cities)]

if selected_experience:
    filtered = filtered[filtered["experience"].isin(selected_experience)]

if exclude_other:
    filtered = filtered[filtered["profession"] != "Other"]

if filtered.empty:
    st.warning("По выбранным фильтрам вакансии не найдены.")
    st.stop()

summary = get_summary(filtered, skills, mapping, matches)

st.sidebar.metric("Вакансий в выборке", summary["total_vacancies"])
st.sidebar.caption("Пустой список фильтра означает выбор всех значений.")
st.sidebar.markdown("---")
st.sidebar.caption("Источники: HeadHunter API и O*NET Database.")


# Основные показатели

col1, col2, col3, col4 = st.columns(4)
col1.metric("Вакансии", summary["total_vacancies"])
col2.metric("Уникальные навыки", summary["unique_skills"])
col3.metric("Работодатели", summary["unique_employers"])
col4.metric("Сопоставлено с O*NET", f'{summary["mapping_rate"]:.1f}%')

overview, skills_tab, salary_tab, onet_tab, data_tab, trend_tab = st.tabs([
    "Обзор", "Навыки", "Зарплаты и опыт", "HeadHunter и O*NET", "Данные", "Тренды",
])


# 1. Обзор

with overview:
    st.header("Обзор рынка труда")
    left, right = st.columns(2)

    with left:
        professions_df = profession_distribution(filtered)
        fig = px.bar(
            professions_df,
            x="vacancy_count",
            y="profession",
            orientation="h",
            title="Распределение вакансий по профессиям",
            color="vacancy_count",
            color_continuous_scale="Blues",
            labels={"vacancy_count": "Вакансии", "profession": "Профессия"},
        )
        fig.update_layout(
            yaxis={"categoryorder": "total ascending"},
            coloraxis_showscale=False,
        )
        st.plotly_chart(fig, width="stretch", key="overview_professions")

    with right:
        cities_df = city_distribution(filtered)
        if not cities_df.empty:
            fig = px.bar(
                cities_df,
                x="vacancy_count",
                y="city",
                orientation="h",
                title="География вакансий",
                labels={"vacancy_count": "Вакансии", "city": "Город / регион"},
            )
            fig.update_layout(yaxis={"categoryorder": "total ascending"})
            st.plotly_chart(fig, width="stretch", key="overview_cities")

    st.subheader("Качество и полнота данных")
    a, b, c = st.columns(3)
    a.metric("Вакансии с навыками", f'{summary["skill_coverage"]:.1f}%')
    b.metric("Вакансии с зарплатой", f'{summary["salary_coverage"]:.1f}%')
    c.metric("Записи о навыках", summary["skill_records"])

    st.caption("Результаты характеризуют собранную выборку, а не весь рынок труда.")


# 2. Профессиональные навыки

with skills_tab:
    st.header("Востребованность навыков")
    ranking = top_skills(filtered, skills, limit=top_n)

    if ranking.empty:
        st.info("В выбранных вакансиях навыки не указаны.")
    else:
        fig = px.bar(
            ranking,
            x="demand_pct",
            y="skill",
            orientation="h",
            text="demand_pct",
            color="demand_pct",
            color_continuous_scale="Blues",
            title="Наиболее востребованные навыки",
            labels={
                "skill": "Навык",
                "demand_pct": "Доля вакансий, %",
                "vacancy_count": "Количество вакансий",
            },
            hover_data=["vacancy_count"],
        )
        fig.update_traces(
            texttemplate="%{text:.1f}%",
            textposition="outside",
            cliponaxis=False,
        )
        fig.update_layout(
            yaxis={"categoryorder": "total ascending"},
            coloraxis_showscale=False,
            height=max(450, top_n * 30),
        )
        st.plotly_chart(fig, width="stretch", key="skills_ranking")
        st.dataframe(
            ranking,
            width="stretch",
            hide_index=True,
            column_config={
                "skill": "Навык",
                "vacancy_count": "Количество вакансий",
                "demand_pct": st.column_config.NumberColumn(
                    "Востребованность, %", format="%.2f",
                ),
            },
        )

    st.caption(
        "Востребованность — доля выбранных вакансий, "
        "в которых явно указан соответствующий навык."
    )

    st.subheader("Навыки по профессиям")
    profession_skills = skills_by_profession(filtered, skills, limit=10)

    if not profession_skills.empty:
        profession = st.selectbox(
            "Выберите профессию для анализа",
            sorted(profession_skills["profession"].unique()),
        )
        selected = profession_skills[profession_skills["profession"] == profession]
        fig = px.bar(
            selected,
            x="demand_pct",
            y="skill",
            orientation="h",
            title=f"Ключевые навыки: {profession}",
            labels={"demand_pct": "Доля вакансий, %", "skill": "Навык"},
        )
        fig.update_layout(yaxis={"categoryorder": "total ascending"})
        st.plotly_chart(fig, width="stretch", key="profession_skills")


# 3. Зарплаты и опыт работы

with salary_tab:
    st.header("Зарплаты и требования к опыту")
    a, b, c = st.columns(3)

    a.metric("Вакансии с зарплатой", summary["vacancies_with_salary"])
    b.metric("Месячные зарплаты для анализа", summary["vacancies_with_monthly_salary"])
    c.metric("Полнота зарплатных данных", f'{summary["salary_coverage"]:.1f}%')

    salaries = salary_statistics(filtered)

    if salaries.empty:
        st.info("В текущей выборке нет пригодных для анализа месячных зарплат.")
    else:
        currency = st.selectbox("Валюта", sorted(salaries["currency"].unique()))
        currency_data = salaries[salaries["currency"] == currency]

        salary_type = st.selectbox(
            "Тип зарплаты",
            sorted(currency_data["salary_type"].unique()),
            format_func=lambda value: {
                "Gross": "До вычета налогов",
                "Net": "После вычета налогов",
                "Unknown": "Не указано",
            }.get(value, value),
        )

        salary_data = currency_data[currency_data["salary_type"] == salary_type].copy()

        currency_symbols = {
            "RUB": "₽",
            "EUR": "€",
            "USD": "$",
            "KZT": "₸",
            "GEL": "₾",
            "UZS": "UZS",
        }

        symbol = currency_symbols.get(currency, currency)

        st.caption(
            f"Вакансий в выбранных зарплатных группах: "
            f"{salary_data['vacancy_count'].sum()}"
        )

        fig = px.bar(
            salary_data,
            x="profession",
            y="median_salary",
            color="profession",
            text="median_salary",
            hover_data=["vacancy_count", "mean_salary", "min_salary", "max_salary"],
            title=f"Медианная расчётная месячная зарплата ({symbol})",
            labels={
                "profession": "Профессия",
                "median_salary": "Расчётная зарплата",
                "vacancy_count": "Количество вакансий",
                "mean_salary": "Средняя оценка",
                "min_salary": "Минимальная оценка",
                "max_salary": "Максимальная оценка",
            },
        )
        fig.update_traces(
            texttemplate="%{text:,.0f}",
            textposition="outside",
            cliponaxis=False,
        )
        fig.update_layout(showlegend=False, yaxis_tickformat=",")
        st.plotly_chart(fig, width="stretch", key="salary_chart")

        st.dataframe(
            salary_data,
            width="stretch",
            hide_index=True,
            column_config={
                "profession": "Профессия",
                "currency": "Валюта",
                "salary_type": "Налогообложение",
                "vacancy_count": "Вакансий",
                "mean_salary": "Средняя оценка",
                "median_salary": "Медианная оценка",
                "min_salary": "Минимальная оценка",
                "max_salary": "Максимальная оценка",
            },
        )

        st.warning(
            "Зарплатная статистика основана только на вакансиях "
            "с опубликованными зарплатами. Группы с малым количеством "
            "наблюдений не являются репрезентативными."
        )
        st.caption(
            "При наличии двух границ зарплаты используется середина диапазона. "
            "При наличии одной границы используется её значение как приближённая оценка. "
            "Разные валюты и типы налогообложения анализируются отдельно."
        )

    st.subheader("Требования к опыту работы")
    experience_df = experience_distribution(filtered)
    fig = px.pie(
        experience_df,
        names="experience",
        values="vacancy_count",
        hole=0.4,
        title="Распределение требований к опыту",
        labels={"experience": "Опыт работы", "vacancy_count": "Вакансии"},
    )
    st.plotly_chart(fig, width="stretch", key="experience_chart")


# 4. Сравнение HeadHunter и O*NET

with onet_tab:
    st.header("Сравнение HeadHunter и O*NET")
    first, second, third = st.columns(3)

    first.metric("Сопоставленные вакансии", summary["mapped_vacancies"])
    second.metric("Доля сопоставленных", f'{summary["mapping_rate"]:.1f}%')
    third.metric("Записи о совпадениях", summary["technology_matches"])

    mapped = summary["mapped_vacancies"]

    mapping_chart = pd.DataFrame({
        "status": ["Сопоставлено", "Не сопоставлено"],
        "count": [mapped, summary["total_vacancies"] - mapped],
    })

    fig = px.pie(
        mapping_chart,
        names="status",
        values="count",
        hole=0.5,
        title="Покрытие классификатором O*NET",
        color="status",
        color_discrete_map={
            "Сопоставлено": "#2563eb",
            "Не сопоставлено": "#94a3b8",
        },
    )
    st.plotly_chart(fig, width="stretch", key="onet_coverage")

    comparison = onet_comparison(filtered, skills, mapping, matches)

    if comparison.empty:
        st.info("Нет данных для сопоставления навыков в выбранных вакансиях.")
    else:
        comparison_top = comparison.head(top_n)
        fig = px.bar(
            comparison_top,
            x="skill",
            y=["hh_vacancies", "matched_vacancies"],
            barmode="group",
            title="Навыки HH и соответствия O*NET",
            labels={
                "skill": "Навык",
                "value": "Количество вакансий",
                "variable": "Показатель",
            },
            color_discrete_sequence=["#2563eb", "#14b8a6"],
        )
        fig.for_each_trace(
            lambda trace: trace.update(name={
                "hh_vacancies": "HH: указан навык",
                "matched_vacancies": "O*NET: найдено соответствие",
            }.get(trace.name, trace.name))
        )
        st.plotly_chart(fig, width="stretch", key="onet_comparison")

        st.subheader("Подробные результаты сопоставления")
        st.dataframe(
            comparison,
            width="stretch",
            hide_index=True,
            column_config={
                "skill": "Навык",
                "hh_vacancies": "Вакансии HH",
                "matched_vacancies": "Вакансии с соответствием O*NET",
                "match_pct": st.column_config.NumberColumn(
                    "Доля совпадений, %", format="%.2f",
                ),
            },
        )
        st.download_button(
            label="Скачать результаты сравнения",
            data=comparison.to_csv(index=False).encode("utf-8-sig"),
            file_name="onet_comparison.csv",
            mime="text/csv",
        )

    st.info(
        "Сравнение проводится только для вакансий с сопоставленными профессиями. "
        "O*NET описывает американский рынок труда. Соответствия основаны "
        "на текстовых правилах и не являются официальной эквивалентностью "
        "профессиональных требований."
    )
    st.markdown(
        "Источник: [O*NET Resource Center](https://www.onetcenter.org/database.html), "
        "[лицензия CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). "
        "Данные преобразованы в рамках проекта."
    )


# 5. Просмотр и экспорт вакансий

with data_tab:
    st.header("Просмотр вакансий")
    search = st.text_input(
        "Поиск по названию вакансии",
        placeholder="Например: Data Analyst",
    )
    table = filtered.copy()

    if search:
        table = table[
            table["title"].str.contains(search, case=False, regex=False, na=False)
        ]

    st.caption(f"Найдено вакансий: {len(table)}")

    columns = [
        "title", "profession", "employer", "city", "experience",
        "salary_from", "salary_to", "currency", "salary_mode", "salary_gross", "url",
    ]

    st.dataframe(
        table[columns],
        width="stretch",
        hide_index=True,
        column_config={
            "title": "Вакансия",
            "profession": "Профессия",
            "employer": "Работодатель",
            "city": "Город",
            "experience": "Опыт работы",
            "salary_from": "Зарплата от",
            "salary_to": "Зарплата до",
            "currency": "Валюта",
            "salary_mode": "Период оплаты",
            "salary_gross": "До вычета налогов",
            "url": st.column_config.LinkColumn("Ссылка на вакансию"),
        },
    )

    csv = table[columns].to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        label="Скачать выборку в CSV",
        data=csv,
        file_name="vacancies_filtered.csv",
        mime="text/csv",
    )



# 6. Временная динамика

with trend_tab:
    st.header("Динамика профессиональных требований")

    try:
        snapshots, history_vacancies, history_skills = load_history()
    except (FileNotFoundError, OSError) as error:
        st.info("История пока недоступна. Соберите второй снимок и запустите python -m src.trend_analyzer.")
    else:
        # Используем одинаковые фильтры для всех исторических снимков.
        historical = history_vacancies.copy()
        if selected_professions:
            historical = historical[historical["profession"].isin(selected_professions)]
        if selected_cities:
            historical = historical[historical["city"].isin(selected_cities)]
        if selected_experience:
            historical = historical[historical["experience"].isin(selected_experience)]
        if exclude_other:
            historical = historical[historical["profession"] != "Other"]

        coverage, trend, changes = calculate_trends(
            snapshots, historical, history_skills, limit=top_n,
        )

        a, b = st.columns(2)
        a.metric("Дат наблюдения", len(snapshots))
        b.metric("Наблюдений в выборках", len(historical))
        st.caption(
            "Сравниваются отдельные снимки по одному поисковому запросу. "
            "Одна вакансия может присутствовать в нескольких снимках. Даты указаны в UTC."
        )

        st.subheader("Сопоставимость и полнота выборок")
        st.dataframe(
            coverage,
            width="stretch",
            hide_index=True,
            column_config={
                "snapshot_date": "Дата сбора",
                "vacancy_count": "Вакансии",
                "with_skills": "С указанными навыками",
                "skill_coverage": st.column_config.NumberColumn(
                    "Полнота данных, %", format="%.2f"
                ),
            },
        )

        if len(snapshots) < 2 or trend.empty:
            st.info("Недостаточно данных для сравнения.")
        elif (coverage["vacancy_count"] == 0).any():
            st.info("В одном из снимков нет вакансий по выбранным фильтрам. Измените фильтры для сравнения.")
        else:
            if len(snapshots) == 2:
                st.caption("Два наблюдения позволяют сравнить снимки, но не установить долгосрочный тренд.")
            if (coverage["vacancy_count"] < 30).any():
                st.warning("В одной из выбранных групп меньше 30 вакансий. Изменения носят описательный характер.")

            dates = sorted(snapshots["snapshot_date"].unique())

            fig = px.line(
                trend,
                x="snapshot_date",
                y="demand_pct",
                color="skill",
                markers=True,
                title="Изменение доли вакансий с явно указанным навыком",
                labels={
                    "snapshot_date": "Дата сбора (UTC)",
                    "demand_pct": "Доля вакансий, %",
                    "skill": "Навык",
                    "vacancy_count": "Вакансии с навыком",
                    "total_vacancies": "Всего вакансий",
                },
                hover_data=["vacancy_count", "total_vacancies"],
            )
            fig.update_xaxes(type="category", categoryorder="array", categoryarray=dates)
            fig.update_yaxes(rangemode="tozero")
            st.plotly_chart(fig, width="stretch", key="skill_trends")

            st.subheader(f"Изменения между {dates[0]} и {dates[-1]}")
            ordered = changes.sort_values(
                "change_pp", key=lambda values: values.abs(), ascending=False,
            )
            fig = px.bar(
                ordered,
                x="change_pp",
                y="skill",
                orientation="h",
                color="change_pp",
                color_continuous_scale=["#dc2626", "#94a3b8", "#0d9488"],
                color_continuous_midpoint=0,
                title="Изменение востребованности, процентные пункты",
                labels={"change_pp": "Изменение, п. п.", "skill": "Навык"},
            )
            fig.update_layout(coloraxis_showscale=False, yaxis={"autorange": "reversed"})
            st.plotly_chart(fig, width="stretch", key="skill_change")

            st.dataframe(
                ordered,
                width="stretch",
                hide_index=True,
                column_config={
                    "skill": "Навык",
                    "baseline_count": "Вакансии в первом снимке",
                    "latest_count": "Вакансии в последнем снимке",
                    "baseline_pct": st.column_config.NumberColumn("Первый снимок, %", format="%.2f"),
                    "latest_pct": st.column_config.NumberColumn("Последний снимок, %", format="%.2f"),
                    "change_pp": st.column_config.NumberColumn("Изменение, п. п.", format="%.2f"),
                },
            )
            st.download_button(
                "Скачать сравнение в CSV",
                ordered.to_csv(index=False).encode("utf-8-sig"),
                file_name="trend_comparison.csv",
                mime="text/csv",
            )

        st.caption(
            "Доля рассчитывается от всех вакансий выбранного снимка. Незаполненное "
            "поле навыков не доказывает отсутствие требований. Различия могут быть "
            "связаны с составом выборок, обновлением выдачи и полнотой данных."
        )



st.markdown("---")
st.caption("Labor Market Analyst | Python · Pandas · SQLite · Streamlit · Plotly")
