import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.loaders import moph_api as api


class RowCounts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        raw = patch.object(api, "RAW_DIR", Path(tmp.name))
        raw.start()
        self.addCleanup(raw.stop)

    def fetch(self, rows, total, year=2570, table="s_childdev_specialpp"):
        with patch.object(api, "_post", return_value={"data": rows, "total": total}):
            return api.get_raw(table, year, "17", refresh=True, log=lambda _: None)

    def rows(self, count):
        return [dict(areacode=f"17{i:06d}", hospcode="12345", monthly="01", target_9=1)
                for i in range(count)]

    def test_conflicting_rows_do_not_replace_cache(self):
        rows = self.rows(2)
        original = self.fetch(rows, 2)
        with self.assertRaises(api.ApiError):
            self.fetch(rows + [dict(rows[0], target_9=2)], 2)
        path = api.raw_path(original["table"], 2570, "17")
        self.assertEqual(json.loads(path.read_text()), original)

    def test_other_tables_stay_strict(self):
        with self.assertRaises(api.ApiError):
            self.fetch(self.rows(1) * 2, 1, table="other")

    def test_short_page_then_empty(self):
        with patch.object(api, "_post", side_effect=[
            {"data": self.rows(1), "total": 2}, {"data": [], "total": 2}
        ]):
            with self.assertRaises(api.ApiError):
                api.get_raw("s_childdev_specialpp", 2570, "17", log=lambda _: None)

    def test_sing_buri_single_page_preserves_all_distinct_rows(self):
        for year, count, total in [(2569, 2283, 2265), (2570, 2019, 2007), (2570, 2021, 2009)]:
            with self.subTest(year=year, count=count):
                rows = self.rows(count)
                raw = self.fetch(rows, total, year)
                self.assertEqual(raw["data"], rows)
                self.assertEqual(raw["total"], count)
                self.assertEqual(raw["reportedTotal"], total)

    def test_overlapping_pages_rejected(self):
        with patch.object(api, "_post", side_effect=[
            {"data": self.rows(1), "total": 2}, {"data": self.rows(3)[1:], "total": 2}
        ]):
            with self.assertRaises(api.ApiError):
                api.get_raw("s_childdev_specialpp", 2570, "17", log=lambda _: None)

    def test_wrong_province_or_invalid_month_rejected(self):
        for change in [dict(areacode="15000001"), dict(monthly="13"), dict(hospcode=None)]:
            rows = self.rows(2)
            rows[1].update(change)
            with self.assertRaises(api.ApiError):
                self.fetch(rows, 1)
