"""2026-12-30 重构·数据层与换模型回归用例（老梦选「先做数据层和换模型」）。"""
import os
import sys
from datetime import date, datetime, timezone, timedelta
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import nba_daily as nd  # noqa: E402

BJ = timezone(timedelta(hours=8))

LINE = {
    "player": "杨瀚森", "team_cn": "撕裂之城混音队", "opp_cn": "苏福尔斯天空力量",
    "team_score": 150, "opp_score": 117, "win": True, "home": True,
    "starter": True,
    "stats": {"MIN": "23", "PTS": "22", "FG": "10-16", "3PT": "2-5",
              "REB": "6", "AST": "1", "STL": "2", "BLK": "3"},
    "halves": (0, 22), "tip_bj": datetime(2026, 12, 30, 7, 0, tzinfo=BJ),
    "date_us": "2026-12-29",
}


# ---------- 1 发展联盟 ----------
def test_gleague_sentence_full_facts():
    s = nd.gleague_sentence(LINE, debut=True)
    for frag in ("发展联盟首秀", "150:117", "大胜苏福尔斯天空力量", "首发23分钟",
                 "16投10中（三分5中2）", "22分", "6篮板", "3盖帽", "2抢断",
                 "下半场独得22分"):
        assert frag in s, (frag, s)


def test_gleague_headline():
    assert nd.gleague_headline(LINE, recalled=True) == "杨瀚森发展联盟砍22分6板3帽后被召回"


def _fake_scoreboard_summary(url, params=None, retries=3):
    if url.endswith("/scoreboard"):
        if params["dates"] != "20261229":
            return {"events": []}
        return {"events": [{"id": "1", "date": "2026-12-29T23:00Z",
                            "competitions": [{"status": {"type": {"completed": True}},
                                              "competitors": [
                                                  {"homeAway": "home", "score": "150",
                                                   "team": {"abbreviation": "RCITY"}},
                                                  {"homeAway": "away", "score": "117",
                                                   "team": {"abbreviation": "SXF"}}]}]}]}
    return {"boxscore": {"players": [{
        "team": {"abbreviation": "RCITY"},
        "statistics": [{"names": ["MIN", "PTS", "FG", "3PT", "REB", "AST", "STL", "BLK"],
                        "athletes": [{"athlete": {"id": nd.YANG_HANSEN_ID,
                                                  "displayName": "Yang Hansen"},
                                      "starter": True,
                                      "stats": ["23", "22", "10-16", "2-5", "6", "1", "2", "3"]}]}]}]},
        "plays": []}


def test_fetch_gleague_lines_parses_yang():
    with mock.patch.object(nd, "fetch_json", side_effect=_fake_scoreboard_summary):
        lines = nd.fetch_gleague_lines(date(2026, 12, 30))
    assert len(lines) == 1
    ln = lines[0]
    assert ln["player"] == "杨瀚森" and ln["win"] and ln["home"] and ln["starter"]
    assert ln["stats"]["PTS"] == "22" and ln["opp_cn"] == "苏福尔斯天空力量"


def test_fetch_gleague_lines_silent_on_failure():
    with mock.patch.object(nd, "fetch_json", side_effect=RuntimeError("down")):
        assert nd.fetch_gleague_lines(date(2026, 12, 30)) == []


def test_yang_wrapper_four_facts_no_raw_title():
    finals = [{"home": {"abbr": nd.BLAZERS_ABBR, "cn": "开拓者", "score": "132"},
               "away": {"abbr": "BKN", "cn": "篮网", "score": "118"}}]
    base = {"text": "本场篮网 118:132 开拓者。杨瀚森未出场（教练决定）。"
                    "下一场北京时间 01月01日 11:00 开球，开拓者主场迎战爵士。",
            "has_news": True}
    title = "一天双赛？开拓者官方，已召回杨瀚森和卡尔森！"
    with mock.patch.object(nd, "_fetch_yang_hansen_nba", return_value=dict(base)), \
            mock.patch.object(nd, "fetch_gleague_lines", return_value=[dict(LINE)]), \
            mock.patch.object(nd, "yang_assignment_context", return_value=(title, "召回")), \
            mock.patch.object(nd, "_gleague_debut_hint", return_value=True):
        y = nd.fetch_yang_hansen(finals, [], date(2026, 12, 30))
    text = y["text"]
    assert "发展联盟首秀" in text and "22分" in text           # 发展联盟数据
    assert "召回" in text and "卡尔森" in text                  # 召回
    assert "132:118击败篮网" in text and "未出场（教练决定）" in text  # 当晚 DNP
    assert "下一场" in text
    assert "？" not in text and "！" not in text and "一天双赛" not in text
    assert nd._sentence_count(text) <= 3
    assert y["gleague_headline"].startswith("杨瀚森发展联盟砍22分")
    assert y["assignment"] == "召回"


