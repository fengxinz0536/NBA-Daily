#!/usr/bin/env python3
"""2026-12-20 日报三瑕疵的回归测试（本地 mock，不联网、不发 PushPlus）。

坏条目取自 12-20 真实日报正文：
1. 03 只有 2 条且保留英文标题，第二条是泛泛交易汇总帖，新浪中文条未入选；
2. 04 条目缺来源标注；
3. 04 分组错位：曾凡博 CBA 语境被分到「NCAA · G League」，
   杨舒予 WNBL 条目未标注联赛本身。
运行：python3 tests/test_nba_daily_fixes.py -v（仓库根目录）
"""
import json
import os
import sys
import unittest
from datetime import date, datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import nba_daily as nd  # noqa: E402

# 12-20 日报 03 的两条坏条目（[标签] 为版式剥离前的形态）
BAD_SEC3 = [
    "[传闻] Mike Brown calls out starting five after 'inconsistent' "
    "Knicks lose to Wizards：尼克斯在输给奇才后，主教练Mike Brown"
    "对首发五人进行了批评。",
    "[话题] NBA buzz：Latest on trades, news, roster moves and intel "
    "for the 2026-27 season：NBA交易、新闻、阵容变动和情报的最新消息。",
]
# 12-20 日报 04 的三段（无来源、分组错位）
BAD_SEC4 = [
    "【NBA 赛场】杨瀚森未出场（COACH'S DECISION）。",
    "【WNBA · 海外女篮】发挥不错！杨舒予今日WNBL比赛7投4中&三分5中3"
    "得到12分4助1帽。",
    "【NCAA · G League】【G League】常规赛第15轮最佳阵容："
    "曾凡博&焦泊乔&高诗岩&古德温&徐杰入选。",
]


def make_data():
    """最小 mock 数据：含新浪中文条（03）与 12-20 的中国球员条目（04）。"""
    sina_item = {
        "when": datetime.now(timezone.utc), "label": "官宣", "kind": "球队",
        "headline": "湖人官方宣布与里夫斯完成续约", "description": "",
        "keyword_hit": True, "subhead": "里夫斯动态", "source": "新浪体育",
        "summary_cn": "据新浪体育报道：湖人官方宣布与里夫斯完成续约。",
    }
    return {
        "game_day": date(2026, 12, 19), "stale_days": 0, "pending": 0,
        "finals": [], "scorers": [], "standings": {}, "upcoming": [],
        "yang": {"text": "开拓者本场输球。杨瀚森未出场（教练决定）。",
                 "has_news": True},
        "chinese_players": [
            {"player": "杨舒予", "league": "中国女篮", "source": "虎扑",
             "headline": "发挥不错！杨舒予今日WNBL比赛7投4中&三分5中3"
                         "得到12分4助1帽",
             "description": "",
             "summary_cn": "据虎扑报道：发挥不错！杨舒予今日WNBL比赛7投4中"
                           "&三分5中3得到12分4助1帽。"},
            {"player": "曾凡博", "league": "G League", "source": "虎扑",
             "headline": "【G League】常规赛第15轮最佳阵容：曾凡博&焦泊乔"
                         "&高诗岩&古德温&徐杰入选",
             "description": "",
             "summary_cn": "据虎扑报道：【G League】常规赛第15轮最佳阵容："
                           "曾凡博&焦泊乔&高诗岩&古德温&徐杰入选。"},
        ],
        "trades": [], "injuries": [],
        "star_news": {"star": [], "team": [sina_item], "topic": []},
        "topic_rss": [], "quotes": [],
    }


