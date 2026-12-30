"""12-30 第二轮回归：03 英文残留（Siegel）、04 事件日期旧闻（冉珂嘉 12-24）。"""
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import nba_daily as nd  # noqa: E402

SIEGEL = "Siegel：若追梦被买断+裁掉 勇尼掘日狼雷魔7队将无法签下他。（来源：直播吧）"
RAN = {
    "player": "冉珂嘉", "league": "NCAA", "source": "直播吧",
    "headline": "冉珂嘉12中8砍21分6板刷新个人NCAA得分纪录",
    "summary_cn": "据直播吧报道，12月24日，泽维尔大学75-71胜英格兰大学，"
                  "冉珂嘉投篮12中8，拿下21分6篮板1助攻2抢断，刷新个人NCAA单场得分纪录。",
    "when": datetime(2026, 12, 30, tzinfo=timezone.utc),
}


def test_siegel_is_residue_despite_low_ratio():
    assert not nd.english_heavy(SIEGEL)  # 旧占比校验正是这里漏的
    assert nd.has_english_residue(nd.cn_media_names(SIEGEL))


def test_enforce_drops_siegel_and_backfills():
    good = "勇士动态：库里核磁结果出炉，无结构性损伤。（来源：新浪体育）"
    other = "湖人动态：东契奇生涯第32次40+10助。（来源：直播吧）"
    nar = {"sec3_items": [good, SIEGEL], "sec3_headline": "库里核磁无碍"}
    nd.enforce_chinese_sections(nar, {"sec3_items": [good, SIEGEL, other]})
    assert SIEGEL not in nar["sec3_items"]
    assert nar["sec3_items"] == [good, other]
    assert not any(nd.has_english_residue(x) for x in nar["sec3_items"])


def test_reporter_names_mapped_not_dropped():
    t = "据Shams报道，太阳有意追梦。"
    out = nd.cn_media_names(t)
    assert "沙姆斯" in out and not nd.has_english_residue(out)


def test_sec4_english_sentence_removed_keeps_rest():
    p = "杨瀚森发展联盟砍下22分6篮板3盖帽。Coach Smith said he was great。"
    nar = {"sec4_paras": [p]}
    nd.enforce_chinese_sections(nar, {})
    assert nar["sec4_paras"] == ["杨瀚森发展联盟砍下22分6篮板3盖帽。"]


def test_page_level_residue_scan():
    html = "<div>NBA DAILY RECAP</div><!-- Adem Bona --><p>Siegel：勇士</p>"
    assert nd.page_english_residue(html) == ["Siegel"]


def test_ran_kejia_1224_is_stale_on_1230():
    assert nd.cn_item_stale(RAN, date(2026, 12, 30))


def test_recent_event_date_kept():
    item = dict(RAN, summary_cn="据直播吧报道，12月29日，冉珂嘉砍下21分。")
    assert not nd.cn_item_stale(item, date(2026, 12, 30))


def test_no_time_no_date_dropped_with_date_judged():
    no_when = dict(RAN, when=None, summary_cn="冉珂嘉砍下21分。",
                   headline="冉珂嘉砍21分")
    assert nd.cn_item_stale(no_when, date(2026, 12, 30))
    with_date = dict(no_when, summary_cn="12月29日，冉珂嘉砍下21分。")
    assert not nd.cn_item_stale(with_date, date(2026, 12, 30))


def test_year_rollover():
    ds = nd.cn_text_dates("12月30日赛况", date(2027, 1, 1))
    assert ds == [date(2026, 12, 30)]


def test_fetch_chinese_players_drops_body_dated_stale(monkeypatch):
    """列表无日期、正文补抓后才出现 12月24日 的条目须在补抓后剔除。"""
    raw = dict(RAN, summary_cn="冉珂嘉刷新个人NCAA得分纪录",
               headline="冉珂嘉21分刷新个人NCAA得分纪录", score=50)

    def fake_check(item):
        item = dict(item)
        item["summary_cn"] = RAN["summary_cn"]
        return item
    monkeypatch.setattr(nd, "_chinese_wnba_games", lambda gd: [])
    monkeypatch.setattr(nd, "fetch_chinese_cn_news", lambda **k: [raw])
    monkeypatch.setattr(nd, "CHINESE_NEWS_SOURCES", [])
    monkeypatch.setattr(nd, "fetch_news_articles", lambda *a, **k: [])
    monkeypatch.setattr(nd, "sec4_item_qualifies", lambda i: True)
    monkeypatch.setattr(nd, "cn_item_fact_check", fake_check)
    monkeypatch.setattr(nd, "_anchor_dt", lambda rd=None: datetime(
        2026, 12, 30, 6, 30, tzinfo=timezone.utc))
    out = nd.fetch_chinese_players(date(2026, 12, 29), report_date=date(2026, 12, 30))
    assert out == []
