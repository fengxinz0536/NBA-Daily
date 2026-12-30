"""2026-12-29 老梦7问拍板回归：版面弹性/排名异动/04取消保位/
03截稿待官宣/页脚诚实化腾讯企鹅号/推送图自适应。mock不联网。"""
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import nba_daily as nd  # noqa: E402

NOW = datetime(2026, 12, 29, 15, 0, tzinfo=nd.BEIJING)


def _game(away="勇士", home="太阳", a_score=107, h_score=110,
          a_abbr="GSW", h_abbr="PHX"):
    def side(cn, abbr, score, winner):
        return {"cn": cn, "abbr": abbr, "score": score,
                "winner": winner, "leaders": [{"name": "库里",
                                               "points": 30}],
                "rating_lines": {}, "stat_leaders": {},
                "resting": []}
    return {"away": side(away, a_abbr, a_score, a_score > h_score),
            "home": side(home, h_abbr, h_score, h_score > a_score),
            "detail": "", "story": {}, "date_utc": ""}


# ---- 1 版面弹性化 ----
def test_layout_profile_tiers():
    few = nd.layout_profile(4)
    many = nd.layout_profile(12)
    assert few["scorers_limit"] == 12 and few["sec1_note_mode"] == "detailed"
    assert many["scorers_limit"] == 8
    assert many["sec1_note_mode"] == "compact"
    assert nd.layout_profile(6)["sec2_heroes"] == 10


def test_game_note_compact_vs_detailed():
    g = _game()
    standings = {"GSW": {"streak_n": -5, "seed": 11, "conf": "西部",
                         "record": "15-16"},
                 "PHX": {"streak_n": 2, "seed": 8, "conf": "西部",
                         "record": "17-14"}}
    compact = nd.game_note(g, standings, mode="compact")
    detailed = nd.game_note(g, standings, mode="detailed")
    assert "5连败" not in compact  # 多场日不堆背景
    assert "库里30分" in detailed  # 少场日带领袖数据


# ---- 2 排名异动行 ----
def test_ranking_movement_boundary():
    finals = [_game()]
    standings = {"GSW": {"conf": "西部", "seed": 11},
                 "PHX": {"conf": "西部", "seed": 6}}
    prev = {"GSW": {"conf": "西部", "seed": 10},
            "PHX": {"conf": "西部", "seed": 7}}
    line = nd.ranking_movement_line(finals, standings, prev)
    assert "太阳升至西部第6，挤进季后赛直通区" in line
    assert "勇士跌至西部第11，跌出附加赛区" in line


def test_ranking_movement_none_without_prev_or_change():
    finals = [_game()]
    standings = {"GSW": {"conf": "西部", "seed": 11},
                 "PHX": {"conf": "西部", "seed": 8}}
    assert nd.ranking_movement_line(finals, standings, {}) == ""
    assert nd.ranking_movement_line(finals, standings, standings) == ""


def test_standings_snapshot_roundtrip(tmp_path):
    standings = {"GSW": {"conf": "西部", "seed": 11, "wins": 15,
                         "losses": 16}}
    comment = nd._standings_snapshot_comment(standings)
    d = tmp_path / "nba"
    d.mkdir()
    (d / "nba-2026-12-28.html").write_text(
        f"<!-- {comment} -->", encoding="utf-8")
    prev = nd._load_prev_standings(date(2026, 12, 29), str(d))
    assert prev["GSW"]["seed"] == 11
    # 当日归档不算昨日快照
    assert nd._load_prev_standings(date(2026, 12, 28), str(d)) == {}


