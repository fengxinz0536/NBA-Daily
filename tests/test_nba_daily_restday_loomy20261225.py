#!/usr/bin/env python3
"""loomy 12-25 休战日版参考：四板块重编/大事分类/留洋组/预告主题。"""
import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import nba_daily as nd  # noqa: E402


def _upcoming():
    def g(away, home, tip, avg_name="", avg=""):
        side = lambda cn, abbr: {  # noqa: E731
            "cn": cn, "abbr": abbr, "score": None, "winner": False,
            "leaders": [], "rating_lines": {},
            "stat_leaders": {"points": ([{"name": avg_name, "value": 31,
                                           "display": avg}]
                                         if avg_name and cn == "马刺" else []),
                             "rebounds": [], "assists": []}}
        return {"away": side(away[0], away[1]), "home": side(home[0], home[1]),
                "completed": False, "state": "pre", "date_utc": tip,
                "national_tv": ["ABC"], "cn_tv": [], "detail": ""}
    return [
        g(("马刺", "SA"), ("尼克斯", "NY"), "2026-12-25T17:00Z",
          "文班亚马", "31.6"),
        g(("热火", "MIA"), ("凯尔特人", "BOS"), "2026-12-25T19:30Z"),
        g(("76人", "PHI"), ("湖人", "LAL"), "2026-12-25T22:00Z"),
        g(("雷霆", "OKC"), ("森林狼", "MIN"), "2026-12-26T01:00Z"),
        g(("掘金", "DEN"), ("勇士", "GS"), "2026-12-26T03:30Z"),
    ]


def _data():
    standings = {
        "SA": {"conf": "西部", "seed": 1, "wins": 26, "record": "26-6",
               "streak": "3连胜", "streak_n": 3},
        "NY": {"conf": "东部", "seed": 5, "wins": 15, "record": "15-15",
               "streak": "3连败", "streak_n": -3},
        "BOS": {"conf": "东部", "seed": 1, "wins": 22, "record": "22-8",
                "streak": "10连胜", "streak_n": 10},
        "MIA": {"conf": "东部", "seed": 2, "wins": 20, "record": "20-10",
                "streak": "", "streak_n": 0},
        "PHI": {"conf": "东部", "seed": 6, "wins": 16, "record": "16-12",
                "streak": "", "streak_n": 0},
        "LAL": {"conf": "西部", "seed": 3, "wins": 20, "record": "20-10",
                "streak": "", "streak_n": 0},
        "OKC": {"conf": "西部", "seed": 2, "wins": 25, "record": "25-7",
                "streak": "", "streak_n": 0},
        "MIN": {"conf": "西部", "seed": 4, "wins": 21, "record": "21-10",
                "streak": "", "streak_n": 0},
        "DEN": {"conf": "西部", "seed": 5, "wins": 21, "record": "21-9",
                "streak": "", "streak_n": 0},
        "GS": {"conf": "西部", "seed": 10, "wins": 15, "record": "15-15",
               "streak": "2连败", "streak_n": -2},
    }
    return {
        "finals": [], "scorers": [], "standings": standings,
        "yang": {"text": "杨瀚森待命，下一场开拓者客战凯尔特人。",
                 "has_news": False},
        "chinese_players": [{
            "player": "赵博新", "league": "留洋塞尔维亚梅加青年队",
            "source": "直播吧", "headline": "赵博新将加盟塞尔维亚梅加",
            "summary_cn": "据直播吧报道：16岁中锋赵博新将加盟塞尔维亚梅加，"
                          "世青赛场均3.6次盖帽。", "score": 50}],
        "star_news": {"star": [], "team": [], "topic": []},
        "topic_rss": [], "trades": [], "injuries": [],
        "quotes": [{"quote": "圣诞大战看马刺打尼克斯，文班亚马值得熬夜",
                    "author": "球迷甲", "source": "虎扑", "lang": "zh",
                    "lights": 88, "replies": 12, "thread": "圣诞大战前瞻"}],
        "upcoming": _upcoming(), "stale_days": 0, "pending": 0,
        "game_day": date(2026, 12, 24), "injured_names": set(),
    }


class TestRestDayLoomy(unittest.TestCase):
    def test_event_classification_big_news(self):
        cases = [
            ("湖人官方宣布东契奇将缺席圣诞大战", "明日缺阵", 92),
            ("唐斯以4年2.2亿美元提前续约尼克斯", "续约大合同", 88),
            ("联盟重罚雄鹿没收两个首轮签", "联盟重罚", 90),
            ("德罗赞暂时离队商讨分道扬镳", "暂离买断", 85),
            ("杰伦·布朗与安踏达成多年合作协议", "代言中国", 72),
        ]
        for text, kind, base in cases:
            self.assertEqual(nd.classify_event(text), (kind, base), text)
        self.assertEqual(nd.sec3_target(0), 6)

    def test_zhao_boxin_tracked_and_grouped(self):
        self.assertIn("赵博新", [c[0] for c in nd.CHINESE_PLAYERS])
        self.assertEqual(
            nd.chinese_group("留洋塞尔维亚梅加青年队",
                             "赵博新将加盟塞尔维亚梅加", player="赵博新"),
            "留洋 / 青年赛场")

    def test_rest_day_four_sections(self):
        data = _data()
        nar = nd.template_narrative(date(2026, 12, 25), data)
        html = nd.build_html(date(2026, 12, 25), data, nar)
        self.assertIn("全联盟休战", html)
        self.assertNotIn("今日赛果", html)
        self.assertNotIn("球星表现", html)
        self.assertNotIn("球星动态 · 场外速览", html)
        for tag in ("联盟资讯 · 场外速览", "中国球员 · 追踪",
                    "球迷热评 · 一句话", "明日预告 · 12月26日 · 圣诞大战5场"):
            self.assertIn(tag, html)
        for num in ("01", "02", "03", "04"):
            self.assertIn(f'<span class="num">{num}</span>', html)
        self.assertNotIn('<span class="num">05</span>', html)
        self.assertIn("今日（12月25日）NBA无赛程经ESPN赛程确认", html)  # 12-29诚实化
        self.assertIn("留洋 / 青年赛场", html)
        text = nd.build_text(date(2026, 12, 25), data, nar, "x")
        self.assertIn("【01 联盟资讯", text)
        self.assertNotIn("今日赛果", text)

    def test_preview_themes_with_averages(self):
        nar = nd.template_narrative(date(2026, 12, 25), _data())
        joined = " ".join(nar["sec6_bullets"])
        self.assertIn("榜首对连败", joined)
        self.assertIn("文班亚马本季场均31.6分", joined)
        self.assertIn("东部前二对话", joined)
        self.assertIn("圣诞夜三连场", joined)


if __name__ == "__main__":
    unittest.main()
