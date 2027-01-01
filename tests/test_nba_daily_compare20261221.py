#!/usr/bin/env python3
"""2026-12-21 与 loomy 日报对比后修复的回归测试（本地 mock，不联网）。

对比结论（我们 12-21 期 vs loomy 12-21 期）：
1. 01 单场注记 2-3 句套话+重复排名，loomy 每场一句；7 名得分王英文上版。
2. 02 模板「同样抢眼」x3、无比赛语境。
3. 03 选条按来源/时间：标题党、国内联赛加盟、日常表态、泛话题入选，
   恩比德伤情/Stein 合同空缺被挤掉；小标题截断「克莱距300」。
4. 04 追踪名单漏黄秋实（日本B联赛30+10）、林葳（NCAA 11分）；
   杨瀚森误选半场战报帖带 emoji；无比赛日没有待命/下一场语境。
5. 05 引语带「火箭vs猛龙 NBA」话题尾巴。
6. 06 焦点战只算胜场漏全美直播湖人主场；连胜条只罗列名单不配对。
运行：python3 tests/test_nba_daily_compare20261221.py -v
"""
import os
import sys
import unittest
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import nba_daily as nd  # noqa: E402


def game(away, a_score, home, h_score, a_leader, h_leader, tv=None):
    def side(cn, score, leader, winner):
        return {"abbr": cn, "cn": cn, "score": score, "winner": winner,
                "leaders": [{"name": leader[0], "points": leader[1]}],
                "stat_leaders": {}, "rating_lines": {}}
    return {"away": side(away, a_score, a_leader, a_score > h_score),
            "home": side(home, h_score, h_leader, h_score > a_score),
            "completed": True, "date_utc": "2026-12-22T01:00Z",
            "national_tv": tv or [], "event_id": "1", "detail": ""}


class TestNamesAndNotes(unittest.TestCase):
    def test_unmapped_leaders_now_chinese(self):
        for en in ("Collin Murray-Boyles", "Cedric Coward", "Ace Bailey",
                   "Darius Acuff Jr.", "Daniss Jenkins",
                   "Gary Trent Jr.", "Max Strus"):
            self.assertRegex(nd.player_cn(en), r"[\u4e00-\u9fff]", en)

    def test_game_note_one_sentence_no_standings(self):
        g = game("火箭", 106, "猛龙", 108, ("申京", 26),
                 ("科林·默里-博伊尔斯", 20))
        standings = {"火箭": {"streak_n": -1, "seed": 8, "record": "12-16",
                              "conf": "东部"},
                     "猛龙": {"streak_n": 1, "seed": 8, "record": "12-16",
                              "conf": "东部"}}
        note = nd.game_note(g, standings)
        self.assertEqual(note.count("。"), 1, note)
        self.assertNotIn("东部第", note)
        self.assertNotIn("申京26分", note)  # loomy极简注记，数据放02


class TestSec3Selection(unittest.TestCase):
    def titles(self):
        now = datetime.now(timezone.utc)
        raw = [
            "俄克拉荷马的悲惨世界！美媒：教练比球员还多.....太惨了",
            "新疆&浙江旧将！宁波男篮官方：刘懿霆正式加盟球队",
            "拉文谈热火：他们队里有两位全明星&其中一位还是FMVP 真的很强",
            "里程碑预警！克莱距3000记三分仅差4球 历史第三人！",
            "队记：恩比德遭遇左脚踝扭伤/骨挫伤 一周后将接受重新评估！",
            "Stein：联盟仅剩13个正式合同空缺 火箭&76人&骑士&马刺等队在列",
            "东部第11了！Amick：骑士已被逼到墙角 但仍非常不愿解雇阿特金森",
        ]
        return [(t, now, "https://example.invalid/") for t in raw]

    def test_filters_and_importance_order(self):
        star, team = nd._cn_star_items(
            "直播吧", self.titles(),
            datetime.now(timezone.utc) - timedelta(hours=72))
        heads = [i["headline"] for i in star + team]
        self.assertFalse(any("悲惨世界" in h for h in heads))
        self.assertFalse(any("宁波男篮" in h for h in heads))
        joined = " ".join(heads)
        self.assertLess(joined.index("恩比德"), joined.index("拉文谈"))
        self.assertLess(joined.index("合同空缺"), joined.index("拉文谈"))

    def test_subhead_not_truncated(self):
        self.assertEqual(
            nd._cn_subhead("里程碑预警！克莱距3000记三分仅差4球", "汤普森"),
            "汤普森里程碑")
        self.assertEqual(
            nd._cn_subhead("Stein：联盟仅剩13个正式合同空缺", ""),
            "合同空缺")


class TestSec4Tracking(unittest.TestCase):
    def test_huang_lin_tracked_and_grouped(self):
        names = [cn for cn, _ in nd.CHINESE_TRACKED_CN]
        self.assertIn("黄秋实", names)
        self.assertIn("林葳", names)
        self.assertEqual(nd.chinese_group(
            "日本B联赛", "黄秋实B联赛17投11中得到30分10板"), "海外联赛")
        self.assertEqual(nd.chinese_group(
            "NCAA俄勒冈大学", "林葳替补出场得到11分帮助球队战胜波特兰州立大学"),
            "NCAA · 校园与青年赛场")

    def test_halftime_recap_filtered_and_emoji_stripped(self):
        now = datetime.now(timezone.utc)
        item = nd._cn_news_item(
            "🔥半场战报-开拓者落后黄蜂7分 杨瀚森未出场 莫兰特15分",
            "直播吧", now, "")
        self.assertIsNone(item)
        self.assertNotIn("🔥", nd._cn_clean("🔥半场战报"))


