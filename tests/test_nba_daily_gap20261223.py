"""2026-12-23 与 loomy 12-22 期对比差距修复测试。"""
import os, sys
from datetime import datetime, timezone
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import nba_daily as nd

NOW = datetime.now(timezone.utc)

def test_names_translated():
    for en, cn in [("Grayson Allen","格雷森·艾伦"),("Sam Merrill","梅里尔"),
                   ("De'Andre Hunter","德安德烈·亨特"),("Dylan Harper","哈珀"),
                   ("Ryan Rollins","罗林斯"),("Tyler Bilodeau","泰勒·比洛多")]:
        assert nd.player_cn(en) == cn
    assert nd.player_cn("Unknown Allen") in ("艾伦", "阿伦")  # 姓氏音译兜底

def test_sec3_big_news_scores_and_vote_filter():
    assert nd._cn_star_score("耐克解约杜兰特，终止合作") > nd._cn_star_score("库里谈全明星")
    assert nd._cn_star_score("米切尔十字韧带撕裂赛季报销") > 80
    assert nd._cn_star_score("克莱命中生涯第3000记三分") > 80
    titles = [("跟随库里脚步签约中国品牌？你认为KD会和哪个品牌签代言合同？", NOW, "x"),
              ("耐克官方宣布解约杜兰特终止合作", NOW, "y")]
    star, team = nd._cn_star_items("直播吧", titles, NOW.replace(year=NOW.year-1))
    heads = [i["headline"] for i in star+team]
    assert not any("你认为" in h for h in heads)
    assert any("解约杜兰特" in h and i["label"] == "官宣" for i in star+team for h in [i["headline"]])

def test_quote_platform_tail_cleaned():
    q = nd._quote_clean("湖人连克森林狼和掘金，传说中那五个字又回来了？ CBA NBA 微博视频精选大赏 微博视频号迎新计划 NBA 段冉在线")
    assert "精选大赏" not in q and "在线" not in q and "CBA" not in q

def test_han_xu_summary_exception_and_linwei_value():
    # 汇总帖整条过滤；单场数据条正常入池
    assert nd._cn_news_item(
        "留洋汇总：韩旭WNBL空砍26分10篮板", "直播吧", NOW, "x") is None
    item = nd._cn_news_item("韩旭WNBL空砍26分10篮板", "直播吧", NOW, "x")
    assert item and item["player"] == "韩旭"
    item2 = nd._cn_news_item("美媒将林葳列入大学赛场最被低估球员榜单", "直播吧", NOW, "x")
    assert item2 and item2["score"] >= 28

def test_broadcast_all_channels():
    page = ('<li label="独行侠,勇士,NBA" data-time="2026-12-23 11:30">'
            '独行侠 - 勇士 CCTV5 劲爆体育</li>')
    e = nd.parse_zhibo8_broadcasts(page)
    assert e[0]["channels"] == ["CCTV5", "劲爆体育"]

def test_llm_failure_reason_recorded(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "x")
    def boom(*a, **k): raise TimeoutError("timed out")
    monkeypatch.setattr(nd.requests, "post", boom)
    data = {"game_day": NOW.date(), "stale_days": 0, "pending": 0,
            "finals": [], "standings": {}, "scorers": [], "trades": [],
            "injuries": [], "yang": {"text": "", "has_news": False},
            "chinese_players": [], "star_news": {}, "topic_rss": [],
            "quotes": [], "upcoming": []}
    out = nd.llm_narrative(NOW.date(), data, {"source": "template"})
    assert "LLM失败" in out["source"] and "TimeoutError" in out["source"]

def test_llm_json_repair(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "x")
    class R:
        def raise_for_status(self): pass
        def json(self): return {"choices":[{"message":{"content":'好的：{"summary":"测试总结"}'}}]}
    monkeypatch.setattr(nd.requests, "post", lambda *a, **k: R())
    data = {"game_day": NOW.date(), "stale_days": 0, "pending": 0,
            "finals": [], "standings": {}, "scorers": [], "trades": [],
            "injuries": [], "yang": {"text": "", "has_news": False},
            "chinese_players": [], "star_news": {}, "topic_rss": [],
            "quotes": [], "upcoming": []}
    fb = {"source":"template","summary":"旧","sec4_headline":None,"sec4_paras":None,
          "sec3_items":[],"sec6_bullets":[]}
    out = nd.llm_narrative(NOW.date(), data, fb)
    assert out["summary"] == "测试总结" and out["source"].startswith("llm:")
