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
        for patcher in (patch.object(api, "RAW_DIR", Path(tmp.name)), patch.object(api.time, "sleep")):
            self.sleep = patcher.start()
            self.addCleanup(patcher.stop)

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
        attempts = len(api.MISMATCH_RETRY) + 1
        with patch.object(api, "_post", side_effect=[
            {"data": self.rows(1), "total": 2}, {"data": [], "total": 2}
        ] * attempts):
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
        attempts = len(api.MISMATCH_RETRY) + 1
        with patch.object(api, "_post", side_effect=[
            {"data": self.rows(1), "total": 2}, {"data": self.rows(3)[1:], "total": 2}
        ] * attempts):
            with self.assertRaises(api.ApiError):
                api.get_raw("s_childdev_specialpp", 2570, "17", log=lambda _: None)

    def test_wrong_province_or_invalid_month_rejected(self):
        for change in [dict(areacode="15000001"), dict(monthly="13"), dict(hospcode=None)]:
            rows = self.rows(2)
            rows[1].update(change)
            with self.assertRaises(api.ApiError):
                self.fetch(rows, 1)

    # ---- rows < total on one page (Rayong 2570, 2026-12-15: 4381 rows, total 4393)
    @staticmethod
    def api_states(*states):
        """Fake API honouring `offset`; each (rows, total) state answers one whole fetch (page + empty page)."""
        states = list(states)

        def post(body):
            data, total = states[0]
            page = data[body.get("offset", 0):]
            if not page and len(states) > 1:
                states.pop(0)                  # this fetch attempt ended -> the next one sees the next state
            return {"data": page, "total": total}
        return post

    def test_fewer_rows_than_total_refetched_until_complete(self):
        short, full = self.rows(4381), self.rows(4393)
        with patch.object(api, "_post", side_effect=self.api_states((short, 4393), (full, 4393))):
            raw = api.get_raw("s_childdev_specialpp", 2570, "21", refresh=True, log=lambda _: None)
        self.assertEqual(raw["data"], full)
        self.assertEqual(raw["total"], 4393)
        self.assertNotIn("reportedTotal", raw)
        self.sleep.assert_called_once_with(api.MISMATCH_RETRY[0])

    def test_fewer_rows_than_total_after_refetches_keeps_previous_cache(self):
        original = self.fetch(self.rows(3), 3)
        path = api.raw_path(original["table"], 2570, "17")
        with patch.object(api, "_post", side_effect=self.api_states((self.rows(2), 3))):
            with self.assertRaises(api.IncompleteResult):
                api.get_raw("s_childdev_specialpp", 2570, "17", refresh=True, log=lambda _: None)
        self.assertEqual(self.sleep.call_count, len(api.MISMATCH_RETRY))
        self.assertEqual(json.loads(path.read_text()), original)

    def test_incomplete_is_not_empty(self):
        # EmptyResult means "year not published"; an incomplete fetch must never be mistaken for it
        self.assertFalse(issubclass(api.IncompleteResult, api.EmptyResult))
        self.assertTrue(issubclass(api.IncompleteResult, api.ApiError))
