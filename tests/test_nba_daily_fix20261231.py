"""2026-12-31 期真实问题回归（A–M）：输入字符串取自远端归档
nba/nba-2026-12-31.html 已上版文本与诊断注释，比分/球员数据取自当期
01 赛果与 12-31 18:10 核对（布克36、布里奇斯33、普理查德27、乔治25、
塔图姆24、阿努诺比25、布伦森23、唐斯20分13板，凯尔特人25-8东部第一、
马刺29-6联盟第一）。"""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import nba_daily as nd  # noqa: E402


def _side(cn, abbr, score, winner):
    return {"cn": cn, "abbr": abbr, "score": str(score), "winner": winner}


def _bl(name, team, pts, reb=3, ast=3, blk=0, stl=0):
    return {"name": name, "team": team, "points": pts, "rebounds": reb,
            "assists": ast, "blocks": blk, "steals": stl, "turnovers": 2}


def _game(a, h, rows):
    return {"away": _side(*a), "home": _side(*h), "story": {},
            "detail": "Final", "date_utc": None, "event_id": "",
            "boxscore_lines": [dict(r) for r in rows]}


# 12-31 期六场真实赛果（客:主）
G_NOP = _game(("鹈鹕", "NO", 97, False), ("活塞", "DET", 115, True),
              [_bl("以赛亚·乔", "活塞", 20, 4, 2, 0, 4), _bl("马瑟林", "鹈鹕", 18, 3, 2)])
G_WAS = _game(("奇才", "WSH", 100, False), ("猛龙", "TOR", 113, True),
              [_bl("巴雷特", "猛龙", 35, 6, 4)])
G_CHI = _game(("凯尔特人", "BOS", 115, True), ("公牛", "CHI", 100, False),
              [_bl("塔图姆", "凯尔特人", 24, 7, 10), _bl("普理查德", "凯尔特人", 27, 4, 3),
               _bl("乔治", "凯尔特人", 25, 5, 2)])
G_PHX = _game(("76人", "PHI", 117, False), ("太阳", "PHX", 123, True),
              [_bl("布里奇斯", "太阳", 33, 8, 3), _bl("布克", "太阳", 36, 4, 6),
               _bl("马克西", "76人", 34, 4, 5), _bl("杰伦·布朗", "76人", 36, 6, 3)])
G_UTA = _game(("尼克斯", "NY", 115, True), ("爵士", "UTAH", 111, False),
              [_bl("唐斯", "尼克斯", 20, 13, 2), _bl("阿努诺比", "尼克斯", 25, 5, 1),
               _bl("布伦森", "尼克斯", 23, 3, 6)])
G_GSW = _game(("火箭", "HOU", 105, False), ("勇士", "GS", 106, True),
              [_bl("波杰姆斯基", "勇士", 26, 5, 4), _bl("申京", "火箭", 18, 9, 5)])
FINALS = [G_NOP, G_WAS, G_CHI, G_PHX, G_UTA, G_GSW]
STANDINGS = {
    "BOS": {"conf": "东部", "seed": 1, "wins": 25, "losses": 8, "streak_n": 13},
    "SA": {"conf": "西部", "seed": 1, "wins": 29, "losses": 6, "streak_n": 2},
    "PHX": {"conf": "西部", "seed": 5, "wins": 19, "losses": 14, "streak_n": 1},
}
DATA = {"finals": FINALS, "standings": STANDINGS, "report_date": date(2026, 12, 31)}

# 03 已上版原文（直播吧/虎扑）
CBA_1 = "据直播吧报道：解说：北控运气不好 邹雨宸赛季报销，王少杰早早罚出，沈梓捷5犯离场"
CBA_2 = "解说，北控运气不好 邹雨宸赛季报销 少杰早早罚出 沈梓捷5犯离场"
TRADE = ("奇才将十届NBA全明星安东尼·戴维斯送往勇士，换来德雷蒙德·格林、克里斯塔普斯·"
         "波尔津吉斯、摩西·穆迪以及一个2032年的无保护首轮签")
CURRY = "现存一人一城出战500+球员：库里1088场断层领跑 约基奇居次"
JAMES = ("虎扑12月30日讯 今日NBA常规赛，76人对阵国王。据数据统计，詹姆斯年满41岁后"
         "在常规赛中得到84次抢断，追平文斯·卡特")
LUKA = "NBA常规赛，湖人主场131-113大胜火箭，东契奇首节18分，全场爆砍40分"


def _item(head, event=None, source="直播吧", desc="", subhead=None, score=90):
    return {"headline": head, "description": desc, "summary_cn": head,
            "source": source, "event": event or nd.classify_event(head)[0],
            "subhead": subhead or nd._cn_subhead(head, ""), "score": score,
            "label": "官宣", "kind": "球队", "when": None}


# ---------- A ----------
def test_a_cba_brand_and_players_blocked():
    assert nd.sec3_is_cba(CBA_1)
    assert nd.sec3_is_cba(CBA_2)


