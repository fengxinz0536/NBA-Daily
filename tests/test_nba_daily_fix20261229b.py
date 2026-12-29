"""2026-12-29 下午新清单五处修复回归（赶 12-30 期）。

1. 04 下放/召回模板硬规则 2. 02 三元组对账/篮板王/通用标题
3. 03 分类去注水/预告禁入/周最佳长伤停保位/官宣替换传闻
4. 04 女篮无数据非官宣过滤 5. 05 毒品俚语/焦点硬绑定
"""
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import nba_daily as nd  # noqa: E402

RD = date(2026, 12, 29)
NOW = datetime(2026, 12, 29, 6, 0, tzinfo=timezone.utc)


def _game(away_cn, home_cn, away_score=100, home_score=110, leaders=None):
    return {
        "event_id": "1", "date_utc": "2026-12-29T03:00Z",
        "detail": "", "completed": True, "state": "post",
        "away": {"abbr": "MIN", "cn": away_cn, "score": away_score,
                 "winner": away_score > home_score},
        "home": {"abbr": "DEN", "cn": home_cn, "score": home_score,
                 "winner": home_score > away_score},
        "leaders": leaders or {},
        "boxscore_lines": [
            dict(v, team=away_cn if k == "away" else home_cn)
            for k, vs in (leaders or {}).items() for v in vs],
    }


def _leader(name, pts, reb, ast):
    return {"name": name, "points": pts, "rebounds": reb, "assists": ast,
            "steals": 0, "blocks": 0, "turnovers": 1, "minutes": 30,
            "shooting": "10/20"}


FINALS = [_game("森林狼", "掘金", 101, 113, leaders={
    "away": [_leader("麦克丹尼尔斯", 25, 4, 4)],
    "home": [_leader("戈贝尔", 17, 20, 6),
             _leader("约基奇", 32, 7, 2)],
})]


# ---- 1. 下放硬规则 ----
def test_assignment_beats_injury_context():
    titles = [
        ("小杨能否迎来更多机会？前队记：克林根伤退 开拓者内线告急",
         NOW, ""),
        ("赛季场均2.7分！开拓者官方：球队将杨瀚森下放至G联盟混音队",
         NOW, ""),
    ]
    with mock.patch.object(nd, "_fetch_sina_titles", return_value=[]), \
            mock.patch.object(nd, "_fetch_zhibo8_titles",
                              return_value=titles), \
            mock.patch.object(nd, "_fetch_hupu_titles", return_value=[]), \
            mock.patch.object(nd, "_fetch_tencent_titles",
                              return_value=[]):
        title, kind = nd.yang_assignment_context(RD)
    assert kind == "下放" and "下放至G联盟混音队" in title


def test_fetch_yang_assignment_no_standby():
    titles = [("开拓者官方：球队将杨瀚森下放至G联盟混音队", NOW, "")]
    with mock.patch.object(nd, "_fetch_sina_titles", return_value=[]), \
            mock.patch.object(nd, "_fetch_zhibo8_titles",
                              return_value=titles), \
            mock.patch.object(nd, "_fetch_hupu_titles", return_value=[]), \
            mock.patch.object(nd, "_fetch_tencent_titles",
                              return_value=[]), \
            mock.patch.object(
                nd, "fetch_remix_next_game",
                return_value="混音队下一场北京时间12月30日 07:00，"
                             "主场迎战苏福尔斯天空力量"), \
            mock.patch.object(nd, "_yang_next_game", return_value=""):
        yang = nd.fetch_yang_hansen([], [], RD)
    assert yang["has_news"] and yang["assignment"] == "下放"
    assert "下放" in yang["text"] and "混音队下一场" in yang["text"]
    assert "待命" not in yang["text"] and "备战" not in yang["text"]


def test_remix_next_game_from_espn():
    payload = {"events": [{
        "date": "2026-12-29T23:00Z",
        "competitions": [{"competitors": [
            {"homeAway": "home",
             "team": {"abbreviation": "RCITY"}},
            {"homeAway": "away",
             "team": {"abbreviation": "SXF"}}]}]}]}
    with mock.patch.object(nd, "fetch_json", return_value=payload):
        out = nd.fetch_remix_next_game(RD)
    assert "12月30日 07:00" in out and "苏福尔斯天空力量" in out


# ---- 2. sec2 数据完整性 ----
def test_sec2_triple_mismatch_detected():
    errs = nd.sec2_stat_errors(
        "麦克丹尼尔斯25分20篮板6助攻，戈贝尔17分20篮板6助攻。", FINALS)
    assert errs and any("麦克丹尼尔斯" in e for e in errs)
    assert nd.sec2_stat_errors(
        "麦克丹尼尔斯25分4篮板4助攻，戈贝尔17分20篮板6助攻。",
        FINALS) == []
    assert nd.sec2_stat_errors("麦克丹尼尔斯25+20+6。", FINALS)