# ---------- 2 正文事实 / 标题党 ----------
def test_titlebait_detection():
    assert nd.is_titlebait("一天双赛？开拓者官方，已召回杨瀚森和卡尔森！")
    assert nd.is_titlebait("媒体人：杨瀚森打发展联盟这级别的比赛就是虐菜，没有什么挑战了")
    assert not nd.is_titlebait("开拓者主帅盛赞杨瀚森传球视野")


def test_body_fact_sentence_picks_declarative():
    body = ("太强了！杨瀚森爆发了？北京时间12月30日，杨瀚森在发展联盟比赛中"
            "首发出战23分钟，16投10中砍下22分。随后开拓者将其召回。")
    s = nd.body_fact_sentence(body, ["杨瀚森"])
    assert s.startswith("北京时间12月30日") and "？" not in s and "！" not in s


def test_cn_item_without_body_dropped():
    item = {"player": "杨瀚森", "headline": "媒体人：杨瀚森打发展联盟就是虐菜",
            "description": "", "link": "", "source": "直播吧",
            "summary_cn": "据直播吧报道：媒体人：杨瀚森打发展联盟就是虐菜。"}
    assert nd.cn_item_fact_check(item) is None


def test_cn_item_with_body_rewritten():
    item = {"player": "张博源", "headline": "太猛了！张博源砍下18分",
            "description": "北京时间12月30日，路易斯维尔大学主场获胜，张博源替补出场砍下18分5篮板。",
            "link": "", "source": "直播吧", "summary_cn": ""}
    out = nd.cn_item_fact_check(item)
    assert out and out["summary_cn"].startswith("据直播吧报道，北京时间")
    assert "！" not in out["summary_cn"]


def test_clean_title_kept():
    item = {"player": "崔永熙", "headline": "崔永熙伤愈复出得到12分", "summary_cn": "s"}
    assert nd.cn_item_fact_check(item) is item


def test_strip_titlebait_sentences():
    t = "杨瀚森首发拿下22分。一天双赛？开拓者官方，已召回杨瀚森！他说「太爽了！」。"
    out = nd.strip_titlebait_sentences(t)
    assert "一天双赛" not in out and "22分" in out and "太爽了！" in out


def test_extract_facts_status_numbers():
    f = nd.extract_facts("掘金裁掉德罗赞", "掘金官方宣布裁掉德罗赞，37岁的他六次入选全明星。")
    assert f["status"] == "官宣" and "掘金" in f["subjects"]
    f2 = nd.extract_facts("勇士奇才交易", "据悉勇士与奇才达成交易，尚待官宣。")
    assert f2["status"] == "传闻"


def test_assignment_sentence_no_raw_title():
    s = nd.assignment_sentence("召回", "一天双赛？开拓者官方，已召回杨瀚森和卡尔森！")
    assert s == "开拓者官方已将杨瀚森和卡尔森从发展联盟召回。"
    s2 = nd.assignment_sentence("下放", "杨瀚森被下放发展联盟")
    assert s2.startswith("据中文源报道")


# ---------- 3 虎扑热评 ----------
ALL_NBA_HTML = (
    '<div class="list-item"><div class="t-info"><a href="/645026276.html" target="_blank" '
    'class=" false"><span class="t-title">[流言板]弗拉格全场29投13中，得到39分11篮板10助攻'
    '</span></a><span class="t-lights">50亮</span><span class="t-replies">300回复</span></div>'
    '<a href="/645000001.html" target="_blank" class=" false"><span class="t-title">'
    '2010年总决赛抢七哪场黑哨更多</span></a><span class="t-replies">197回复</span>')