def test_a_no_false_positive_on_nba_items():
    for t in (TRADE, CURRY, JAMES, "宁波籍球迷赴美观战勇士主场",
              "浙江卫视转播：湖人对阵勇士", "杨瀚森发展联盟砍22分被召回"):
        assert not nd.sec3_is_cba(t), t


def test_a_positive_nba_gate():
    assert not nd.sec3_nba_hit("北控运气不好 邹雨宸赛季报销")
    assert nd.sec3_nba_hit(TRADE) and nd.sec3_nba_hit(CURRY)


def test_a_final_gate_drops_cba_on_shared_selection():
    kept, dropped = nd.sec3_final_gates([_item(CBA_1), _item(CURRY)], DATA)
    assert [k["headline"] for k in kept] == [CURRY]
    assert dropped and dropped[0][0] == "国内联赛"


# ---------- B ----------
def test_b_prefix_stripped_dedupe():
    a = {"headline": "邹雨宸赛季报销：" + CBA_1, "subhead": "邹雨宸赛季报销"}
    b = {"headline": "联盟赛季报销：" + CBA_2, "subhead": "联盟赛季报销"}
    assert nd.sec3_same_event(a, b)
    assert nd.sec3_norm_text("解说：库里1088场") == nd.sec3_norm_text("库里1088场")
    assert nd.sec3_norm_text("虎扑12月30日讯 詹姆斯追平卡特") == \
        nd.sec3_norm_text("詹姆斯追平卡特")


def test_b_distinct_items_not_merged():
    assert not nd.sec3_same_event({"headline": CURRY}, {"headline": TRADE})


# ---------- C ----------
def test_c_trade_not_classified_as_waiver():
    assert nd.classify_event(TRADE)[0] == "交易"
    assert nd._cn_subhead(TRADE, "浓眉") == "浓眉交易动态"
    it = _item("联盟解约：格林告别勇士", event="解约", desc=TRADE, subhead="联盟解约")
    out = nd.sec3_reclassify_trade(it)
    assert out["event"] == "交易" and "解约" not in out["subhead"]
    assert out["subhead"].endswith("交易动态")


def test_c_rumor_trade_keeps_rumor_class():
    t = "据悉奇才将戴维斯送往勇士，换来格林（待官宣）"
    assert nd.classify_event(t)[0] == "交易升温"
    assert nd.classify_label(t) == "传闻"


# ---------- D ----------
def test_d_stale_recap_blocked():
    assert nd.sec3_stale_recap({"headline": LUKA}, FINALS, date(2026, 12, 31))


def test_d_current_recap_and_non_recap_pass():
    assert not nd.sec3_stale_recap({"headline": "勇士106-105险胜火箭 波杰姆斯基26分"},
                                    FINALS, date(2026, 12, 31))
    assert not nd.sec3_stale_recap({"headline": CURRY}, FINALS)
    assert not nd.sec3_stale_recap({"headline": TRADE}, FINALS)


# ---------- E ----------
def test_e_matchup_lead_removed_when_protagonist_not_in_game():
    text, changed = nd.sec3_fix_matchup_lead(JAMES, FINALS, {"詹姆斯": "湖人"})
    assert changed and "76人对阵国王" not in text and "追平文斯·卡特" in text


def test_e_kept_when_protagonist_team_matches_or_unknown():
    # 本赛季名单里詹姆斯效力76人（12-30 box score），导语与主角一致应保留
    _t, changed = nd.sec3_fix_matchup_lead(JAMES, FINALS, {"詹姆斯": "76人"})
    assert not changed
    _t, changed = nd.sec3_fix_matchup_lead(JAMES, FINALS, {})
    assert not changed


# ---------- F ----------
def test_f_team_fragment_repaired():
    h = "杨瀚森发展联盟砍22分6板3帽后被召回 拓下一战迎战凯尔特人"
    fixed = nd.repair_team_fragments(h)
    assert "开拓者下一战" in fixed and " 拓" not in fixed
    assert nd.repair_team_fragments("开拓者击败篮网") == "开拓者击败篮网"
    assert nd.repair_team_fragments("拓展训练营") == "拓展训练营"
    assert nd.repair_team_fragments("尔特人13连胜") == "凯尔特人13连胜"


def test_f_gleague_headline_word_boundary():
    line = {"player": "杨瀚森", "stats": {"PTS": "22", "REB": "6", "BLK": "3"}}
    h = nd.gleague_headline(line, recalled=True)
    assert h == "杨瀚森发展联盟砍22分6板3帽后被召回"


# ---------- G ----------
def test_g_recall_day_dnp_sentence():
    g = _game(("篮网", "BKN", 118, False), ("开拓者", "POR", 132, True), [])
    summary = {"boxscore": {"players": [{"statistics": [{
        "names": ["MIN", "PTS"], "athletes": [{
            "athlete": {"id": nd.YANG_HANSEN_ID}, "didNotPlay": True,
            "reason": "COACH'S DECISION", "stats": []}]}]}]}}
    st = nd.yang_box_status(summary)
    assert st[0] == "dnp"
    s = nd.recall_day_game_sentence(g, st)
    assert "132:118击败篮网" in s and "未出场" in s


