#!/usr/bin/env python3
"""2026-12-29 审计编辑层五条修复回归（赶 12-30 期）。mock 不联网。

1. 02 完整性闸门 2. 03 串版/言论配额/增量门 3. 标签标题对账
4. 跨板块去重 + 05 相关性撤版 5. 04 负面动态双源门
"""
import os
import sys
import unittest
from datetime import date, datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import nba_daily as nd  # noqa: E402

NOW = datetime(2026, 12, 29, 6, 0, tzinfo=timezone.utc)
RD = date(2026, 12, 29)


def _item(headline, source="新浪体育", score=80, event=None):
    it = {"headline": headline, "description": "", "source": source,
          "when": NOW, "label": "传闻", "kind": "球星",
          "subhead": headline[:8],
          "summary_cn": f"据{source}报道：{headline}。", "score": score}
    if event:
        it["event"] = event
    nd._score_news_item(it, anchor=NOW)
    it["score"] = score
    return it


def _data(star, finals=None, chinese=None, yang=None):
    return {"finals": finals or [],
            "yang": yang or {"has_news": False, "text": ""},
            "chinese_players": chinese or [], "trades": [],
            "injuries": [], "standings": {}, "upcoming": [],
            "star_news": {"star": star, "team": [], "topic": []},
            "topic_rss": []}


def _game(away, home, aw, hw):
    return {"away": {"cn": away, "score": 110 if aw else 100,
                     "winner": aw},
            "home": {"cn": home, "score": 110 if hw else 100,
                     "winner": hw},
            "leaders": {}, "boxscore_lines": []}


class TestSec2Completeness(unittest.TestCase):
    SCORERS = [
        {"name": "约基奇", "team": "掘金", "points": 32},
        {"name": "麦克丹尼尔斯", "team": "森林狼", "points": 25},
        {"name": "戈贝尔", "team": "森林狼", "points": 17},
        {"name": "穆雷", "team": "掘金", "points": 28},
    ]
    FINALS = [_game("森林狼", "掘金", False, True)]

    def test_degraded_list_fails(self):
        # 12-29 退化形态：通用标题、无队名、人数不足、未排序
        errs = nd.sec2_completeness_errors(
            "数据统计", ["麦克丹尼尔斯25分；约基奇32分。"],
            self.SCORERS, self.FINALS)
        joined = "；".join(errs)
        self.assertIn("通用标题", joined)
        self.assertIn("人数不足", joined)
        self.assertIn("未带队名", joined)

    def test_complete_ordered_passes(self):
        para = ("掘金的约基奇砍下32分；掘金的穆雷贡献28分；"
                "森林狼的麦克丹尼尔斯拿下25分；"
                "森林狼的戈贝尔得到17分。")
        self.assertEqual(nd.sec2_completeness_errors(
            "约基奇32分领跑", [para], self.SCORERS, self.FINALS), [])


class TestSec3Gates(unittest.TestCase):
    def test_cross_section_and_increment(self):
        self.assertTrue(nd._sec3_cross_section_reason(
            {"headline": "森林狼首发五人加起来抢了8个篮板"}))
        self.assertTrue(nd._sec3_cross_section_reason(
            {"headline": "篮球强档：明日湖人对阵国王"}))
        self.assertTrue(nd._sec3_cross_section_reason(
            {"headline": "帕森斯谈詹姆斯：他仍是联盟门面"}))
        self.assertFalse(nd._sec3_increment_ok(
            {"headline": "弗拉格与詹姆斯谁更强话题热议"}))
        self.assertTrue(nd._sec3_increment_ok(
            {"headline": "库里右膝核磁将缺席对阵太阳"}))

    def test_statement_quota_and_official_topic_not_headline(self):
        star = [
            _item("NBA官方话题：詹姆斯与弗拉格谁更强热议",
                  source="NBA官方", score=99, event="表态"),
            _item("詹姆斯谈弗拉格：年轻人未来可期", score=98,
                  event="表态"),
            _item("库里右膝核磁将缺席对阵太阳", score=90),
            _item("里德申请交易森林狼听取报价", score=89),
            _item("浓眉生涯总得分突破20000分里程碑", score=88),
            _item("雄鹿官方终止特伦特合同", score=87),
            _item("杜兰特回应解约风波：本人确认留队", score=86),
        ]
        sel = nd.select_sec3_items(_data(star))
        heads = [x["headline"] for x in sel]
        self.assertNotIn("话题", heads[0])
        stmt_pos = [i for i, x in enumerate(sel)
                    if nd._sec3_is_statement(x)]
        self.assertLessEqual(len(stmt_pos), 1, heads)
        if stmt_pos:
            self.assertGreaterEqual(stmt_pos[0], 3, heads)


