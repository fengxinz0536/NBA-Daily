import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import nba_daily as nd


def _game(story=None):
    return {"away": {"cn": "老鹰", "abbr": "ATL", "score": "110",
                     "winner": True,
                     "leaders": [{"name": "特雷·杨", "points": 30}],
                     "rating_lines": {}},
            "home": {"cn": "掘金", "abbr": "DEN", "score": "105",
                     "winner": False,
                     "leaders": [{"name": "约基奇", "points": 28}],
                     "rating_lines": {}},
            "story": story or {}}


def test_story_comeback_note():
    g = _game({"max_deficit_winner": 16, "max_lead_winner": 5,
               "lead_changes": 8, "q4_winner": 35, "q4_loser": 24})
    assert "一度落后16分完成逆转" in nd.game_note(g, {})


def test_story_q4_run_and_no_story():
    g = _game({"max_deficit_winner": 4, "max_lead_winner": 9,
               "lead_changes": 6, "q4_winner": 38, "q4_loser": 22})
    assert "末节打出38-22攻势" in nd.game_note(g, {})
    assert nd.story_phrase(_game()) == ""


def test_rewrite_cn():
    assert nd.rewrite_cn("【流言】恩比德谈伤情：膝盖仍有肿胀；预计缺席一周") == \
        "恩比德谈伤情时表示，膝盖仍有肿胀，预计缺席一周。"
    assert nd.rewrite_cn("很伤！字母哥确认缺席&归期未定").endswith("。")
    assert "【" not in nd.rewrite_cn("[赛后]黄秋实砍下30分10板")
    assert len(nd.rewrite_cn("某球员" + "表现稳定，" * 30)) <= 112


def test_second_quote():
    quotes = [{"quote": "这场属于血脉压制了", "author": "甲",
               "source": "虎扑", "lang": "zh"},
              {"quote": "关键时刻一个不进，太伤了", "author": "乙",
               "source": "微博", "lang": "zh"}]
    sent = nd.second_quote_sentence(quotes, "甲", 50)
    # 2027-01-01 去 AI 味：不再「另一边，乙在微博写道」，来源只在括号里写一次
    assert "乙写道" in sent and "（来源：微博" in sent and "真实抓取的公开引述" in sent
    assert "另一边" not in sent
    assert nd.second_quote_sentence(quotes[:1], "甲", 50) == ""
    assert nd.second_quote_sentence(quotes, "甲", 290) == ""


def test_fetch_game_stories_shape(monkeypatch):
    class Resp:
        def json(self):
            return {"header": {"competitions": [{"competitors": [
                {"homeAway": "home", "linescores": [
                    {"displayValue": "30"}, {"displayValue": "28"},
                    {"displayValue": "25"}, {"displayValue": "22"}]},
                {"homeAway": "away", "linescores": [
                    {"displayValue": "20"}, {"displayValue": "30"},
                    {"displayValue": "32"}, {"displayValue": "28"}]}]}]},
                "plays": [{"homeScore": 16, "awayScore": 0},
                          {"homeScore": 58, "awayScore": 50},
                          {"homeScore": 105, "awayScore": 110}]}
    monkeypatch.setattr(nd.requests, "get", lambda *a, **k: Resp())
    g = _game()
    g["event_id"] = "1"
    nd.fetch_game_stories([g])
    assert g["story"]["max_deficit_winner"] == 16
    assert g["story"]["q4_winner"] == 28