def test_rebound_leader_forced_into_scorers():
    many = [_leader(f"球员{i}", 30 - i, 3, 3) for i in range(10)]
    finals = [_game("森林狼", "掘金", leaders={
        "away": many, "home": [_leader("戈贝尔", 8, 21, 2)]})]
    scorers = nd.top_scorers(finals, limit=8)
    assert any(s["name"] == "戈贝尔" for s in scorers)


def test_generic_data_headline():
    assert nd.is_generic_headline("数据统计")
    assert nd.is_generic_headline("球员数据")
    assert not nd.is_generic_headline("威廉姆斯34分领跑")


# ---- 3. sec3 分类去注水 ----
def test_classify_deinflation():
    assert nd.classify_event(
        "帕森斯：詹姆斯是圣诞大战出场最年轻球员 这纪录无人能破"
    ) == ("表态", 12)
    assert nd.classify_event(
        "吃大亏！掘金首发五人加起来抢了19个篮板 戈贝尔一人20板"
    ) == ("表态", 12)
    assert nd.classify_event(
        "12月29日篮球强档：火箭再客战湖人 东契奇出战成疑"
    ) == (None, 0)
    kind, base = nd.classify_event("Shams：库明加右肩扭伤预计缺席3-4周")
    assert kind == "伤情" and base >= 90
    kind, base = nd.classify_event(
        "周最佳出炉：弗拉格场均36.3分 布兰登·米勒率队4-0")
    assert kind == "官方榜单" and base >= 80
    assert nd.classify_event(
        "月最佳稳不稳？塔图姆本月场均29.7分")[1] < 80
    # 真里程碑不误伤
    kind, base = nd.classify_event("浓眉生涯总得分突破20000分")
    assert base >= 80


def _sec3_item(headline, score, event, label="传闻"):
    return {"headline": headline, "description": "", "score": score,
            "event": event, "label": label, "kind": "球星",
            "source": "直播吧", "when": NOW, "subhead": headline[:8],
            "summary_cn": f"据直播吧报道：{headline}。"}


def test_official_waive_replaces_rumor():
    data = {
        "finals": FINALS, "yang": {"text": "", "has_news": False},
        "chinese_players": [], "standings": {}, "trades": [],
        "injuries": [], "topic_rss": [],
        "star_news": {"star": [
            _sec3_item("美记：若德罗赞达成解约 预计勇士湖人将展开追求",
                       120, "解约"),
            _sec3_item("掘金官方裁掉德罗赞", 110, "解约", "官宣"),
            _sec3_item("周最佳出炉：弗拉格与米勒当选", 100, "官方榜单",
                       "官宣"),
            _sec3_item("Shams：库明加右肩扭伤预计缺席3-4周", 100, "伤情"),
        ], "team": [], "topic": []},
    }
    selected = nd.select_sec3_items(data)
    heads = [x["headline"] for x in selected]
    assert any("官方裁掉德罗赞" in h for h in heads)
    assert not any("若德罗赞达成解约" in h for h in heads)
    assert any("周最佳" in h for h in heads)
    assert any("库明加" in h for h in heads)


# ---- 4. 女篮过滤 ----
def test_women_no_data_filtered():
    assert nd._uncertain_women_item(
        "王思雨", "媒体人：WNBL球队将会根据违约条例裁掉中国球员王思雨",
        "WNBL")
    assert nd._uncertain_women_item(
        "王思雨", "王思雨？WNBL某球员与主教练不和", "WNBL")
    assert not nd._uncertain_women_item(
        "冉珂嘉", "21分6篮板！冉珂嘉入选BIG EAST周最佳阵容", "NCAA")
    assert not nd._uncertain_women_item(
        "韩旭", "韩旭正式加盟WNBA球队，官宣签约", "WNBA")
    # 男球员不受影响
    assert not nd._uncertain_women_item(
        "林葳", "林葳考虑回国", "NCAA")


def test_clean_keeps_data_prefix():
    out = nd.rewrite_cn("21分6篮板！冉珂嘉入选BIG EAST周最佳阵容")
    assert "21分6篮板" in out
    out2 = nd.rewrite_cn("很伤！库里右膝核磁检查")
    assert "很伤" not in out2


# ---- 5. sec5 ----
def test_drug_slang_filtered():
    assert not nd._quote_ok("约什杰克逊吸du把自己废了真是可惜啊")
    assert nd._quote_ok("勇士今天输在伦德博格这点，替补没人站出来")


import unittest as _ut


class Fix20261229b(_ut.TestCase):
    pass


for _name, _fn in list(globals().items()):
    if _name.startswith("test_"):
        setattr(Fix20261229b, _name, lambda self, f=_fn: f())

if __name__ == "__main__":
    _ut.main()
