"""Автоматические тесты очистки данных и расчёта трендов."""

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import cleaner, trend_analyzer as trends


class CleanerTests(unittest.TestCase):
    def test_clean_html(self):
        self.assertEqual(cleaner.clean_html('<p>SQL &amp; Python</p>\n<b>Excel</b>'),
                         'SQL & Python Excel')
        self.assertEqual(cleaner.clean_html(None), '')

    def test_classify_profession(self):
        cases = {
            'Senior Data Analyst': 'Data Analyst',
            'Инженер данных': 'Data Engineer',
            'Data Scientist': 'Data Scientist',
            'BI-аналитик': 'BI Analyst',
            'Продуктовый аналитик': 'Product Analyst',
            'Бизнес-аналитик': 'Business Analyst',
            'Системный аналитик': 'System Analyst',
            'Менеджер по продажам': 'Other',
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(cleaner.classify_profession(title), expected)

    def test_normalize_skill(self):
        for original, normalized in [(' Python 3 ', 'python'), ('MS   Excel', 'excel'),
                                     ('Postgres', 'postgresql'), ('SQL', 'sql'),
                                     ('Microsoft Power BI', 'power bi'), ('  ', '')]:
            with self.subTest(skill=original):
                self.assertEqual(cleaner.normalize_skill(original), normalized)

    def test_salary_range_priority_and_currency(self):
        result = cleaner.extract_salary({
            'salary': {'from': 1, 'currency': 'EUR'},
            'salary_range': {'from': 100000, 'to': 150000, 'currency': 'RUR',
                             'gross': False, 'mode': {'id': 'MONTH'},
                             'frequency': {'id': 'TWICE_PER_MONTH'}},
        })
        self.assertEqual(result, {'salary_from': 100000, 'salary_to': 150000,
                                  'currency': 'RUB', 'salary_gross': False,
                                  'salary_mode': 'MONTH', 'salary_frequency': 'TWICE_PER_MONTH'})

    def test_legacy_salary_and_missing_bound(self):
        result = cleaner.extract_salary({'salary_range': None,
                                         'salary': {'to': 2000, 'currency': 'EUR', 'gross': True}})
        self.assertIsNone(result['salary_from'])
        self.assertEqual(result['salary_to'], 2000)
        self.assertEqual(result['currency'], 'EUR')
        self.assertIs(result['salary_gross'], True)
        self.assertIsNone(result['salary_mode'])

    def test_missing_salary(self):
        self.assertTrue(all(value is None for value in cleaner.extract_salary({}).values()))

    def test_process_data_to_sqlite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw, processed = root / 'raw', root / 'processed'
            raw.mkdir()
            db = processed / 'test.db'
            vacancy = {'id': '1', 'name': 'Data Analyst',
                       'description': '<p>SQL</p>',
                       'salary_range': {'from': 100000, 'currency': 'RUR', 'mode': {'id': 'MONTH'}},
                       'key_skills': [{'name': 'SQL'}, {'name': 'sql'}, {'name': 'Python 3'}]}
            record = {'vacancy': vacancy, 'collected_at': '2026-12-16T12:00:00+00:00'}
            (raw / 'hh_details_test.jsonl').write_text(
                '\n'.join([json.dumps(record)] * 2), encoding='utf-8')
            with patch.multiple(cleaner, RAW_DATA_DIR=raw, PROCESSED_DATA_DIR=processed,
                                DATABASE_PATH=db), redirect_stdout(io.StringIO()):
                cleaner.process_data()
            with closing(sqlite3.connect(db)) as connection:
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM vacancies').fetchone()[0], 1)
                self.assertEqual(connection.execute('SELECT skill FROM skills ORDER BY skill').fetchall(),
                                 [('python',), ('sql',)])
                self.assertEqual(connection.execute('SELECT currency FROM vacancies').fetchone()[0], 'RUB')
                self.assertEqual(connection.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertTrue((processed / 'vacancies.csv').is_file())
            self.assertTrue((processed / 'skills.csv').is_file())


class TrendCalculationTests(unittest.TestCase):
    def setUp(self):
        self.first, self.last = '2026-12-16', '2026-12-19'
        self.snapshots = pd.DataFrame({'snapshot_date': [self.first, self.last]})
        self.vacancies = pd.DataFrame([(date, str(i)) for date in (self.first, self.last)
                                       for i in range(1, 5)],
                                      columns=['snapshot_date', 'vacancy_id'])
        self.skills = pd.DataFrame([
            (self.first, '1', 'sql'), (self.first, '1', 'sql'),
            (self.first, '2', 'python'),
            (self.last, '1', 'sql'), (self.last, '2', 'sql'), (self.last, '3', 'sql'),
            (self.last, '3', 'kafka'), (self.last, '999', 'orphan'),
        ], columns=trends.SKILL_COLUMNS)

    def calculate(self, limit=10):
        return trends.calculate_trends(self.snapshots, self.vacancies, self.skills, limit=limit)

    def test_coverage_and_duplicates(self):
        self.vacancies = pd.concat([self.vacancies, self.vacancies.iloc[[0]]], ignore_index=True)
        coverage, _, _ = self.calculate()
        self.assertEqual(coverage['vacancy_count'].tolist(), [4, 4])
        self.assertEqual(coverage['with_skills'].tolist(), [2, 3])
        self.assertEqual(coverage['skill_coverage'].tolist(), [50.0, 75.0])

    def test_percentage_point_change(self):
        _, _, changes = self.calculate()
        sql = changes.set_index('skill').loc['sql']
        self.assertEqual(sql['baseline_count'], 1)
        self.assertEqual(sql['latest_count'], 3)
        self.assertAlmostEqual(sql['baseline_pct'], 25.0)
        self.assertAlmostEqual(sql['latest_pct'], 75.0)
        self.assertAlmostEqual(sql['change_pp'], 50.0)

    def test_new_and_disappearing_skills(self):
        _, _, changes = self.calculate()
        changes = changes.set_index('skill')
        self.assertEqual(changes.loc['kafka', 'change_pp'], 25.0)
        self.assertEqual(changes.loc['python', 'change_pp'], -25.0)
        self.assertNotIn('orphan', changes.index)

    def test_empty_snapshot_is_not_zero_demand(self):
        self.vacancies = self.vacancies[self.vacancies['snapshot_date'] == self.first]
        coverage, _, changes = self.calculate()
        self.assertEqual(coverage.iloc[1]['vacancy_count'], 0)
        self.assertTrue(pd.isna(coverage.iloc[1]['skill_coverage']))
        self.assertTrue(changes['change_pp'].isna().all())

    def test_one_date_has_no_comparison(self):
        self.snapshots = self.snapshots.iloc[:1]
        self.vacancies = self.vacancies[self.vacancies['snapshot_date'] == self.first]
        coverage, timeline, changes = self.calculate()
        self.assertEqual(len(coverage), 1)
        self.assertTrue(timeline.empty)
        self.assertTrue(changes.empty)

    def test_skill_limit(self):
        _, timeline, changes = self.calculate(limit=1)
        self.assertEqual(changes['skill'].tolist(), ['sql'])
        self.assertEqual(len(timeline), 2)


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.raw = Path(self.temp.name)
        self.timestamp = '2026-12-16T12:00:00+00:00'
        self.source = 'hh_vacancies_test.json'
        self.path = self.raw / 'hh_details_test.jsonl'
        self.source_data = {'search_query': 'Data Analyst', 'collected_at': self.timestamp,
                            'items': [{'id': '1'}, {'id': '2'}]}
        self.records = [
            {'source_file': self.source, 'collected_at': self.timestamp,
             'vacancy': {'id': '1', 'name': 'Data Analyst',
                         'key_skills': [{'name': 'SQL'}, {'name': 'sql'}]}},
            {'source_file': self.source, 'collected_at': self.timestamp,
             'vacancy': {'id': '2', 'name': 'Data Engineer', 'key_skills': []}},
        ]

    def read(self):
        (self.raw / self.source).write_text(json.dumps(self.source_data), encoding='utf-8')
        self.path.write_text('\n'.join(json.dumps(r) for r in self.records), encoding='utf-8')
        with patch.object(trends, 'RAW_DIR', self.raw):
            return trends.read_snapshot(self.path, sample_size=2)

    def test_complete_snapshot(self):
        metadata, vacancies, skills = self.read()
        self.assertEqual(metadata['snapshot_date'], '2026-12-16')
        self.assertEqual(metadata['search_query'], 'Data Analyst')
        self.assertEqual(len(vacancies), 2)
        self.assertEqual(len(skills), 1)
        self.assertEqual(skills[0]['skill'], 'sql')

    def test_incomplete_snapshot_rejected(self):
        self.records.pop()
        with self.assertRaisesRegex(ValueError, 'Expected 2 unique vacancies'):
            self.read()

    def test_duplicate_vacancy_rejected(self):
        self.records[1]['vacancy']['id'] = '1'
        with self.assertRaisesRegex(ValueError, 'Expected 2 unique vacancies'):
            self.read()

    def test_mixed_utc_dates_rejected(self):
        self.records[1]['collected_at'] = '2026-12-17T00:01:00+00:00'
        with self.assertRaisesRegex(ValueError, 'more than one UTC date'):
            self.read()

    def test_unrelated_vacancy_rejected(self):
        self.records[1]['vacancy']['id'] = '999'
        with self.assertRaisesRegex(ValueError, 'do not belong'):
            self.read()


if __name__ == '__main__':
    unittest.main()
