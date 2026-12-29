"""2026-12-23 抓取+编写逻辑系统升级回归测试（审计1-16）。

本地 mock，不联网、不发 PushPlus。运行：
python3 -m pytest tests/test_nba_daily_audit20261223.py -v
"""
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import nba_daily as nd  # noqa: E402

NOW = datetime.now(timezone.utc)


def _inj(player, reason="", en="", ret="", hours_ago=2, status="缺阵"):
    return {"player": player, "team": "骑士", "status": status,
            "reason": reason, "details_en": en, "return_date": ret,
            "when": NOW - timedelta(hours=hours_ago)}


# ---- 1 伤病池+评分 ----
def test_major_injuries_scoring_acl_not_truncated():
    pool = [_inj("普通球员%d" % i) for i in range(68)]
    pool.append(_inj("米切尔", "左膝前十字韧带撕裂", "Left Knee ACL tear",
                     ret="2027-06-01", hours_ago=30))
    out = nd.major_injuries(pool, cap=2)
    assert [i["player"] for i in out] == ["米切尔"]
    assert out[0]["score"] >= 55


def test_injury_cn_severe_words():
    assert "韧带" in nd.injury_cn("ACL")
    assert "半月板" in nd.injury_cn("Meniscus")
    assert "韧带" in nd.injury_cn("Ligament")


def test_fetch_injuries_pool_limit_default():
    import inspect
    assert inspect.signature(nd.fetch_injuries).parameters["limit"].default >= 200


# ---- 2 门槛与评分共用分类 ----
def test_event_gate_shared_categories():
    for title in ("杜兰特与耐克终止合作", "某球星被停赛三场",
                  "詹姆斯入选美国国家队名单", "全明星投票结果公布，字母哥票王",
                  "球星结束合作关系"):
        assert nd.classify_event(title)[0] is not None, title


def test_vote_only_kills_polls_and_interview_injury_exempt():
    titles = [("全明星投票结果公布：字母哥当选票王", NOW, "a"),
              ("你认为谁该进全明星？投票选一个", NOW, "b"),
              ("恩比德赛后采访谈伤情：膝盖一周后重新评估", NOW, "c"),
              ("库里赛后采访谈对手表现", NOW, "d")]
    star, team = nd._cn_star_items("直播吧", titles, NOW - timedelta(days=3))
    heads = [i["headline"] for i in star + team]
    assert any("票王" in h for h in heads)
    assert not any("你认为" in h for h in heads)
    assert any("重新评估" in h for h in heads)


def test_espn_star_keywords_and_milestone_not_killed():
    for h in ("Star to part ways with brand", "Player joins national team",
              "League announces suspension and punishment",
              "Veteran elected to HOF", "Brand terminates deal"):
        assert nd.STAR_KEYWORDS.search(h), h
    assert nd.is_milestone_headline(
        "Thompson passes legend on all-time list, scores 30")


# ---- 3 聚类/评分封顶/衰减/层级 ----
def test_score_caps_brand_below_season_ending():
    brand = nd._cn_star_score("杜兰特签约中国品牌，李宁官方宣布代言合作")
    season = nd._cn_star_score("米切尔十字韧带撕裂赛季报销")
    assert brand < season


def test_milestone_not_double_counted():
    single = nd._cn_star_score("克莱命中生涯第3000记三分里程碑")
    assert single < 88 + 20 + 12  # 事件88封顶+层级，不叠加第二类


def test_cluster_merges_same_event_multi_source():
    items = []
    for src in ("直播吧", "虎扑", "新浪体育"):
        it = {"headline": "克莱命中生涯第3000记三分里程碑",
              "description": "", "source": src, "when": NOW, "label": "官宣",
              "kind": "球星", "subhead": "汤普森里程碑",
              "summary_cn": "据报道：克莱命中生涯第3000记三分。"}
        nd._score_news_item(it, anchor=NOW)
        items.append(it)
    out = nd.cluster_news_items(items)
    assert len(out) == 1
    assert set(out[0]["sources"]) == {"直播吧", "虎扑", "新浪体育"}
    assert out[0]["score"] > items[0]["score"]  # 多源印证加分


