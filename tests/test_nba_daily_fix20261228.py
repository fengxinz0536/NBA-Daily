#!/usr/bin/env python3
"""2026-12-28 修复回归：RSSHub停用/ESPN弱化/新浪优先/腾讯网站/
中国球员保位新鲜度/资讯去重时态/热评指代/胜方成语。mock不联网。"""
import os, sys, unittest
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import nba_daily as nd

class TestSources(unittest.TestCase):
    def test_rsshub_disabled(self):
        self.assertFalse(nd.RSSHUB_ENABLED)
        with self.assertRaises(RuntimeError):
            nd._rsshub_weibo("123")
    def test_source_scores(self):
        now = datetime.now(timezone.utc)
        def item(src):
            return {"headline": "湖人官方宣布签约新援", "description": "",
                    "source": src, "when": now}
        self.assertGreater(nd._score_news_item(item("新浪体育"), anchor=now),
                           nd._score_news_item(item("直播吧"), anchor=now))
        self.assertLess(nd._score_news_item(item("ESPN"), anchor=now),
                        nd._score_news_item(item("直播吧"), anchor=now))
    def test_stale_tense_penalty(self):
        now = datetime.now(timezone.utc)
        old = {"headline": "德罗赞将缺席圣诞大战", "description": "",
               "source": "直播吧", "when": now - timedelta(hours=30)}
        fresh = dict(old, when=now)
        self.assertLess(nd._score_news_item(old, anchor=now),
                        nd._score_news_item(fresh, anchor=now) - 40)
    def test_tencent_jsonld(self):
        page = ('<script type="application/ld+json">{"mainEntity":'
                '{"itemListElement":[{"name":"杨瀚森打出好球主帅回应",'
                '"url":"https://news.qq.com/rain/a/X",'
                '"item":{"datePublished":"2026-12-27T18:38:38+08:00"}}]}}'
                '</script>')
        items = nd._parse_tencent_channel_jsonld(page)
        self.assertEqual(len(items), 1)
        self.assertIn("杨瀚森", items[0][0])

class TestChinese(unittest.TestCase):
    def test_summary_filtered(self):
        when = datetime.now(timezone.utc)
        self.assertEqual(nd._cn_news_items(
            "本周海外球员战绩&赛程 冉珂嘉21分 韩旭两双", "直播吧", when, ""), [])
    def test_roster_groups(self):
        self.assertEqual(nd.chinese_group("WNBA纽约/WNBL吉朗", "NCAA女篮",
                                          player="韩旭"), "WNBL · 海外女篮")
        self.assertEqual(nd.chinese_group("CBA广东队", "广东队流感",
                                          player="崔永熙"), "CBA · 国内联赛")
        self.assertEqual(nd.chinese_group("NCAA泽维尔", "21分",
                                          player="冉珂嘉"), "NCAA · 海外女篮")
    def test_normalize_dedupe(self):
        data = {"chinese_players": [{"player": "冉珂嘉", "league": "NCAA泽维尔",
                                     "source": "直播吧", "headline": "冉珂嘉21分",
                                     "summary_cn": "冉珂嘉21分"}]}
        paras = ["【NCAA · 海外女篮】据直播吧报道：据直播吧报道：冉珂嘉21分。",
                 "【NCAA · 海外女篮】据直播吧报道：冉珂嘉21分。"]
        out = nd.normalize_sec4_paras(paras, data)
        self.assertEqual(len(out), 1)
        self.assertNotIn("报道：据", out[0])
    def test_yang_play_context(self):
        summary = {"boxscore": {"players": [{"statistics": [{"athletes": [
            {"athlete": {"id": "1", "displayName": "Robert Williams III"}},
            {"athlete": {"id": "2", "displayName": "Ja Morant"}}]}]}]},
            "plays": [
                {"text": "Yang Hansen enters the game for Robert Williams III",
                 "period": {"number": 2}, "clock": {"displayValue": "5:09"},
                 "participants": [{"athlete": {"id": nd.YANG_HANSEN_ID}}]},
                {"text": "Ja Morant makes 25-foot three point jumper (Yang Hansen assists)",
                 "period": {"number": 2}, "clock": {"displayValue": "4:59"},
                 "participants": []},
                {"text": "Sidy Cissoko enters the game for Yang Hansen",
                 "period": {"number": 2}, "clock": {"displayValue": "1:49"},
                 "participants": []}]}
        dur, bg = nd._yang_play_context(summary)
        self.assertEqual(dur, "3分20秒")
        self.assertIn("登场10秒后助攻莫兰特", bg)

class TestSec3(unittest.TestCase):
    def test_official_terminate_not_rumor(self):
        self.assertEqual(nd.classify_label("雄鹿官方终止特伦特合同"), "官宣")
    def test_daily_statement(self):
        self.assertEqual(nd.classify_event("库里：这里就是家")[0], "表态")
    def test_trent_entity(self):
        self.assertIn("小加里·特伦特", nd._entities_in("特伦特计划重返开拓者"))
    def test_english_name_cn(self):
        self.assertIn("戴尔·埃利斯", nd.cn_names_in_text("超越Dale Ellis纪录"))

class TestSec5Sec2(unittest.TestCase):
    def test_epithet_binding(self):
        finals = [{"away": {"cn": "太阳", "score": 100},
                   "home": {"cn": "独行侠", "score": 110}}]
        scorers = [{"name": "布克", "team": "太阳", "points": 31,
                    "rebounds": 5, "assists": 5, "game": "太阳100:110独行侠"}]
        self.assertEqual(nd.sec5_background(
            "两连MVP就这水平", finals, scorers, "布克31分超皮蓬"), "")
    def test_winner_negative_idiom(self):
        finals = [{"away": {"cn": "马刺", "winner": True},
                   "home": {"cn": "尼克斯", "winner": False}}]
        scorers = [{"name": "文班亚马", "team": "马刺"}]
        self.assertTrue(nd.team_attribution_errors(
            "文班亚马独木难支率队取胜", scorers, finals))

if __name__ == "__main__":
    unittest.main(verbosity=2)
