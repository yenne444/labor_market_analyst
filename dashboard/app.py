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


CHART_COLORS = [
    "#60a5fa", "#14b8a6", "#f59e0b", "#a78bfa", "#f472b6",
    "#38bdf8", "#84cc16", "#fb923c", "#e879f9", "#94a3b8",
]
px.defaults.color_discrete_sequence = CHART_COLORS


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


# История загружается отдельно от текущего среза.
try:
    history = load_history()
except (FileNotFoundError, OSError):
    history = None


def filter_options(column):
    values = vacancies[column]
    if history is not None:
        values = pd.concat([values, history[1][column]], ignore_index=True)
    return sorted(values.dropna().unique())


# Боковая панель и фильтры

st.sidebar.header("Фильтры")

selected_professions = st.sidebar.multiselect(
    "Профессия",
    options=filter_options("profession"),
    default=[],
    placeholder="Все профессии",
)

selected_cities = st.sidebar.multiselect(
    "Город / регион",
    options=filter_options("city"),
    default=[],
    placeholder="Все города",
)

selected_experience = st.sidebar.multiselect(
    "Опыт работы",
    options=filter_options("experience"),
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

def apply_filters(frame):
    result = frame.copy()
    if selected_professions:
        result = result[result["profession"].isin(selected_professions)]
    if selected_cities:
        result = result[result["city"].isin(selected_cities)]
    if selected_experience:
        result = result[result["experience"].isin(selected_experience)]
    if exclude_other:
        result = result[result["profession"] != "Other"]
    return result


filtered = apply_filters(vacancies)
summary = get_summary(filtered, skills, mapping, matches) if not filtered.empty else None

st.sidebar.metric("Вакансий в основном срезе", len(filtered))
st.sidebar.caption("Фильтры применяются к основному срезу и истории. Пустой список означает все значения.")
st.sidebar.markdown("---")
st.sidebar.caption("Источники: HeadHunter API и O*NET Database.")


# Основные показатели относятся к основному срезу, а не всей истории.
snapshot_dates = pd.to_datetime(vacancies.get("collected_at", pd.Series(dtype="object")), errors="coerce", utc=True).dropna()
if not snapshot_dates.empty:
    first_day = snapshot_dates.min().date().isoformat()
    last_day = snapshot_dates.max().date().isoformat()
    date_label = first_day if first_day == last_day else f"{first_day} — {last_day}"
    st.caption(f"Основной срез: {date_label} (UTC). Исторические выборки — на вкладке «Тренды».")
else:
    st.caption("Основной срез. Исторические выборки — на вкладке «Тренды».")

col1, col2, col3, col4 = st.columns(4)
col1.metric("Вакансии в срезе", len(filtered))
col2.metric("Уникальные навыки", summary["unique_skills"] if summary else 0)
col3.metric("Работодатели", summary["unique_employers"] if summary else 0)
col4.metric("Сопоставлено с O*NET", f'{summary["mapping_rate"]:.1f}%' if summary else "—")

overview, skills_tab, salary_tab, onet_tab, data_tab, trend_tab = st.tabs([
    "Обзор", "Навыки", "Зарплаты и опыт", "HeadHunter и O*NET", "Данные", "Тренды",
])


# 1. Обзор

with overview:
    if filtered.empty:
        st.info("В основном срезе нет вакансий по выбранным фильтрам.")
    else:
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
                color_continuous_scale=["#cbd5e1", "#60a5fa", "#2563eb"],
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
    if filtered.empty:
        st.info("В основном срезе нет вакансий по выбранным фильтрам.")
    else:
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
                color_continuous_scale=["#cbd5e1", "#60a5fa", "#2563eb"],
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
    if filtered.empty:
        st.info("В основном срезе нет вакансий по выбранным фильтрам.")
    else:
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
                salary_data.assign(salary_type=salary_data["salary_type"].replace({
                    "Gross": "До вычета налогов",
                    "Net": "После вычета налогов",
                    "Unknown": "Не указано",
                })),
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
    if filtered.empty:
        st.info("В основном срезе нет вакансий по выбранным фильтрам.")
    else:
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
    if filtered.empty:
        st.info("В основном срезе нет вакансий по выбранным фильтрам.")
    else:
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

    if history is None:
        st.info(
            "История пока недоступна. Соберите второй снимок "
            "и запустите python -m src.trend_analyzer."
        )
    else:
        snapshots, history_vacancies, history_skills = history
        all_dates = sorted(snapshots["snapshot_date"].unique())

        if len(all_dates) < 2:
            st.info("Для сравнения необходимы как минимум две даты наблюдения.")
        else:
            st.caption(
                "Выберите период сравнения. Используются одинаковые фильтры "
                "и один поисковый запрос для всех снимков. Даты указаны в UTC."
            )
            left, right = st.columns(2)
            with left:
                start = st.selectbox("Начальная дата", all_dates[:-1])
            with right:
                end_options = [date for date in all_dates if date > start]
                end = st.selectbox("Конечная дата", end_options, index=len(end_options) - 1)

            dates = [date for date in all_dates if start <= date <= end]
            selected_snapshots = snapshots[snapshots["snapshot_date"].isin(dates)]
            historical = history_vacancies[
                history_vacancies["snapshot_date"].isin(dates)
            ].copy()
            historical = apply_filters(historical)

            # Считаем все навыки, чтобы выбор графика и рейтинг изменений
            # не ограничивались только навыками, популярными в последнем снимке.
            coverage, trend, changes = calculate_trends(
                selected_snapshots,
                historical,
                history_skills,
                limit=max(1, history_skills["skill"].nunique()),
            )

            a, b, c = st.columns(3)
            a.metric("Дат наблюдения", len(dates))
            b.metric("Наблюдений в выборках", int(coverage["vacancy_count"].sum()))
            total = coverage["vacancy_count"].sum()
            completeness = 100 * coverage["with_skills"].sum() / total if total else None
            c.metric("Полнота данных о навыках", f"{completeness:.1f}%" if total else "—")
            st.caption(
                "Одна вакансия может присутствовать в нескольких снимках. "
                "Исторические наблюдения не равны числу уникальных вакансий."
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
                        "Полнота данных, %", format="%.2f",
                    ),
                },
            )

            if len(dates) < 5:
                st.caption(
                    "Короткий период позволяет описать изменения в выборках, "
                    "но не установить долгосрочный тренд."
                )

            if (coverage["vacancy_count"] == 0).any():
                st.warning(
                    "В некоторых снимках нет вакансий по выбранным фильтрам. "
                    "На графике такие даты показываются как пропуски."
                )
            elif (coverage["vacancy_count"] < 30).any():
                st.warning(
                    "В одной из выбранных групп меньше 30 вакансий. "
                    "Изменения носят описательный характер."
                )

            if trend.empty:
                st.info("Недостаточно данных о навыках в выбранном периоде.")
            else:
                st.subheader("Динамика навыков")
                skill_options = trend["skill"].drop_duplicates().tolist()
                selected_skills = st.multiselect(
                    "Навыки на графике",
                    options=skill_options,
                    default=skill_options[:5],
                    help="По умолчанию показаны пять навыков с наибольшей долей в выбранном периоде.",
                )

                if selected_skills:
                    line_data = trend[trend["skill"].isin(selected_skills)].copy()
                    line_data["snapshot_date"] = pd.to_datetime(line_data["snapshot_date"])
                    line_data = line_data.sort_values(["skill", "snapshot_date"])
                    # Сохраняем один цвет навыка при изменении выбора линий.
                    color_map = {
                        skill: CHART_COLORS[index % len(CHART_COLORS)]
                        for index, skill in enumerate(skill_options)
                    }
                    fig = px.line(
                        line_data,
                        x="snapshot_date",
                        y="demand_pct",
                        color="skill",
                        markers=True,
                        color_discrete_map=color_map,
                        title="Доля вакансий с явно указанным навыком",
                        labels={
                            "snapshot_date": "Дата сбора (UTC)",
                            "demand_pct": "Доля вакансий, %",
                            "skill": "Навык",
                            "vacancy_count": "Вакансии с навыком",
                            "total_vacancies": "Всего вакансий",
                        },
                        hover_data={"demand_pct": ":.2f", "vacancy_count": True, "total_vacancies": True},
                    )
                    fig.update_xaxes(
                        type="date",
                        tickmode="array",
                        tickvals=pd.to_datetime(dates).tolist(),
                        tickformat="%d.%m.%Y",
                    )
                    fig.update_yaxes(rangemode="tozero", ticksuffix="%")
                    fig.update_traces(connectgaps=False, line={"width": 2.5}, marker={"size": 7})
                    fig.update_layout(height=460, legend_title_text="Навык")
                    st.plotly_chart(fig, width="stretch", key="skill_trends")
                else:
                    st.info("Выберите хотя бы один навык для графика.")

                st.subheader(f"Изменения между {start} и {end}")

                valid_changes = changes.dropna(subset=["change_pp"])
                if valid_changes.empty:
                    st.info(
                        "Невозможно рассчитать изменения: в начальном или конечном "
                        "снимке нет вакансий по выбранным фильтрам."
                    )
                else:
                    only_selected = st.checkbox(
                        "Сравнивать только навыки, выбранные для графика",
                        value=False,
                    )
                    if only_selected:
                        valid_changes = valid_changes[valid_changes["skill"].isin(selected_skills)]
                    ordered = valid_changes.sort_values(
                        "change_pp", key=lambda values: values.abs(), ascending=False,
                        kind="stable",
                    ).head(top_n).copy()

                    if ordered.empty:
                        st.info("Выберите навыки для сравнения.")
                    else:
                        ordered["direction"] = ordered["change_pp"].map(
                            lambda value: "Рост" if value > 0 else "Снижение" if value < 0 else "Без изменений"
                        )
                        ordered["change_label"] = ordered["change_pp"].map(lambda x: f"{x:+.2f}" if x else "0.00")
                        st.caption(
                            "Рейтинг по абсолютной величине изменения доли между выбранными датами, "
                            "в процентных пунктах."
                        )
                        fig = px.bar(
                            ordered,
                            x="change_pp",
                            y="skill",
                            orientation="h",
                            color="direction",
                            text="change_label",
                            color_discrete_map={
                                "Рост": "#14b8a6",
                                "Снижение": "#f87171",
                                "Без изменений": "#94a3b8",
                            },
                            labels={
                                "change_pp": "Изменение, п. п.", "skill": "Навык",
                                "direction": "Изменение", "baseline_pct": f"{start}, %",
                                "latest_pct": f"{end}, %",
                            },
                            hover_data={"direction": False, "change_label": False,
                                        "baseline_pct": ":.2f", "latest_pct": ":.2f"},
                        )
                        fig.update_layout(
                            yaxis={"categoryorder": "array", "categoryarray": ordered["skill"].tolist(),
                                   "autorange": "reversed"},
                            height=max(380, 35 * len(ordered) + 100),
                            legend_title_text="",
                        )
                        fig.add_vline(x=0, line_width=1, line_color="#94a3b8")
                        fig.update_traces(textposition="outside", cliponaxis=False)
                        st.plotly_chart(fig, width="stretch", key="skill_change")

                        comparison_table = ordered[[
                            "skill", "baseline_count", "latest_count",
                            "baseline_pct", "latest_pct", "change_pp",
                        ]]
                        st.dataframe(
                            comparison_table,
                            width="stretch",
                            hide_index=True,
                            column_config={
                                "skill": st.column_config.TextColumn("Навык", width="medium"),
                                "baseline_count": f"Вакансии · {start}",
                                "latest_count": f"Вакансии · {end}",
                                "baseline_pct": st.column_config.NumberColumn(f"{start}, %", format="%.2f"),
                                "latest_pct": st.column_config.NumberColumn(f"{end}, %", format="%.2f"),
                                "change_pp": st.column_config.NumberColumn("Изменение, п. п.", format="%.2f"),
                            },
                        )
                        export = comparison_table.assign(baseline_date=start, latest_date=end)
                        st.download_button(
                            "Скачать сравнение в CSV",
                            export.to_csv(index=False).encode("utf-8-sig"),
                            file_name=f"trend_comparison_{start}_{end}.csv",
                            mime="text/csv",
                        )

            st.caption(
                "Доля рассчитывается от всех вакансий выбранного снимка. Незаполненное "
                "поле навыков не доказывает отсутствие требований. Различия могут быть "
                "связаны с составом выборок, обновлением выдачи и полнотой данных."
            )


st.markdown("---")
st.caption("Labor Market Analyst | Python · Pandas · SQLite · Streamlit · Plotly")