def test_recency_decay_and_context_bonus():
    fresh = {"headline": "湖人官方宣布签约新援", "description": "",
             "when": NOW}
    old = dict(fresh, when=NOW - timedelta(hours=50))
    assert nd._score_news_item(dict(fresh), anchor=NOW) > \
        nd._score_news_item(dict(old), anchor=NOW) + 20
    with_ctx = nd._score_news_item(dict(fresh), {"湖人"}, NOW)
    without = nd._score_news_item(dict(fresh), {"勇士"}, NOW)
    assert with_ctx > without


def test_cn_star_items_returns_up_to_30():
    titles = [(f"湖人官方宣布签约球员{i}号补强阵容深度", NOW, str(i))
              for i in range(35)]
    star, team = nd._cn_star_items("直播吧", titles, NOW - timedelta(days=1))
    assert len(star) + len(team) >= 30


# ---- 4 正文抓取 ----
def test_fetch_article_body(monkeypatch):
    class R:
        status_code = 200
        apparent_encoding = "utf-8"
        encoding = "utf-8"
        text = ("<html><p>短</p><p>" + "这是一段足够长的正文首段内容，" * 8
                + "</p><p>责任编辑：某某</p></html>")
        def raise_for_status(self):
            pass
    monkeypatch.setattr(nd.requests, "get", lambda *a, **k: R())
    body = nd.fetch_article_body("https://example.invalid/a")
    assert 60 <= len(body) <= 500
    assert "责任编辑" not in body


