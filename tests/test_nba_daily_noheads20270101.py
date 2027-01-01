"""2027-01-01 16:48 老梦：「前四个板块都不需要主标题」。
有比赛日 01 赛果/02 球星/03 资讯/04 中国球员不出板块主标题（模板/模型/HTML/文本
全路径），03 逐条「小标题：内容」保留，05/06 与休战日不变；04 标题里的事实并入正文。
"""
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "scripts"))
import nba_daily as nd  # noqa: E402
import test_nba_daily_fix20270101 as f0101  # noqa: E402

RD = date(2027, 1, 1)
KEYS = ("sec1_headline", "sec2_headline", "sec3_headline", "sec4_headline")


def _seg(html, start_kw, end_kw):
    s = html.find(start_kw)
    assert s >= 0, start_kw
    e = html.find(end_kw, s + len(start_kw)) if end_kw else -1
    return html[s:e if e > 0 else s + 6000]


def test_template_gameday_first_four_headlines_empty():
    nar = nd.template_narrative(RD, f0101._template_data())
    for k in KEYS:
        assert nar[k] == "", k
    assert nar["sec6_headline"]  # 06 不变


def test_html_and_text_have_no_title_in_first_four_cards():
    data = f0101._template_data()
    nar = nd.template_narrative(RD, data)
    nar["sec3_items"] = ["浓眉4换1赴勇士：奇才将浓眉送往勇士（来源：直播吧）"]
    html = nd.build_html(RD, data, nar)
    for a, b in (("今日赛果", "球星表现"), ("球星表现", "联盟资讯"),
                 ("联盟资讯", "明日预告")):
        assert 'class="c-title"' not in _seg(html, a, b), a
    # 03 逐条小标题保留
    assert "<b>浓眉4换1赴勇士：</b>" in html
    # 06 标题还在
    assert 'class="c-title"' in _seg(html, "明日预告", None)
    txt = nd.build_text(RD, data, nar, "https://example.invalid/x.png")
    blk = txt.split("【03 联盟资讯 · 场外速览】")[1].split("\n")
    assert blk[1].startswith("- 浓眉4换1赴勇士")


def test_sec4_headline_facts_moved_into_body():
    paras = ["【NBA 赛场】杨瀚森本比赛日随队，下一场主场迎战凯尔特人。"]
    out = nd.sec4_headline_facts_into_body("杨瀚森发展联盟砍11分8板后被召回", paras)
    body = "".join(out)
    assert out[0].startswith("【NBA 赛场】杨瀚森发展联盟砍11分8板后被召回。")
    assert "11分" in body and "召回" in body and "下一场" in body


def test_sec4_headline_facts_not_duplicated_when_body_has_them():
    paras = ["【NBA 赛场】杨瀚森在发展联盟拿下11分、8篮板，赛后被召回。"]
    assert nd.sec4_headline_facts_into_body(
        "杨瀚森发展联盟砍11分8板后被召回", paras) == paras


def test_sec4_other_player_bits_kept():
    paras = ["【NBA 赛场】杨瀚森待命。", "【海外联赛】黄秋实拿下30分10篮板。"]
    assert nd.sec4_headline_facts_into_body("杨瀚森待命，黄秋实30+10", paras) == paras
    paras2 = ["【NBA 赛场】杨瀚森待命。"]
    out = nd.sec4_headline_facts_into_body("杨瀚森待命，黄秋实30+10", paras2)
    assert "黄秋实30+10" in out[0]


def test_llm_path_first_four_headlines_dropped(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "x")
    data = f0101._template_data()
    fallback = nd.template_narrative(RD, data)
    payload = {"summary": fallback["summary"],
               "sec1_headline": "米切尔42分",
               "sec2_headline": "米切尔42分领衔",
               "sec3_headline": "浓眉官宣加盟勇士",
               "sec4_headline": "杨瀚森发展联盟砍11分8板",
               "sec6_headline": fallback["sec6_headline"]}

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {
                "content": json.dumps(payload, ensure_ascii=False)}}]}
    monkeypatch.setattr(nd.requests, "post", lambda *a, **k: R())
    notes = []
    monkeypatch.setattr(nd, "note_source",
                        lambda k, v="": notes.append((k, v)))
    out = nd.llm_narrative(RD, data, fallback)
    for k in KEYS:
        assert out[k] == "", k
    dropped = {k for k, _ in notes}
    assert {"01标题丢弃", "02标题丢弃", "03标题丢弃", "04标题丢弃"} <= dropped


def test_restday_headlines_unchanged():
    nar = {"sec3_headline": "x"}
    nd.strip_gameday_headlines(nar, [])
    assert nar["sec3_headline"] == "x"
