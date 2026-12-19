#!/usr/bin/env python3
"""NBA 每日战报自动化脚本（GitHub Actions 每天北京时间 14:30 运行）。

流程：
1. 采集核实 NBA 数据（ESPN 公开接口，免 key）：赛果比分、球星数据、
   伤病动态、交易消息、杨瀚森表现、次日赛程、东西部排名/连胜。
   抓不到的板块写明情况，绝不编造。
2. 生成中文战报：顶部「一句话总结」+ 六个板块，交易消息区分官宣/传闻。
   内容为叙述段落：默认用数据驱动的模板生成；若配置了可选 Secrets
   LLM_API_KEY / LLM_BASE_URL / LLM_MODEL，则调用 OpenAI 兼容接口生成
   叙述文字（只喂结构化数据、要求不编造），失败自动回退模板并记录日志。
3. Playwright 手机宽度视口渲染整页长图 PNG（密排杂志版式）。
4. 按日期归档到仓库 nba/ 目录：nba-YYYY-MM-DD.html / .png（workflow 负责 commit）。
5. PushPlus 推送（必备）：html 模板，微信里直接显示日报长图
   （图片走 jsdelivr 链接，发送前探活 CDN，html 发送失败回退文本模板
   重发一次，两次都失败才标红）；邮件为可选渠道，配置了 SMTP
   Secrets 才发（正文完整战报 + 链接，附件 HTML+PNG），没配置就
   跳过、不算失败。

日期逻辑：战报日期为北京时间当天。14:30 运行时，赛果取北京时间当天
凌晨至上午已结束的比赛（美东前一晚，即美东日期 = 战报日期 - 1）；
明日预告取北京时间次日凌晨的比赛（美东日期 = 战报日期当晚）。
若目标比赛日尚无完赛（提前手动运行/停赛），回退到最近完赛日并在
战报中明确写明，不冒充当天赛果。

用法：
    python scripts/nba_daily.py                 # 生成 + 发送
    python scripts/nba_daily.py --generate-only # 只生成归档
    python scripts/nba_daily.py --send-only     # 只发送（文件须已生成）
    python scripts/nba_daily.py --date 2026-12-18   # 指定战报日期（补跑）

环境变量（GitHub Secrets 注入）：
    PUSHPLUS_TOKEN（必填）
    SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASS / MAIL_TO（可选，想发邮件时再填）
    LLM_API_KEY / LLM_BASE_URL / LLM_MODEL（可选，不填走模板叙述）
PushPlus 未配置或推送失败、已配置的邮件发送失败：打印明确错误并以
非零状态退出，绝不假成功。邮件未配置则跳过并在日志注明，不算失败。
"""

import argparse
import html as html_lib
import json
import os
import re
import smtplib
import sys
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

import requests

REPO = "fengxinz0536/NBA-Daily"
BRANCH = "main"
BEIJING = timezone(timedelta(hours=8))

API = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
SCOREBOARD_URL = f"{API}/scoreboard"
NEWS_URL = f"{API}/news"
INJURIES_URL = f"{API}/injuries"
SUMMARY_URL = f"{API}/summary"
STANDINGS_URL = "https://site.api.espn.com/apis/v2/sports/basketball/nba/standings"

YANG_HANSEN_ID = "5217746"  # 杨瀚森（波特兰开拓者）ESPN 球员 ID
BLAZERS_ABBR = "POR"

# ESPN 球队缩写 -> 中文名
TEAM_CN = {
    "ATL": "老鹰", "BOS": "凯尔特人", "BKN": "篮网", "CHA": "黄蜂",
    "CHI": "公牛", "CLE": "骑士", "DAL": "独行侠", "DEN": "掘金",
    "DET": "活塞", "GSW": "勇士", "GS": "勇士", "HOU": "火箭", "IND": "步行者",
    "LAC": "快船", "LAL": "湖人", "MEM": "灰熊", "MIA": "热火",
    "MIL": "雄鹿", "MIN": "森林狼", "NO": "鹈鹕", "NOP": "鹈鹕",
    "NY": "尼克斯", "NYK": "尼克斯", "OKC": "雷霆", "ORL": "魔术",
    "PHI": "76人", "PHX": "太阳", "POR": "开拓者", "SAC": "国王",
    "SA": "马刺", "SAS": "马刺", "TOR": "猛龙", "UTAH": "爵士",
    "UTA": "爵士", "WSH": "奇才", "WAS": "奇才",
}
# ESPN 球队全名 -> 中文名（伤病/新闻接口用全名）
TEAM_FULL_CN = {
    "Atlanta Hawks": "老鹰", "Boston Celtics": "凯尔特人",
    "Brooklyn Nets": "篮网", "Charlotte Hornets": "黄蜂",
    "Chicago Bulls": "公牛", "Cleveland Cavaliers": "骑士",
    "Dallas Mavericks": "独行侠", "Denver Nuggets": "掘金",
    "Detroit Pistons": "活塞", "Golden State Warriors": "勇士",
    "Houston Rockets": "火箭", "Indiana Pacers": "步行者",
    "LA Clippers": "快船", "Los Angeles Clippers": "快船",
    "Los Angeles Lakers": "湖人", "Memphis Grizzlies": "灰熊",
    "Miami Heat": "热火", "Milwaukee Bucks": "雄鹿",
    "Minnesota Timberwolves": "森林狼", "New Orleans Pelicans": "鹈鹕",
    "New York Knicks": "尼克斯", "Oklahoma City Thunder": "雷霆",
    "Orlando Magic": "魔术", "Philadelphia 76ers": "76人",
    "Phoenix Suns": "太阳", "Portland Trail Blazers": "开拓者",
    "Sacramento Kings": "国王", "San Antonio Spurs": "马刺",
    "Toronto Raptors": "猛龙", "Utah Jazz": "爵士",
    "Washington Wizards": "奇才",
}
# 新闻文本里出现的球队昵称 -> 中文名（长词优先匹配）
TEAM_NICK_CN = {
    "Trail Blazers": "开拓者", "Timberwolves": "森林狼",
    "Celtics": "凯尔特人", "Mavericks": "独行侠", "Warriors": "勇士",
    "Clippers": "快船", "Lakers": "湖人", "Nuggets": "掘金",
    "Thunder": "雷霆", "Rockets": "火箭", "Spurs": "马刺",
    "Suns": "太阳", "Kings": "国王", "Jazz": "爵士", "Knicks": "尼克斯",
    "Nets": "篮网", "76ers": "76人", "Sixers": "76人", "Raptors": "猛龙",
    "Hornets": "黄蜂", "Heat": "热火", "Hawks": "老鹰", "Wizards": "奇才",
    "Bulls": "公牛", "Cavaliers": "骑士", "Cavs": "骑士", "Pistons": "活塞",
    "Pacers": "步行者", "Bucks": "雄鹿", "Grizzlies": "灰熊",
    "Pelicans": "鹈鹕", "Magic": "魔术",
}