def test_enrich_top_items_failure_keeps_title(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("timeout")
    monkeypatch.setattr(nd.requests, "get", boom)
    items = [{"headline": "标题", "description": "", "link": "x"}]
    nd.enrich_top_items(items)
    assert items[0]["description"] == ""


# ---- 5 虎扑后缀通用正则 ----
def test_hupu_title_generic_suffix():
    cases = [
        ("湖人官方宣布签约新援补强内线虎扑篮球 2小时前", "湖人官方宣布签约新援补强内线"),
        ("杜兰特与耐克终止合作引发热议ESPN 30分钟前", "杜兰特与耐克终止合作引发热议"),
        ("米切尔十字韧带撕裂赛季报销 篮球先锋报 1天前", "米切尔十字韧带撕裂赛季报销"),
        ("克莱命中生涯第3000记三分 某新媒体 3小时前 128回复",
         "克莱命中生涯第3000记三分"),
    ]
    for text, want in cases:
        got = nd._parse_hupu_title(text)
        assert got and got[0] == want, (text, got)


# ---- 6 中国球员拆条/保位/锚定 ----
def test_summary_split_per_player():
    items = nd._cn_news_items(
        "留洋汇总：韩旭WNBL空砍26分10篮板，黄秋实日本B联赛砍下30分10篮板",
        "直播吧", NOW, "x")
    # 2026-12-28 起汇总帖整条过滤（宁缺毋滥），不再拆条
    assert items == []


def test_yang_context_window(monkeypatch):
    old = NOW - timedelta(days=10)
    monkeypatch.setattr(nd, "_fetch_zhibo8_titles",
                        lambda: [("主帅盛赞杨瀚森传球能力出色", old, "x")])
    monkeypatch.setattr(nd, "_fetch_hupu_titles", lambda: [])
    monkeypatch.setattr(nd, "_fetch_sina_titles", lambda: [])
    monkeypatch.setattr(nd, "_fetch_tencent_titles", lambda: [])
    assert nd.yang_cn_context() == ""


def test_anchor_dt_backfill():
    anchor = nd._anchor_dt(date(2026, 12, 20))
    assert anchor.astimezone(nd.BEIJING).date() == date(2026, 12, 20)


# ---- 7 比分投票日期/同题一票 ----
def test_score_votes_date_filter():
    rd = date(2026, 12, 23)
    titles = [("快船106-117热火", datetime(2026, 12, 23, 10, tzinfo=nd.BEIJING), "a"),
              ("湖人131-116森林狼", datetime(2026, 12, 22, 10, tzinfo=nd.BEIJING), "b")]
    votes = nd._score_votes_from_titles(titles, rd)
    assert frozenset(("快船", "热火")) in votes
    assert frozenset(("湖人", "森林狼")) not in votes


# ---- 8 引语 ----
def test_quote_alias_relevance():
    kws = nd._relevance_keywords([], [{"name": "戴维斯"}, {"name": "杜兰特"}])
    assert "浓眉" in kws and "KD" in kws
    bg = nd.sec5_background(
        "浓眉今晚攻防一体", [],
        [{"name": "戴维斯", "points": 30, "rebounds": 12, "assists": 4,
          "game": "湖人 110:100 勇士"}])
    assert "戴维斯" in bg


def test_weibo_repost_recheck_pattern():
    import re
    assert re.search(r"转发|//@|@[\u4e00-\u9fffA-Za-z0-9_]{2,}",
                     "转发 @某人 的观点说得对")


# ---- 9 降级 ----
def test_note_source_failure_not_overwritten():
    nd.SOURCE_STATUS.clear()
    nd.note_source("X源", "抓取失败: timeout")
    nd.note_source("X源", "抓取成功，候选0条")
    assert "失败" in nd.SOURCE_STATUS["X源"]
    nd.SOURCE_STATUS.clear()


def test_fetch_json_429_no_retry(monkeypatch):
    calls = []
    class R:
        status_code = 429
        def raise_for_status(self):
            raise RuntimeError("429")
    monkeypatch.setattr(nd.requests, "get",
                        lambda *a, **k: calls.append(1) or R())
    try:
        nd.fetch_json("https://example.invalid")
        assert False
    except RuntimeError:
        pass
    assert len(calls) == 1


def test_get_with_retry_5xx_once(monkeypatch):
    calls = []
    class R:
        def __init__(self, code):
            self.status_code = code
        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(str(self.status_code))
    def fake(*a, **k):
        calls.append(1)
        return R(503 if len(calls) == 1 else 200)
    monkeypatch.setattr(nd.requests, "get", fake)
    assert nd._get_with_retry("https://example.invalid").status_code == 200
    assert len(calls) == 2


def test_title_count_threshold():
    try:
        nd._check_title_count("测试源", [1, 2])
        assert False
    except RuntimeError:
        pass


def test_injuries_cache_shared(monkeypatch):
    calls = []
    monkeypatch.setattr(nd, "_INJURIES_RAW_CACHE", None)
    monkeypatch.setattr(nd, "fetch_json",
                        lambda url, **k: calls.append(url) or {"injuries": []})
    nd._fetch_injuries_raw()
    nd._fetch_injuries_raw()
    assert len(calls) == 1
    monkeypatch.setattr(nd, "_INJURIES_RAW_CACHE", None)


# ---- 10 球员综合分/boxscore ----
def _game(box=None):
    side = lambda cn, abbr, score, win: {  # noqa: E731
        "cn": cn, "abbr": abbr, "score": score, "winner": win,
        "leaders": [], "stat_leaders": {}, "rating_lines": {}}
    g = {"away": side("湖人", "LAL", "110", True),
         "home": side("勇士", "GSW", "100", False),
         "completed": True, "state": "post", "event_id": "1",
         "date_utc": "", "national_tv": [], "cn_tv": []}
    if box:
        g["boxscore_lines"] = box
    return g


def test_top_scorers_composite_and_boxscore():
    box = [
        {"name": "詹姆斯", "team": "湖人", "points": 28, "rebounds": 12,
         "assists": 11, "blocks": 2, "steals": 2},
        {"name": "库里", "team": "勇士", "points": 35, "rebounds": 4,
         "assists": 5, "blocks": 0, "steals": 1},
    ]
    rows = nd.top_scorers([_game(box)])
    assert rows[0]["name"] == "詹姆斯"  # 三双综合分压过纯得分
    assert rows[0]["triple_double"]


# ---- 11 预告状态/转播别名/排名校验 ----
def test_broadcast_aliases():
    page = ('<li label="湖人,勇士,NBA" data-time="2026-12-24 11:00">'
            '湖人 - 勇士 腾讯体育 咪咕视频 CCTV5+</li>')
    entries = nd.parse_zhibo8_broadcasts(page)
    assert entries[0]["channels"] == ["腾讯视频", "CCTV5+", "咪咕"]


def test_parse_game_state():
    event = {"id": "1", "date": "2026-12-24T03:00Z",
             "status": {"type": {"completed": False, "state": "in",
                                 "shortDetail": "Q3"}},
             "competitions": [{"competitors": [
                 {"homeAway": "home", "team": {"abbreviation": "LAL"}},
                 {"homeAway": "away", "team": {"abbreviation": "GSW"}}],
                 "broadcasts": []}]}
    assert nd.parse_game(event)["state"] == "in"


# ---- 12/13/14/15 编写 ----
def _data_with_sec3():
    item = {"headline": "耐克官方宣布与杜兰特终止合作，结束代言关系",
            "description": "双方合作多年后分道扬镳。", "source": "直播吧",
            "label": "官宣", "kind": "球星", "when": NOW,
            "subhead": "杜兰特代言解约",
            "summary_cn": "据直播吧报道：耐克官方宣布与杜兰特终止合作。"}
    nd._score_news_item(item, anchor=NOW)
    return {"game_day": NOW.date(), "stale_days": 0, "pending": 0,
            "finals": [_game()], "standings": {},
            "scorers": [{"name": "詹姆斯", "team": "湖人", "points": 28,
                         "rebounds": 12, "assists": 11, "blocks": 2,
                         "steals": 2, "game": "湖人 110:100 勇士",
                         "triple_double": True, "near_triple": False}],
            "trades": [], "injuries": [],
            "yang": {"text": "", "has_news": False},
            "chinese_players": [],
            "star_news": {"star": [item], "team": [], "topic": []},
            "topic_rss": [], "quotes": [], "upcoming": [],
            "injured_names": set()}


def test_classify_label_subject_rules():
    assert nd.classify_label("湖人官方宣布正式签约新援") == "官宣"
    assert nd.classify_label("Shams确认杜兰特将被交易") == "传闻"
    assert nd.classify_label("球队否认交易传闻") == "传闻"
    assert nd.classify_label("克莱命中生涯第3000记三分里程碑") == "官宣"
    assert nd.classify_label("曝湖人有意追求某球星") == "传闻"


def test_select_sec3_items_ids_and_cap():
    data = _data_with_sec3()
    selected = nd.select_sec3_items(data)
    assert selected and selected[0]["item_id"] == "s3-1"
    assert len(selected) <= nd.filler_budget(1, False)["sec3"]


def test_llm_id_anchoring_and_unknown_id_dropped(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "x")
    data = _data_with_sec3()
    fallback = nd.template_narrative(NOW.date(), data)
    payload = {"summary": fallback["summary"],
               "sec3_items": [
                   {"id": "s3-1", "subhead": "杜兰特代言解约",
                    "body": "耐克官方宣布与杜兰特终止合作，双方结束代言关系"},
                   {"id": "s3-999", "subhead": "编造条目",
                    "body": "这条不在输入集里必须被丢弃"}]}
    class R:
        def raise_for_status(self):
            pass
        def json(self):
            return {"choices": [{"message": {
                "content": json.dumps(payload, ensure_ascii=False)}}]}
    monkeypatch.setattr(nd.requests, "post", lambda *a, **k: R())
    out = nd.llm_narrative(NOW.date(), data, fallback)
    joined = "".join(out["sec3_items"])
    assert "编造条目" not in joined
    assert "杜兰特解约代言：" in joined and "代言解约" not in joined and "球星·" not in joined
    assert "（来源：直播吧）" in joined
    assert out["validation_removed"] >= 1
    assert out["sec3_selection"]
    assert out["provenance"]["sec3_items"] in (
        "llm", "template（校验回退/未提供）")


def test_number_whitelist():
    data = _data_with_sec3()
    wl = nd.build_number_whitelist(data, None, nd.select_sec3_items(data))
    assert nd.numbers_ok("詹姆斯砍下28分", wl)[0]
    assert not nd.numbers_ok("詹姆斯砍下99分", wl)[0]


def test_llm_number_out_of_whitelist_falls_back(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "x")
    data = _data_with_sec3()
    fallback = nd.template_narrative(NOW.date(), data)
    payload = {"summary": "詹姆斯一夜砍下99分刷新纪录，湖人110比100取胜。"}
    class R:
        def raise_for_status(self):
            pass
        def json(self):
            return {"choices": [{"message": {
                "content": json.dumps(payload, ensure_ascii=False)}}]}
    monkeypatch.setattr(nd.requests, "post", lambda *a, **k: R())
    out = nd.llm_narrative(NOW.date(), data, fallback)
    assert out["summary"] == fallback["summary"]


def test_sec5_quote_must_be_substring(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "x")
    data = _data_with_sec3()
    data["quotes"] = [{"quote": "湖人这场防守强度拉满了", "author": "段冉",
                       "source": "新浪微博", "lang": "zh", "when": NOW}]
    fallback = nd.template_narrative(NOW.date(), data)
    payload = {"sec5_quote": "“这句引语是模型自己编出来的话”",
               "sec5_para": "段冉在新浪微博留下这句点评，背景是湖人取胜一战，"
                            "这段背景足够长足够具体可以过长度校验了。"}
    class R:
        def raise_for_status(self):
            pass
        def json(self):
            return {"choices": [{"message": {
                "content": json.dumps(payload, ensure_ascii=False)}}]}
    monkeypatch.setattr(nd.requests, "post", lambda *a, **k: R())
    out = nd.llm_narrative(NOW.date(), data, fallback)
    assert "编出来" not in out["sec5_quote"]


def test_filler_budget_drives_target():
    assert nd.filler_budget(10, True)["sec3"] == nd.sec3_target(10, True)
    assert nd.filler_budget(0, True)["sec3"] == 6  # 休战日上限6不注水（12-25 loomy版）


# ---- 16 连胜=1 弱表述 + 英文残留 ----
def test_game_note_streak_one_no_assertion():
    g = _game()
    g["away"]["leaders"] = [{"name": "詹姆斯", "points": 28}]
    g["home"]["leaders"] = [{"name": "库里", "points": 35}]
    standings = {"LAL": {"streak_n": 1, "seed": 5, "conf": "西部",
                         "record": "18-9"},
                 "GSW": {"streak_n": -1, "seed": 8, "conf": "西部",
                         "record": "15-12"}}
    note = nd.game_note(g, standings)
    assert "止血" not in note and "终结" not in note


def test_english_residue_scan():
    nar = {"summary": "LeBron James scored many points tonight overall",
           "sec3_items": ["[传闻] 湖人动态：湖人有交易动态。（来源：ESPN）"]}
    assert "summary" in nd.scan_english_residue(nar)


def test_build_html_archive_comment():
    data = _data_with_sec3()
    nar = nd.template_narrative(NOW.date(), data)
    html = nd.build_html(NOW.date(), data, nar)
    assert "逐字段来源" in html and "sec3入选" in html
    assert "校验剔除" in html and "英文残留告警" in html
