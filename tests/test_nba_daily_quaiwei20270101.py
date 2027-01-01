"""2027-01-01 17:51 老梦：「把这套规则写进日报，测试和推送都可以」。

去 AI 味（提炼自 qu-ai-wei）：模型提示词加写法规则；模板 01 不再套「N分大胜/
击退」、02 不再用「另一边/再看/此外」串联和「X的Y拿下N分（比分）」连排、05
来源只写一次；模型稿加确定性 AI 味检查（清洗连接词/空洞总结/感叹号，问句、
标题腔、连排同句式回退模板）。数据取自 2027-01-01 期真实九场（fixtures/20270101）。
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "scripts"))
import nba_daily as nd  # noqa: E402
import test_nba_daily_fix20270101 as f0101  # noqa: E402

RD = f0101.RD
CONNECTORS = ("另一边", "再看", "此外", "与此同时", "值得一提的是", "紧随其后")


def _fake_llm(monkeypatch, payload):
    monkeypatch.setenv("LLM_API_KEY", "x")

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {
                "content": json.dumps(payload, ensure_ascii=False)}}]}
    monkeypatch.setattr(nd.requests, "post", lambda *a, **k: R())
    notes = []
    monkeypatch.setattr(nd, "note_source", lambda k, v="": notes.append((k, v)))
    return notes


# ---------- 01 赛果注记：不套分差话 ----------
def test_sec1_notes_drop_margin_cliches_keep_scorer():
    nar = nd.template_narrative(RD, f0101._template_data())
    notes = nar["game_notes"]
    assert len(notes) == 9
    joined = "".join(notes)
    for w in ("大胜", "击退", "险胜", "狂胜"):
        assert w not in joined, w
    assert "米切尔42分" in joined and "文班亚马31分13篮板" in joined


def test_sec1_note_keeps_streak_and_comeback():
    fin = f0101._finals()
    g = next(x for x in fin if "马刺" in nd.game_line(x))
    key = nd.game_line(g)
    hl = [{"game": key, "player": None, "kind": "连胜", "text": "马刺7连胜"}]
    note = nd.story_game_note(g, hl, {})
    assert note.startswith("文班亚马31分13篮板") and "马刺7连胜" in note
    assert "大胜" not in note
    g2 = json.loads(json.dumps(g))
    g2["story"] = {"max_deficit_winner": 18}
    assert "一度落后18分逆转" in nd.story_game_note(g2, [], {})


# ---------- 02 模板：自然句 ----------
def _tpl_sec2():
    fin = f0101._finals()
    sc = nd.top_scorers(fin, limit=8)
    _h, paras = nd.story_sec2(sc, [], fin)
    return fin, sc, paras


def test_sec2_template_no_connectors_no_ledger_pattern():
    fin, sc, paras = _tpl_sec2()
    text = "".join(paras)
    for w in CONNECTORS:
        assert w not in text, w
    iss = nd.ai_flavor_issues(text)
    assert iss["connectors"] == 0 and iss["same_run"] <= 1 and not iss["titlebait"]
    assert not re.search(r"（[^（）]*\d+:\d+[^（）]*）", text)  # 不再括号挂比分
    assert "的米切尔拿下" not in text


def test_sec2_template_facts_intact():
    fin, sc, paras = _tpl_sec2()
    text = "".join(paras)
    assert nd.sec2_completeness_errors("", paras, sc, fin) == []
    assert nd.sec2_stat_errors(text, fin) == []
    for frag in ("米切尔砍下当天最高的42分", "里夫斯补了33分", "卡斯尔补了28分14助攻",
                 "唐斯还是拿下24分20篮板", "亚历山大40分", "布克拿下37分"):
        assert frag in text, frag
    # 每场比分只交代一次：同队两人合成一句
    assert text.count("鹈鹕") == 1 and text.count("黄蜂") == 1


def test_sec2_same_points_merged():
    fin = f0101._finals()
    sc = nd.top_scorers(fin, limit=8)
    rows = [r for r in sc if r["name"] in ("默里", "沃克")]
    para = nd.natural_sec2_paragraph(rows, {}, fin)
    assert para in ("掘金默里、老鹰沃克都是32分。", "老鹰沃克、掘金默里都是32分。")


def test_sec2_fill_missing_uses_natural_sentences():
    fin = f0101._finals()
    sc = nd.top_scorers(fin, limit=8)
    paras = ["骑士的米切尔拿下42分（快船 123:135 骑士），雷霆的亚历山大拿下40分"
             "（热火 109:114 雷霆）。湖人东契奇36分11助攻（湖人 116:111 鹈鹕）。"]
    merged = nd.sec2_fill_missing(paras, sc, fin)
    text = "".join(merged)
    assert "此外" not in text and "湖人的里夫斯拿下" not in text
    assert nd.sec2_completeness_errors("", merged, sc, fin) == []
    assert text.count("鹈鹕") == 1  # 模型已交代的场次不再重复比分


# ---------- 05：来源只写一次 ----------
def test_sec5_template_format_trimmed():
    data = f0101._template_data()
    data["quotes"] = [
        {"quote": "交易留言多来点，好久没看到这么猛的布克了", "author": "妳再美也是妃",
         "source": "虎扑湿乎乎的话题", "lang": "zh", "lights": 191, "replies": 51,
         "thread": ""},
        {"quote": "米切尔今晚手感太烫了吧", "author": "路人甲",
         "source": "虎扑湿乎乎的话题", "lang": "zh", "lights": 88, "thread": ""}]
    nar = nd.template_narrative(RD, data)
    p = nar["sec5_para"]
    assert "留下这句点评" not in p and "这条评论拿到" not in p and "另一边" not in p
    assert "评论来自妳再美也是妃，191亮51回复（来源：虎扑湿乎乎的话题" in p
    assert "路人甲写道：“米切尔今晚手感太烫了吧”" in p
    assert p.count("真实抓取的公开引述") == 2  # 真实引述标注保留


# ---------- 清洗函数：不动数字和引号原话 ----------
def test_clean_keeps_quotes_and_numbers():
    t = ("湖人的东契奇拿下36分；另一边，骑士的米切尔拿下42分！总的来说，这是精彩的一夜。"
         "球迷说：“另一边，这球太猛了！”")
    out, ch = nd.ai_flavor_clean(t)
    assert "“另一边，这球太猛了！”" in out  # 引语原样
    assert "另一边，骑士" not in out and "总的来说" not in out and "精彩的一夜" not in out
    assert re.findall(r"\d+", out) == re.findall(r"\d+", t)
    assert ch


def test_clean_summary_with_number_keeps_fact():
    out, _ = nd.ai_flavor_clean("总之，太阳19分赢了尼克斯。")
    assert out == "太阳19分赢了尼克斯。"


def test_issues_flags_titlebait_not_in_quotes():
    assert "问句" in nd.ai_flavor_issues("杨瀚森能进轮换吗？")["titlebait"]
    assert "标题腔" in nd.ai_flavor_issues("媒体人：他是新核心")["titlebait"]
    assert nd.ai_flavor_issues("球迷说：“这还能输？”")["titlebait"] == []


# ---------- 模型路径 ----------
def test_llm_sec2_connectors_cleaned_kept_as_model(monkeypatch):
    data = f0101._template_data()
    fallback = nd.template_narrative(RD, data)
    s2 = ("米切尔砍下42分，骑士12分赢快船；另一边，亚历山大40分，雷霆5分赢热火；"
          "此外，湖人东契奇36分11助攻，里夫斯33分，湖人5分赢鹈鹕！"
          "总的来说，这是属于得分手的一夜。")
    notes = _fake_llm(monkeypatch, {"summary": fallback["summary"],
                                    "sec2_paras": [s2]})
    out = nd.llm_narrative(RD, data, fallback)
    t = "".join(out["sec2_paras"])
    assert t.startswith("米切尔砍下42分")  # 模型原文保留
    assert "另一边" not in t and "此外" not in t and "总的来说" not in t
    assert "！" not in t
    for n in ("42分", "40分", "36分11助攻", "33分"):
        assert n in t
    assert any(k == "去AI味检查" and "sec2_paras" in v for k, v in notes)
    assert out["provenance"]["sec2_paras"] == "llm"


def test_llm_sec2_ledger_run_falls_back_to_template(monkeypatch):
    data = f0101._template_data()
    fallback = nd.template_narrative(RD, data)
    s2 = ("骑士的米切尔拿下42分（快船 123:135 骑士）；雷霆的亚历山大拿下40分"
          "（热火 109:114 雷霆）；太阳的布克拿下37分（尼克斯 102:121 太阳）；"
          "湖人的东契奇拿下36分11助攻（湖人 116:111 鹈鹕）；湖人的里夫斯拿下33分；"
          "掘金的默里拿下32分（掘金 123:114 森林狼）；老鹰的沃克拿下32分（雄鹿 111:128 老鹰）；"
          "马刺的文班亚马拿下31分13篮板（马刺 115:93 黄蜂）；马刺的卡斯尔拿下28分14助攻；"
          "尼克斯的唐斯拿下24分20篮板；老鹰的戴森·丹尼尔斯拿下10分7抢断。")
    notes = _fake_llm(monkeypatch, {"summary": fallback["summary"],
                                    "sec2_paras": [s2]})
    out = nd.llm_narrative(RD, data, fallback)
    assert out["sec2_paras"] == fallback["sec2_paras"]
    assert "去AI味检查回退" in out["provenance"]["sec2_paras"]
    assert any(k == "去AI味检查" and "回退模板" in v for k, v in notes)


def test_llm_summary_titlebait_falls_back(monkeypatch):
    data = f0101._template_data()
    fallback = nd.template_narrative(RD, data)
    _fake_llm(monkeypatch, {"summary": "媒体人：米切尔42分是今年最佳表现吗？"})
    out = nd.llm_narrative(RD, data, fallback)
    assert out["summary"] == fallback["summary"]


def test_prompt_carries_writing_rules():
    import inspect
    src = inspect.getsource(nd.llm_narrative)
    assert "AI_FLAVOR_PROMPT_RULES" in src
    assert "遗憾的一方同样抢眼" not in src
    r = nd.AI_FLAVOR_PROMPT_RULES
    for w in ("另一边", "同一句式", "不照搬标题", "不编造", "一字不改", "空洞总结"):
        assert w in r, w
    # 既有规则仍在
    assert "sec3_headline/sec4_headline 一律返回空字符串" in inspect.getsource(nd)


def test_template_narrative_sec2_passes_gate():
    nar = nd.template_narrative(RD, f0101._template_data())
    iss = nd.ai_flavor_issues("".join(nar["sec2_paras"]))
    assert not nd.ai_flavor_severe(iss, "sec2_paras") and iss["connectors"] == 0