def run_llm(data, fallback, sec3_items, sec4_paras):
    """mock 掉 LLM HTTP 调用（无真实 token、无网络），跑校验逻辑。"""
    parsed = {
        "summary": fallback["summary"],
        "sec1_headline": fallback["sec1_headline"],
        "sec1_intro": fallback["sec1_intro"],
        "game_notes": [],
        "sec2_headline": fallback["sec2_headline"],
        "sec2_paras": fallback["sec2_paras"],
        "sec3_headline": fallback["sec3_headline"],
        "sec3_items": sec3_items,
        "sec4_headline": fallback["sec4_headline"],
        "sec4_paras": sec4_paras,
        "sec5_quote": fallback["sec5_quote"],
        "sec5_para": fallback["sec5_para"],
        "sec6_headline": fallback["sec6_headline"],
        "sec6_para": fallback["sec6_para"],
        "sec6_bullets": [],
    }
    resp = mock.Mock()
    resp.json.return_value = {"choices": [{"message": {
        "content": json.dumps(parsed, ensure_ascii=False)}}]}
    resp.raise_for_status.return_value = None
    with mock.patch.dict(os.environ, {"LLM_API_KEY": "mock-only"}), \
            mock.patch.object(nd.requests, "post", return_value=resp):
        return nd.llm_narrative(date(2026, 12, 20), data, fallback)


class TestRoundupFilter(unittest.TestCase):
    def test_generic_roundup_headlines(self):
        self.assertTrue(nd.is_generic_roundup_headline(
            "NBA buzz: Latest on trades, news, roster moves and intel "
            "for the 2026-27 season"))
        self.assertTrue(nd.is_generic_roundup_headline(
            "NBA trade tracker: latest deals and intel"))
        self.assertFalse(nd.is_generic_roundup_headline(
            "Mike Brown calls out starting five after 'inconsistent' "
            "Knicks lose to Wizards"))

    def test_fetch_star_news_drops_buzz_keeps_sina(self):
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        articles = [{
            "headline": "NBA buzz: Latest on trades, news, roster moves "
                        "and intel for the 2026-27 season",
            "description": "All the latest buzz around the league.",
            "published": now, "categories": [],
        }]
        sina_titles = [("湖人官方宣布与里夫斯完成续约",
                        datetime.now(timezone.utc),
                        "https://example.invalid/1")]
        with mock.patch.object(nd, "fetch_news_articles",
                               return_value=articles), \
                mock.patch.object(nd, "_fetch_sina_titles",
                                  return_value=sina_titles), \
                mock.patch.object(nd, "_fetch_zhibo8_titles",
                                  return_value=[]), \
                mock.patch.object(nd, "_fetch_hupu_titles",
                                  return_value=[]):
            out = nd.fetch_star_news()
        headlines = [i["headline"] for b in out.values() for i in b]
        self.assertFalse(any("Latest on trades" in h for h in headlines))
        self.assertTrue(any("新浪体育" == i["source"]
                            for b in out.values() for i in b))

    def test_fetch_trades_drops_tracker(self):
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        articles = [{
            "headline": "NBA trade tracker: latest deals and intel",
            "description": "", "published": now, "categories": [],
        }]
        with mock.patch.object(nd, "fetch_news_articles",
                               return_value=articles):
            self.assertEqual(nd.fetch_trades(), [])


class TestSec3Validation(unittest.TestCase):
    def test_bad_items_rejected(self):
        for item in BAD_SEC3:
            self.assertFalse(nd.sec3_item_ok(item), item)

    def test_good_item_accepted(self):
        self.assertTrue(nd.sec3_item_ok(
            "[球队·官宣] 里夫斯动态：湖人官方宣布与里夫斯完成续约。"
            "（来源：新浪体育）"))
        self.assertTrue(nd.sec3_item_ok(
            "[伤病] 某球星伤情：湖人缺阵（膝盖），预计下月复出。"
            "（来源：ESPN伤病名单）"))

    def test_llm_bad_sec3_falls_back_to_template_with_sina(self):
        data = make_data()
        fallback = nd.template_narrative(date(2026, 12, 20), data)
        out = run_llm(data, fallback, BAD_SEC3, BAD_SEC4)
        self.assertEqual(out["sec3_items"], fallback["sec3_items"])
        joined = "".join(out["sec3_items"])
        self.assertIn("新浪体育", joined)
        self.assertNotIn("Mike Brown calls out", joined)
        self.assertNotIn("Latest on trades", joined)


