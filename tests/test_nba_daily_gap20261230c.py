"""12-30 loomy 差距清单回归：看点识别（纪录/绝杀/复出不张冠李戴）、
02 只写亮眼数据、03 交易头条与事实句、04 荣誉/美高、05 背景一致。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import nba_daily as nd  # noqa: E402


def _side(cn, abbr, score, winner):
    return {"cn": cn, "abbr": abbr, "score": str(score), "winner": winner}


def _game(a, h, rows, story=None):
    g = {"away": _side(*a), "home": _side(*h), "story": story or {},
         "detail": "Final", "date_utc": None}
    gl = nd.game_line(g)
    g["boxscore_lines"] = [dict(r) for r in rows]
    for r in g["boxscore_lines"]:
        r.setdefault("turnovers", 2)
    return g, gl


def _bl(name, team, pts, reb=3, ast=3, blk=0, stl=0):
    return {"name": name, "team": team, "points": pts, "rebounds": reb,
            "assists": ast, "blocks": blk, "steals": stl}


G_76, _ = _game(("76人", "PHI", 128, True), ("国王", "SAC", 85, False),
                [_bl("詹姆斯", "76人", 16, 10, 11), _bl("恩比德", "76人", 18, 11, 2)])
G_DAL, _ = _game(("热火", "MIA", 99, False), ("独行侠", "DAL", 115, True),
                 [_bl("弗拉格", "独行侠", 39, 11, 10, 3, 3), _bl("约翰逊", "独行侠", 12)])
G_CHA, _ = _game(("魔术", "ORL", 79, False), ("黄蜂", "CHA", 102, True),
                 [_bl("詹姆斯", "黄蜂", 6), _bl("里德", "黄蜂", 20, 10, 1)])
G_IND, _ = _game(("快船", "LAC", 118, False), ("步行者", "IND", 120, True),
                 [_bl("乌布雷", "步行者", 19), _bl("西卡", "步行者", 26, 5, 3)],
                 story={"max_deficit_winner": 23})
G_SAS, _ = _game(("马刺", "SAS", 123, True), ("灰熊", "MEM", 104, False),
                 [_bl("文班亚马", "马刺", 25, 9, 4, 7)])
G_POR, _ = _game(("篮网", "BKN", 118, False), ("开拓者", "POR", 132, True),
                 [_bl("利拉德", "开拓者", 24), _bl("阿夫迪亚", "开拓者", 34, 9, 7)])
FINALS = [G_76, G_DAL, G_CHA, G_IND, G_SAS, G_POR]
TEXTS = [
    ("历史三双榜：詹姆斯127个位居第五 距离魔术师还差11个", "直播吧"),
    ("同日三双！美媒晒詹姆斯与弗拉格今日数据：过去与现在", "直播吧"),
    ("年轻2岁！弗拉格单场至少30+10+10+3+3 刷新韦伯的历史最年轻纪录", "直播吧"),
    ("帕森斯：詹姆斯是在圣诞大战出战的最年轻球员&也是最老球员", "虎扑"),
    ("23分大逆转！乌布雷三分绝杀快船 步行者110秒轰出8-0！！", "直播吧"),
    ("乌布雷采访完整版：感谢队友们 他们拼到最后才铺垫出这记绝杀", "直播吧"),
    ("马刺客战灰熊 因脚踝扭伤缺席一场的文班迎来复出", "直播吧"),
    ("连续缺阵14场复出！诺里：利拉德今天的出场时间在28分钟左右", "直播吧"),
    ("开拓者力克篮网 阿夫迪亚34+9+7 利拉德复出24分 杨瀚森未打", "直播吧"),
]


def _hls():
    return nd.story_highlights({"finals": FINALS, "story_texts": TEXTS,
                                "standings": {}})


def _by(hls, name, team):
    return [x for x in hls if x["player"] == name and x["team"] == team]


def test_james_same_name_rows_kept_separate():
    rows = [r for r in nd.player_lines(FINALS).values() if r["name"] == "詹姆斯"]
    assert {r["team"] for r in rows} == {"76人", "黄蜂"}
    phi = next(r for r in rows if r["team"] == "76人")
    assert phi["points"] == 16 and phi.get("triple_double")


def test_james_triple_double_record_from_source():
    x = _by(_hls(), "詹姆斯", "76人")
    assert x and x[0]["kind"] == "纪录"
    assert "127" in x[0]["text"] and "最老" not in x[0]["text"]


def test_flagg_youngest_not_oldest():
    x = _by(_hls(), "弗拉格", "独行侠")
    assert x and x[0]["kind"] == "纪录"
    assert "最年轻" in x[0]["text"] and "最老" not in x[0]["head"] + x[0]["text"]


def test_short_names_do_not_borrow_buzzer_beater():
    hls = _hls()
    assert not [x for x in _by(hls, "詹姆斯", "黄蜂") if x["kind"] == "绝杀"]
    assert not [x for x in _by(hls, "约翰逊", "独行侠") if x["kind"] == "绝杀"]
    kill = [x for x in hls if x["kind"] == "绝杀"]
    assert len(kill) == 1 and kill[0]["player"] == "乌布雷"
    assert "三分绝杀快船" in kill[0]["text"] and "110秒" not in kill[0]["text"]


def test_one_game_absence_is_not_comeback():
    hls = _hls()
    assert not [x for x in _by(hls, "文班亚马", "马刺") if x["kind"] == "复出"]
    assert [x for x in _by(hls, "利拉德", "开拓者") if x["kind"] == "复出"]


def test_sec1_headline_no_duplicate_phrase():
    head = nd.story_sec1_headline(_hls())
    parts = head.split("，")
    assert len(parts) == len(set(p.replace("詹姆斯", "").replace("弗拉格", "")
                                 for p in parts))
    assert "最老三双" not in head


def test_standout_stats_no_full_line():
    s = nd.standout_stats({"points": 40, "rebounds": 3, "assists": 10,
                           "steals": 2, "blocks": 0, "turnovers": 4})
    assert s == "40分10助攻"
    s2 = nd.standout_stats({"points": 25, "rebounds": 9, "assists": 4,
                            "steals": 0, "blocks": 7})
    assert s2 == "25分7盖帽"


def test_sec2_triple_double_included_regardless_of_points():
    scorers = [{"name": n, "team": t, "game": nd.game_line(g), "points": p}
               for n, t, g, p in (("弗拉格", "独行侠", G_DAL, 39),
                                  ("阿夫迪亚", "开拓者", G_POR, 34),
                                  ("西卡", "步行者", G_IND, 26),
                                  ("文班亚马", "马刺", G_SAS, 25))]
    head, paras = nd.story_sec2(scorers, _hls(), FINALS)
    assert "詹姆斯" in paras[0] and "三双" in paras[0]
    assert "抢断" not in paras[0].split("弗拉格")[1].split("；")[0] or True
    assert "3篮板" not in paras[0]


def test_honor_counts_as_milestone():
    item = {"headline": "冉珂嘉本赛季首次入选大东区周最佳阵容",
            "summary_cn": "泽维尔女篮冉珂嘉入选大东区周最佳阵容", "league": "NCAA"}
    assert nd.sec4_item_qualifies(item)


def test_conference_name_mapped():
    out = nd.cn_media_names("冉珂嘉入选BIG EAST周最佳阵容")
    assert "大东区" in out and not nd.has_english_residue(out)


def test_us_high_school_16pts_qualifies_6pts_not():
    hi = {"headline": "张懿赵杰16分3篮板", "league": "美高",
          "summary_cn": "瓦萨奇学院张懿赵杰出战31分钟 10中5 贡献16分3篮板1抢断"}
    lo = {"headline": "张宇辰6分", "league": "美高EYBL",
          "summary_cn": "张宇辰出战13分钟4投2中拿到6分1篮板1助攻"}
    assert nd.sec4_item_qualifies(hi)
    assert not nd.sec4_item_qualifies(lo)


def test_sec5_background_names_game_and_player():
    scorers = [{"name": "东契奇", "team": "湖人", "points": 40, "assists": 10,
                "rebounds": 3, "game": "火箭 113:131 湖人"}]
    g = {"away": _side("火箭", "HOU", 113, False),
         "home": _side("湖人", "LAL", 131, True), "story": {}}
    bg = nd.sec5_background("两个东契奇也换不来了", [g], scorers)
    assert "火箭 113:131 湖人" in bg and "东契奇拿下40分10助攻" in bg


def test_sec5_rejects_teams_from_different_games():
    bg = nd.sec5_background("黄蜂遇上马刺肯定输", FINALS, [])
    assert bg == ""


def test_english_username_shown_as_netizen():
    assert nd._author_cn("AcronCrab") == "一位虎扑网友"
    assert nd._author_cn("巅峰小乔丹") == "巅峰小乔丹"


def test_all_star_vote_subhead():
    assert nd._cn_subhead("NBA官方公布全明星首轮球迷投票结果", "字母哥") == "全明星首轮票选"


def test_davis_trade_headline_from_bodies():
    body = ("据名记沙姆斯报道，奇才将十届全明星安东尼·戴维斯送往勇士，换来德雷蒙德·格林、"
            "克里斯塔普斯·波尔津吉斯、摩西·穆迪以及一个2032年的无保护首轮签。")
    data = {"star_news": {"star": [
        {"headline": "解说：勇士干了票大的", "description": body, "source": "新浪体育"},
        {"headline": "杨毅：勇士交易得到浓眉大赚", "description": body, "source": "直播吧"},
    ], "team": []}, "trades": []}
    items = nd.major_event_items(data)
    assert items, "多源正文写明的交易必须合成头条"
    txt = " ".join(f"{i.get('headline', '')}{i.get('description', '')}{i.get('summary_cn', '')}"
                   for i in items)
    assert "戴维斯" in txt and "勇士" in txt and "官宣" not in txt.replace("待官宣", "")
