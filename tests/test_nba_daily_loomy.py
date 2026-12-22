#!/usr/bin/env python3
"""借鉴 loomy 任务描述 4 点改进的回归测试（本地 mock，不联网）。

1. 三站比分交叉验证：多数一致为准、1对1保留ESPN、中文源全挂以ESPN为准
2. 卡04 篇幅分级：杨瀚森≤3句、女篮/其他≤2句（模板截断+LLM校验回退）
3. 卡01 胜方队名加粗（CSS 800 + win 类）
4. 出图自检：PNG 尺寸/绿边/底部裁切像素检查
运行：python3 tests/test_nba_daily_loomy.py -v（仓库根目录）
"""
import os
import sys
import unittest
from datetime import date, datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.path.insert(0, os.path.dirname(__file__))
import nba_daily as nd  # noqa: E402
from test_nba_daily_fixes import make_data, run_llm  # noqa: E402

REPORT_DATE = date(2026, 12, 21)


def make_game(away="快船", home="热火", a_score="106", h_score="117"):
    return {
        "away": {"cn": away, "abbr": "LAC", "score": a_score,
                 "winner": int(a_score) > int(h_score), "leaders": [],
                 "record": "", "stat_leaders": {}, "rating_lines": {}},
        "home": {"cn": home, "abbr": "MIA", "score": h_score,
                 "winner": int(h_score) > int(a_score), "leaders": [],
                 "record": "", "stat_leaders": {}, "rating_lines": {}},
    }


def title(text):
    # 审计7：比分投票只收战报日标题，测试标题日期锚定 REPORT_DATE
    return (text, datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc),
            "https://example.invalid/")


class TestScoreCrossCheck(unittest.TestCase):
    def run_check(self, finals, hupu_scores=None, zhibo8=None, hupu_t=None,
                  sina=None):
        with mock.patch.object(nd, "_fetch_hupu_scores",
                               return_value=hupu_scores or {}), \
                mock.patch.object(nd, "_fetch_zhibo8_titles",
                                  return_value=zhibo8 or []), \
                mock.patch.object(nd, "_fetch_hupu_titles",
                                  return_value=hupu_t or []), \
                mock.patch.object(nd, "_fetch_sina_titles",
                                  return_value=sina or []):
            return nd.cross_check_scores(finals, REPORT_DATE)

    def test_title_score_parsing(self):
        votes = nd._score_votes_from_titles([
            title("[赛后]快船106-117热火，加兰16分2板7助"),
            title("半场战报-勇士47-53落后雄鹿"),
            title("湖人131-116森林狼，东契奇42分"),
        ])
        self.assertEqual(votes[frozenset(("快船", "热火"))],
                         {"快船": 106, "热火": 117})
        self.assertNotIn(frozenset(("勇士", "雄鹿")), votes)
        self.assertEqual(votes[frozenset(("湖人", "森林狼"))],
                         {"湖人": 131, "森林狼": 116})

    def test_majority_corrects_espn(self):
        finals = [make_game(a_score="106", h_score="115")]
        summary = self.run_check(
            finals,
            hupu_scores={frozenset(("快船", "热火")):
                         {"快船": 106, "热火": 117}},
            hupu_t=[title("[赛后]快船106-117热火")])
        self.assertEqual(finals[0]["home"]["score"], "117")
        self.assertTrue(finals[0]["home"]["winner"])
        self.assertIn("修正1", summary)

    def test_one_vs_one_keeps_espn(self):
        finals = [make_game()]
        summary = self.run_check(
            finals,
            hupu_scores={frozenset(("快船", "热火")):
                         {"快船": 106, "热火": 118}})
        self.assertEqual(finals[0]["home"]["score"], "117")
        self.assertIn("存疑保留ESPN1", summary)

    def test_agreement_and_no_cn_source(self):
        finals = [make_game()]
        summary = self.run_check(
            finals,
            hupu_scores={frozenset(("快船", "热火")):
                         {"快船": 106, "热火": 117}})
        self.assertIn("一致1", summary)
        finals = [make_game()]
        summary = self.run_check(finals)
        self.assertIn("以ESPN为准", summary)
        self.assertEqual(finals[0]["home"]["score"], "117")

    def test_stale_skips(self):
        finals = [make_game()]
        with mock.patch.object(nd, "_fetch_hupu_scores") as m:
            summary = nd.cross_check_scores(finals, REPORT_DATE, stale_days=1)
        m.assert_not_called()
        self.assertIn("跳过", summary)

    def test_hupu_scores_parsing(self):
        page = ("<html><body>12月21日 共3场比赛 "
                "奇才 102 篮网 105 数据 奇才(客) 篮网(主) 查看详情数据 "
                "活塞 87 凯尔特人 90 数据 活塞(客) 凯尔特人(主) 第三节 剩2:27 "
                "步行者 - 快船 - 12-21 11:00 前瞻</body></html>")
        resp = mock.Mock(text=page)
        resp.raise_for_status.return_value = None
        with mock.patch.object(nd.requests, "get", return_value=resp):
            votes = nd._fetch_hupu_scores(REPORT_DATE)
        self.assertEqual(votes, {frozenset(("奇才", "篮网")):
                                 {"奇才": 102, "篮网": 105}})


