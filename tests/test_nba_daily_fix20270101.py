"""2027-01-01 期真实问题回归：输入取自当期真实数据。

fixtures/20270101/：
- zhibo8_titles.json：直播吧 NBA 列表页（2027-01-01 16:22 北京时间抓取，
  出刊后约 35 分钟的近似快照）中 12-31、1-1 两天的标题；
- trade_bodies.json：上述标题中写明交易事实的正文首段（同时抓取）；
- finals.json：美东 2026-12-31 九场完赛比分与 ESPN box score。
"""
import json
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "scripts"))
import nba_daily as nd  # noqa: E402

FIX = ROOT / "fixtures" / "20270101"
RD = date(2027, 1, 1)


def _titles():
    raw = json.loads((FIX / "zhibo8_titles.json").read_text(encoding="utf-8"))
    return [(t, datetime.fromisoformat(w), link) for t, w, link in raw]


def _finals():
    return json.loads((FIX / "finals.json").read_text(encoding="utf-8"))


def _boom():
    raise RuntimeError("offline")


@pytest.fixture
def cn_sources(monkeypatch):
    titles = _titles()
    bodies = json.loads((FIX / "trade_bodies.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(nd, "_fetch_zhibo8_titles", lambda: titles)
    monkeypatch.setattr(nd, "_fetch_sina_titles", _boom)
    monkeypatch.setattr(nd, "_fetch_hupu_titles", _boom)
    monkeypatch.setattr(nd, "fetch_article_body",
                        lambda link, timeout=8: bodies.get(link, ""))
    # 锚点固定在当日出刊时刻（北京 15:30）
    monkeypatch.setattr(nd, "_anchor_dt", lambda report_date=None: datetime(
        2027, 1, 1, 15, 30, tzinfo=nd.BEIJING))
    return titles


# ---------- 1. 浓眉官宣：标题无交易事实，正文有 ----------
def test_trade_fact_regex_accepts_jiaoyi_zhi():
    body = "今日重磅交易官宣，奇才将浓眉交易至勇士，换回追梦、波尔津吉斯、摩西·穆迪和一个2032年首轮签。"
    m = nd._TRADE_FACT_RE.search(body)
    assert m and m.group(1) == "奇才" and m.group(3) == "勇士"


def test_trade_storyline_builds_official_lead(cn_sources):
    story = nd.trade_storyline_items(RD)
    assert len(story) >= 3
    majors = nd.major_event_items({"star_news": {"trade_story": story}})
    assert len(majors) == 1
    m = majors[0]
    assert m["label"] == "官宣"
    assert m["subhead"] == "浓眉4换1赴勇士"
    assert "奇才将浓眉送往勇士" in m["summary_cn"]
    assert "2032年首轮签" in m["summary_cn"]
    assert nd.reconcile_sec3_label(m) == "官宣"


def test_trade_lead_ranked_first_and_tribute_folded(cn_sources):
    story = nd.trade_storyline_items(RD)
    tribute = {"headline": "勇士官方发布致敬追梦视频：NBA历史上最伟大的赢家之一！",
               "description": "", "summary_cn": "勇士官方发布致敬追梦视频。",
               "source": "直播吧", "event": "里程碑", "score": 107,
               "label": "官宣", "kind": "球星", "when": None,
               "subhead": "勇士动态"}
    data = {"finals": _finals(), "upcoming": [],
            "star_news": {"star": [tribute], "team": [], "topic": [],
                          "trade_story": story},
            "trades": [], "injuries": None, "topic_rss": []}
    sel = nd.select_sec3_items(data)
    assert sel and sel[0].get("_major")
    assert "浓眉4换1赴勇士" in sel[0]["template_text"]
    assert not any("致敬追梦视频" in x["template_text"] for x in sel)


# ---------- 2. 已完赛比赛的赛前缺阵/首发旧闻 ----------
def _final_sets():
    fin = _finals()
    teams = {g[s]["cn"] for g in fin for s in ("away", "home")}
    pairs = {frozenset((g["away"]["cn"], g["home"]["cn"])) for g in fin}
    return teams, pairs


def test_pregame_items_of_finished_games_expire():
    teams, pairs = _final_sets()
    for h in ("鹈鹕主场迎战湖人 小波特&赫伯特·琼斯将缺席比赛",
              "凯斯勒缺阵！湖人首发：东契奇、里夫斯、塞布尔、拉拉维亚、库珀"):
        assert nd.sec3_pregame_expired(h, teams, pairs), h


def test_pregame_items_for_future_or_long_term_kept():
    teams, pairs = _final_sets()
    for h in ("Stein：弗拉格右臂肌肉拉伤/深部挫伤 预计将缺席2027年初的比赛",
              "库里将缺席对阵太阳的比赛",          # 单队+对阵，对手未完赛判断不了
              "字母哥将缺席明日对阵76人的比赛",
              "布克常规赛生涯11次首节20+分，追平库里位列历史第3"):
        assert not nd.sec3_pregame_expired(h, teams, pairs), h


def test_select_drops_pelicans_absence_twice():
    item = {"headline": "鹈鹕主场迎战湖人 小波特&赫伯特·琼斯将缺席比赛",
            "description": "", "summary_cn": "据直播吧报道：鹈鹕主场迎战湖人 小波特&赫伯特·琼斯将缺席比赛。",
            "source": "直播吧", "event": "明日缺阵", "score": 108,
            "label": "官宣", "kind": "球星", "when": None, "subhead": "鹈鹕动态"}
    data = {"finals": _finals(), "upcoming": [],
            "star_news": {"star": [item, dict(item)], "team": [], "topic": []},
            "trades": [], "injuries": None, "topic_rss": []}
    assert not any("鹈鹕" in x["template_text"] for x in nd.select_sec3_items(data))


# ---------- 3. 布克条拼进前一天言论标题残片 ----------
def test_merge_extra_rejects_titlebait_fragment():
    frag = {"headline": "迟来的判罚！记者：昨日没有当场驱逐布克 这让76人输掉了比赛",
            "summary_cn": "据直播吧报道：迟来的判罚！记者：昨日没有当场驱逐布克 这让76人输掉了比赛。",
            "description": "", "event": "停赛处罚"}
    assert nd.sec3_merge_extra(frag) == ""


def test_booker_entry_has_no_spliced_fragment():
    milestone = {"headline": "布克常规赛生涯11次首节20+分，追平库里位列历史第3",
                 "description": "", "summary_cn": "据虎扑报道：布克常规赛生涯11次首节20+分，追平库里位列历史第3。",
                 "source": "直播吧、虎扑", "event": "里程碑", "score": 122,
                 "label": "官宣", "kind": "球星", "when": None,
                 "subhead": "布克动态", "entities": ["布克", "库里"]}
    frag = {"headline": "迟来的判罚！记者：昨日没有当场驱逐布克 这让76人输掉了比赛",
            "description": "", "summary_cn": "据直播吧报道：迟来的判罚！记者：昨日没有当场驱逐布克 这让76人输掉了比赛。",
            "source": "直播吧", "event": "停赛处罚", "score": 101,
            "label": "官宣", "kind": "球星", "when": None, "subhead": "布克动态"}
    data = {"finals": _finals(), "upcoming": [],
            "star_news": {"star": [milestone, frag], "team": [], "topic": []},
            "trades": [], "injuries": None, "topic_rss": []}
    text = " ".join(x["template_text"] for x in nd.select_sec3_items(data))
    assert "布克" in text and "驱逐" not in text and "记者，" not in text


# ---------- 4. 02 亮眼球员全覆盖 + 模型半成品补齐 ----------
def test_top_scorers_include_all_standouts():
    sc = nd.top_scorers(_finals(), limit=8)
    names = {r["name"] for r in sc}
    for n in ("米切尔", "亚历山大", "布克", "东契奇", "里夫斯", "默里", "沃克",
              "文班亚马", "唐斯"):
        assert n in names, n


def test_template_sec2_covers_reaves():
    fin = _finals()
    sc = nd.top_scorers(fin, limit=8)
    rows = nd.sec2_story_players(sc, [], len(fin))
    assert "里夫斯" in {r["name"] for r in rows}


def test_partial_llm_sec2_merged_not_dropped():
    fin = _finals()
    sc = nd.top_scorers(fin, limit=8)
    paras = ["骑士的米切尔拿下42分（快船 123:135 骑士）；雷霆的亚历山大拿下40分"
             "（热火 109:114 雷霆）；湖人的东契奇拿下36分11助攻（湖人 116:111 鹈鹕）。"]
    assert nd.sec2_completeness_errors("米切尔42分领衔", paras, sc, fin)
    merged = nd.sec2_fill_missing(paras, sc, fin)
    assert nd.sec2_completeness_errors("米切尔42分领衔", merged, sc, fin) == []
    text = "".join(merged)
    # 2027-01-01 17:51 去 AI 味：补句改自然句（不再「；此外，X的Y拿下N分」）
    assert "里夫斯33分" in text and "默里拿下32分" in text
    assert "此外" not in text
    assert text.count("（尼克斯 102:121 太阳）") <= 1  # 同场背景只交代一次
    assert "3抢断" not in text  # 只写亮眼数据


def test_partial_llm_sec2_with_bad_clause_not_merged():
    fin = _finals()
    sc = nd.top_scorers(fin, limit=8)
    bad = ["米切尔表现出色，亚历山大也不错。"]  # 无队名无得分 -> 仍回退模板
    assert nd.sec2_fill_missing(bad, sc, fin) == bad


# ---------- 5. 04 杨瀚森：G联赛数据优先 + 场上崴脚 ----------
def test_standby_clause_stripped_when_gleague_played():
    t = ("杨瀚森北京时间1月1日发展联盟出战：撕裂之城混音队主场133:127战胜苏福尔斯天空力量，"
         "拿下11分、8篮板。下一场，北京时间 01月03日 11:00 开球，开拓者主场迎战凯尔特人；"
         "本比赛日开拓者无比赛，他不在伤病名单，进入大名单待命。")
    out = nd.strip_yang_standby(t)
    assert "待命" not in out and "无比赛" not in out
    assert "开拓者主场迎战凯尔特人" in out and "11分" in out


def test_ingame_sprain_clause_from_real_titles(cn_sources):
    assert nd.yang_ingame_injury_clause(RD) == "比赛中他一度崴脚，据直播吧报道并无大碍。"


def test_no_sprain_clause_without_titles(monkeypatch):
    monkeypatch.setattr(nd, "_fetch_zhibo8_titles", lambda: [])
    monkeypatch.setattr(nd, "_fetch_sina_titles", _boom)
    monkeypatch.setattr(nd, "_fetch_hupu_titles", _boom)
    assert nd.yang_ingame_injury_clause(RD) == ""


# ---------- 6. 05 引语绑场与重复 ----------
def test_quote_naming_absent_player_not_bound_by_team():
    fin = _finals()
    sc = nd.top_scorers(fin, limit=8)
    assert nd.quote_game_context("狄龙的气质太适合骑士了", fin, sc, "") == ""
    assert nd.sec5_background("狄龙的气质太适合骑士了", fin, sc, "") == ""


def test_quote_binding_still_works_for_players_in_game():
    fin = _finals()
    sc = nd.top_scorers(fin, limit=8)
    ctx = nd.quote_game_context("交易留言多来点，好久没看到这么猛的布克了", fin, sc, "")
    assert "尼克斯 102:121 太阳" in ctx and "布克" in ctx
    assert "热火 109:114 雷霆" in nd.quote_game_context(
        "热火的这赛季的总冠军梦其实已经结束了", fin, sc, "")


def test_second_quote_detected_under_anonymised_author():
    quotes = [{"author": "妳再美也是妃", "quote": "交易留言多来点，好久没看到这么猛的布克了"},
              {"author": "某原始昵称", "quote": "狄龙的气质太适合骑士了"}]
    para = ("妳再美也是妃在虎扑留下这句点评（来源：虎扑，真实抓取的公开引述）。"
            "另一边，一位虎扑网友在虎扑写道：“狄龙的气质太适合骑士了”（来源：虎扑，"
            "275亮136回复，真实抓取的公开引述）。")
    assert nd.sec5_has_second_quote(para, quotes, "妳再美也是妃")
    single = "妳再美也是妃在虎扑留下这句点评（来源：虎扑，真实抓取的公开引述）。"
    assert not nd.sec5_has_second_quote(single, quotes, "妳再美也是妃")


# ---------- 老梦 16:31/16:32：01 赛果不加标题 ----------
def _template_data():
    fin = _finals()
    sc = nd.top_scorers(fin, limit=8)
    return {"finals": fin, "upcoming": [], "scorers": sc, "standings": {},
            "star_news": {"star": [], "team": [], "topic": []},
            "trades": [], "injuries": None, "topic_rss": [], "quotes": [],
            "yang": {"text": "本比赛日开拓者没有比赛，杨瀚森无出场数据。",
                     "has_news": False},
            "chinese_players": [], "story_texts": [], "game_day": "2026-12-31",
            "upcoming_day": "2027-01-01", "stale_days": 0, "pending": 0,
            "report_date": RD, "ranking_movement": ""}


def test_sec1_has_no_headline_in_template():
    nar = nd.template_narrative(RD, _template_data())
    assert nar["sec1_headline"] == ""


def test_sec1_html_has_no_title_block():
    data = _template_data()
    nar = nd.template_narrative(RD, data)
    html = nd.build_html(RD, data, nar)
    start = html.find("今日赛果")
    assert start >= 0
    nxt = html.find("球星表现", start)
    seg = html[start:nxt if nxt > 0 else start + 4000]
    assert 'class="c-title"' not in seg
    assert "米切尔42分" not in seg.split('class="game"')[0]


def test_llm_prompt_does_not_ask_for_sec1_title():
    import inspect
    src = inspect.getsource(nd)
    assert "sec1_headline 单点抓人" not in src
    assert "sec1_headline/sec2_headline/" in src
    assert "sec3_headline/sec4_headline 一律返回空字符串" in src


# ---------- 模型路径：01 标题丢弃 + 02 半成品补齐（不回退模板） ----------
def test_llm_path_sec1_title_dropped_and_sec2_merged(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "x")
    data = _template_data()
    fallback = nd.template_narrative(RD, data)
    payload = {
        "summary": fallback["summary"],
        "sec1_headline": "米切尔42分",
        "sec2_headline": "米切尔42分领衔四十分之夜",
        "sec2_paras": ["骑士的米切尔拿下42分（快船 123:135 骑士）；雷霆的亚历山大拿下40分"
                       "（热火 109:114 雷霆）；湖人的东契奇拿下36分11助攻（湖人 116:111 鹈鹕）。"]}

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {
                "content": json.dumps(payload, ensure_ascii=False)}}]}
    monkeypatch.setattr(nd.requests, "post", lambda *a, **k: R())
    out = nd.llm_narrative(RD, data, fallback)
    assert out["sec1_headline"] == ""
    s2 = "".join(out["sec2_paras"])
    assert s2.startswith("骑士的米切尔拿下42分")  # 模型原文保留
    assert "里夫斯" in s2 and "默里" in s2 and "沃克" in s2