def test_g_recall_day_played_sentence():
    g = _game(("篮网", "BKN", 118, False), ("开拓者", "POR", 132, True), [])
    summary = {"boxscore": {"players": [{"statistics": [{
        "names": ["MIN", "PTS"], "athletes": [{
            "athlete": {"id": nd.YANG_HANSEN_ID}, "stats": ["8", "4"]}]}]}]}}
    s = nd.recall_day_game_sentence(g, nd.yang_box_status(summary))
    assert "出场8分钟" in s and "4分" in s


# ---------- H ----------
def test_h_twin_star_points_must_be_explicit():
    errs = nd.sec1_headline_claim_errors(
        "凯尔特人13连胜领跑联盟 太阳双星36分逆转76人", FINALS, STANDINGS)
    assert any("太阳双星" in e for e in errs)
    assert any("凯尔特人非联盟第一" in e for e in errs)
    ok = nd.sec1_headline_claim_errors(
        "凯尔特人13连胜坐稳东部第一 太阳双星合砍69分击退76人", FINALS, STANDINGS)
    assert ok == []


def test_h_conf_first_checked():
    assert nd.sec1_headline_claim_errors("太阳领跑西部", FINALS, STANDINGS)
    assert not nd.sec1_headline_claim_errors("马刺领跑联盟", FINALS, STANDINGS)


# ---------- I ----------
def test_i_game_note_names_team_top_scorer():
    n_bos = nd.story_game_note(G_CHI, [], STANDINGS)
    assert n_bos.startswith("普理查德27分")
    n_phx = nd.story_game_note(G_PHX, [], STANDINGS)
    assert n_phx.startswith("布克36分")
    n_ny = nd.story_game_note(G_UTA, [], STANDINGS)
    assert n_ny.startswith("阿努诺比25分")
    assert "唐斯20分13篮板" in n_ny  # 两双亮点另写，但不代表全队


# ---------- J ----------
def test_j_trade_gets_head_and_storyline_adjacent():
    trade = nd.sec3_reclassify_trade(_item(
        "勇士交易：" + TRADE, desc=TRADE + "。勇士要为库里再搏一把。", score=91))
    trade["template_text"] = "浓眉交易动态：" + TRADE + "。（来源：直播吧）"
    curry = _item(CURRY, score=108)
    curry["template_text"] = "库里里程碑：" + CURRY + "。（来源：直播吧）"
    other = _item("詹姆斯41岁后抢断追平卡特", source="虎扑", score=101)
    other["template_text"] = "詹姆斯里程碑：詹姆斯年满41岁后得到84次抢断。（来源：虎扑）"
    kept, _ = nd.sec3_final_gates([curry, other, trade], DATA)
    assert kept[0]["event"] == "交易"
    assert kept[1]["headline"] == CURRY
    assert "背景见上条交易" in kept[1]["template_text"]


# ---------- K ----------
def test_k_sec2_per_player_repair():
    txt = "活塞的以赛亚·乔拿下20分6篮板4抢断，鹈鹕的马瑟林18分10篮板。"
    assert nd.sec2_stat_errors(txt, FINALS)
    fixed, fixes = nd.repair_sec2_stats(txt, FINALS)
    assert "20分4篮板4抢断" in fixed and "18分3篮板" in fixed
    assert len(fixes) == 2
    assert nd.sec2_stat_errors(fixed, FINALS) == []


# ---------- L ----------
def test_l_footer_and_card_follow_actual_check_sources():
    g1 = dict(G_CHI, cn_check_sources=["虎扑", "直播吧"])
    assert nd.sec1_check_sources([g1]) == ["虎扑", "直播吧"]
    names = nd._actual_source_names(
        {"finals": [dict(G_CHI, cn_check_sources=["新浪体育", "虎扑"])]},
        {"sec3_items": ["库里里程碑：…（来源：直播吧）"], "sec4_paras": []})
    assert "新浪体育" in names and "直播吧" in names and "NBA官方" not in names


# ---------- M ----------
def test_m_second_quote_has_game_context():
    quotes = [{"lang": "zh", "author": "你的举办键按冒烟了吗",
               "quote": "申京是真喜欢他那个小转身", "source": "虎扑",
               "lights": 445, "replies": 382, "thread": ""}]
    s = nd.second_quote_sentence(quotes, "微笑甜瓜", 0, finals=FINALS, scorers=[])
    assert "火箭 105:106 勇士" in s


def test_m_quote_without_game_skipped():
    quotes = [{"lang": "zh", "author": "路人甲", "quote": "今年的比赛真是越来越好看了",
               "source": "虎扑", "lights": 10, "thread": ""}]
    assert nd.second_quote_sentence(quotes, "微笑甜瓜", 0, finals=FINALS,
                                    scorers=[]) == ""
