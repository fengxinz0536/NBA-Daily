"""2026-12-21 loomy HTML 原文精确对比后的修复回归测试。"""
import importlib.util
import pathlib

spec = importlib.util.spec_from_file_location(
    "nba_daily",
    pathlib.Path(__file__).parent.parent / "scripts" / "nba_daily.py")
nd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nd)


def test_rich_only_story_highlight():
    out = nd.rich("太阳9分击败灰熊，布克35分、考沃德31分，太阳豪取4连胜。")
    assert out.count("<b>") == 1 and "<b>4连胜</b>" in out


def test_stat_line_blocks():
    line = nd.stat_line_cn({"points": 33, "rebounds": 10, "assists": 6,
                            "blocks": 6, "steals": 3})
    assert "6盖帽" in line and "3抢断" in line
    line2 = nd.stat_line_cn({"points": 20, "rebounds": 5, "assists": 5,
                             "blocks": 1, "steals": 1})
    assert "盖帽" not in line2


def test_clean_cn_body():
    assert nd.clean_cn_body("很伤！恩比德一周后评估：缺阵战火箭&湖人。") \
        == "恩比德一周后评估：缺阵战火箭、湖人。"
    assert nd.clean_cn_body("Stein：联盟仅剩13个合同空缺。") \
        .startswith("据Stein报道，")
    assert nd.clean_cn_body("生涯新高！黄秋实17投11中&三分6中4。") \
        == "黄秋实17投11中、三分6中4。"


def _game():
    return {"away": {"abbr": "SAC", "cn": "国王", "score": 107,
                     "winner": False,
                     "leaders": [{"name": "阿卡夫", "points": 25}],
                     "rating_lines": {}},
            "home": {"abbr": "MIA", "cn": "热火", "score": 119,
                     "winner": True,
                     "leaders": [{"name": "字母哥", "points": 33}],
                     "rating_lines": {"字母哥": {"points": 33, "rebounds": 10,
                                                 "assists": 6, "blocks": 6}}}}


def test_game_note_full_line_and_record():
    standings = {"MIA": {"streak_n": 2, "seed": 3, "conf": "东部",
                         "record": "19-9"},
                 "SAC": {"streak_n": -1, "seed": 14, "conf": "西部",
                         "record": "4-23"}}
    note = nd.game_note(_game(), standings)
    assert "字母哥" not in note  # 01极简注记，球员数据移02（12-24 loomy版）
    assert "国王跌至4胜23负" in note


def test_game_note_top_seed():
    g = _game()
    standings = {"MIA": {"streak_n": 2, "seed": 1, "conf": "东部",
                         "record": "21-8"},
                 "SAC": {"streak_n": -1, "seed": 10, "conf": "西部",
                         "record": "12-16"}}
    assert "热火稳坐东部第一" in nd.game_note(g, standings)