# 球员英文名 -> 中文常用译名（模板叙述用；映射不到保留英文原名）
PLAYER_CN = {
    "LeBron James": "詹姆斯", "Anthony Davis": "戴维斯",
    "Luka Doncic": "东契奇", "Kyrie Irving": "欧文",
    "Klay Thompson": "汤普森", "Cooper Flagg": "弗拉格",
    "Austin Reaves": "里夫斯", "Rui Hachimura": "八村塁",
    "Deandre Ayton": "艾顿", "Stephen Curry": "库里",
    "Jimmy Butler": "巴特勒", "Draymond Green": "格林",
    "Andrew Wiggins": "维金斯", "Brandin Podziemski": "波杰姆斯基",
    "Jonathan Kuminga": "库明加", "Moses Moody": "穆迪",
    "Kevin Durant": "杜兰特", "Devin Booker": "布克",
    "Bradley Beal": "比尔", "Jalen Green": "杰伦·格林",
    "Dillon Brooks": "狄龙·布鲁克斯", "Nikola Jokic": "约基奇",
    "Jamal Murray": "贾马尔·穆雷", "Aaron Gordon": "阿隆·戈登",
    "Michael Porter Jr.": "小迈克尔·波特", "Russell Westbrook": "威斯布鲁克",
    "Christian Braun": "布劳恩", "Cameron Johnson": "卡梅伦·约翰逊",
    "Shai Gilgeous-Alexander": "亚历山大", "Jalen Williams": "杰伦·威廉姆斯",
    "Chet Holmgren": "霍姆格伦", "Isaiah Hartenstein": "哈尔滕施泰因",
    "Anthony Edwards": "爱德华兹", "Julius Randle": "兰德尔",
    "Rudy Gobert": "戈贝尔", "Jaden McDaniels": "麦克丹尼尔斯",
    "Naz Reid": "里德", "Victor Wembanyama": "文班亚马",
    "De'Aaron Fox": "福克斯", "Stephon Castle": "卡斯尔",
    "Devin Vassell": "瓦塞尔", "Jayson Tatum": "塔图姆",
    "Jaylen Brown": "杰伦·布朗", "Derrick White": "怀特",
    "Jrue Holiday": "霍勒迪", "Payton Pritchard": "普理查德",
    "Anfernee Simons": "西蒙斯", "Giannis Antetokounmpo": "字母哥",
    "Damian Lillard": "利拉德", "Kyle Kuzma": "库兹马",
    "Joel Embiid": "恩比德", "Tyrese Maxey": "马克西",
    "Paul George": "乔治", "Jared McCain": "麦凯恩",
    "Jalen Brunson": "布伦森", "Karl-Anthony Towns": "唐斯",
    "Mikal Bridges": "布里奇斯", "OG Anunoby": "阿奴诺比",
    "Josh Hart": "哈特", "Donovan Mitchell": "米切尔",
    "Darius Garland": "加兰", "Evan Mobley": "莫布利",
    "Jarrett Allen": "阿伦", "Tyrese Haliburton": "哈利伯顿",
    "Pascal Siakam": "西亚卡姆", "Aaron Nesmith": "内史密斯",
    "Bennedict Mathurin": "马瑟林", "Bam Adebayo": "阿德巴约",
    "Tyler Herro": "希罗", "Norman Powell": "鲍威尔",
    "Terry Rozier": "罗齐尔", "Trae Young": "特雷·杨",
    "Jalen Johnson": "杰伦·约翰逊", "Kristaps Porzingis": "波尔津吉斯",
    "Nickeil Alexander-Walker": "沃克", "Dyson Daniels": "戴森·丹尼尔斯",
    "Onyeka Okongwu": "奥孔古", "Zaccharie Risacher": "里萨谢",
    "Paolo Banchero": "班凯罗", "Franz Wagner": "弗朗茨·瓦格纳",
    "Desmond Bane": "贝恩", "Jalen Suggs": "萨格斯",
    "Cade Cunningham": "坎宁安", "Jaden Ivey": "艾维",
    "Tobias Harris": "哈里斯", "Scottie Barnes": "巴恩斯",
    "Brandon Ingram": "英格拉姆", "RJ Barrett": "巴雷特",
    "Immanuel Quickley": "奎克利", "LaMelo Ball": "拉梅洛·鲍尔",
    "Brandon Miller": "布兰登·米勒", "Miles Bridges": "迈尔斯·布里奇斯",
    "Zion Williamson": "锡安", "Jordan Poole": "普尔",
    "Trey Murphy III": "特雷·墨菲", "CJ McCollum": "麦科勒姆",
    "Ja Morant": "莫兰特", "Jaren Jackson Jr.": "小贾伦·杰克逊",
    "Santi Aldama": "阿尔达马", "Alperen Sengun": "申京",
    "Amen Thompson": "阿门·汤普森", "Fred VanVleet": "范弗里特",
    "Kawhi Leonard": "莱昂纳德", "James Harden": "哈登",
    "Ivica Zubac": "祖巴茨", "Domantas Sabonis": "萨博尼斯",
    "Zach LaVine": "拉文", "DeMar DeRozan": "德罗赞",
    "Keegan Murray": "基根·穆雷", "Lauri Markkanen": "马尔卡宁",
    "Keyonte George": "基昂特·乔治", "Walker Kessler": "凯斯勒",
    "Deni Avdija": "阿夫迪亚", "Shaedon Sharpe": "夏普",
    "Scoot Henderson": "亨德森", "Yang Hansen": "杨瀚森",
    "Josh Giddey": "吉迪", "Nikola Vucevic": "武切维奇",
    "Coby White": "科比·怀特", "Alex Sarr": "萨尔",
    "Bilal Coulibaly": "库利巴利", "Khris Middleton": "米德尔顿",
    "Cam Thomas": "卡梅伦·托马斯", "Nic Claxton": "克拉克斯顿",
    "Kyle Anderson": "李凯尔", "Gary Payton II": "佩顿二世",
    "Tim Hardaway Jr.": "小蒂姆·哈达威", "Collin Sexton": "塞克斯顿",
    "Dejounte Murray": "德章泰·穆雷", "Zion Williamson": "锡安",
    "Anthony Simons": "西蒙斯", "Malik Monk": "蒙克",
    "D'Angelo Russell": "拉塞尔", "Kyle Lowry": "洛瑞",
    "Chris Paul": "保罗",
    "Jalen Duren": "杜伦", "Jakob Poeltl": "珀尔特尔",
    "Luke Kennard": "肯纳德", "Tre Jones": "特雷·琼斯",
    "Ajay Mitchell": "阿贾伊·米切尔", "Isaiah Jackson": "以赛亚·杰克逊",
    "Jaylin Williams": "杰林·威廉姆斯", "Ausar Thompson": "奥萨尔·汤普森",
    "Isaiah Stewart": "斯图尔特", "Duncan Robinson": "邓肯·罗宾逊",
    "Kelly Oubre Jr.": "乌布雷", "Quentin Grimes": "格莱姆斯",
    "VJ Edgecombe": "埃奇库姆", "Reed Sheppard": "谢泼德",
    "Tari Eason": "伊森", "Jabari Smith Jr.": "小贾巴里·史密斯",
    "Brook Lopez": "布鲁克·洛佩斯", "Clint Capela": "卡佩拉",
    "Steven Adams": "亚当斯", "Daniel Gafford": "加福德",
    "PJ Washington": "华盛顿", "Daniel Theis": "泰斯",
    "Jonas Valanciunas": "瓦兰丘纳斯", "Nikola Vucevic": "武切维奇",
    "Wendell Carter Jr.": "小温德尔·卡特", "Mark Williams": "马克·威廉姆斯",
    "Donovan Clingan": "克林根", "Toumani Camara": "卡马拉",
    "Jerami Grant": "杰拉米·格兰特", "Matisse Thybulle": "塞布尔",
}


def _norm_name(name):
    """去掉重音符号并统一空白，便于匹配 ESPN 姓名写法差异。"""
    import unicodedata
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip()


_PLAYER_CN_NORM = {_norm_name(k): v for k, v in PLAYER_CN.items()}


def player_cn(name):
    """球员英文名 -> 中文常用译名；映射不到保留英文原名，不出错。"""
    if not name:
        return name or ""
    hit = _PLAYER_CN_NORM.get(_norm_name(name))
    if hit:
        return hit
    base = re.sub(r"\s+(Jr\.|Sr\.|II|III|IV)$", "", _norm_name(name))
    return _PLAYER_CN_NORM.get(base, name)

HEADERS = {"User-Agent": "Mozilla/5.0 (NBA-Daily automation)"}


def log(msg):
    print(f"[{datetime.now(BEIJING):%H:%M:%S}] {msg}", flush=True)


def fetch_json(url, params=None, retries=3):
    """带重试的 GET，全部失败抛异常。"""
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, params=params, headers=HEADERS, timeout=30)
            resp.raise_for_status()
            return resp.json()
        except Exception as e:  # noqa: BLE001
            last_err = e
            log(f"抓取失败（第 {attempt}/{retries} 次）{url} params={params}: {e}")
            if attempt < retries:
                time.sleep(5 * attempt)
    raise RuntimeError(f"抓取失败，已重试 {retries} 次: {url} ({last_err})")


def team_cn(abbr, fallback=""):
    return TEAM_CN.get((abbr or "").upper(), fallback or abbr or "未知球队")


# ---------- 数据采集 ----------

def parse_game(event):
    comp = (event.get("competitions") or [{}])[0]
    competitors = comp.get("competitors") or []
    home = next((c for c in competitors if c.get("homeAway") == "home"), {})
    away = next((c for c in competitors if c.get("homeAway") == "away"), {})
    status = (event.get("status") or {}).get("type") or {}

    def side(c):
        team = c.get("team") or {}
        leaders = []
        for ld in c.get("leaders") or []:
            if ld.get("name") == "points":
                for athlete in ld.get("leaders") or []:
                    name = (athlete.get("athlete") or {}).get("displayName", "")
                    val = athlete.get("displayValue", "")
                    if name:
                        try:
                            pts = int(float(val))
                        except (TypeError, ValueError):
                            pts = 0
                        leaders.append({"name": player_cn(name), "points": pts})
        return {
            "abbr": team.get("abbreviation", ""),
            "cn": team_cn(team.get("abbreviation"), team.get("shortDisplayName", "")),
            "score": c.get("score"),
            "record": ((c.get("records") or [{}])[0]).get("summary", ""),
            "winner": bool(c.get("winner")),
            "leaders": leaders[:1],
        }

    return {
        "event_id": event.get("id", ""),
        "home": side(home),
        "away": side(away),
        "completed": bool(status.get("completed")),
        "detail": status.get("shortDetail") or status.get("detail") or "",
        "date_utc": event.get("date", ""),
    }


def fetch_scoreboard(day):
    data = fetch_json(SCOREBOARD_URL, params={"dates": day.strftime("%Y%m%d"), "limit": 50})
    return [parse_game(e) for e in data.get("events") or []]


def fetch_results(report_date):
    """按战报日期（北京时间）确定赛果日与预告日。

    目标赛果日 = 美东 report_date-1（北京时间当天凌晨至上午打完的比赛）。
    该日无完赛时回退最近完赛日并标记 stale；预告取美东 report_date
    当晚（北京时间次日凌晨）未开赛的比赛，没有则往后找最近一天。
    返回 dict：game_day/finals/pending/stale_days/upcoming_day/upcoming。
    """
    target_day = report_date - timedelta(days=1)
    game_day, finals, pending, stale = None, [], 0, 0
    for back in range(0, 5):
        day = target_day - timedelta(days=back)
        games = fetch_scoreboard(day)
        done = [g for g in games if g["completed"]]
        log(f"赛果候选日 美东{day}：共 {len(games)} 场，已完赛 {len(done)} 场")
        if done:
            game_day, finals, stale = day, done, back
            pending = len(games) - len(done)
            break
    if game_day is None:
        raise RuntimeError("最近 5 个比赛日内没有已完赛的 NBA 比赛，无法生成战报（停赛期？）")
    if stale:
        log(f"注意：目标比赛日美东{target_day}尚无完赛，回退到美东{game_day}（差 {stale} 天）")

    upcoming, upcoming_day = [], None
    for fwd in range(0, 4):
        day = report_date + timedelta(days=fwd)
        games = [g for g in fetch_scoreboard(day) if not g["completed"]]
        log(f"预告候选日 美东{day}：未开赛 {len(games)} 场")
        if games:
            upcoming = sorted(games, key=lambda g: g["date_utc"])
            upcoming_day = day
            break
    return {
        "game_day": game_day, "finals": finals, "pending": pending,
        "stale_days": stale, "upcoming_day": upcoming_day, "upcoming": upcoming,
    }