class TestLabelTitleReconcile(unittest.TestCase):
    def test_official_fact_not_rumor(self):
        self.assertEqual(nd.reconcile_sec3_label(
            {"headline": "雄鹿官方终止特伦特合同", "source": "新浪体育"},
            "球星·传闻"), "官宣")
        self.assertEqual(nd.reconcile_sec3_label(
            {"headline": "克林根右脚踝扭伤伤退本场不会回归",
             "source": "直播吧"}, "传闻"), "官宣")
        self.assertEqual(nd.reconcile_sec3_label(
            {"headline": "曝雄鹿考虑裁掉特伦特", "source": "直播吧"},
            "官宣"), "传闻")

    def test_typo_intercept(self):
        self.assertEqual(nd.fix_editorial_typos("杜兰特代言解约"),
                         "杜兰特解约代言")
        self.assertEqual(nd._cn_subhead("耐克与杜兰特终止合作", "杜兰特"),
                         "杜兰特解约代言")
        self.assertEqual(nd._cn_subhead("若德罗赞达成解约", "德罗赞"),
                         "德罗赞解约")
        self.assertEqual(nd.reconcile_sec3_label(
            {"headline": "排名暗流：凯尔特人12连胜领跑",
             "event": "排名格局", "source": "ESPN"}, "传闻"), "官宣")


class TestCrossSectionAndSec5(unittest.TestCase):
    def test_sec3_sec4_same_event_once(self):
        chinese = [{"player": "王思雨", "league": "WNBA·海外女篮",
                    "headline": "王思雨所在球队官方宣布裁掉王思雨",
                    "summary_cn": "球队官方宣布裁掉王思雨。",
                    "event": "解约", "source": "直播吧"}]
        star = [
            _item("王思雨所在球队官方宣布裁掉王思雨", score=95),
            _item("库里右膝核磁将缺席对阵太阳", score=90),
            _item("里德申请交易森林狼听取报价", score=89),
            _item("浓眉生涯总得分突破20000分里程碑", score=88),
            _item("雄鹿官方终止特伦特合同", score=87),
        ]
        sel = nd.select_sec3_items(_data(
            star, chinese=chinese,
            yang={"has_news": True, "text": "杨瀚森待命。"}))
        self.assertFalse(any("王思雨" in x["headline"] for x in sel))

    def test_quote_relevance(self):
        finals = [_game("森林狼", "掘金", False, True)]
        scorers = [{"name": "约基奇", "team": "掘金", "points": 32}]
        self.assertTrue(nd.sec5_quote_relevant(
            "掘金这场赢在约基奇", finals, scorers))
        self.assertFalse(nd.sec5_quote_relevant(
            "当年选秀顺位之争还没结束", finals, scorers))

    def test_build_text_omits_sec5_and_renumbers(self):
        nar = {
            "summary": "总结。", "sec1_headline": "掘金胜森林狼",
            "sec1_intro": "介绍。", "game_notes": ["掘金胜。"],
            "sec2_headline": "约基奇32分", "sec2_paras": ["掘金的约基奇32分。"],
            "sec3_headline": "库里伤情", "sec3_items": ["库里伤情：核磁。（来源：新浪体育）"],
            "sec4_headline": None, "sec4_paras": None,
            "sec5_quote": None, "sec5_para": None,
            "sec6_headline": "明日焦点", "sec6_bullets": ["湖人对阵国王。"],
            "sec6_para": "湖人对阵国王。",
        }
        data = {"finals": [_game("森林狼", "掘金", False, True)],
                "upcoming": [], "standings": {}, "scorers": []}
        text = nd.build_text(RD, data, nar, "")
        self.assertNotIn("球迷热评", text)
        self.assertIn("【04 明日预告】", text)


class TestNegativeDoubleSource(unittest.TestCase):
    def _fetch(self, titles_by_source):
        src_names = {"sina": "新浪体育", "zhibo8": "直播吧",
                     "hupu": "虎扑", "tencent": "腾讯体育"}
        patches = []
        for fn, key in (("_fetch_sina_cn_news", "sina"),
                        ("_fetch_zhibo8_cn_news", "zhibo8"),
                        ("_fetch_hupu_cn_news", "hupu"),
                        ("_fetch_tencent_cn_news", "tencent")):
            items = []
            for title, when, link in titles_by_source.get(key, []):
                items += nd._cn_news_items(title, src_names[key],
                                           when, link)
            patches.append(mock.patch.object(
                nd, fn, return_value=items))
        for p in patches:
            p.start()
        try:
            return nd.fetch_chinese_cn_news(report_date=RD)
        finally:
            for p in patches:
                p.stop()

    def test_single_source_negative_dropped(self):
        items = self._fetch({"zhibo8": [
            ("曝林葳将被球队裁掉去留成疑", NOW, "")]})
        self.assertFalse(any(i["player"] == "林葳" for i in items))

    def test_double_source_negative_kept(self):
        items = self._fetch({
            "zhibo8": [("曝林葳将被球队裁掉去留成疑", NOW, "")],
            "sina": [("林葳恐被裁掉未来去向成疑", NOW, "")],
        })
        kept = [i for i in items if i["player"] == "林葳"]
        self.assertTrue(kept)
        self.assertGreaterEqual(
            len(kept[0].get("corroborating_sources") or []), 2)

    def test_official_negative_kept_single_source(self):
        items = self._fetch({"zhibo8": [
            ("王思雨所在球队官方宣布裁掉王思雨", NOW, "")]})
        self.assertTrue(any(i["player"] == "王思雨" for i in items))


if __name__ == "__main__":
    unittest.main()