class TestSec4SourceAndGrouping(unittest.TestCase):
    def test_template_sec4_has_source_and_right_groups(self):
        data = make_data()
        nar = nd.template_narrative(date(2026, 12, 20), data)
        for para in nar["sec4_paras"]:
            # 杨瀚森数据段版面不露ESPN来源（2026-12-24白名单），可无来源
            if "杨瀚森" not in para:
                self.assertRegex(para, r"来源[:：]|据.+报道", para)
            self.assertNotIn("ESPN", para)
        joined = "\n".join(nar["sec4_paras"])
        self.assertIn("【WNBL · 海外女篮】", joined)
        self.assertIn("【CBA · 国内联赛】", joined)
        self.assertNotIn("NCAA · G League", joined)
        self.assertNotIn("【G League】", joined)

    def test_llm_bad_sec4_gets_source_and_regrouped(self):
        data = make_data()
        fallback = nd.template_narrative(date(2026, 12, 20), data)
        good_sec3 = ["[球队·官宣] 里夫斯动态：湖人官方宣布与里夫斯"
                     "完成续约。（来源：新浪体育）"]
        out = run_llm(data, fallback, good_sec3, BAD_SEC4)
        for para in out["sec4_paras"]:
            if "杨瀚森" not in para:
                self.assertRegex(para, r"来源[:：]|据.+报道", para)
            self.assertNotIn("ESPN", para)
        joined = "\n".join(out["sec4_paras"])
        self.assertIn("【WNBL · 海外女篮】", joined)
        self.assertIn("【CBA · 国内联赛】", joined)
        self.assertNotIn("NCAA · G League", joined)
        self.assertNotIn("【G League】", joined)

    def test_league_context_detection(self):
        self.assertEqual(nd.chinese_group("G League", "常规赛第15轮最佳阵容"),
                         "CBA · 国内联赛")
        self.assertEqual(nd.chinese_group("中国女篮", "今日WNBL比赛"),
                         "WNBL · 海外女篮")
        self.assertEqual(nd.chinese_group("中国女篮", "国家队集训名单公布"),
                         "女篮动态")  # 拿不准用中性名，不错标 WNBA
        self.assertEqual(nd.chinese_group("G League", "发展联盟首秀"),
                         "NCAA · 校园与青年赛场")
        self.assertEqual(nd.chinese_group("WNBA达拉斯飞翼", ""),
                         "WNBA · 海外女篮")




class TestSec4FallbackAndRender(unittest.TestCase):
    def test_unsourceable_sec4_para_falls_back(self):
        data = make_data()
        fallback = nd.template_narrative(date(2026, 12, 20), data)
        good_sec3 = ["[球队·官宣] 里夫斯动态：湖人官方宣布与里夫斯"
                     "完成续约。（来源：新浪体育）"]
        bad_sec4 = ["【NBA 赛场】杨瀚森未出场。",
                    "【NBA 赛场】联盟今日还有其他动态值得留意。"]
        out = run_llm(data, fallback, good_sec3, bad_sec4)
        for para in out["sec4_paras"]:
            if "杨瀚森" not in para:
                self.assertRegex(para, r"来源[:：]|据.+报道", para)
            self.assertNotIn("ESPN", para)
        self.assertTrue(any("杨舒予" in p for p in out["sec4_paras"]))

    def test_build_html_groups_and_sina(self):
        data = make_data()
        nar = nd.template_narrative(date(2026, 12, 20), data)
        nar["game_notes"] = []
        html = nd.build_html(date(2026, 12, 20), data, nar)
        self.assertIn("WNBL · 海外女篮", html)
        self.assertIn("CBA · 国内联赛", html)
        self.assertNotIn("NCAA · G League", html)
        self.assertIn("新浪体育", html)
        self.assertNotIn("Latest on trades", html)


if __name__ == "__main__":
    unittest.main()