def fetch_standings():
    """东西部排名/战绩/连胜。失败返回 {}（叙述自动少提排名，不编造）。"""
    try:
        data = fetch_json(STANDINGS_URL)
    except Exception as e:  # noqa: BLE001
        log(f"排名数据抓取失败，本期叙述不提排名: {e}")
        return {}
    out = {}
    for conf in data.get("children") or []:
        conf_cn = "东部" if "East" in conf.get("name", "") else "西部"
        for entry in (conf.get("standings") or {}).get("entries") or []:
            abbr = (entry.get("team") or {}).get("abbreviation", "")
            stats = {s.get("name"): s.get("displayValue")
                     for s in entry.get("stats") or []}
            streak_raw = stats.get("streak") or ""
            m = re.match(r"([WL])(\d+)", streak_raw)
            streak_cn = ""
            if m and int(m.group(2)) >= 2:
                streak_cn = (f"{m.group(2)}连胜" if m.group(1) == "W"
                             else f"{m.group(2)}连败")
            try:
                seed = int(stats.get("playoffSeed") or 0) or None
            except ValueError:
                seed = None
            out[abbr] = {
                "conf": conf_cn, "seed": seed,
                "wins": stats.get("wins"), "losses": stats.get("losses"),
                "record": stats.get("overall") or "",
                "streak": streak_cn, "last10": stats.get("Last Ten Games") or "",
            }
    log(f"排名数据：{len(out)} 支球队")
    return out


def game_line(g):
    a, h = g["away"], g["home"]
    return f"{a['cn']} {a['score']}:{h['score']} {h['cn']}"


