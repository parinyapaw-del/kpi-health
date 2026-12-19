"""Partial update: a DSPM province whose API rows stay incomplete keeps its previous data; the rest is published."""
import json
import os
import signal
from threading import Event
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import kpi
from scripts.indicators import dspm
from scripts.loaders import moph_api as api

YEAR = 2570


def rows(province, count, value=1):
    base = {f: value for f in dspm.raw_fields()}
    return [dict(base, areacode=f"{province}{i % 50:06d}", hospcode=f"{i:05d}", monthly="01",
                 date_com="2026-12-14 10:00:00") for i in range(count)]


class StaleProvinces(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for patcher in (patch.object(dspm, "ROOT", self.root), patch.object(api, "RAW_DIR", self.root / "raw"),
                        patch.object(api.time, "sleep")):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.api = {}          # province -> (rows, total) the fake API answers

    def post(self, body):
        data, total = self.api[body["province"]]
        return {"data": data[body.get("offset", 0):], "total": total}

    def run_fetch(self, fn, *args, **kw):
        with patch.object(api, "_post", side_effect=self.post):
            return fn(*args, log=lambda _: None, **kw)

    def seed(self, provinces, value=1):
        """Previous run: complete data for every province (caches + national summary)."""
        for p in provinces:
            self.api[p] = (rows(p, 3, value), 3)
        self.run_fetch(dspm.fetch_all, YEAR, provinces, True)

    def test_deadline_interrupts_blocked_page_and_preserves_cache(self):
        self.seed(["17", "21"])
        before = dspm.cache_path(YEAR, "17").read_bytes()
        previous = signal.getsignal(signal.SIGALRM)

        def blocked(body):
            if body["province"] == "17":
                if "offset" in body:
                    Event().wait(2)
                    self.fail("deadline did not interrupt the request")
                return {"data": rows("17", 1), "total": 3}
            return self.post(body)

        stale = []
        with patch.object(api, "_post", side_effect=blocked), patch.object(dspm, "PROVINCE_SECONDS", 0.05):
            dspm.fetch_provinces(YEAR, ["17", "21"], True, stale=stale, log=lambda _: None)
        self.assertEqual(signal.getsignal(signal.SIGALRM), previous)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL)[0], 0)
        self.assertEqual(dspm.cache_path(YEAR, "17").read_bytes(), before)
        self.assertEqual([s["province"] for s in stale], ["17"])
        self.assertIn("exceeded", stale[0]["reason"])

    def test_timeout_without_previous_data_is_hard(self):
        with patch.object(api, "_post", side_effect=dspm.ProvinceTimeout("deadline")):
            with self.assertRaisesRegex(dspm.ProvinceTimeout, "no previous data"):
                dspm.fetch_provinces(YEAR, ["35"], True, stale=[])

    def test_repair_restores_only_completed_provinces(self):
        directory = self.root / "checkpoint"
        self.seed(["17", "21", "35"])
        self.api["17"] = rows("17", 3, 7), 3
        self.api["21"] = rows("21", 1), 3
        with patch.dict(os.environ, DSPM_CHECKPOINT=str(directory)):
            self.run_fetch(dspm.fetch_provinces, YEAR, ["17", "21"], True, stale=[])
            saved = directory / str(YEAR)
            self.assertFalse((saved / "21.json").exists())
            (saved / "35.json").write_text("{")
            dspm.cache_path(YEAR, "17").unlink()
            self.api["21"] = rows("21", 3), 3
            with patch.object(api, "_post", side_effect=self.post) as post:
                dspm.fetch_all(YEAR, ["17", "21", "35"], True, stale=[], log=lambda _: None)
            self.assertEqual([c.args[0]["province"] for c in post.call_args_list], ["21", "35"])
            self.assertEqual(dspm.load_cache(YEAR, "17")["rows"][0][3], 7)

    def test_drill_province_keeps_committed_cache(self):
        self.seed(["17", "21"])
        before = dspm.cache_path(YEAR, "17").read_text()
        self.api["17"] = (rows("17", 2, value=5), 3)          # incomplete now
        self.api["21"] = (rows("21", 3, value=5), 3)
        stale = []
        self.run_fetch(dspm.fetch_provinces, YEAR, ["17", "21"], True, stale=stale)
        self.assertEqual([s["province"] for s in stale], ["17"])
        self.assertEqual(dspm.cache_path(YEAR, "17").read_text(), before)
        self.assertEqual(dspm.load_cache(YEAR, "21")["rows"][0][3], 5)

    def test_national_summary_keeps_previous_row_of_stale_province(self):
        self.seed(["17", "21"])
        prev = dspm.load_summary(YEAR)["provinces"]["21"]
        dspm.cache_path(YEAR, "21").unlink()                   # CI: non-drill caches are not committed
        self.api["17"] = (rows("17", 3, value=7), 3)
        self.api["21"] = (rows("21", 4381, value=7), 4393)
        stale = []
        summ = self.run_fetch(dspm.fetch_all, YEAR, ["17", "21"], True, stale=stale)
        self.assertEqual(summ["provinces"]["21"], prev)
        self.assertNotIn("21", summ["empty"])
        self.assertEqual(list(summ["stale"]), ["21"])
        self.assertNotEqual(summ["provinces"]["17"], prev)    # fresh data of the other province is published

    def test_no_previous_data_is_hard(self):
        self.api["21"] = (rows("21", 2), 3)
        with self.assertRaises(api.IncompleteResult):
            self.run_fetch(dspm.fetch_provinces, YEAR, ["21"], True, stale=[])

    def test_without_stale_list_errors_propagate(self):
        self.seed(["17"])
        self.api["17"] = (rows("17", 2), 3)
        with self.assertRaises(api.IncompleteResult):
            self.run_fetch(dspm.fetch_provinces, YEAR, ["17"], True)

    def test_update_summary_clears_refreshed_stale_province(self):
        self.seed(["17", "21"])
        self.api["21"] = (rows("21", 2), 3)
        self.run_fetch(dspm.fetch_all, YEAR, ["17", "21"], True, stale=[])
        self.assertIn("21", dspm.load_summary(YEAR)["stale"])
        self.api["21"] = (rows("21", 3, value=9), 3)
        self.run_fetch(dspm.fetch_provinces, YEAR, ["21"], True)
        summ = dspm.update_summary(YEAR, ["21"], log=lambda _: None)
        self.assertNotIn("stale", summ)

    def do_fetch(self, provinces):
        ctx = {"drill_provinces": ["17"], "prov_region": {p: "4" for p in provinces}}
        stale = []
        with patch.object(api, "_post", side_effect=self.post):
            hard, _ = kpi.do_fetch(ctx, ["dspm"], {YEAR: "national"}, True, log=lambda _: None, stale=stale)
        return hard, stale

    def test_do_fetch_partial_within_threshold(self):
        provs = [str(p) for p in range(20, 20 + kpi.MAX_STALE + 1)]
        self.seed(provs)
        for p in provs[:kpi.MAX_STALE]:
            self.api[p] = (rows(p, 2), 3)
        hard, stale = self.do_fetch(provs)
        self.assertEqual(hard, [])
        self.assertEqual(len(stale), kpi.MAX_STALE)

    def test_do_fetch_too_many_stale_is_hard(self):
        provs = [str(p) for p in range(20, 20 + kpi.MAX_STALE + 2)]
        self.seed(provs)
        for p in provs[:kpi.MAX_STALE + 1]:
            self.api[p] = (rows(p, 2), 3)
        hard, _ = self.do_fetch(provs)
        self.assertEqual(len(hard), 1)
        self.assertIn("API unstable", hard[0])


if __name__ == "__main__":
    unittest.main()
