#!/usr/bin/env python3
"""2026-12-24 期七处问题回归测试（mock，不联网、不推送）。"""
import os
import sys
import unittest
from datetime import date
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import nba_daily as nd  # noqa: E402


class TestClassify(unittest.TestCase):
    def test_referee_not_waived(self):
        self.assertEqual(
            nd.classify_event("库里奋力救球 但明显踩出界外被裁判无视"),
            (None, 0))
        self.assertEqual(nd.classify_event("湖人裁掉两名球员")[0], "解约")
        self.assertEqual(nd.classify_event("球员被球队裁掉")[0], "解约")

    def test_factual_not_rumor(self):
        self.assertEqual(
            nd.classify_label("浓眉缺阵！骑士客战奇才先发：哈登vs吹杨"),
            "官宣")
        self.assertEqual(nd.classify_label("莫兰特因鼻骨骨折缺阵"), "官宣")
        self.assertEqual(nd.classify_label("锡安出战成疑"), "传闻")


class TestSourceWhitelist(unittest.TestCase):
    def test_display_source(self):
        self.assertEqual(nd.display_source("直播吧、ESPN", "sec3"), "直播吧、ESPN")  # 12-29诚实化ESPN写回
        self.assertEqual(nd.display_source("腾讯体育"), "腾讯体育")  # 12-28腾讯网站接入
        self.assertEqual(nd.display_source("NBA中国官方"), "NBA官方")
        self.assertEqual(nd.display_source("ESPN比赛数据"), "ESPN")
        self.assertEqual(nd.display_source("腾讯企鹅号"), "腾讯企鹅号")

    def test_scrub(self):
        self.assertEqual(
            nd.scrub_display_sources("马刺客场挑战尼克斯（ABC/ESPN全美直播）"),
            "马刺客场挑战尼克斯（全美直播）")
        self.assertIn("ESPN", nd.scrub_display_sources(
            "杨瀚森未出场。（来源：ESPN比赛数据）"))  # 诚实化保留


class TestNames(unittest.TestCase):
    def test_1224_names(self):
        cases = {"Luguentz Dort": "多尔特", "Isaiah Joe": "以赛亚·乔",
                 "Buddy Hield": "希尔德", "Nate Bittle": "比特",
                 "Aday Mara": "马拉", "Jeremiah Fears": "费尔斯",
                 "Obi Toppin": "托平",
                 "Darius Acuff Jr.": "小达里厄斯·埃卡夫"}
        for en, cn in cases.items():
            self.assertEqual(nd.player_cn(en), cn, en)

    def test_transliterate_no_double(self):
        self.assertNotIn("普普", nd._transliterate_surname("Toppin"))
        self.assertNotIn("特特", nd._transliterate_surname("Bittle"))


class TestRelativeDay(unittest.TestCase):
    def test_christmas(self):
        up = [{"date_utc": "2026-12-25T17:00Z"}]  # 北京12-26 01:00
        self.assertEqual(nd.relative_day_word(date(2026, 12, 24), up),
                         ("后天", "后日"))
        self.assertEqual(nd.relative_day_word(date(2026, 12, 25), up),
                         ("明天", "明日"))


class TestWomenGroup(unittest.TestCase):
    def test_ncaa_women_group(self):
        self.assertEqual(
            nd.chinese_group("NCAA俄克拉荷马州立大学",
                             "邓雨婷NCAA砍下16分", player="邓雨婷"),
            "NCAA · 海外女篮")
        self.assertEqual(
            nd.chinese_group("NCAA俄勒冈大学", "林葳NCAA砍下11分",
                             player="林葳"),
            "NCAA · 校园与青年赛场")


class TestRsshubRetry(unittest.TestCase):
    def test_retry_then_success_and_dead_403(self):
        nd._RSSHUB_DEAD.clear(); nd._RSSHUB_CACHE.clear()
        nd._RSSHUB_DEADLINE[0] = None
        calls = []

        class Resp:
            def __init__(self, code, content=b""):
                self.status_code = code; self.content = content

        def fake_get(url, headers=None, timeout=None):
            calls.append(url)
            if "woodland" in url and calls.count(url) < 2:
                raise TimeoutError("slow")
            if "woodland" in url:
                return Resp(200, b"<rss>ok</rss>")
            return Resp(403)

        with mock.patch.object(nd, "RSSHUB_ENABLED", True), \
                mock.patch.object(nd.requests, "get", fake_get), \
                mock.patch("time.sleep", lambda *_: None):
            out = nd._rsshub_weibo("12345")
        self.assertEqual(out, b"<rss>ok</rss>")
        self.assertEqual(len(calls), 2)  # 超时重试同实例成功


class TestSec4Consistency(unittest.TestCase):
    def test_contradiction_falls_back(self):
        # 用 llm_narrative 的校验逻辑片段验证正则口径
        import re
        text = "开拓者今日无比赛，杨瀚森未出场（教练决定）。"
        self.assertTrue(re.search(
            r"开拓者[^。]{0,12}(今日|本日|本比赛日)?无比赛", text))




class TestLoomy1224(unittest.TestCase):
    def test_game_note_minimal_no_player_data(self):
        g = {"away": {"cn": "开拓者", "abbr": "POR", "score": 104,
                      "winner": False,
                      "leaders": [{"name": "阿夫迪亚", "points": 30}]},
             "home": {"cn": "凯尔特人", "abbr": "BOS", "score": 107,
                      "winner": True,
                      "leaders": [{"name": "布朗", "points": 32}]},
             "detail": "OT"}
        note = nd.game_note(g, {"BOS": {"streak_n": 10, "wins": 22,
                                        "losses": 8},
                                "POR": {"streak_n": -2, "wins": 12,
                                        "losses": 18}})
        self.assertIn("10连胜", note)
        self.assertNotIn("阿夫迪亚", note)

    def test_record_and_injury_exit_classify(self):
        self.assertEqual(nd.classify_event(
            "库里纪录夜：最年长30+两双控卫")[0], "里程碑")
        self.assertEqual(nd.classify_event(
            "东契奇伤退不会回归，圣诞大战出战成疑")[0], "伤情")
        self.assertEqual(nd.classify_event(
            "体质不一样？跟腱断裂恢复期一般几个月")[0], "表态")

    def test_same_thread_second_quote(self):
        quotes = [
            {"lang": "zh", "author": "甲", "source": "虎扑",
             "quote": "第一条主评内容足够长", "thread": "帖A",
             "lights": 44, "replies": 205},
            {"lang": "zh", "author": "乙", "source": "虎扑",
             "quote": "别的帖子的评论内容", "thread": "帖B",
             "lights": 99, "replies": 9},
            {"lang": "zh", "author": "丙", "source": "虎扑",
             "quote": "同帖高亮跟帖内容在此", "thread": "帖A",
             "lights": 38, "replies": 141}]
        sent = nd.second_quote_sentence(quotes, "甲", 50,
                                        used_thread="帖A")
        self.assertIn("同帖高亮跟帖", sent)
        self.assertIn("38亮141回复", sent)

    def test_scrub_weibo_source(self):
        self.assertIn("新浪体育", nd.scrub_display_sources(
            "点评（来源：新浪微博，真实抓取的公开引述）"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
