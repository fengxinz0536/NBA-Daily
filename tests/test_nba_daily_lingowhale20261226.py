"""2026-12-26 语鲸 NBAToday 官方公众号频道接入测试。

样本标题取自 2026-12-26 实测 feed/subscription 返回（20 条）。
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import nba_daily as nd  # noqa: E402

ANCHOR = datetime(2026, 12, 26, 6, 0, tzinfo=timezone.utc)
CUTOFF = ANCHOR - timedelta(hours=72)


def _raw(title, hours_ago=12, abstract=""):
    return {"title": title, "abstract": abstract,
            "pub_time": int((ANCHOR - timedelta(hours=hours_ago))
                            .timestamp()),
            "orig_url": "http://mp.weixin.qq.com/s?__biz=x&mid=1",
            "entry_id": "e1", "entry_type": 7}


FEED = [
    _raw("NBA圣诞夜限定菜单来啦", 13),
    _raw("Shams：德罗赞将暂时离队 与掘金商讨或分道扬镳的相关事宜", 13,
         "据记者报道，德罗赞将暂时离队，他将缺席对阵勇士的圣诞大战。"),
    _raw("MVP榜：文班亚马雄居榜首 弗拉格强势跻身前五之列", 13,
         "NBA官方公布最新一期MVP榜，文班亚马居首。"),
    _raw("联盟官方：NBA董事会投票一致通过拉斯维加斯扩军", 40),
    _raw("雄鹿官方：球队决定解除乔恩-霍斯特的总经理职务", 40),
    _raw("周最佳球员：东部塔图姆 西部里夫斯", 60),
    _raw("球队实力榜：凯尔特人蹿升至榜首 马刺位列次席", 60),
    _raw("斯波谈圣诞大战9胜0负：直到最近有人提起 我才意识到这项纪录", 36),
    _raw("当“外星人”文班亚马威名日重，他或许是“人类最后的希望”？", 13),
    _raw("旧闻：某队官方宣布签约新援", 100),
]


def test_parse_filters_and_labels():
    out = nd._parse_lingowhale_feed(FEED, CUTOFF, ANCHOR)
    heads = [i["headline"] for i in out]
    assert not any("限定菜单" in h for h in heads)      # 活动营销过滤
    assert not any("斯波谈" in h for h in heads)        # 采访表态过滤
    assert not any("外星人" in h for h in heads)        # 特稿无事件过滤
    assert not any("旧闻" in h for h in heads)          # 超72h过滤
    by_head = {i["headline"].split("：")[0]: i for i in out}
    assert by_head["Shams"]["label"] == "传闻"        # 名记转述仍传闻
    assert by_head["MVP榜"]["label"] == "官宣"
    assert by_head["MVP榜"]["event"] == "官方榜单"
    assert by_head["MVP榜"]["subhead"] == "MVP榜更新"
    assert by_head["联盟官方"]["label"] == "官宣"
    assert by_head["联盟官方"]["subhead"] == "扩军官宣"
    assert by_head["雄鹿官方"]["event"] == "管理层变动"
    assert by_head["雄鹿官方"]["label"] == "官宣"
    assert by_head["周最佳球员"]["event"] == "官方榜单"
    assert by_head["球队实力榜"]["subhead"] == "球队实力榜"
    assert all(i["source"] == "NBA官方" for i in out)
    assert nd.display_source("NBA官方", section="sec3") == "NBA官方"


def test_official_bonus_survives_rescore():
    out = nd._parse_lingowhale_feed(FEED, CUTOFF, ANCHOR)
    mvp = [i for i in out if i["headline"].startswith("MVP榜")][0]
    before = mvp["score"]
    nd._score_news_item(mvp, anchor=ANCHOR)  # 跨源统一重评分
    assert mvp["score"] == before            # 官方权重不被冲掉
    plain = {"headline": mvp["headline"], "description": "",
             "when": mvp["when"], "source": "直播吧", "score": 0}
    assert mvp["score"] > nd._score_news_item(plain, anchor=ANCHOR)


def test_fetch_failure_degrades_silently():
    nd.SOURCE_STATUS.clear()
    with mock.patch.object(nd.requests, "post",
                           side_effect=nd.requests.Timeout("t")):
        assert nd.fetch_lingowhale_nbatoday(CUTOFF, ANCHOR) == []
    assert "失败" in nd.SOURCE_STATUS.get("语鲸NBAToday", "")


def test_fetch_success_note():
    nd.SOURCE_STATUS.clear()
    resp = mock.Mock(status_code=200)
    resp.json.return_value = {"code": 0, "data": {"feed_list": FEED}}
    resp.raise_for_status.return_value = None
    with mock.patch.object(nd.requests, "post", return_value=resp):
        out = nd.fetch_lingowhale_nbatoday(CUTOFF, ANCHOR)
    assert len(out) == 6
    assert "候选6条" in nd.SOURCE_STATUS.get("语鲸NBAToday", "")
