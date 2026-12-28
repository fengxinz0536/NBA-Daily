#!/usr/bin/env python3
"""2026-12-29 修复回归（loomy 12-28 对比）：03同人硬去重/话题封顶/
大事保位/过期缺席、04女篮宁缺毋滥/杨瀚森背景/病句/刘浩鑫、
02译名校验放宽、05焦点加权粗口过滤。mock 不联网。"""
import os, sys, unittest
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import nba_daily as nd

NOW = datetime(2026, 12, 29, 6, 0, tzinfo=timezone.utc)


def _item(headline, source="新浪体育", score=80, event=None, when=NOW):
    it = {"headline": headline, "description": "", "source": source,
          "when": when, "label": "传闻", "kind": "球星",
          "subhead": headline[:8], "summary_cn": f"据{source}报道：{headline}。",
          "score": score}
    if event:
        it["event"] = event
    nd._score_news_item(it, anchor=NOW)
    it["score"] = score
    return it


def _data(star, finals=None):
    return {"finals": finals or [], "yang": {"has_news": False, "text": ""},
            "chinese_players": [], "trades": [], "injuries": [],
            "standings": {},
            "star_news": {"star": star, "team": [], "topic": []},
            "topic_rss": []}


class TestSec3Dedup(unittest.TestCase):
    def test_same_person_diff_category_dedup(self):
        # 克林根伤退两条分类不同（伤情/明日缺阵）+ 特伦特解约两条
        star = [
            _item("克林根右脚踝扭伤伤退本场不会回归", score=95, event="伤情"),
            _item("开拓者官方：克林根明日缺阵", score=94, event="明日缺阵"),
            _item("雄鹿官方终止特伦特合同", score=93, event="解约"),
            _item("特伦特计划重返开拓者签约", score=92, event="签约"),
            _item("库里右膝核磁检查将缺席对阵太阳", score=90),
            _item("里德申请交易森林狼听取报价", score=89),
            _item("浓眉生涯总得分突破20000分里程碑", score=88),
        ]
        sel = nd.select_sec3_items(_data(star))
        heads = "；".join(x["headline"] for x in sel)
        self.assertEqual(heads.count("克林根"), 1, heads)
        # 特伦特只占一格（合并条 headline 含分号拼接时仍是一条）
        self.assertEqual(
            sum(1 for x in sel if "特伦特" in x["headline"]), 1, heads)
        self.assertIn("库里", heads)
        self.assertIn("里德", heads)
        self.assertIn("浓眉", heads)

    def test_dedupe_texts_backfill(self):
        items = ["克林根伤情：克林根扭伤伤退。（来源：新浪体育）",
                 "克林根缺阵：克林根明日缺阵。（来源：直播吧）",
                 "特伦特解约：雄鹿终止特伦特合同。（来源：虎扑）"]
        fb = ["库里伤情：库里核磁缺席太阳。（来源：新浪体育）",
              "里德交易：里德申请交易。（来源：直播吧）"]
        out = nd.dedupe_sec3_texts(items, fb, target=4)
        self.assertEqual(len(out), 4)
        self.assertEqual(sum("克林根" in x for x in out), 1)
        self.assertTrue(any("库里" in x for x in out))

    def test_topic_cap_and_major_events(self):
        self.assertEqual(nd.classify_event("库里右膝核磁将缺席太阳")[0], "伤情")
        self.assertGreaterEqual(
            nd.classify_event("库里右膝核磁将缺席太阳")[1], 85)
        self.assertEqual(nd.classify_event("里德申请交易")[0], "交易申请")
        self.assertEqual(
            nd.classify_event("浓眉生涯总得分突破20000分")[0], "里程碑")
        topic = {"headline": "弗拉格新秀赛季与詹姆斯对比话题热议",
                 "description": "", "source": "新浪体育", "when": NOW}
        self.assertLessEqual(nd._score_news_item(topic, anchor=NOW), 48)

    def test_expired_absence_filtered(self):
        finals = [{"away": {"cn": "湖人", "score": 110, "winner": True},
                   "home": {"cn": "国王", "score": 100, "winner": False}}]
        star = [
            _item("詹姆斯将缺席本场比赛湖人迎战国王", score=99),
            _item("库里核磁检查将缺席对阵太阳", score=90),
            _item("里德申请交易", score=89),
        ]
        # 库里条含「对阵」未来标记保留；詹姆斯条无未来标记且湖人已完赛
        star[0]["headline"] = "詹姆斯将缺席湖人本场比赛"
        sel = nd.select_sec3_items(_data(star, finals))
        heads = "；".join(x["headline"] for x in sel)
        self.assertNotIn("詹姆斯将缺席", heads)
        self.assertIn("库里", heads)


class TestSec4(unittest.TestCase):
    def test_uncertain_women_filtered(self):
        self.assertTrue(nd._uncertain_women_item(
            "王思雨", "王思雨？WNBL某球员与主教练不和考虑提前回国",
            "WNBL墨尔本南部飞翼"))
        self.assertFalse(nd._uncertain_women_item(
            "王思雨", "王思雨WNBL砍下18分6篮板", "WNBL"))
        self.assertEqual(nd._cn_news_items(
            "王思雨？WNBL某球员与主教练不和考虑提前回国",
            "直播吧", NOW, ""), [])
        ok = nd._cn_news_items("韩旭WNBL砍下26分10篮板两双",
                               "直播吧", NOW, "")
        self.assertEqual(len(ok), 1)

    def test_liu_haoxin_tracked(self):
        names = {cn: league for cn, _e, league in nd.CHINESE_PLAYERS}
        self.assertIn("刘浩鑫", names)
        self.assertIn("Link Academy", names["刘浩鑫"])
        self.assertEqual(
            nd.chinese_group(names["刘浩鑫"], "美高邀请赛刘浩鑫出战",
                             player="刘浩鑫"),
            "NCAA · 校园与青年赛场")

    def test_yang_sentence_no_dup_team(self):
        data = {"chinese_players": []}
        out = nd.normalize_sec4_paras(
            ["【NBA 赛场】开拓者本场 开拓者97:104活塞，杨瀚森出场7分钟。"],
            data)
        self.assertNotIn("开拓者本场 开拓者", out[0])
        self.assertIn("本场开拓者97:104活塞", out[0])


class TestSec2Sec5(unittest.TestCase):
    def test_murray_lundberg_names(self):
        self.assertEqual(nd.player_cn("Jamal Murray"), "默里")
        self.assertEqual(nd.player_cn("Yaxel Lendeborg"), "伦德博格")
        self.assertIn("伦德博格", nd.cn_names_in_text("勒恩德博尔格砍下20分"))
        self.assertIn("默里", nd.cn_names_in_text("贾马尔·穆雷砍下30分"))

    def test_quote_bad_words(self):
        self.assertFalse(nd._quote_ok("这球打得我吃一坨都行啊真的"))
        self.assertTrue(nd._quote_ok("雷霆三阵掀翻火箭这场太硬了"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