def beijing_tipoff(g):
    if g["date_utc"]:
        try:
            dt = datetime.strptime(g["date_utc"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
            return f"北京时间 {dt.astimezone(BEIJING):%m月%d日 %H:%M} 开球"
        except ValueError:
            pass
    return g["detail"]


def fetch_yang_hansen(finals, upcoming, report_date=None):
    """杨瀚森表现。返回文字说明（拿不到数据时如实写明，不编造）。"""
    game = next(
        (g for g in finals if BLAZERS_ABBR in (g["home"]["abbr"], g["away"]["abbr"])),
        None,
    )
    if game is None:
        pool = list(upcoming)
        if report_date is not None:
            # 开拓者下一场可能在北京时间今天上午（美东昨晚），不在明日预告里，补查
            for day in (report_date - timedelta(days=1), report_date,
                        report_date + timedelta(days=1)):
                try:
                    pool += [g for g in fetch_scoreboard(day) if not g["completed"]]
                except Exception as e:  # noqa: BLE001
                    log(f"杨瀚森下一场补查失败（美东{day}）: {e}")
        pool.sort(key=lambda g: g["date_utc"])
        nxt = next(
            (g for g in pool if BLAZERS_ABBR in (g["home"]["abbr"], g["away"]["abbr"])),
            None,
        )
        text = "本比赛日开拓者没有比赛，杨瀚森无出场数据。"
        if nxt:
            text += f"开拓者下一场：{nxt['away']['cn']} @ {nxt['home']['cn']}（{beijing_tipoff(nxt)}）。"
        return text
    score_line = game_line(game)
    try:
        data = fetch_json(SUMMARY_URL, params={"event": game["event_id"]})
    except Exception as e:  # noqa: BLE001
        log(f"杨瀚森数据抓取失败: {e}")
        return f"开拓者本场 {score_line}。杨瀚森个人数据接口未更新，暂无数据。"
    for team in (data.get("boxscore") or {}).get("players") or []:
        for stat_block in team.get("statistics") or []:
            names = stat_block.get("names") or []
            for athlete in stat_block.get("athletes") or []:
                if str((athlete.get("athlete") or {}).get("id")) == YANG_HANSEN_ID:
                    if athlete.get("didNotPlay"):
                        reason = injury_cn(athlete.get("reason") or "")
                        inj = fetch_yang_injury()
                        if inj and (not reason or reason in ("教练决定", "Coach's Decision")):
                            reason = inj["reason"]
                        suffix = f"（{reason}）" if reason else "（教练决定）"
                        text = f"开拓者本场 {score_line}。杨瀚森未出场{suffix}。"
                        if inj and inj["return_date"]:
                            text += f"伤病名单预计 {inj['return_date']} 复出。"
                        return text
                    stats = dict(zip(names, athlete.get("stats") or []))
                    return (
                        f"开拓者本场 {score_line}。杨瀚森出场 {stats.get('MIN', '?')} 分钟，"
                        f"得到 {stats.get('PTS', '?')} 分、{stats.get('REB', '?')} 篮板、"
                        f"{stats.get('AST', '?')} 助攻、{stats.get('BLK', '?')} 盖帽，"
                        f"投篮 {stats.get('FG', '?')}，正负值 {stats.get('+/-', '?')}。"
                    )
    inj = fetch_yang_injury()
    if inj:
        text = (f"开拓者本场 {score_line}。杨瀚森未进入本场出场名单，"
                f"伤病名单状态为{inj['status']}（{inj['reason']}），无个人数据。")
        if inj["return_date"]:
            text += f"预计 {inj['return_date']} 复出。"
        return text
    return f"开拓者本场 {score_line}。杨瀚森未进入本场出场名单，无个人数据。"


# ---------- 伤病 / 交易（中文化） ----------

INJURY_STATUS_CN = {
    "Out": "缺阵", "Day-To-Day": "每日观察", "Questionable": "出战成疑",
    "Doubtful": "大概率缺阵", "Probable": "大概率出战",
}
INJURY_WORD_CN = [
    ("Not Injury Related", "非伤病原因"), ("Load Management", "负荷管理"),
    ("Personal Reasons", "个人原因"), ("Achilles", "跟腱"),
    ("Hamstring", "腿筋"), ("Shoulder", "肩部"), ("Concussion", "脑震荡"),
    ("Inflammation", "炎症"), ("Soreness", "酸痛"), ("Fracture", "骨折"),
    ("Sprain", "扭伤"), ("Strain", "拉伤"), ("Bruise", "挫伤"),
    ("Surgery", "手术"), ("Illness", "生病"), ("Ankle", "脚踝"),
    ("Knee", "膝盖"), ("Back", "背部"), ("Calf", "小腿"), ("Foot", "足部"),
    ("Hip", "髋部"), ("Wrist", "手腕"), ("Finger", "手指"),
    ("Groin", "腹股沟"), ("Elbow", "肘部"), ("Neck", "颈部"),
    ("Toe", "脚趾"), ("Heel", "脚跟"), ("Thigh", "大腿"), ("Rib", "肋骨"),
    ("Chest", "胸部"), ("Abdomen", "腹部"), ("Eye", "眼部"),
    ("Rest", "轮休"), ("Personal", "个人原因"), ("Management", "负荷管理"),
    ("Left", "左"), ("Right", "右"),
]


def injury_cn(text):
    """伤病部位/类型英文 -> 中文（词表替换，残余英文原样保留在括号外由调用方处理）。"""
    out = (text or "").strip()
    for en, cn in INJURY_WORD_CN:
        out = re.sub(rf"\b{re.escape(en)}\b", cn, out, flags=re.IGNORECASE)
    out = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", out)
    return out.strip(" ,，、")


def fetch_injuries(hours=72, limit=12):
    """近 hours 小时内更新的伤病动态（已中文化）。失败返回 None。"""
    try:
        data = fetch_json(INJURIES_URL)
    except Exception as e:  # noqa: BLE001
        log(f"伤病数据抓取失败，本期省略: {e}")
        return None
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    items = []
    for team in data.get("injuries") or []:
        team_name = TEAM_FULL_CN.get(team.get("displayName", ""), team.get("displayName", ""))
        for inj in team.get("injuries") or []:
            try:
                when = datetime.strptime(inj.get("date", ""), "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if when < cutoff:
                continue
            details = inj.get("details") or {}
            side_cn = {"Left": "左", "Right": "右"}.get(details.get("side", ""), "")
            type_cn = injury_cn(details.get("type", ""))
            detail_cn = injury_cn(details.get("detail", ""))
            reason = side_cn + "".join(x for x in [type_cn, detail_cn] if x)
            items.append({
                "when": when,
                "team": team_name,
                "player": player_cn((inj.get("athlete") or {}).get("displayName", "")),
                "status": INJURY_STATUS_CN.get(inj.get("status", ""), inj.get("status", "")),
                "reason": reason,
                "return_date": details.get("returnDate", ""),
            })
    items.sort(key=lambda x: x["when"], reverse=True)
    return items[:limit]


def fetch_yang_injury():
    """单独查杨瀚森在伤病名单里的状态（不受近三日/条数上限影响）。无则 None。"""
    try:
        data = fetch_json(INJURIES_URL)
    except Exception as e:  # noqa: BLE001
        log(f"杨瀚森伤病状态抓取失败: {e}")
        return None
    for team in data.get("injuries") or []:
        for inj in team.get("injuries") or []:
            if (inj.get("athlete") or {}).get("displayName") == "Yang Hansen":
                details = inj.get("details") or {}
                side_cn = {"Left": "左", "Right": "右"}.get(details.get("side", ""), "")
                reason = side_cn + "".join(
                    x for x in [injury_cn(details.get("type", "")),
                                injury_cn(details.get("detail", ""))] if x)
                return {
                    "status": INJURY_STATUS_CN.get(inj.get("status", ""),
                                                   inj.get("status", "")),
                    "reason": reason or "伤病",
                    "return_date": details.get("returnDate", ""),
                }
    return None


TRADE_KEYWORDS = re.compile(
    r"\b(trade|traded|acquire|acquired|sign|signed|signing|re-sign|waive|waived|"
    r"deal|agree|agrees|contract|extension|buyout|release|released|claim|claimed)\b",
    re.IGNORECASE,
)
OFFICIAL_MARKERS = re.compile(
    r"\b(announce|announces|announced|officially|official)\b", re.IGNORECASE
)
RUMOR_MARKERS = re.compile(
    r"(sources?:|reportedly|buzz|intel|rumor|could|expected to|interest|target)",
    re.IGNORECASE,
)


def teams_mentioned(text):
    found = []
    for nick, cn in sorted(TEAM_NICK_CN.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(nick)}\b", text) and cn not in found:
            found.append(cn)
    return found


def trade_summary_cn(headline, description, label):
    """模板模式下把英文交易新闻转述成中文摘要句（不贴英文标题）。"""
    text = f"{headline} {description}"
    teams = teams_mentioned(text)
    teams_str = "、".join(teams[:3])
    # 形如 "Aaron Gordon's trade from Nuggets to Clippers"
    m = re.search(r"([A-Z][a-zA-Z.'-]+(?: [A-Z][a-zA-Z.'-]+){0,2})'s trade from "
                  r"([A-Z][a-zA-Z ]+?) to ([A-Z][a-zA-Z ]+?)(?:\b|$)", headline)
    if m:
        frm = teams_mentioned(m.group(2))
        to = teams_mentioned(m.group(3))
        if frm and to:
            return (f"ESPN 披露了 {player_cn(m.group(1).strip())} 从{frm[0]}交易至{to[0]}的细节，"
                    f"目前按「{label}」处理，等待球队官方确认。")
    if re.search(r"trade grades|trade tracker", headline, re.IGNORECASE):
        names = re.findall(r":\s*([A-Z][a-zA-Z.'-]+(?: [A-Z][a-zA-Z.'-]+){1,3})", headline)
        names = [n for n in names if not re.search(
            r"\b(Every|deal|deals|season|more)\b", n)]
        extra = f"，涉及 {player_cn(names[0].strip())} 等人" if names else ""
        return (f"ESPN 发布本赛季交易评级与汇总{extra}"
                + (f"，相关球队包括{teams_str}" if teams_str else "")
                + "；此类汇总为媒体盘点，具体以球队官宣为准。")
    if re.search(r"re-sign|extension", text, re.IGNORECASE):
        who = re.search(r"(?:Celtics|Lakers|Warriors|Knicks|Heat|Bulls|Spurs|"
                        r"Nuggets|Thunder|Rockets|Clippers|Mavericks|Suns|Kings|"
                        r"Jazz|Nets|Raptors|Hornets|Hawks|Wizards|Cavaliers|"
                        r"Pistons|Pacers|Bucks|Grizzlies|Pelicans|Magic|"
                        r"Timberwolves|Trail Blazers|76ers) re-sign ([A-Z][a-zA-Z .'-]+)",
                        headline)
        team_part = f"{teams[0]}" if teams else "相关球队"
        person = f" {player_cn(who.group(1).strip())}" if who else "队内人员"
        return (f"据 ESPN 报道，{team_part}与{person}完成续约/延长合同，"
                f"目前标注为「{label}」。")
    if re.search(r"\bwaiv", text, re.IGNORECASE):
        return (f"据 ESPN 报道，{teams_str or '相关球队'}有裁员/买断动态，"
                f"目前标注为「{label}」，等待官方确认。")
    if re.search(r"\bsign", text, re.IGNORECASE):
        return (f"据 ESPN 报道，{teams_str or '相关球队'}有签约动态，"
                f"目前标注为「{label}」，等待官方确认。")
    return (f"据 ESPN 报道，{teams_str or '联盟'}出现交易相关动态，"
            f"目前标注为「{label}」，等待官方确认。")


def fetch_trades(hours=48, limit=5):
    """交易/签约消息，区分官宣与传闻，附中文转述。失败返回 None。宁缺毋滥。"""
    try:
        data = fetch_json(NEWS_URL, params={"limit": 50})
    except Exception as e:  # noqa: BLE001
        log(f"新闻抓取失败，本期省略交易板块: {e}")
        return None
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    items = []
    for article in data.get("articles") or []:
        headline = article.get("headline", "")
        description = article.get("description", "")
        categories = " ".join(
            c.get("description", "") for c in article.get("categories") or []
        ).lower()
        if "fantasy" in categories or not TRADE_KEYWORDS.search(headline):
            continue
        try:
            when = datetime.strptime(article.get("published", ""), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if when < cutoff:
            continue
        label = ("官宣" if OFFICIAL_MARKERS.search(f"{headline} {description}")
                 and not RUMOR_MARKERS.search(headline) else "传闻")
        roundup = bool(re.search(r"trade grades|trade tracker", headline, re.IGNORECASE))
        items.append({
            "when": when, "label": label, "headline": headline,
            "description": description, "roundup": roundup,
            "summary_cn": trade_summary_cn(headline, description, label),
        })
    # 具体消息优先，汇总盘点靠后；同类按时间倒序
    items.sort(key=lambda x: (x["roundup"], -x["when"].timestamp()))
    return items[:limit]


# ---------- 叙述生成（模板 / 可选 LLM） ----------

def top_scorers(finals, limit=8):
    rows = []
    for g in finals:
        for side in (g["away"], g["home"]):
            for leader in side["leaders"]:
                rows.append({
                    "name": leader["name"], "points": leader["points"],
                    "team": side["cn"], "game": game_line(g),
                })
    rows.sort(key=lambda x: x["points"], reverse=True)
    return rows[:limit]


def margin(g):
    try:
        return abs(int(g["away"]["score"]) - int(g["home"]["score"]))
    except (TypeError, ValueError):
        return None


def standing_phrase(standings, abbr):
    """如「西部第3、18胜9负、3连胜」；无数据返回空串。"""
    st = standings.get(abbr) or {}
    bits = []
    if st.get("seed"):
        bits.append(f"{st['conf']}第{st['seed']}")
    if st.get("record"):
        bits.append(f"{st['record'].replace('-', '胜')}负")
    if st.get("streak"):
        bits.append(st["streak"])
    return "、".join(bits)


def game_note(g, standings):
    """单场叙述点评：分差定性 + 双方得分王 + 胜负方排名/连胜。"""
    a, h = g["away"], g["home"]
    diff = margin(g)
    winner = a if a["winner"] else h if h["winner"] else None
    loser = h if winner is a else a if winner is h else None
    sentences = []
    if winner and diff is not None:
        if diff <= 3:
            head = f"打到最后一刻，{winner['cn']}以{diff}分险胜{loser['cn']}"
        elif diff <= 6:
            head = f"{winner['cn']}末节顶住反扑，{diff}分拿下{loser['cn']}"
        elif diff >= 25:
            head = f"一边倒的比赛，{winner['cn']}狂胜{loser['cn']}{diff}分"
        elif diff >= 15:
            head = f"{winner['cn']}早早拉开分差，{diff}分轻取{loser['cn']}"
        else:
            head = f"{winner['cn']}{diff}分击败{loser['cn']}"
        w_phrase = standing_phrase(standings, winner["abbr"])
        if w_phrase:
            head += f"，球队目前{w_phrase}"
        sentences.append(head + "。")
    leader_bits = []
    for s in (a, h):
        if s["leaders"]:
            leader_bits.append(f"{s['cn']}的{s['leaders'][0]['name']}砍下{s['leaders'][0]['points']}分")
    if leader_bits:
        sentences.append("；".join(leader_bits) + "。")
    if loser:
        l_streak = (standings.get(loser["abbr"]) or {}).get("streak", "")
        if l_streak.endswith("连败"):
            sentences.append(f"{loser['cn']}吞下{l_streak}。")
    return "".join(sentences)


def template_narrative(report_date, data):
    """数据驱动的中文叙述（无 LLM 时的默认内容）。"""
    finals, scorers, standings = data["finals"], data["scorers"], data["standings"]
    yang = data["yang"]
    n = len(finals)
    close = [g for g in finals if (margin(g) or 99) <= 5]
    blowouts = [g for g in finals if (margin(g) or 0) >= 20]
    top = scorers[0] if scorers else None

    stale_note = ""
    if data["stale_days"]:
        stale_note = (f"（北京时间今天的比赛尚未打完，以下为最近一个比赛日"
                      f"美东{data['game_day'].month}月{data['game_day'].day}日的赛果）")
    elif data["pending"]:
        stale_note = f"（另有 {data['pending']} 场尚未结束，未计入本期）"

    summary_bits = [f"一夜{n}场"]
    if top:
        summary_bits.append(f"{top['name']} {top['points']}分领跑全场")
    if close:
        summary_bits.append(f"{len(close)}场打到最后5分以内")
    if "无出场数据" in yang or "没有比赛" in yang:
        summary_bits.append("杨瀚森本日无比赛")
    elif "未出场" in yang or "未进入" in yang:
        summary_bits.append("杨瀚森本场未出场")
    else:
        summary_bits.append("杨瀚森本场有出场")
    summary = "，".join(summary_bits) + "。" + stale_note

    # 01 今日赛果
    sec1_head = f"一夜{n}场"
    if top:
        sec1_head += f"：{top['name']} {top['points']}分最高"
    if close:
        g = min(close, key=lambda x: margin(x) or 99)
        sec1_head += f"，{g['away']['cn']}与{g['home']['cn']}只差{margin(g)}分"
    intro_bits = [f"这个比赛日全联盟共打了{n}场"]
    if close:
        intro_bits.append(f"其中{len(close)}场分差在5分以内，悬念留到了最后")
    if blowouts:
        intro_bits.append(f"{len(blowouts)}场打出20分以上的大胜")
    if top:
        intro_bits.append(f"个人表现方面，{top['team']}的{top['name']}以{top['points']}分"
                          f"成为当晚得分王")
    leaders = []
    for conf in ("东部", "西部"):
        first = next((abbr for abbr, st in standings.items()
                      if st.get("conf") == conf and st.get("seed") == 1), None)
        if first:
            leaders.append(f"{conf}榜首是{team_cn(first)}（{standing_phrase(standings, first)}）")
    if leaders:
        intro_bits.append("排名方面，" + "，".join(leaders))
    sec1_intro = "；".join(intro_bits) + "。" + stale_note

    # 02 球星表现
    if scorers:
        forty = [s for s in scorers if s["points"] >= 40]
        sec2_head = (f"{top['name']} {top['points']}分一夜封神" if top["points"] >= 40
                     else f"{top['name']} {top['points']}分领跑得分榜")
        paras = []
        if len(scorers) >= 3:
            paras.append(
                f"当晚的得分表演由{top['team']}的{top['name']}领衔，他一人砍下"
                f"{top['points']}分；紧随其后的是{scorers[1]['team']}的"
                f"{scorers[1]['name']}（{scorers[1]['points']}分）和"
                f"{scorers[2]['team']}的{scorers[2]['name']}（{scorers[2]['points']}分）。"
                + (f"全晚共有{len(forty)}人得分达到40分。" if forty
                   else "当晚没有40分以上的个人表演，得分分布相对均衡。"))
        if len(scorers) > 3:
            rest = "、".join(f"{s['name']}（{s['team']}）{s['points']}分"
                             for s in scorers[3:])
            paras.append(f"得分榜后续依次是：{rest}，均为各队本场得分最高的球员。")
    else:
        sec2_head = "球星数据未更新"
        paras = ["本比赛日球星数据接口未更新，暂时无法排出得分榜。"]

    # 03 联盟要闻
    trades, injuries = data["trades"], data["injuries"]
    sec3_items = []
    if trades:
        for t in trades:
            sec3_items.append(f"[{t['label']}] {t['summary_cn']}")
    if injuries:
        for inj in injuries[:8]:
            ret = f"，预计{inj['return_date']}复出" if inj["return_date"] else ""
            reason = f"（{inj['reason']}）" if inj["reason"] else ""
            sec3_items.append(f"[伤病] {inj['team']} {inj['player']} {inj['status']}{reason}{ret}。")
        if len(injuries) > 8:
            sec3_items.append(f"[伤病] 近三日另有{len(injuries) - 8}名球员更新伤病状态，"
                              "名单较长，本期只列最新动态。")
    if not sec3_items:
        if trades is None and injuries is None:
            sec3_items = ["新闻与伤病接口暂时不可用，本期省略这一板块。"]
        else:
            sec3_items = ["近两日无重要交易消息，近三日无新的伤病动态，联盟暂时风平浪静。"]
    trade_n = len(trades) if trades else 0
    sec3_head = (f"交易市场有{trade_n}条新动态，官宣传闻分开看" if trade_n
                 else "伤病名单更新，交易市场暂时安静")

    # 04 中国球员追踪
    if "无出场数据" in yang or "没有比赛" in yang:
        sec4_head = "杨瀚森今日无比赛"
    elif "未出场" in yang or "未进入" in yang:
        sec4_head = "杨瀚森本场未出场"
    else:
        sec4_head = "杨瀚森本场出场数据"
    sec4_paras = [yang]
    por = standing_phrase(standings, BLAZERS_ABBR)
    if por:
        if "伤病名单" in yang or "扭伤" in yang or "缺阵" in yang:
            sec4_paras.append(f"开拓者目前{por}。杨瀚森先把伤养好，复出时间以球队"
                              "伤病报告为准，本板块只记录已确认的信息，不做猜测。")
        else:
            sec4_paras.append(f"开拓者目前{por}。杨瀚森的出场时间仍取决于球队轮换安排，"
                              "本板块只记录已确认的比赛数据，不做猜测。")

    # 05 球迷热评·一句话（编辑点评，非球迷原话）
    if top and top["points"] >= 40:
        quote = f"“{top['name']}这一夜砍下{top['points']}分，{top['team']}的比赛基本被他一个人接管了。”"
    elif close:
        g = min(close, key=lambda x: margin(x) or 99)
        quote = f"“{game_line(g)}，就差{margin(g)}分，这场球看到最后手心都是汗。”"
    elif top:
        quote = f"“今晚的头条属于{top['name']}，{top['points']}分，全场最高。”"
    else:
        quote = "“比赛打完，故事留到明天继续讲。”"
    sec5_para = "—— 编辑点评，基于当日赛果；暂无真实球迷评论来源，不冒充球迷原话。"

    # 06 明日预告
    upcoming = data["upcoming"]
    if upcoming:
        def strength(g):
            total = 0
            for s in (g["away"], g["home"]):
                st = standings.get(s["abbr"]) or {}
                try:
                    total += int(st.get("wins") or 0)
                except ValueError:
                    pass
            return total
        focus = max(upcoming, key=strength)
        sec6_head = (f"明天{len(upcoming)}场，{focus['away']['cn']}客场挑战"
                     f"{focus['home']['cn']}是头牌")
        focus_bits = []
        for s in (focus["away"], focus["home"]):
            phrase = standing_phrase(standings, s["abbr"])
            if phrase:
                focus_bits.append(f"{s['cn']}目前{phrase}")
        sec6_para = ("焦点战方面，" + "；".join(focus_bits) + "。"
                     if focus_bits else "具体对阵与北京时间开球时间见下。")
        yang_next = next((g for g in upcoming
                          if BLAZERS_ABBR in (g["home"]["abbr"], g["away"]["abbr"])), None)
        if yang_next:
            sec6_para += (f"杨瀚森所在的开拓者也在明日赛程中："
                          f"{yang_next['away']['cn']} @ {yang_next['home']['cn']}，"
                          f"{beijing_tipoff(yang_next)}。")
    else:
        sec6_head = "未来三天暂无赛程"
        sec6_para = "联盟停赛期，明日无比赛安排。"

    return {
        "summary": summary,
        "sec1_headline": sec1_head, "sec1_intro": sec1_intro,
        "game_notes": [game_note(g, standings) for g in finals],
        "sec2_headline": sec2_head, "sec2_paras": paras,
        "sec3_headline": sec3_head, "sec3_items": sec3_items,
        "sec4_headline": sec4_head, "sec4_paras": sec4_paras,
        "sec5_quote": quote, "sec5_para": sec5_para,
        "sec6_headline": sec6_head, "sec6_para": sec6_para,
        "source": "template",
    }


def llm_narrative(report_date, data, fallback):
    """可选 LLM 叙述：配置了 LLM_API_KEY 才调用，失败回退模板。

    只把结构化数据喂给模型，要求只用给定数据、不编造、区分官宣/传闻，
    返回 JSON；逐字段校验，缺失字段用模板兜底。
    """
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    if not api_key:
        log("未配置 LLM_API_KEY，使用模板叙述。")
        return fallback
    base_url = (os.environ.get("LLM_BASE_URL", "").strip()
                or "https://api.openai.com/v1").rstrip("/")
    model = os.environ.get("LLM_MODEL", "").strip() or "gpt-4o-mini"
    payload_data = {
        "report_date_beijing": str(report_date),
        "game_day_eastern": str(data["game_day"]),
        "stale_days": data["stale_days"], "pending_games": data["pending"],
        "finals": [{
            "away": g["away"]["cn"], "away_score": g["away"]["score"],
            "home": g["home"]["cn"], "home_score": g["home"]["score"],
            "away_top_scorer": g["away"]["leaders"], "home_top_scorer": g["home"]["leaders"],
            "away_standing": standing_phrase(data["standings"], g["away"]["abbr"]),
            "home_standing": standing_phrase(data["standings"], g["home"]["abbr"]),
        } for g in data["finals"]],
        "top_scorers": data["scorers"],
        "trades": [{"label": t["label"], "headline_en": t["headline"],
                    "description_en": t["description"]}
                   for t in (data["trades"] or [])],
        "injuries": [{k: inj[k] for k in ("team", "player", "status", "reason", "return_date")}
                     for inj in (data["injuries"] or [])],
        "yang_hansen": data["yang"],
        "upcoming": [{"away": g["away"]["cn"], "home": g["home"]["cn"],
                      "tipoff": beijing_tipoff(g)} for g in data["upcoming"]],
    }
    prompt = (
        "你是 NBA 中文战报编辑。只能使用下面 JSON 里的数据写叙述，禁止编造"
        "比分、数据、伤病、交易细节；交易消息必须保留给定的官宣/传闻标注，"
        "英文新闻要翻译转述成中文，不要贴英文标题。球员、球队一律用中文"
        "常用译名（如 Tyrese Maxey 写马克西、Joel Embiid 写恩比德、"
        "Jamal Murray 写贾马尔·穆雷、Giannis Antetokounmpo 写字母哥），"
        "不确定的用音译，不要保留英文原名；一句话总结、板块标题、正文"
        "全部用中文，JSON 里不要出现英文人名。文风像体育报纸：密排、叙述段落、每板块先一句话"
        "小标题再正文。只返回 JSON，不要解释，字段如下："
        "summary（一句话总结）, sec1_headline, sec1_intro（一段）, "
        "game_notes（与 finals 等长的字符串数组，每场1-2句点评）, "
        "sec2_headline, sec2_paras（字符串数组）, sec3_headline, "
        "sec3_items（字符串数组，每条以[官宣]/[传闻]/[伤病]开头）, "
        "sec4_headline, sec4_paras（字符串数组）, sec5_quote（带中文引号的"
        "编辑点评一句话）, sec5_para, sec6_headline, sec6_para。\n"
        + json.dumps(payload_data, ensure_ascii=False)
    )
    try:
        resp = requests.post(
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"model": model, "temperature": 0.4,
                  "messages": [{"role": "user", "content": prompt}]},
            timeout=120,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        content = re.sub(r"^```(?:json)?|```$", "", content.strip(), flags=re.MULTILINE)
        parsed = json.loads(content)
    except Exception as e:  # noqa: BLE001
        log(f"LLM 叙述调用失败，回退模板叙述: {e}")
        return fallback
    out = dict(fallback)
    for key in ("summary", "sec1_headline", "sec1_intro", "sec2_headline",
                "sec3_headline", "sec4_headline", "sec5_quote", "sec5_para",
                "sec6_headline", "sec6_para"):
        if isinstance(parsed.get(key), str) and parsed[key].strip():
            out[key] = parsed[key].strip()
    for key in ("sec2_paras", "sec3_items", "sec4_paras"):
        val = parsed.get(key)
        if isinstance(val, list) and val and all(isinstance(x, str) and x.strip() for x in val):
            out[key] = [x.strip() for x in val]
    notes = parsed.get("game_notes")
    if (isinstance(notes, list) and len(notes) == len(data["finals"])
            and all(isinstance(x, str) and x.strip() for x in notes)):
        out["game_notes"] = [x.strip() for x in notes]
    out["source"] = f"llm:{model}"
    log(f"LLM 叙述已生成（模型 {model}）。")
    return out


# ---------- HTML / 文本组装 ----------
# 版式严格照用户 2026-12-17 期样本 HTML（index_0_aprq.html）移植：
# 960px 海报、#0A1226 底、NBA 蓝 #1D428A 刊头 + 红 #C8102E 点缀、
# 六张编号卡片。CSS 原样复用样本，只换数据填充。

CSS = """
  * { margin:0; padding:0; box-sizing:border-box; }
  /* 页面底色与海报同色（#0A1226），不再用绿色哨兵底，避免任何残留绿边 */
  html, body { background:#0A1226; }
  body {
    font-family:"Microsoft YaHei","PingFang SC","Hiragino Sans GB","Source Han Sans SC",sans-serif;
    -webkit-font-smoothing:antialiased;
  }
  .poster { width:960px; margin:0 auto; background:#0A1226; }

  /* ===== 标题横幅（NBA 蓝 + 红） ===== */
  .banner {
    position:relative; overflow:hidden;
    background:#1D428A;
    color:#F2F5FB;
    padding:104px 49px 120px;
    border-bottom:9px solid #C8102E;
  }
  .banner::after {
    content:""; position:absolute; right:-140px; top:-160px;
    width:520px; height:520px; border-radius:50%;
    background:radial-gradient(circle, rgba(200,16,46,.55), rgba(200,16,46,0) 68%);
  }
  .eyebrow {
    position:relative; z-index:2;
    display:flex; justify-content:space-between; align-items:center;
    font-size:31px; letter-spacing:2px; color:#CFDDF7;
  }
  .eyebrow .edition { display:flex; align-items:center; gap:15px; letter-spacing:2px; }
  .eyebrow .dot { width:15px; height:15px; border-radius:50%; background:#FFFFFF; display:inline-block; }
  .main-title {
    position:relative; z-index:2;
    margin-top:54px;
    font-size:90px; font-weight:800; letter-spacing:4px; line-height:1; color:#FFFFFF;
  }
  .main-sub {
    position:relative; z-index:2;
    margin-top:26px; font-size:30px; letter-spacing:6px; color:#B9CBF0; font-weight:400;
  }
  .brand {
    position:absolute; right:54px; top:196px; z-index:2;
    width:210px; height:150px;
    background:#C8102E;
    border:2px solid rgba(255,255,255,.75);
    border-radius:10px;
    display:flex; flex-direction:column; align-items:center; justify-content:center;
    line-height:1.35;
  }
  .brand b { font-size:52px; font-weight:800; letter-spacing:2px; color:#FFFFFF; }
  .brand span { font-size:20px; letter-spacing:6px; color:#FFD9E0; }

  /* ===== 内容区 ===== */
  .cards { padding:16px 34px 0; }

  .card {
    background:#141F38;
    border:1px solid #24375E;
    border-radius:20px;
    padding:48px 38px 26px;
    margin-bottom:17px;
  }
  .tag-row {
    display:flex; justify-content:space-between; align-items:center;
    margin-bottom:40px;
  }
  .tag {
    display:inline-flex; align-items:center;
    font-size:32px; line-height:1; font-weight:500; letter-spacing:1px;
    padding:17px 26px; border-radius:10px;
    background:#C8102E; color:#FFFFFF;
  }
  .tag .dot { width:14px; height:14px; border-radius:50%; margin-right:15px; background:#FFFFFF; }
  .tag.blue { background:#1D428A; }
  .num {
    font-family:"Times New Roman",Georgia,serif;
    font-style:italic; font-weight:600; font-size:52px; line-height:1;
    color:#41598A; letter-spacing:1px;
  }
  .c-title {
    font-size:46px; line-height:68px; font-weight:700; color:#FFFFFF;
    margin-bottom:38px;
  }
  .c-body {
    font-size:38px; line-height:66px; color:#C7D3E8;
    margin-bottom:34px;
  }
  .c-sub {
    font-size:33px; font-weight:700; color:#FF6079; letter-spacing:1px;
    margin:32px 0 18px;
  }
  .c-sub.first { margin-top:0; }
  .c-list { margin:0 0 28px; }
  .c-list li {
    list-style:none; position:relative; padding-left:46px;
    font-size:36px; line-height:62px; color:#C7D3E8;
  }
  .c-list li::before {
    content:""; position:absolute; left:8px; top:22px;
    width:14px; height:14px; border-radius:50%; background:#C8102E;
  }
  .c-list li b { color:#FFFFFF; font-weight:700; }
  .c-divider { height:1px; background:#24375E; margin-bottom:15px; }
  .c-src { font-size:29px; color:#7E8FB4; letter-spacing:1px; }

  /* ===== 赛果行 ===== */
  .game {
    padding:26px 28px 24px;
    border-radius:14px;
    background:#101A30;
    border:1px solid #1F3055;
    margin-bottom:16px;
  }
  .g-line { display:flex; align-items:center; font-size:38px; flex-wrap:nowrap; }
  .g-line .side {
    font-size:27px; line-height:1; padding:9px 12px; border-radius:7px;
    font-weight:700; letter-spacing:1px; flex:0 0 auto;
  }
  .g-line .side.away { background:#1D428A; color:#DCE6FA; }
  .g-line .side.home { background:#C8102E; color:#FFE3E8; }
  .g-line .team { color:#B9C6E5; font-size:35px; font-weight:500; flex:0 1 auto; white-space:nowrap; }
  .g-line .team.win { color:#FFFFFF; font-weight:700; }
  .g-line .score {
    font-family:"Times New Roman",Georgia,serif;
    font-size:42px; font-weight:700; color:#FFFFFF; letter-spacing:0;
    margin:0 16px; white-space:nowrap; flex:0 0 auto;
  }
  .g-line .team.home-name { margin-left:2px; }
  .g-note {
    font-size:31px; line-height:52px; color:#8DA0C8; margin-top:14px; padding-left:4px;
  }
  .g-note b { color:#FF6079; font-weight:700; }

  /* ===== 明日预告 ===== */
  .sched { margin-bottom:32px; }
  .sched-cap { font-size:29px; color:#7E8FB4; margin-bottom:20px; letter-spacing:.6px; }
  .sched-grid { display:grid; grid-template-columns:1fr 1fr; gap:16px 22px; }
  .sched-grid .g {
    font-size:34px; color:#C7D3E8; line-height:1.3;
    padding:18px 20px; border-radius:10px; background:#101A30; border:1px solid #1F3055;
  }
  .sched-grid .g .t { color:#FF6079; font-weight:700; font-size:30px; margin-right:14px; }

  /* ===== 点评条 ===== */
  .quote {
    background:#141F38; border:1px solid #24375E; border-radius:20px;
    margin:17px 34px 0;
    padding:50px 46px 50px 68px;
    position:relative; overflow:hidden;
  }
  .quote::before {
    content:""; position:absolute; left:0; top:0; bottom:0;
    width:11px; background:#C8102E;
  }
  .quote::after {
    content:"”"; position:absolute; right:34px; bottom:-30px;
    font-family:Georgia,serif; font-size:200px; color:#1D428A; opacity:.35; line-height:1;
  }
  .q-title { font-size:33px; font-weight:700; color:#FF6079; letter-spacing:2px; margin-bottom:18px; }
  .q-text { font-size:40px; line-height:66px; color:#D3DEF1; letter-spacing:1px; position:relative; z-index:2; }

  /* ===== 页脚 ===== */
  .footer {
    margin:56px 49px 58px;
    font-size:27px; line-height:1.8; color:#7183A8; letter-spacing:.6px;
  }
  .footer p { margin-bottom:8px; }
""".strip()


def esc(s):
    return html_lib.escape(str(s if s is not None else ""))


WEEKDAY_CN = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
WEEKDAY_SHORT = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def rich(text):
    """转义后把关键数字/连胜短语加粗（样本 g-note 里的 <b> 红色强调）。"""
    out = esc(text)
    out = re.sub(r"(\d+\s*分|\d+连胜|\d+连败|险胜|大胜|狂胜)",
                 r"<b>\1</b>", out)
    return out


def card(num, tag_text, body_html, blue=False, style=""):
    tag_cls = "tag blue" if blue else "tag"
    style_attr = f' style="{style}"' if style else ""
    return (
        f'<div class="card"{style_attr}>'
        f'<div class="tag-row"><span class="{tag_cls}"><i class="dot"></i>'
        f"{esc(tag_text)}</span>"
        f'<span class="num">{num:02d}</span></div>{body_html}</div>'
    )


def build_html(report_date, data, nar):
    date_dot = f"{report_date.year}.{report_date.month:02d}.{report_date.day:02d}"
    weekday = WEEKDAY_CN[report_date.weekday()]
    finals = data["finals"]
    parts = [
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">'
        f"<title>NBA每日战报 · 长图</title><style>{CSS}</style></head><body>"
        '<div class="poster">',
        # 标题横幅
        '<div class="banner"><div class="eyebrow">'
        f'<span class="date">{date_dot} · {weekday} · 全联盟{len(finals)}场</span>'
        '<span class="edition"><i class="dot"></i>NBA版</span></div>'
        '<div class="main-title">NBA 每日战报</div>'
        '<div class="main-sub">DAILY RECAP · 赛场速递</div>'
        '<div class="brand"><b>NBA</b><span>DAILY</span></div></div>',
        '<div class="cards">',
    ]

    # 01 今日赛果（红签）：标题 + 逐场比分牌 + 来源行，样本无导语段
    body = f'<div class="c-title">{esc(nar["sec1_headline"])}</div>'
    for g, note in zip(finals, nar["game_notes"]):
        a, h = g["away"], g["home"]
        a_cls = "team win" if a["winner"] else "team"
        h_cls = "team win" if h["winner"] else "team"
        body += (
            '<div class="game"><div class="g-line">'
            f'<span class="side away">客</span><span class="{a_cls}">{esc(a["cn"])}</span>'
            f'<span class="score">{esc(a["score"])}:{esc(h["score"])}</span>'
            f'<span class="{h_cls}">{esc(h["cn"])}</span>'
            '<span class="side home">主</span></div>'
            f'<div class="g-note">{rich(note)}</div></div>'
        )
    src1 = "ESPN 公开接口（比分与各队得分王交叉核对）"
    if data["stale_days"]:
        gd = data["game_day"]
        src1 = (f"北京时间今天的比赛尚未打完，以下为最近一个比赛日"
                f"（美东{gd.month}月{gd.day}日）赛果 · " + src1)
    elif data["pending"]:
        src1 = f"另有 {data['pending']} 场尚未结束，未计入本期 · " + src1
    body += ('<div class="c-divider" style="margin-top:14px"></div>'
             f'<div class="c-src">{esc(src1)}</div>')
    parts.append(card(1, f"今日赛果 · {len(finals)}场全结束", body))

    # 02 球星表现（蓝签）：标题 + 叙述段落
    body = f'<div class="c-title">{esc(nar["sec2_headline"])}</div>'
    for para in nar["sec2_paras"]:
        body += f'<div class="c-body">{esc(para)}</div>'
    body += ('<div class="c-divider"></div>'
             '<div class="c-src">ESPN 技术统计与各队得分王数据</div>')
    parts.append(card(2, "球星表现 · 一人之夜", body, blue=True))

    # 03 联盟资讯（红签）：标题 + 红点列表，官宣/传闻/伤病做加粗前缀
    body = f'<div class="c-title">{esc(nar["sec3_headline"])}</div><ul class="c-list">'
    for item in nar["sec3_items"]:
        m = re.match(r"\[(官宣|传闻|伤病)\]\s*(.*)", item, re.DOTALL)
        if m:
            body += f"<li><b>{m.group(1)}：</b>{esc(m.group(2))}</li>"
        else:
            body += f"<li>{esc(item)}</li>"
    body += ('</ul><div class="c-divider"></div>'
             '<div class="c-src">ESPN 新闻与伤病名单 · 标注「传闻」者未经官方证实</div>')
    parts.append(card(3, "联盟资讯 · 场外速览", body))

    # 04 中国球员（蓝签）：小标题 + 段落（无 NCAA 数据，省略该小节不编造）
    body = f'<div class="c-title">{esc(nar["sec4_headline"])}</div>'
    body += '<div class="c-sub first">NBA 赛场</div>'
    for para in nar["sec4_paras"]:
        body += f'<div class="c-body">{esc(para)}</div>'
    body += ('<div class="c-divider"></div>'
             '<div class="c-src">开拓者伤病名单与 ESPN 比赛数据</div>')
    parts.append(card(4, "中国球员 · 追踪", body, blue=True))

    # 05 球迷热评（红签）：点评句做标题，说明做正文
    body = (f'<div class="c-title">{esc(nar["sec5_quote"])}</div>'
            f'<div class="c-body">{esc(nar["sec5_para"])}</div>'
            '<div class="c-divider"></div>'
            '<div class="c-src">编辑点评 · 基于当日赛果</div>')
    parts.append(card(5, "球迷热评 · 一句话", body))

    parts.append("</div>")

    # 06 明日预告（蓝签，样本中此卡在 .cards 之外，单独 margin）
    upcoming = data["upcoming"]
    body = f'<div class="c-title">{esc(nar["sec6_headline"])}</div>'
    if upcoming:
        tip0 = beijing_tipoff(upcoming[0])
        m = re.search(r"(\d+)月(\d+)日", tip0)
        if m:
            sched_date = report_date.replace(month=int(m.group(1)), day=int(m.group(2)))
            if sched_date < report_date:
                sched_date = sched_date.replace(year=report_date.year + 1)
        else:
            sched_date = report_date + timedelta(days=1)
        tag6 = (f"明日预告 · {sched_date.month}月{sched_date.day}日"
                f"{WEEKDAY_SHORT[sched_date.weekday()]} · {len(upcoming)}场")
        body += (
            '<div class="sched">'
            f'<div class="sched-cap">明日（{sched_date.month}月{sched_date.day}日，'
            '北京时间）NBA 全部赛程，格式「客队 vs 主队」</div>'
            '<div class="sched-grid">'
        )
        for g in upcoming:
            tm = re.search(r"(\d{2}:\d{2})", beijing_tipoff(g))
            body += (f'<div class="g"><span class="t">{esc(tm.group(1) if tm else "")}</span>'
                     f'{esc(g["away"]["cn"])} vs {esc(g["home"]["cn"])}</div>')
        body += "</div></div>"
        focus = re.sub(r"^焦点战方面，", "", nar["sec6_para"])
        body += f'<ul class="c-list"><li><b>焦点战：</b>{esc(focus)}</li></ul>'
    else:
        tag6 = "明日预告"
        body += f'<div class="c-body">{esc(nar["sec6_para"])}</div>'
    body += ('<div class="c-divider"></div>'
             '<div class="c-src">ESPN 赛程 · 开赛时间已换算北京时间</div>')
    parts.append(card(6, tag6, body, blue=True, style="margin:15px 34px 0;"))

    # 页脚（样本三段式小字，来源按实际数据如实写）
    gen_time = datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M")
    parts.append(
        '<div class="footer">'
        "<p>信息来源：ESPN 公开接口（赛果、排名、伤病名单与新闻）；交易消息已标注"
        "官宣/传闻，传闻未经官方证实；球员姓名为中文常用译名，未收录者保留英文原名。</p>"
        "<p>本简报内容均整理自公开报道，仅供休闲参考，不构成任何投资或决策建议；"
        "如有疏漏或出入，以官方发布为准。</p>"
        f"<p>出品日期：{report_date.year}年{report_date.month}月{report_date.day}日"
        f"（北京时间）· 常规赛版 · NBA每日战报 · 生成时间 {gen_time} · "
        f"历史战报 github.com/{REPO}/tree/{BRANCH}/nba</p>"
        "</div></div></body></html>"
    )
    return "\n".join(parts)


def build_text(report_date, data, nar, link):
    lines = [
        f"NBA 每日战报｜{report_date.year}年{report_date.month}月{report_date.day}日"
        f"（{WEEKDAY_CN[report_date.weekday()]}）",
        f"一句话总结：{nar['summary']}",
        "",
        "【01 今日赛果】", nar["sec1_headline"], nar["sec1_intro"],
    ]
    for g, note in zip(data["finals"], nar["game_notes"]):
        lines.append(f"- {game_line(g)}。{note}")
    lines += ["", "【02 球星表现 · 一人之夜】", nar["sec2_headline"]]
    lines += nar["sec2_paras"]
    for i, s in enumerate(data["scorers"], 1):
        lines.append(f"{i}. {s['name']}（{s['team']}）{s['points']} 分｜{s['game']}")
    lines += ["", "【03 联盟资讯 · 场外速览】", nar["sec3_headline"]]
    lines += [f"- {item}" for item in nar["sec3_items"]]
    lines += ["", "【04 中国球员 · 追踪】", nar["sec4_headline"]]
    lines += nar["sec4_paras"]
    lines += ["", "【05 球迷热评 · 一句话】", nar["sec5_quote"], nar["sec5_para"]]
    lines += ["", "【06 明日预告】", nar["sec6_headline"]]
    if data["upcoming"]:
        for g in data["upcoming"]:
            lines.append(f"- {g['away']['cn']} @ {g['home']['cn']}（{beijing_tipoff(g)}）")
    lines.append(nar["sec6_para"])
    lines += ["", f"完整版（含长图）：{link}",
              "数据来源：ESPN 公开接口，自动生成；传闻未经官方证实。"]
    return "\n".join(lines)


def collect_data(report_date):
    result = fetch_results(report_date)
    finals, upcoming = result["finals"], result["upcoming"]
    scorers = top_scorers(finals)
    yang = fetch_yang_hansen(finals, upcoming, report_date)
    injuries = fetch_injuries()
    trades = fetch_trades()
    standings = fetch_standings()
    data = {
        **result, "scorers": scorers, "yang": yang,
        "injuries": injuries, "trades": trades, "standings": standings,
    }
    log(f"数据采集完成：赛果 {len(finals)} 场（美东{result['game_day']}，"
        f"回退 {result['stale_days']} 天，未结束 {result['pending']} 场），"
        f"球星榜 {len(scorers)} 人，伤病 {len(injuries) if injuries else 0} 条，"
        f"交易 {len(trades) if trades else 0} 条，"
        f"预告 {len(upcoming)} 场（美东{result['upcoming_day']}）")
    return data


# ---------- 渲染长图 ----------

def render_png(html_path, png_path):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(
            viewport={"width": 960, "height": 1200},
            device_scale_factor=2,
        )
        page.goto(html_path.resolve().as_uri(), wait_until="networkidle")
        page.screenshot(path=str(png_path), full_page=True)
        browser.close()
    size = png_path.stat().st_size
    if size < 10_000:
        raise RuntimeError(f"长图渲染异常：PNG 仅 {size} 字节，疑似空白/截断")
    log(f"长图已生成：{png_path}（{size/1024:.0f} KB）")


# ---------- 发送 ----------

def send_email(report_date, text_body, html_path, png_path):
    host = os.environ.get("SMTP_HOST", "").strip()
    port = int(os.environ.get("SMTP_PORT", "465") or 465)
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASS", "").strip()
    mail_to = os.environ.get("MAIL_TO", "").strip()
    missing = [n for n, v in [
        ("SMTP_HOST", host), ("SMTP_USER", user),
        ("SMTP_PASS", password), ("MAIL_TO", mail_to),
    ] if not v]
    if len(missing) == 4:
        # 邮件是可选渠道：一个 SMTP Secret 都没配 = 不想发邮件，跳过不算失败
        log("未配置邮件，已跳过（想发邮件时再填 SMTP_* 和 MAIL_TO Secrets）")
        return
    if missing:
        raise RuntimeError(f"邮件未发送：SMTP 配置不完整，缺少 Secrets {', '.join(missing)}")

    msg = EmailMessage()
    msg["Subject"] = f"NBA日报 {report_date:%Y-%m-%d}"
    msg["From"] = user
    msg["To"] = mail_to
    msg.set_content(text_body)
    msg.add_attachment(html_path.read_bytes(), maintype="text", subtype="html",
                       filename=html_path.name)
    msg.add_attachment(png_path.read_bytes(), maintype="image", subtype="png",
                       filename=png_path.name)

    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=60)
    else:
        server = smtplib.SMTP(host, port, timeout=60)
        server.starttls()
    with server:
        server.login(user, password)
        refused = server.send_message(msg)
    if refused:
        raise RuntimeError(f"邮件被拒收：{refused}")
    log(f"邮件已发送至 {mail_to}（附件 {html_path.name} + {png_path.name}）")


def _pushplus_post(token, title, content, template):
    resp = requests.post(
        "https://www.pushplus.plus/send",
        json={"token": token, "title": title, "content": content, "template": template},
        timeout=30,
    )
    resp.raise_for_status()
    result = resp.json()
    if result.get("code") != 200:
        raise RuntimeError(f"PushPlus 返回异常：{result}")
    return result


def _wait_cdn_image(png_link):
    """归档 commit 在发送之前，但 jsdelivr 可能还没同步到新图。

    发送前探活几次（最多约 1 分钟）；探不到也照常发送——微信里点开
    时多半已同步，且正文另有完整战报链接兜底。只记录日志，不拦截。
    """
    for attempt in range(1, 7):
        try:
            resp = requests.head(png_link, timeout=15, allow_redirects=True)
            if resp.status_code == 200:
                log(f"长图 CDN 已可达（第 {attempt} 次探活）：{png_link}")
                return
            log(f"长图 CDN 探活第 {attempt} 次返回 {resp.status_code}，稍后重试")
        except Exception as e:  # noqa: BLE001
            log(f"长图 CDN 探活第 {attempt} 次失败：{e}")
        if attempt < 6:
            time.sleep(10)
    log("警告：长图 CDN 暂未探活成功，仍发送推送（点开时可能需稍等同步）")


def send_pushplus(report_date, summary, link, png_link):
    token = os.environ.get("PUSHPLUS_TOKEN", "").strip()
    if not token:
        raise RuntimeError("PushPlus 未发送：缺少 Secret PUSHPLUS_TOKEN")
    title = f"NBA日报 {report_date:%Y-%m-%d}"
    _wait_cdn_image(png_link)
    # html 模板：微信推送里直接显示长图。图片文件名带日期、每天不重名，
    # 再带确定性的日期参数 ?v=YYYYMMDD 防 CDN 旧缓存（同日补跑覆盖时
    # 链接保持稳定，不用随机数）。
    img_src = f"{png_link}?v={report_date:%Y%m%d}"
    html_content = (
        f"<p>{html_lib.escape(summary)}</p>"
        f'<p><a href="{link}"><img src="{img_src}" style="width:100%" '
        f'alt="NBA日报长图（点图打开完整战报）"></a></p>'
        f'<p style="text-align:center">'
        f'<a href="{link}" style="display:inline-block;padding:10px 28px;'
        f'background:#1D428A;color:#ffffff;text-decoration:none;'
        f'border-radius:6px;font-size:16px">打开完整战报</a></p>'
        f'<p>完整战报链接：<a href="{link}">{link}</a></p>'
    )
    try:
        result = _pushplus_post(token, title, html_content, "html")
        log(f"PushPlus 已推送长图（html 模板，code=200，流水号 {result.get('data')}）")
        return
    except Exception as e:  # noqa: BLE001
        log(f"警告：PushPlus html 模板发送失败（{e}），回退文本模板重发一次")
    # 回退文本模板，保证推送到达；回退也失败则抛错标红，不假成功
    result = _pushplus_post(token, title, f"{summary}\n\n完整战报：{link}", "txt")
    log(f"PushPlus 已推送（文本模板回退成功，code=200，流水号 {result.get('data')}）")


# ---------- 主流程 ----------

def main():
    parser = argparse.ArgumentParser(description="NBA 每日战报")
    parser.add_argument("--generate-only", action="store_true", help="只生成归档，不发送")
    parser.add_argument("--send-only", action="store_true", help="只发送已生成的文件")
    parser.add_argument("--date", help="战报日期 YYYY-MM-DD（默认北京时间今天，补跑时用）")
    parser.add_argument("--out-dir", default="nba", help="归档目录（默认仓库根目录下 nba/）")
    args = parser.parse_args()

    if args.date:
        report_date = datetime.strptime(args.date, "%Y-%m-%d").date()
    else:
        report_date = datetime.now(BEIJING).date()

    out_dir = Path(args.out_dir)
    html_path = out_dir / f"nba-{report_date:%Y-%m-%d}.html"
    png_path = out_dir / f"nba-{report_date:%Y-%m-%d}.png"
    link = f"https://cdn.jsdelivr.net/gh/{REPO}@{BRANCH}/nba/{html_path.name}"
    png_link = f"https://cdn.jsdelivr.net/gh/{REPO}@{BRANCH}/nba/{png_path.name}"
    text_path = out_dir / f".nba-{report_date:%Y-%m-%d}.txt"  # 正文缓存（不提交）

    if not args.send_only:
        data = collect_data(report_date)
        nar = llm_narrative(report_date, data, template_narrative(report_date, data))
        log(f"叙述来源：{nar['source']}")
        out_dir.mkdir(parents=True, exist_ok=True)
        html_path.write_text(build_html(report_date, data, nar), encoding="utf-8")
        log(f"HTML 已生成：{html_path}")
        render_png(html_path, png_path)
        text = build_text(report_date, data, nar, link)
        text_path.write_text(
            json.dumps({"summary": nar["summary"], "text": text}, ensure_ascii=False),
            encoding="utf-8",
        )
        log(f"稳定链接：{link}")
        if args.generate_only:
            log("仅生成模式，跳过发送。")
            return 0

    # 发送阶段：两个渠道都试，任一失败最终非零退出
    if not html_path.exists() or not png_path.exists():
        log(f"错误：归档文件不存在（{html_path} / {png_path}），无法发送")
        return 1
    if text_path.exists():
        cached = json.loads(text_path.read_text(encoding="utf-8"))
        summary, text = cached["summary"], cached["text"]
    else:
        summary = f"NBA 每日战报 {report_date:%Y-%m-%d} 已生成。"
        text = f"{summary}\n\n完整战报：{link}"

    errors = []
    for name, fn in [
        ("邮件", lambda: send_email(report_date, text, html_path, png_path)),
        ("PushPlus", lambda: send_pushplus(report_date, summary, link, png_link)),
    ]:
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}失败：{e}")
            log(f"错误：{name}失败：{e}")
    if errors:
        log("发送阶段存在失败，workflow 应标红：" + "；".join(errors))
        return 1
    log("全部发送成功。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
