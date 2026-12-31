"""2026-12-23 期四处修复 + loomy 新增差距 + 去标签回归测试。"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import nba_daily as nd  # noqa: E402

NOW = datetime.now(timezone.utc)


def _game(away="猛龙", home="奇才", a_score=102, h_score=109,
          a_abbr="TOR", h_abbr="WAS"):
    return {"away": {"cn": away, "abbr": a_abbr, "score": a_score,
                     "winner": a_score > h_score, "leaders": [],
                     "stat_leaders": {}, "rating_lines": {}},
            "home": {"cn": home, "abbr": h_abbr, "score": h_score,
                     "winner": h_score > a_score, "leaders": [],
                     "stat_leaders": {}, "rating_lines": {}},
            "completed": True, "state": "post", "date_utc": "",
            "national_tv": [], "cn_tv": [], "event_id": "1"}


# 1 球队归属
def test_team_attribution_errors():
    sc = [{"name": "奎克利", "team": "猛龙", "points": 40},
          {"name": "亚历山大", "team": "雷霆", "points": 31}]
    fin = [_game(), _game("活塞", "雷霆", 127, 117, "DET", "OKC")]
    errs = nd.team_attribution_errors(
        "奇才球员奎克利全场40分。活塞球员亚历山大31分，带领球队战胜雷霆。",
        sc, fin)
    assert len(errs) >= 2
    assert nd.team_attribution_errors(
        "猛龙的奎克利空砍40分，雷霆亚历山大31分独木难支。", sc, fin) == []


# 2 03 分类/上限/标签
def test_event_classification_split():
    assert nd.classify_event("骑士不打算解雇阿特金森")[1] <= 40
    assert nd.classify_event("耐克与杜兰特解约，终止合作")[0] == "品牌合作"
    assert nd.classify_event("雄鹿GM就地下课")[0] == "管理层变动"
    assert nd.classify_event("NBA官方宣布董事会通过扩军方案")[0] == "扩军官方"
    assert nd.classify_event("詹姆斯明日缺阵")[0] == "明日缺阵"
    assert nd.classify_label("里程碑预警！哈登距3万分仅差129分") == "传闻"
    assert nd.sec3_target(3) == 6 and nd.sec3_target(10) == 6


def test_sec3_no_verbose_labels():
    item = {"subhead": "拉斯维加斯扩军", "summary_cn": "NBA官方宣布扩军获批。",
            "source": "直播吧"}
    out = nd._structured_sec3("球队·官宣", item)
    assert out.startswith("拉斯维加斯扩军：") and "球队·" not in out
    # 标签内容对账：官方宣布内容即使旧标签传闻也不挂（传闻）
    out2 = nd._structured_sec3("球星·传闻", item)
    assert out2.startswith("拉斯维加斯扩军：") and "（传闻）" not in out2
    rumor = dict(item, summary_cn="曝联盟考虑在拉斯维加斯扩军。")
    out3 = nd._structured_sec3("球队·官宣", rumor)
    assert out3.startswith("拉斯维加斯扩军（传闻）：")
    assert nd.sec3_item_ok(out) and nd.sec3_item_ok(out2)
    assert nd.strip_sec3_label_prefix("球队·传闻 解约") == "解约"


def test_generic_filler_filtered():
    assert nd._is_generic_filler(
        {"summary_cn": "雄鹿出现交易相关动态，目前标注为「传闻」，等待官方确认。",
         "description": ""})
    assert not nd._is_generic_filler(
        {"summary_cn": "据直播吧报道：浓眉交易升温，勇士积极追求。",
         "description": "x" * 50})


def test_ranking_undercurrent():
    abbrs = list(nd.TEAM_CN)[:30]
    st = {a: {"conf": "西部" if i >= 15 else "东部", "seed": i % 15 + 1,
              "record": "15-14" if i in (23, 24, 25) else f"{40-i}-{i}",
              "streak_n": 9 if i == 0 else -8 if i in (28, 29) else 1}
          for i, a in enumerate(abbrs)}
    item = nd.ranking_undercurrent_item(st)
    assert item and "15胜14负" in item["summary_cn"]


# 3 英文名
def test_english_name_fallback_and_scan():
    assert nd.player_cn("AJ Dybantsa") == "AJ·迪班萨"
    cn = nd.player_cn("John Zxqwvbr")
    assert any("\u4e00" <= c <= "\u9fff" for c in cn)
    assert "Dybantsa" in nd.english_residue_tokens("AJ Dybantsa23分")
    assert "game_notes" in nd.scan_english_residue(
        {"game_notes": ["AJ Dybantsa23分，奎克利40分"]})


# 4 04 时效/截断/女篮
def test_rewrite_no_fragment_tail():
    out = nd.rewrite_cn("NCAA常规赛朱正2中0得到5篮板6助攻 助队取胜；手感冰凉！")
    assert "手感冰凉" not in out and out.endswith("。")


def test_women_item_by_roster():
    assert nd._is_women_item({"player": "邓雨婷", "league": "NCAA大学",
                              "headline": ""})
    assert not nd._is_women_item({"player": "王俊杰", "league": "NCAA",
                                  "headline": ""})


def test_cn_item_age_and_minutes_penalty():
    old = nd._cn_news_item("王俊杰仅上阵18分钟即砍下15分7板2助",
                           "直播吧", NOW - timedelta(hours=50), "x")
    fresh = nd._cn_news_item("李信仪出战15分钟拿到5分1篮板2助攻",
                             "直播吧", NOW - timedelta(hours=2), "x")
    tiny = nd._cn_news_item("郇斯楠赛季第二次登场 出战4分钟2中0抢1个前场板",
                            "直播吧", NOW - timedelta(hours=2), "x")
    assert fresh["score"] > old["score"]
    assert tiny["score"] < fresh["score"]


# 01/02/06 loomy 差距
def test_game_note_empty砍_and_resting():
    g = _game("独行侠", "勇士", 128, 118, "DAL", "GSW")
    g["away"]["leaders"] = [{"name": "弗拉格", "points": 29}]
    g["home"]["leaders"] = [{"name": "波杰姆斯基", "points": 29}]
    g["home"]["resting"] = ["库里", "追梦", "霍福德"]
    note = nd.game_note(g, {})
    assert "勇士轮休库里、追梦、霍福德" in note
    g2 = _game()
    g2["away"]["leaders"] = [{"name": "奎克利", "points": 40}]
    g2["home"]["leaders"] = [{"name": "AJ·迪班萨", "points": 23}]
    assert "奎克利空砍40分" in nd.game_note(g2, {})


def test_display_cn_tv_filters_interactive():
    assert nd.display_cn_tv({"cn_tv": ["互动直播"]}) == []
    assert nd.display_cn_tv({"cn_tv": ["腾讯视频", "互动直播"]}) == ["腾讯视频"]


def test_llm_team_attribution_fallback_and_provenance(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "x")
    fin = [_game(), _game("活塞", "雷霆", 127, 117, "DET", "OKC")]
    scorers = [{"name": "奎克利", "team": "猛龙", "points": 40,
                "rebounds": 5, "assists": 6, "blocks": 0, "steals": 1,
                "game": "猛龙 102:109 奇才", "triple_double": False,
                "near_triple": False, "composite": 48.0},
               {"name": "亚历山大", "team": "雷霆", "points": 31,
                "rebounds": 4, "assists": 8, "blocks": 1, "steals": 2,
                "game": "活塞 127:117 雷霆", "triple_double": False,
                "near_triple": False, "composite": 42.0}]
    data = {"finals": fin, "scorers": scorers, "standings": {},
            "yang": {"text": "杨瀚森待命。", "has_news": False},
            "chinese_players": [], "star_news": {"star": [], "team": [],
                                                 "topic": []},
            "trades": [], "injuries": [], "topic_rss": [], "quotes": [],
            "upcoming": [], "stale_days": 0, "pending": 0,
            "game_day": NOW.date(), "injured_names": set()}
    fallback = nd.template_narrative(NOW.date(), data)
    payload = {"sec2_paras": ["奇才球员奎克利全场贡献40分，"
                              "活塞球员亚历山大31分带领球队战胜雷霆。"],
               "sec1_headline": "NBA常规赛：奇才逆转猛龙，活塞击败雷霆"}
    class R:
        def raise_for_status(self):
            pass
        def json(self):
            return {"choices": [{"message": {
                "content": json.dumps(payload, ensure_ascii=False)}}]}
    monkeypatch.setattr(nd.requests, "post", lambda *a, **k: R())
    out = nd.llm_narrative(NOW.date(), data, fallback)
    assert out["sec2_paras"] == fallback["sec2_paras"]
    assert "球队归属" in out["provenance"]["sec2_paras"]
    assert out["sec1_headline"] == fallback["sec1_headline"]
    # 05/06 未提供原因写明
    assert "无合格引语撤05" in out["provenance"]["sec5_quote"]
    assert "未提供" in out["provenance"]["sec6_bullets"]


def test_source_lines_loomy_only():
    fin = [_game()]
    data = {"finals": fin, "scorers": [], "standings": {},
            "yang": {"text": "杨瀚森待命。", "has_news": False},
            "chinese_players": [], "star_news": {"star": [], "team": [],
                                                 "topic": []},
            "trades": [], "injuries": [], "topic_rss": [], "quotes": [],
            "upcoming": [], "stale_days": 0, "pending": 0,
            "game_day": NOW.date(), "injured_names": set()}
    nar = nd.template_narrative(NOW.date(), data)
    html = nd.build_html(NOW.date(), data, nar)
    body = html.split("<!--")[0]
    # 2026-12-31 L：01 卡来源行按实际参与比分互校的中文源写，
    # 本用例无中文源投票，不再静态冒写新浪/虎扑/直播吧
    for expect in ("ESPN（1场赛果，中文源本期未参与比分互校）",
                   "ESPN球员数据 · 虎扑 · 直播吧赛后报道",
                   "信息来源：ESPN"):  # 12-29页脚诚实化按实际贡献
        assert expect in body, expect
    for banned in ("github.com", "生成时间", "Prime Video"):
        assert banned not in body, banned


def test_tencent_and_nba_china_parsing():
    page = ('<a href="https://sports.qq.com/a/20261223/001.htm">'
            '湖人官方宣布正式签约新援补强阵容</a>')
    items = nd._parse_tencent_titles(page)
    assert items and "湖人" in items[0][0]
    rss = ('<?xml version="1.0"?><rss><channel>'
           '<item><title>扩军</title><description>NBA官方宣布董事会'
           '投票通过扩军方案，第31支球队落户拉斯维加斯</description>'
           '<pubDate>Wed, 23 Dec 2026 08:00:00 +0800</pubDate>'
           '<link>https://weibo.com/1883881851/x</link></item>'
           '<item><title>集锦</title><description>今日十佳球集锦来了'
           '快来围观精彩瞬间</description>'
           '<pubDate>Wed, 23 Dec 2026 09:00:00 +0800</pubDate>'
           '<link>https://weibo.com/1883881851/y</link></item>'
           '</channel></rss>').encode()
    out = nd._parse_nba_china_rss(
        rss, datetime(2026, 12, 20, tzinfo=timezone.utc))
    assert len(out) == 1 and out[0]["label"] == "官宣"
    assert out[0]["source"] == "NBA中国官方"  # RSSHub停用后不再高分保位