class TestSec4LengthGrading(unittest.TestCase):
    def test_sentence_count_and_trim(self):
        self.assertEqual(nd._sentence_count("一句。两句！（来源：虎扑）"), 2)
        trimmed = nd._trim_sentences("一。二。三。（来源：虎扑）", 2)
        self.assertEqual(trimmed, "一。二。（来源：虎扑）")

    def test_length_ok(self):
        self.assertTrue(nd.sec4_length_ok([
            "【NBA 赛场】开拓者赢球。杨瀚森未出场。开拓者目前西部第6。",
            "【WNBL · 海外女篮】杨舒予得到12分。球队取胜。（来源：虎扑）",
        ]))
        self.assertFalse(nd.sec4_length_ok([
            "【NBA 赛场】一。杨瀚森二。三。四。",
        ]))
        self.assertFalse(nd.sec4_length_ok([
            "【WNBA · 海外女篮】李月汝一。二。三。",
        ]))

    def test_template_sec4_within_limits(self):
        data = make_data()
        data["standings"] = {"POR": {"conf": "西部", "seed": 6,
                                     "record": "16胜11负", "streak": "",
                                     "streak_n": 0, "wins": "16",
                                     "losses": "11", "last10": ""}}
        nar = nd.template_narrative(REPORT_DATE, data)
        self.assertTrue(nd.sec4_length_ok(nar["sec4_paras"]),
                        nar["sec4_paras"])
        yang_paras = [p for p in nar["sec4_paras"] if "杨瀚森" in p]
        self.assertEqual(len(yang_paras), 1)

    def test_llm_overlong_sec4_trimmed_not_fallback(self):
        data = make_data()
        fallback = nd.template_narrative(REPORT_DATE, data)
        good_sec3 = ["[球队·官宣] 里夫斯动态：湖人官方宣布与里夫斯"
                     "完成续约。（来源：新浪体育）"]
        long_sec4 = [
            "【NBA 赛场】杨瀚森未出场。教练决定。伤情无变化。下一场再看。",
            "【WNBL · 海外女篮】杨舒予得到12分。球队取胜。过程一波三折。"
            "（来源：虎扑）",
        ]
        out = run_llm(data, fallback, good_sec3, long_sec4)
        self.assertTrue(nd.sec4_length_ok(out["sec4_paras"]))  # 裁剪保留LLM文案
        self.assertIn("杨瀚森", "".join(out["sec4_paras"]))


class TestWinnerBold(unittest.TestCase):
    def test_css_and_html(self):
        self.assertIn(".g-line .team.win", nd.CSS)
        self.assertRegex(nd.CSS, r"\.team\.win \{[^}]*font-weight:800")
        data = make_data()
        data["finals"] = [make_game()]
        nar = nd.template_narrative(REPORT_DATE, data)
        html = nd.build_html(REPORT_DATE, data, nar)
        self.assertIn('<span class="team win">热火</span>', html)
        self.assertIn('<span class="team">快船</span>', html)
        self.assertIn("交叉验证", html)


class TestRenderSelfCheck(unittest.TestCase):
    def _make_png(self, path, size=(1920, 3000), green=False,
                  footer=True):
        from PIL import Image, ImageDraw
        im = Image.new("RGB", size, (10, 18, 38))
        d = ImageDraw.Draw(im)
        if footer:
            d.rectangle([100, size[1] - 200, 900, size[1] - 160],
                        fill=(200, 210, 230))
        if green:
            d.rectangle([0, 0, 60, 60], fill=(0, 255, 0))
        im.save(path)

    def test_pixel_problems(self):
        import tempfile
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("本地无 PIL（Actions 环境按 requirements 安装）")
        with tempfile.TemporaryDirectory() as td:
            good = os.path.join(td, "good.png")
            self._make_png(good)
            self.assertEqual(nd._png_pixel_problems(good), [])
            self.assertEqual(nd._png_dimensions(good), (1920, 3000))

            green = os.path.join(td, "green.png")
            self._make_png(green, green=True)
            self.assertTrue(any("绿" in p
                                for p in nd._png_pixel_problems(green)))

            no_footer = os.path.join(td, "nofooter.png")
            self._make_png(no_footer, footer=False)
            self.assertTrue(any("页脚" in p
                                for p in nd._png_pixel_problems(no_footer)))

            narrow = os.path.join(td, "narrow.png")
            self._make_png(narrow, size=(960, 3000))
            self.assertTrue(any("宽度" in p
                                for p in nd._png_pixel_problems(narrow)))


if __name__ == "__main__":
    unittest.main()
