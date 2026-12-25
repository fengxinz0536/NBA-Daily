#!/usr/bin/env python3
"""2026-12-25 休战日回归测试（mock，不联网、不推送）。

圣诞夜美东 12-24 赛程为空，12-25 期不得回退重发 12-23 的赛果；
有赛程但未完赛（提前运行）仍回退最近完赛日。
"""
import os
import sys
import unittest
from datetime import date
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import nba_daily as nd  # noqa: E402


def _game(completed=True, state=None):
    return {"completed": completed,
            "state": state or ("post" if completed else "pre"),
            "date_utc": "2026-12-26T01:00:00Z"}


class TestRestDay(unittest.TestCase):
    def test_christmas_rest_day_no_fallback(self):
        # 美东 12-24 无赛程，12-23 有 15 场完赛，12-25 圣诞大战 5 场未开赛
        board = {date(2026, 12, 24): [],
                 date(2026, 12, 23): [_game()] * 15,
                 date(2026, 12, 25): [_game(False)] * 5}
        with mock.patch.object(nd, "fetch_scoreboard",
                               side_effect=lambda d: board.get(d, [])):
            r = nd.fetch_results(date(2026, 12, 25))
        self.assertEqual(r["finals"], [])
        self.assertEqual(r["stale_days"], 0)
        self.assertEqual(r["game_day"], date(2026, 12, 24))
        self.assertEqual(len(r["upcoming"]), 5)
        self.assertEqual(r["upcoming_day"], date(2026, 12, 25))

    def test_early_run_still_falls_back(self):
        # 目标日有赛程但全未完赛（提前手动运行）→ 回退最近完赛日
        board = {date(2026, 12, 24): [_game(False)] * 3,
                 date(2026, 12, 23): [_game()] * 15,
                 date(2026, 12, 25): [_game(False)] * 5}
        with mock.patch.object(nd, "fetch_scoreboard",
                               side_effect=lambda d: board.get(d, [])):
            r = nd.fetch_results(date(2026, 12, 25))
        self.assertEqual(len(r["finals"]), 15)
        self.assertEqual(r["stale_days"], 1)

    def test_normal_day_unchanged(self):
        board = {date(2026, 12, 23): [_game()] * 15,
                 date(2026, 12, 24): [_game(False)] * 2}
        with mock.patch.object(nd, "fetch_scoreboard",
                               side_effect=lambda d: board.get(d, [])):
            r = nd.fetch_results(date(2026, 12, 24))
        self.assertEqual(len(r["finals"]), 15)
        self.assertEqual(r["stale_days"], 0)


if __name__ == "__main__":
    unittest.main()
