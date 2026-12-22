"""2026-12-21 待拍板 4 点（用户批准都按 loomy）回归测试。

1. 06 腾讯直播标注（直播吧根页赛程解析/匹配，抓不到不标）
2. 05 引语标题+背景段（真实引语与编辑一句话同样式）
3. 04 女篮汇总帖宁缺毋滥（汇总/周报/一览不进栏目）
4. 海外中国球员追踪扩围（王俊杰等，分组归位）
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import nba_daily as nd  # noqa: E402

NOW = datetime.now(timezone.utc)


def game(away, home, a_score=100, h_score=110, date_utc="2026-12-22T00:30Z"):
    return {"away": {"cn": away, "abbr": "AAA", "score": a_score,
                     "winner": a_score > h_score, "leaders": [],
                     "stat_leaders": {}, "rating_lines": {}},
            "home": {"cn": home, "abbr": "BBB", "score": h_score,
                     "winner": h_score > a_score, "leaders": [],
                     "stat_leaders": {}, "rating_lines": {}},
            "completed": True, "detail": "", "date_utc": date_utc,
            "national_tv": [], "cn_tv": []}


# ---- 1. 腾讯直播标注 ----
def test_parse_zhibo8_broadcasts_plain_and_escaped():
    page = (
        '<li label="湖人,步行者,NBA,NBA常规赛,篮球" id="saishi1" '
        'data-time="2026-12-22 11:00" data-type="basketball"><time>11:00</time>'
        '<b><span class="_league">NBA常规赛</span><span class="_teams">'
        '步行者 - 湖人</span></b><a href="/zhibo/nba/2026/match1v.htm">'
        '互动直播</a></li>'
        # 内嵌 JS 字符串里的 \\uXXXX 转义条目（实测根页形态）
        '<li label="\\u5f00\\u62d3\\u8005,\\u7bee\\u7f51,NBA,NBA\\u5e38\\u89c4\\u8d5b" '
        'data-time="2026-12-22 08:30"><b>开拓者 - 篮网</b>'
        '<a href="\\/zhibo\\/nba\\/2026\\/match2v.htm">'
        '\\u817e\\u8baf\\u89c6\\u9891</a></li>'
        '<li label="足球,英超" data-time="2026-12-22 03:00">足球 腾讯视频</li>'
    )
    entries = nd.parse_zhibo8_broadcasts(page)
    assert len(entries) == 2
    by_pair = {e["teams"]: e for e in entries}
    assert by_pair[frozenset(("步行者", "湖人"))]["channels"] == ["互动直播"]
    assert by_pair[frozenset(("开拓者", "篮网"))]["channels"] == ["腾讯视频"]
    assert by_pair[frozenset(("开拓者", "篮网"))]["when"] == "2026-12-22 08:30"


def test_annotate_cn_broadcasts_matches_pair_and_time(monkeypatch):
    page = ('<li label="开拓者,篮网,NBA" data-time="2026-12-22 08:30">'
            '开拓者 - 篮网 腾讯视频</li>'
            '<li label="湖人,步行者,NBA" data-time="2026-12-22 11:00">'
            '步行者 - 湖人 互动直播</li>')

    class Resp:
        content = page.encode("utf-8")
        def raise_for_status(self):
            pass
    monkeypatch.setattr(nd.requests, "get", lambda *a, **k: Resp())
    upcoming = [game("开拓者", "篮网", date_utc="2026-12-22T00:30Z"),
                game("步行者", "湖人", date_utc="2026-12-22T03:00Z")]
    nd.annotate_cn_broadcasts(upcoming)
    assert upcoming[0]["cn_tv"] == ["腾讯视频"]   # 北京时间 08:30 对上
    assert upcoming[1]["cn_tv"] == ["互动直播"]  # 互动直播也标注（2026-12-23）


def test_annotate_cn_broadcasts_failure_silent(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("blocked")
    monkeypatch.setattr(nd.requests, "get", boom)
    upcoming = [game("开拓者", "篮网")]
    nd.annotate_cn_broadcasts(upcoming)  # 不抛异常、不阻塞
    assert upcoming[0]["cn_tv"] == []


# ---- 2. 05 引语标题+背景段 ----
def test_sec5_background_matchup_and_scorer():
    finals = [game("火箭", "猛龙", 106, 117)]
    assert "火箭 106:117 猛龙" in nd.sec5_background(
        "老杜真的老了，火箭关键时刻一个不进，猛龙笑到最后", finals, [])
    scorers = [{"name": "杜兰特", "points": 30, "rebounds": 8,
                "assists": 5, "team": "火箭", "game": "火箭 106:117 猛龙"}]
    assert "杜兰特" in nd.sec5_background("杜兰特尽力了", finals, scorers)
    assert nd.sec5_background("完全无关的一句", finals, scorers) == ""


# ---- 3. 女篮汇总帖宁缺毋滥 ----
def test_cn_news_summary_posts_rejected():
    for title in ("WNBL中国女篮汇总：韩旭25分7板，杨舒予17分",
                  "留洋球员周：韩旭WNBL25分，冉珂嘉15分9板",
                  "海外女篮一览：王思雨8分4板3助"):
        assert nd._cn_news_item(title, "虎扑", NOW, "x") is None, title
    # 单场数据条正常入选
    item = nd._cn_news_item("WNBL：韩旭首发35分钟砍下25分7篮板3盖帽",
                            "虎扑", NOW, "x")
    assert item and item["player"] == "韩旭"
    assert nd.chinese_group(item["league"], item["headline"]) == "WNBL · 海外女篮"


# ---- 4. 追踪扩围 ----
def test_tracked_expansion_and_groups():
    names = {cn: league for cn, _ens, league in nd.CHINESE_PLAYERS}
    for cn in ("王俊杰", "张博源", "郇斯楠", "郇斯枫", "朱正", "李信仪",
               "于泓凯", "吴天昊", "洪麦", "张笑", "王芙蕖", "邹雨霏",
               "赵柏清", "张王来", "张懿赵杰"):
        assert cn in names, cn
    assert "马萨诸塞大学" in names["王俊杰"]
    assert nd.chinese_group(names["王俊杰"], "NCAA：王俊杰砍下28分9篮板") \
        == "NCAA · 校园与青年赛场"
    assert nd.chinese_group(names["张懿赵杰"], "美高：张懿赵杰砍下24分") \
        == "NCAA · 校园与青年赛场"
    assert nd.chinese_group(names["赵柏清"], "日本B联赛赵柏清25分") == "海外联赛"
    assert nd.chinese_group(names["张王来"], "WNBL张王来未出场") == "WNBL · 海外女篮"
    # 中文源标题能命中新追踪球员
    item = nd._cn_news_item("NCAA：王俊杰出战31分钟砍下16分4篮板",
                            "直播吧", NOW, "x")
    assert item and item["player"] == "王俊杰"
