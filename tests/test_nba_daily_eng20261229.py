# -*- coding: utf-8 -*-
"""工程层7条回归（2026-12-29）：时间预算/ESPN兜底/LLM默认/
推送幂等/图片30天清理/邮件代码已删。"""
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import nba_daily as nd  # noqa: E402


class TestPruneOldImages(unittest.TestCase):
    def _mk(self, d, name):
        p = Path(d) / name
        p.write_bytes(b"x")
        return p

    def test_prune_only_over_30d_images(self):
        with tempfile.TemporaryDirectory() as d:
            old = self._mk(d, "nba-2026-11-28.png")        # 31天前
            old_push = self._mk(d, "nba-2026-11-20-push.png")
            edge = self._mk(d, "nba-2026-11-29.png")       # 恰好30天保留
            recent = self._mk(d, "nba-2026-12-29-push.png")
            html = self._mk(d, "nba-2026-11-01.html")      # HTML永久保留
            other = self._mk(d, "test-long.png")           # 非日期命名不动
            victims = nd.prune_old_images(d, date(2026, 12, 29), keep_days=30)
            self.assertEqual({v.name for v in victims},
                             {old.name, old_push.name})
            for keep in (edge, recent, html, other):
                self.assertTrue(keep.exists(), keep)
            self.assertFalse(old.exists())
            self.assertFalse(old_push.exists())

    def test_dry_run_deletes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            old = self._mk(d, "nba-2026-10-01.png")
            victims = nd.prune_old_images(d, date(2026, 12, 29),
                                          dry_run=True)
            self.assertEqual(len(victims), 1)
            self.assertTrue(old.exists())


class TestIdempotency(unittest.TestCase):
    def test_marker_roundtrip_and_force(self):
        with tempfile.TemporaryDirectory() as d:
            rd = date(2026, 12, 29)
            self.assertFalse(nd.already_sent(d, rd))
            nd.mark_sent(d, rd)
            self.assertTrue(nd.already_sent(d, rd))
            with mock.patch.dict(os.environ, {"NBA_FORCE_SEND": "1"}):
                self.assertFalse(nd.already_sent(d, rd))


class TestLlmDefaults(unittest.TestCase):
    def test_defaults_are_zhipu_free(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            base, model = nd.resolve_llm_config()
        self.assertIn("bigmodel.cn", base)
        self.assertEqual(model, "glm-4-flash")

    def test_explicit_config_respected(self):
        env = {"LLM_BASE_URL": "https://example.com/v1/",
               "LLM_MODEL": "m1"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(nd.resolve_llm_config(),
                             ("https://example.com/v1", "m1"))


class TestTimeBudget(unittest.TestCase):
    def tearDown(self):
        nd._BUDGET["deadline"] = None
        nd._BUDGET["total"] = None

    def test_budget_ok_and_cap(self):
        nd.start_time_budget(1000)
        self.assertTrue(nd.budget_ok(240, "x"))
        self.assertEqual(nd._capped_timeout(30), 30)
        nd.start_time_budget(10)
        self.assertFalse(nd.budget_ok(240, "可选阶段"))
        self.assertLessEqual(nd._capped_timeout(180), 10)

    def test_llm_skipped_when_budget_low(self):
        nd.start_time_budget(10)
        with mock.patch.dict(os.environ, {"LLM_API_KEY": "k"}):
            out = nd.llm_narrative(date(2026, 12, 29), {},
                                   {"summary": "s"})
        self.assertIn("时间预算", out["source"])


class TestEspnFallback(unittest.TestCase):
    def test_cn_fallback_builds_finals(self):
        titles = [("快船106-117热火", None, "")]
        with mock.patch.object(nd, "_fetch_hupu_scores",
                               return_value={frozenset(("奇才", "篮网")):
                                             {"奇才": 102, "篮网": 105}}), \
             mock.patch.object(nd, "_fetch_zhibo8_titles",
                               return_value=titles), \
             mock.patch.object(nd, "_fetch_hupu_titles", return_value=[]), \
             mock.patch.object(nd, "_fetch_sina_titles", return_value=[]):
            finals = nd.cn_fallback_finals(date(2026, 12, 29))
        self.assertEqual(len(finals), 2)
        for g in finals:
            self.assertTrue(g["completed"])
            self.assertTrue(g["cn_fallback"])
            scores = {g["away"]["cn"]: int(g["away"]["score"]),
                      g["home"]["cn"]: int(g["home"]["score"])}
            winner = g["away"] if g["away"]["winner"] else g["home"]
            self.assertEqual(int(winner["score"]), max(scores.values()))

    def test_fetch_results_espn_down_uses_fallback(self):
        fake = [nd._cn_game("奇才", 102, "篮网", 105)]
        with mock.patch.object(nd, "fetch_scoreboard",
                               side_effect=RuntimeError("ESPN down")), \
             mock.patch.object(nd, "cn_fallback_finals",
                               return_value=fake):
            r = nd.fetch_results(date(2026, 12, 29))
        self.assertEqual(r["finals"], fake)
        self.assertTrue(r["espn_fallback"])
        self.assertEqual(r["upcoming"], [])


class TestEmailRemoved(unittest.TestCase):
    def test_no_send_email(self):
        self.assertFalse(hasattr(nd, "send_email"))


if __name__ == "__main__":
    unittest.main()