def test_parse_all_nba_list():
    got = nd._parse_hupu_list(ALL_NBA_HTML)
    assert ("645026276", "弗拉格全场29投13中，得到39分11篮板10助攻", 300) in got


def test_rank_threads_relevance_without_vs_keyword():
    raw = nd._parse_hupu_list(ALL_NBA_HTML)
    finals = [{"away": {"cn": "热火", "score": 99}, "home": {"cn": "独行侠", "score": 115}}]
    scorers = [{"name": "弗拉格", "team": "独行侠"}]
    kws = nd._relevance_keywords(finals, scorers)
    th = nd._rank_hupu_threads(raw, finals, scorers, kws)
    tids = [x[1] for x in th]
    assert "645026276" in tids          # 旧过滤要求 [赛后]/vs，会被丢
    assert "645000001" not in tids      # 历史话题帖过滤


def test_hupu_list_both_fail_returns_empty():
    with mock.patch.object(nd.requests, "get", side_effect=RuntimeError("blocked")):
        assert nd.fetch_hupu_quotes([], [], upcoming=[]) == []


# ---------- 4 模型链 ----------
def test_model_chain_default_zhipu_legacy_last():
    env = {"LLM_BASE_URL": "https://open.bigmodel.cn/api/paas/v4", "LLM_MODEL": "glm-4-flash"}
    with mock.patch.dict(os.environ, env, clear=True):
        chain = nd.resolve_llm_models()
    assert chain[0] == "glm-4.7-flash" and chain[1] == "glm-4.5-flash"
    assert "glm-4-flash" in chain and chain.index("glm-4-flash") > 1


def test_model_chain_custom_and_other_provider():
    with mock.patch.dict(os.environ, {"LLM_MODELS": "a,b"}, clear=True):
        assert nd.resolve_llm_models() == ["a", "b"]
    with mock.patch.dict(os.environ, {"LLM_BASE_URL": "https://x.example/v1",
                                      "LLM_MODEL": "m1"}, clear=True):
        assert nd.resolve_llm_models() == ["m1"]


class _R:
    def __init__(self, code=200, content=None, text=""):
        self.status_code, self._content, self.text = code, content, text

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return {"choices": [{"message": {"content": self._content,
                                         "reasoning_content": "思考很长"}}]}


def test_chain_skips_rate_limited_and_empty():
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(json)
        m = json["model"]
        if m == "glm-4.7-flash":
            return _R(429, text='{"error":{"code":"1305","message":"访问量过大"}}')
        if m == "glm-4.5-flash":
            return _R(200, content="")
        return _R(200, content='{"summary": "ok"}')

    with mock.patch.object(nd.requests, "post", side_effect=fake_post):
        parsed, err, model = nd._llm_call_chain(
            "https://open.bigmodel.cn/api/paas/v4", "k", "p",
            models=["glm-4.7-flash", "glm-4.5-flash", "glm-4-flash"])
    assert parsed == {"summary": "ok"} and model == "glm-4-flash"
    assert calls[0]["thinking"] == {"type": "disabled"}
    assert calls[0]["max_tokens"] >= 8192
    assert "thinking" not in calls[2]


def test_chain_all_fail_reports_reasons():
    with mock.patch.object(nd.requests, "post", side_effect=TimeoutError("t")):
        parsed, err, model = nd._llm_call_chain("https://open.bigmodel.cn/api/paas/v4",
                                                "k", "p", models=["glm-4.7-flash", "glm-4-flash"])
    assert parsed is None and "glm-4.7-flash" in err and "glm-4-flash" in err


def test_exclaim_prefix_with_data_kept_without_body():
    item = {"player": "李信仪", "headline": "手感不错！长岛大学球员李信仪替补出战20分钟 三分3中2拿到10分",
            "description": "", "link": "", "source": "直播吧", "summary_cn": ""}
    out = nd.cn_item_fact_check(item)
    assert out and "！" not in out["summary_cn"] and "10分" in out["summary_cn"]


def test_cba_injury_report_not_nba():
    assert nd._SINA_NON_NBA.search("鲁媒：山东发布伤情通报 高诗岩利文斯顿将缺席今晚对阵四川比赛")
    assert not nd._SINA_NON_NBA.search("掘金官方：球队已经裁掉后卫德马尔-德罗赞")