class TestQuoteClean(unittest.TestCase):
    def test_weibo_topic_tail_stripped(self):
        q = nd._quote_clean(
            "没有巴恩斯，没有伦纳德的猛龙居然对火箭完成了16分逆转。"
            "CMB真是高级货 火箭vs猛龙 NBA")
        self.assertTrue(q.endswith("高级货"), q)


class TestTemplateNarrative(unittest.TestCase):
    def make_data(self):
        finals = [game("活塞", 115, "凯尔特人", 118, ("达尼斯·詹金斯", 23),
                       ("塔图姆", 35)),
                  game("勇士", 116, "雄鹿", 101, ("库里", 31),
                       ("小加里·特伦特", 26)),
                  game("步行者", 132, "快船", 124, ("西亚卡姆", 24),
                       ("马克斯·斯特鲁斯", 25))]
        standings = {
            "凯尔特人": {"streak_n": 9, "seed": 1, "record": "21-8",
                         "conf": "东部", "wins": "21", "streak": "9连胜"},
            "雄鹿": {"streak_n": -7, "seed": 15, "record": "5-25",
                     "conf": "东部", "wins": "5", "streak": "7连败"},
            "快船": {"streak_n": -7, "seed": 14, "record": "5-22",
                     "conf": "西部", "wins": "5", "streak": "7连败"},
            "湖人": {"streak_n": 4, "seed": 2, "record": "22-6",
                     "conf": "西部", "wins": "22", "streak": "4连胜"},
            "步行者": {"streak_n": 1, "seed": 10, "record": "12-16",
                       "conf": "东部", "wins": "12", "streak": ""},
            "太阳": {"streak_n": 4, "seed": 11, "record": "14-14",
                     "conf": "西部", "wins": "14", "streak": "4连胜"},
            "森林狼": {"streak_n": -2, "seed": 4, "record": "20-9",
                       "conf": "西部", "wins": "20", "streak": ""},
        }
        scorers = [
            {"name": "布克", "team": "太阳", "points": 35, "rebounds": 9,
             "assists": 5, "game": "太阳 105:96 灰熊"},
            {"name": "塔图姆", "team": "凯尔特人", "points": 35,
             "rebounds": 9, "assists": 4, "game": "活塞 115:118 凯尔特人"},
            {"name": "亚历山大", "team": "雷霆", "points": 34,
             "rebounds": 6, "assists": 6, "game": "雷霆 120:110 老鹰"},
            {"name": "字母哥", "team": "热火", "points": 33, "rebounds": 10,
             "assists": 6, "game": "国王 107:119 热火"},
        ]
        return {
            "game_day": date(2026, 12, 20), "stale_days": 0, "pending": 0,
            "finals": finals, "scorers": scorers, "standings": standings,
            "upcoming": [game("太阳", 0, "森林狼", 0, ("布克", 0),
                              ("爱德华兹", 0)),
                         game("步行者", 0, "湖人", 0, ("西亚卡姆", 0),
                              ("詹姆斯", 0), tv=["NBA TV"])],
            "yang": {"text": "杨瀚森随开拓者备战下一场，北京时间 12月22日 "
                             "08:30 开球，开拓者客场挑战篮网；本比赛日"
                             "开拓者无比赛，他不在伤病名单，进入大名单待命。",
                     "has_news": False},
            "chinese_players": [
                {"player": "黄秋实", "league": "日本B联赛", "source": "直播吧",
                 "headline": "生涯新高！黄秋实B联赛17投11中得到30分10板3助",
                 "description": "",
                 "summary_cn": "据直播吧报道：黄秋实B联赛得到30分10板3助。"},
                {"player": "林葳", "league": "NCAA俄勒冈大学", "source": "直播吧",
                 "headline": "林葳替补出场得到11分2助攻 帮助球队战胜波特兰州立大学",
                 "description": "",
                 "summary_cn": "据直播吧报道：林葳得到11分2助攻。"},
            ],
            "trades": [], "injuries": [],
            "star_news": {"star": [], "team": [], "topic": []},
            "topic_rss": [],
            "quotes": [{"quote": "猛龙居然对火箭完成了16分逆转",
                        "author": "段冉", "source": "新浪微博",
                        "lang": "zh"}],
        }

    def test_headlines_and_sections(self):
        nar = nd.template_narrative(date(2026, 12, 21), self.make_data())
        # 2027-01-01 老梦：01 赛果板块不加标题
        self.assertEqual(nar["sec1_headline"], "")
        # 2027-01-01 16:48 老梦：前四个板块都不需要主标题，事实留在正文
        for k in ("sec2_headline", "sec3_headline", "sec4_headline"):
            self.assertEqual(nar[k], "", k)
        self.assertIn("35分", "".join(nar["sec2_paras"]))
        self.assertLessEqual("".join(nar["sec2_paras"]).count("同样抢眼"), 1)  # 只作输方转折一次
        joined4 = "\n".join(nar["sec4_paras"])
        self.assertIn("杨瀚森", joined4)
        self.assertIn("待命", joined4)
        self.assertIn("黄秋实", joined4)
        self.assertIn("30", joined4)
        self.assertIn("【海外联赛】", joined4)
        self.assertIn("【NCAA · 校园与青年赛场】", joined4)
        self.assertIn("下一场", joined4)
        self.assertIn("湖人主场迎步行者", nar["sec6_headline"])


if __name__ == "__main__":
    unittest.main()