# ---- 3 04 取消保位配额 ----
def test_sec4_gate_filler_out_core_in():
    filler = {"player": "冉珂嘉", "league": "NCAA",
              "headline": "冉珂嘉入选周最佳阵容",
              "summary_cn": "冉珂嘉入选周最佳阵容。", "source": "直播吧"}
    core = {"player": "冉珂嘉", "league": "NCAA",
            "headline": "冉珂嘉21分6篮板",
            "summary_cn": "冉珂嘉砍下21分6篮板。", "source": "直播吧"}
    youth_low = {"player": "张懿赵杰", "league": "美高",
                 "headline": "张懿赵杰邀请赛13分4篮板",
                 "summary_cn": "张懿赵杰得到13分4篮板。",
                 "source": "直播吧"}
    milestone = {"player": "赵博新", "league": "留洋",
                 "headline": "赵博新加盟塞尔维亚梅加",
                 "summary_cn": "赵博新加盟塞尔维亚梅加。",
                 "source": "新浪体育"}
    # 2026-12-30 老梦批 loomy 差距清单：分区/联盟级周最佳等荣誉改算里程碑可上
    assert nd.sec4_item_qualifies(filler)
    assert nd.sec4_item_qualifies(core)
    assert not nd.sec4_item_qualifies(youth_low)
    assert nd.sec4_item_qualifies(milestone)


# ---- 4 03 截稿/待官宣 ----
def test_sec3_progress_mark():
    item = {"subhead": "里德交易", "source": "新浪体育",
            "summary_cn": "里德申请交易，勇士有意。", "event": "交易申请"}
    text = nd._structured_sec3("传闻", item)
    assert "（传闻）" in text and "（待官宣）" in text
    official = dict(item, summary_cn="勇士官方宣布签约里德。")
    assert "待官宣" not in nd._structured_sec3("官宣", official)
    assert "截稿" in nd._cutoff_label(date(2020, 1, 1))
    assert "14:30" in nd._cutoff_label(date(2020, 1, 1))


# ---- 5 来源诚实化 / 腾讯企鹅号 ----
def test_tencent_author_label():
    assert nd._tencent_author_label(
        {"author": {"name": "腾讯体育"}}) == "腾讯体育"
    assert nd._tencent_author_label(
        {"author": {"name": "篮球先锋号"}}) == "腾讯企鹅号"
    assert nd._tencent_author_label({}) == "腾讯企鹅号"


def test_tencent_jsonld_author_split():
    payload = {"mainEntity": {"itemListElement": [
        {"name": "库里伤情更新勇士官方通报",
         "url": "https://news.qq.com/rain/a/1",
         "item": {"datePublished": "2026-12-29T10:00:00+08:00",
                  "author": {"name": "腾讯体育"}}},
        {"name": "湖人交易传闻又有新进展了",
         "url": "https://news.qq.com/rain/a/2",
         "item": {"datePublished": "2026-12-29T11:00:00+08:00",
                  "author": {"name": "某篮球自媒体"}}},
    ]}}
    page = ('<script type="application/ld+json">'
            + json.dumps(payload, ensure_ascii=False) + "</script>")
    items = nd._parse_tencent_channel_jsonld(page)
    labels = {t[0][:2]: t[3] for t in items}
    assert labels["库里"] == "腾讯体育"
    assert labels["湖人"] == "腾讯企鹅号"


def test_display_source_honest():
    assert nd.display_source("ESPN") == "ESPN"
    assert nd.display_source("ESPN NBA") == "ESPN"
    assert nd.display_source("腾讯企鹅号") == "腾讯企鹅号"
    assert "ESPN" in nd.scrub_display_sources("数据（来源：ESPN）")


def test_footer_actual_sources():
    data = {"finals": [_game()], "upcoming": [], "standings": {},
            "scorers": [], "chinese_players": [], "quotes": [],
            "yang": {"has_news": False}}
    nar = {"sec3_items": ["里德交易（传闻）：申请交易（待官宣）。"
                          "（来源：腾讯企鹅号）"],
           "sec4_paras": []}
    names = nd._actual_source_names(data, nar)
    assert names[0] == "ESPN" and "腾讯企鹅号" in names
    assert "新浪体育" not in names  # 没贡献不写


# ---- 6 推送图自适应 ----
def test_push_image_adaptive_under_800kb(tmp_path):
    from PIL import Image
    import os
    # 高熵噪声图模拟超长版面，128色档大概率超800KB需降档
    im = Image.frombytes("RGB", (1920, 16000),
                         os.urandom(1920 * 16000 * 3))
    src = tmp_path / "full.png"
    im.save(src)
    out = tmp_path / "push.png"
    nd.make_push_image(src, out)
    assert out.stat().st_size <= nd.PUSH_IMAGE_MAX_BYTES
