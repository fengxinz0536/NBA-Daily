"""2026-12-30 归档三期对照发现的内容层修复回归：01得分对账 /
交易传闻不挂里程碑 / 跨板块标题撞车 / 06标题随首条焦点战对齐 /
通用词标题 / 空砍动词叠加。mock 不联网。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import nba_daily as nd  # noqa: E402


def _finals():
    def side(cn, abbr, score, winner, leaders):
        return {"cn": cn, "abbr": abbr, "score": score, "winner": winner,
                "leaders": leaders, "rating_lines": {},
                "stat_leaders": {"points": [{"name": x["name"],
                                             "value": x["points"]}
                                            for x in leaders]},
                "resting": []}
    return [{"away": side("热火", "MIA", 99, False, []),
             "home": side("独行侠", "DAL", 115, True,
                          [{"name": "弗拉格", "points": 39}]),
             "detail": "", "story": {}, "date_utc": ""}]


def test_sec1_headline_stat_errors_40plus_vs_actual_39():
    h = ("弗拉格40+三双，亚历山大40分，东契奇40分，"
         "阿夫迪亚34分，文班亚马25分")
    errs = nd.sec1_headline_stat_errors(h, _finals())
    assert any("弗拉格" in e and "40+" in e and "39" in e for e in errs)
    assert not nd.sec1_headline_stat_errors(
        "弗拉格39分、11篮板、10助攻三双", _finals())


def test_sec1_headline_not_false_positive_on_game_scores():
    assert not nd.sec1_headline_stat_errors(
        "勇士1分险胜，雄鹿10连败", _finals())


def test_trade_rumor_not_milestone():
    t = ("金州勇士队与奇才队达成重磅交易，奇才将十届NBA全明星"
         "安东尼·戴维斯送往勇士，换来德雷蒙德·格林等（待官宣）")
    assert nd.classify_event(t)[0] == "交易升温"
    assert nd.classify_label(t) == "传闻"
    assert "交易动态" in nd._cn_subhead(t, "安东尼·戴维斯")
    assert nd.reconcile_sec3_label(
        {"headline": t, "summary_cn": t}, "里程碑") == "传闻"


def test_focus_pair_from_bullet():
    b = ("强强对话：北京时间 12月31日 11:00 开球，火箭客场挑战勇士"
         "（全美直播），火箭目前西部第3。")
    assert nd._focus_pair_from_bullet(b) == ("火箭", "勇士")
    assert nd._focus_pair_from_bullet(
        "08:00 鹈鹕 vs 活塞，8连败的鹈鹕遇到2连胜的活塞") == ("鹈鹕", "活塞")
    assert nd._focus_pair_from_bullet("凯尔特人主场迎战公牛") == (
        "凯尔特人", "公牛")


def test_headline_similarity_dedupe():
    assert nd._headline_similarity(
        "杨瀚森未出场，明日焦点战：活塞VS鹈鹕，奇才VS猛龙",
        "明日焦点战：活塞VS鹈鹕，奇才VS猛龙") == 1.0
    assert nd._headline_similarity("勇士1分险胜", "雄鹿10连败") < 0.72


def test_generic_headline_and_verb_stack():
    assert nd.is_generic_headline("数据统计")
    assert nd.fix_verb_stack("申京空砍轰下36分、18篮板") == (
        "申京空砍36分、18篮板")
    assert nd.fix_verb_stack("马克西砍下39分、5篮板") == (
        "马克西砍下39分、5篮板")
