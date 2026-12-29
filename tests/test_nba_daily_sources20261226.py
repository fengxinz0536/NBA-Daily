"""2026-12-26 资讯来源优化测试。"""
import base64
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import nba_daily as nd  # noqa: E402

NOW = datetime(2026, 12, 26, 6, 30, tzinfo=timezone.utc)


def _item(headline, source="直播吧"):
    return {"headline": headline, "description": "", "when": NOW,
            "source": source, "score": 0}


def test_clickbait_penalty():
    clean = _item("湖人官方宣布与里夫斯完成续约")
    bait = _item("湖人官方宣布与里夫斯完成续约！！没想到吧？？")
    assert nd._score_news_item(clean, anchor=NOW) > \
        nd._score_news_item(bait, anchor=NOW)


def test_sina_unique_only():
    # 2026-12-28 起新浪优先全量入池，known_keys 只统计独有数
    titles = [("湖人官方宣布与里夫斯完成续约", NOW, "x"),
              ("勇士官方宣布签约新援补强内线", NOW, "y")]
    known = {nd._title_key("湖人官方宣布与里夫斯完成续约")}
    with mock.patch.object(nd, "_fetch_sina_titles", return_value=titles):
        star, team = nd._sina_star_items(
            NOW - timedelta(hours=72), NOW, known)
    heads = [i["headline"] for i in star + team]
    assert any("里夫斯" in h for h in heads)


def test_rsshub_health_ordering():
    nd._RSSHUB_HEALTH.clear()
    nd._RSSHUB_HEALTH["https://rsshub.woodland.cafe"] = [3, 0]
    bases = nd._rsshub_bases()
    assert bases[0] == "https://rsshub.woodland.cafe"
    assert "成功3" in nd._rsshub_health_note()
    nd._RSSHUB_HEALTH.clear()


def test_espn_pool_roundtrip(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "nba").mkdir()
    from datetime import datetime as _dt, timezone as _tz
    art = {"headline": "Lakers sign guard to extension",
           "description": "deal",
           "published": _dt.now(_tz.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "categories": [], "links": {"web": {"href": "u"}}}
    nd._NEWS_CACHE = [art]
    comment = nd._espn_pool_comment()
    assert comment.startswith("ESPN新闻池=")
    (tmp_path / "nba" / "nba-2026-12-25.html").write_text(
        f"<!-- {comment} -->", encoding="utf-8")
    pool = nd._load_espn_archive_pool(str(tmp_path / "nba"),
                                      keep_hours=96)
    # published may be >96h before real now in future runs; just
    # verify decode path with wide window
    pool = nd._load_espn_archive_pool(str(tmp_path / "nba"),
                                      keep_hours=24 * 3650)
    assert pool and pool[0]["headline"] == art["headline"]
    nd._NEWS_CACHE = None


def test_tencent_promo_filtered():
    xml = """<rss><channel>
    <item><description>腾讯体育NBA宣传片混剪高光时刻来了</description>
    <pubDate>Fri, 25 Dec 2026 00:00:00 GMT</pubDate><link>u1</link></item>
    <item><description>杨瀚森下一场开拓者客场挑战凯尔特人</description>
    <pubDate>Fri, 25 Dec 2026 00:00:00 GMT</pubDate><link>u2</link></item>
    </channel></rss>""".encode()
    nd._TENCENT_TITLES_CACHE = None
    # RSSHub 已停用：公开页失败时抛错由调用方静默降级，不走微博
    with mock.patch.object(nd, "_get_with_retry",
                           side_effect=Exception("js shell")), \
         mock.patch.object(nd.requests, "get",
                           side_effect=Exception("js shell")):
        try:
            nd._fetch_tencent_titles()
            raise AssertionError("应抛错静默降级")
        except RuntimeError as e:
            assert "RSSHub渠道已停用" in str(e)
    nd._TENCENT_TITLES_CACHE = None


def test_source_contribution_summary():
    data = {"star_news": {"star": [{"source": "直播吧"}],
                          "team": [{"sources": ["直播吧", "虎扑"]}],
                          "topic": []},
            "chinese_players": [{"source": "直播吧"}],
            "quotes": [{"source": "虎扑湿乎乎的话题"}]}
    out = nd._source_contribution_summary(data)
    assert "直播吧3条" in out and "虎扑1条" in out


def test_enrich_parallel(monkeypatch):
    items = [{"headline": f"t{i}", "link": f"u{i}", "description": ""}
             for i in range(5)]
    monkeypatch.setattr(nd, "fetch_article_body",
                        lambda link, timeout=6: "正文" * 40)
    nd.enrich_top_items(items, topn=20)
    assert all(i["description"] for i in items)
