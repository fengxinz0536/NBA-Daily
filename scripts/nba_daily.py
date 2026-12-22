#!/usr/bin/env python3
"""NBA 每日战报自动化脚本（GitHub Actions 每天北京时间 14:30 运行）。

流程：
1. 采集核实 NBA 数据（ESPN 公开接口，免 key）：赛果比分、球星数据、
   伤病动态、交易消息、杨瀚森表现、次日赛程、东西部排名/连胜。
   抓不到的板块写明情况，绝不编造。
2. 生成中文战报：顶部「一句话总结」+ 板块（今日赛果/球星表现/联盟资讯/
   中国球员/球迷热评/明日预告），交易与球星资讯区分官宣/传闻。
   内容规则：当天无中国球员/杨瀚森消息时整块省略该板块（编号自适应，
   不写「今日无消息」凑数）；比赛少或无比赛（季后赛间隙/休赛期）时
   用球星资讯（代言、中国行等）与球迷话题填补，整体篇幅保持不变。
   话题条为 ESPN 话题报道的编辑转述（标明来源、不冒充原话），或可选
   NEWS_RSS_URLS 公开 RSS 订阅。05 板块真实引语来源（近 48 小时）：
   虎扑湿乎乎的话题高亮回复（直抓公开页）、微博 NBA 大V评论（微博
   直抓被访客系统拦截，经 RSSHub 公共实例多路轮换，RSSHUB_BASES
   可换自建实例）、RSS 中文引语、ESPN 英文引述；抓到就用引号体+
   署名，抓不到维持编辑一句话，绝不编造引语。内容质量规则
   （对比 loomy 版后定）：板块小标题编辑化（通用词标题代码回退）、
   02 用得分/篮板/助攻全面数据写 3-4 人叙事（三双代码识别）、
   03 条目「小标题：内容（来源：X）」结构且过滤赛后战报、06 预告
   带焦点战/二番战/连胜连败/全美直播分析条、01 单场点评带止血/
   连胜终结等背景句、04 按联赛分子标题。借鉴 loomy 任务描述
   （2026-12-21 用户批准）：ESPN 比分与虎扑结构化比分及直播吧/虎扑/
   新浪标题比分交叉验证（不一致以多数一致为准，中文源抓不到以 ESPN
   为准不阻塞出刊）；04 篇幅分级（杨瀚森 2-3 句、WNBA/海外女篮
   1-2 句只报核心数据）；01 胜方队名加粗；出图后 DOM+像素自检
   （尺寸/裁切/标题溢出/页脚完整），失败重试一次仍失败标红不假成功。
   04 中国球员资讯源：ESPN
   WNBA boxscore/新闻 + 直播吧/虎扑/新浪体育中文新闻（中文名筛选近 72 小时
   标题，过滤社媒八卦类，标注来源，抓取失败静默回退）。
   内容为叙述段落：默认用数据驱动的模板生成；若配置了可选 Secrets
   LLM_API_KEY / LLM_BASE_URL / LLM_MODEL，则调用 OpenAI 兼容接口生成
   叙述文字（只喂结构化数据、要求不编造），失败自动回退模板并记录日志。
3. Playwright 手机宽度视口渲染整页长图 PNG（密排杂志版式）。
4. 按日期归档到仓库 nba/ 目录：nba-YYYY-MM-DD.html / .png 全图 +
   nba-YYYY-MM-DD-push.png 推送压缩图（720px 量化，<800KB；文件名
   匹配 workflow 现有 nba-*.png 归档规则，无需改 workflow）。
5. PushPlus 推送（必备）：html 模板，微信里直接显示压缩长图，点图/
   按钮打开全尺寸 PNG（jsdelivr 对 .html 返回 text/plain 会显示源码，
   故推送链接不再指向 HTML；HTML 仍归档，开启 GitHub Pages 后可用
   Pages 链接打开，见 README）。图片走 jsdelivr 链接，发送前探活 CDN，
   html 发送失败回退文本模板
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
    # 2026-12-21 对比 loomy 时发现的未收录得分王（新秀/轮换球员），
    # 英文原名上版违反全中文规则，补齐常用音译
    "Collin Murray-Boyles": "科林·默里-博伊尔斯",
    "Cedric Coward": "塞德里克·考沃德", "Ace Bailey": "艾斯·贝利",
    "Darius Acuff Jr.": "小达里厄斯·阿卡夫",
    "Daniss Jenkins": "达尼斯·詹金斯",
    "Gary Trent Jr.": "小加里·特伦特", "Max Strus": "马克斯·斯特鲁斯",
    "Andrew Nembhard": "内姆哈德", "Bennedict Mathurin": "马瑟林",
    "Keyonte George": "基昂特·乔治", "Brandon Miller": "布兰登·米勒",
    # 2026-12-22 期漏译的6人 + 常见轮换补齐
    "Grayson Allen": "格雷森·艾伦", "Sam Merrill": "梅里尔",
    "De'Andre Hunter": "德安德烈·亨特", "Tyler Bilodeau": "泰勒·比洛多",
    "Dylan Harper": "哈珀", "Ryan Rollins": "罗林斯",
    "Keldon Johnson": "凯尔登·约翰逊", "Harrison Barnes": "哈里森·巴恩斯",
    "Luke Kornet": "科内特", "Jeremy Sochan": "索汉",
    "Bobby Portis": "波蒂斯", "AJ Green": "AJ·格林",
    "Gary Harris": "加里·哈里斯", "Taurean Prince": "普林斯",
    "Dean Wade": "迪恩·韦德", "Isaac Okoro": "奥科罗",
    "Georges Niang": "尼昂", "Caris LeVert": "勒韦尔",
    "Moussa Diabate": "迪亚巴特", "Tre Mann": "特雷·曼恩",
    "Seth Curry": "塞斯·库里", "Grant Williams": "格兰特·威廉姆斯",
    "Kelly Oubre": "乌布雷", "Andre Drummond": "德拉蒙德",
    "Eric Gordon": "埃里克·戈登", "Kyle Anderson": "李凯尔",
    "Jonathan Isaac": "艾萨克", "Goga Bitadze": "比塔泽",
    "Tristan da Silva": "达席尔瓦", "Anthony Black": "安东尼·布莱克",
    "Scoot Henderson": "亨德森", "Dalano Banton": "班顿",
    "Jabari Walker": "贾巴里·沃克", "Kris Murray": "克里斯·穆雷",
    "Cody Williams": "科迪·威廉姆斯", "Brice Sensabaugh": "森萨博",
    "Isaiah Collier": "科利尔", "Kyle Filipowski": "菲利波夫斯基",
    "Ben Simmons": "本·西蒙斯", "Cam Johnson": "卡梅伦·约翰逊",
    "Day'Ron Sharpe": "夏普", "Ziaire Williams": "扎伊尔·威廉姆斯",
    "Noah Clowney": "克洛尼", "Keon Johnson": "基翁·约翰逊",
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
    hit = _PLAYER_CN_NORM.get(base)
    if hit:
        return hit
    # 音译兜底：姓氏在映射表出现过则用姓氏译名（宁可只写姓也不上版英文）
    surname = base.split()[-1] if base.split() else ""
    for en, cn in PLAYER_CN.items():
        if _norm_name(en).split()[-1:] == [surname]:
            return cn.split("·")[-1]
    return name

HEADERS = {"User-Agent": "Mozilla/5.0 (NBA-Daily automation)"}

# 全美直播频道（ESPN 赛程 broadcasts 字段）；CCTV5 无可靠数据源，不写
NATIONAL_BROADCASTS = ("ESPN", "ABC", "TNT", "NBA TV", "Peacock",
                       "Prime Video", "NBC", "ESPN2")


def log(msg):
    print(f"[{datetime.now(BEIJING):%H:%M:%S}] {msg}", flush=True)


# 每源抓取/入选状态摘要：写入日志并以 HTML 注释形式随归档保存，
# 方便事后核对某源是抓取失败、被限流还是无合适条目（2026-12-20
# 新浪条目未入选却无从判断，2026-12-21 起记录）。
SOURCE_STATUS = {}


def note_source(name, status):
    SOURCE_STATUS[name] = status


# 英文占比校验：03/04 不得出现英文标题/大段英文（2026-12-20 用户
# 反馈「传闻部分英文内容太多」——LLM 把英文 headline 原样当小标题）。
# 允许的英文缩写（NBA/MVP/G League 等）先剔除再算占比。
_EN_ALLOWED = re.compile(
    r"\b(NBA|WNBA|MVP|NCAA|ESPN|WNBL|NJCAA|CBA|G\s*League|"
    r"NBA\s*TV|ABC|TNT|NBC)\b", re.IGNORECASE)


def english_heavy(text):
    """文本英文字符占比过高（英文标题/人名未翻译）时返回 True。"""
    t = _EN_ALLOWED.sub("", text or "")
    latin = len(re.findall(r"[A-Za-z]", t))
    cjk = len(re.findall(r"[\u4e00-\u9fff]", t))
    return latin >= 8 and latin / max(1, latin + cjk) > 0.2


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
        # 全面数据：得分/篮板/助攻三类 leaders 都抓（02 板块叙事用），
        # rating 的 displayValue 形如 "23 PTS, 15 REB, 6 AST" 带完整
        # 数据行，一并解析用于补齐个人数据与三双识别。
        stat_leaders = {"points": [], "rebounds": [], "assists": []}
        rating_lines = {}
        for ld in c.get("leaders") or []:
            cat = ld.get("name")
            for athlete in ld.get("leaders") or []:
                name = (athlete.get("athlete") or {}).get("displayName", "")
                val = athlete.get("displayValue", "")
                if not name:
                    continue
                cn = player_cn(name)
                if cat in stat_leaders:
                    try:
                        num = int(float(val))
                    except (TypeError, ValueError):
                        num = 0
                    stat_leaders[cat].append({"name": cn, "value": num})
                elif cat == "rating":
                    line = {}
                    for num_s, key in re.findall(r"(\d+)\s+(PTS|REB|AST|BLK|STL)",
                                                 str(val)):
                        line[{"PTS": "points", "REB": "rebounds",
                              "AST": "assists", "BLK": "blocks",
                              "STL": "steals"}[key]] = int(num_s)
                    if line:
                        rating_lines[cn] = line
        leaders = [{"name": x["name"], "points": x["value"]}
                   for x in stat_leaders["points"][:1]]
        return {
            "abbr": team.get("abbreviation", ""),
            "cn": team_cn(team.get("abbreviation"), team.get("shortDisplayName", "")),
            "score": c.get("score"),
            "record": ((c.get("records") or [{}])[0]).get("summary", ""),
            "winner": bool(c.get("winner")),
            "leaders": leaders,
            "stat_leaders": stat_leaders,
            "rating_lines": rating_lines,
        }

    # 全美直播：broadcasts 里只认全国性频道，地方台/League Pass 不算
    national = []
    for b in comp.get("broadcasts") or []:
        for name in b.get("names") or []:
            if name in NATIONAL_BROADCASTS and name not in national:
                national.append(name)
    return {
        "event_id": event.get("id", ""),
        "home": side(home),
        "away": side(away),
        "completed": bool(status.get("completed")),
        "detail": status.get("shortDetail") or status.get("detail") or "",
        "date_utc": event.get("date", ""),
        "national_tv": national,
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
        # 休赛期/季后赛间隙：没有比赛也照常出刊，靠球星资讯与话题填补
        # 篇幅（用户规则），不报错、不冒充有赛果。
        game_day, finals, stale, pending = target_day, [], 0, 0
        log(f"最近 5 个比赛日无已完赛比赛，按无比赛日处理（美东{target_day}），"
            "本期以联盟/球星资讯为主")
    elif stale:
        log(f"注意：目标比赛日美东{target_day}尚无完赛，回退到美东{game_day}（差 {stale} 天）")

    upcoming, upcoming_day = [], None
    for fwd in range(0, 14):  # 休赛期往后多找几天，预告最近一个比赛日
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


# ---------- 比分交叉验证（借鉴 loomy：三站互校，多数一致为准） ----------
# ESPN 是主源；中文源投票：虎扑 NBA 页结构化比分（实测 2026-12-21：
# nba.hupu.com 服务端渲染「12月21日 共N场比赛 … 奇才 102 篮网 105
# 数据 奇才(客) 篮网(主)」，进行中场次带「第三节 剩X:XX」可排除）
# + 直播吧/虎扑/新浪新闻标题里的「球队A比分-比分球队B」（如虎扑
# [赛后]快船106-117热火）。直播吧根页/新浪 PC 页比分靠 JS 或为旧闻，
# 不直抓比分，只用标题机会性投票。判定：某比分得票严格多于 ESPN
# 比分得票（含 ESPN 自身 1 票）才采纳并改比分/胜负；1 对 1 不一致
# 保留 ESPN 并日志报警；中文源全抓不到以 ESPN 为准，不阻塞出刊。
_CN_TEAM_NAMES = sorted(set(TEAM_CN.values()), key=len, reverse=True)
_CN_SCORE_TITLE_RE = re.compile(
    r"(" + "|".join(map(re.escape, _CN_TEAM_NAMES)) + r")\s*(\d{2,3})\s*"
    r"[-:：]\s*(\d{2,3})\s*(" + "|".join(map(re.escape, _CN_TEAM_NAMES)) + r")")


def _score_votes_from_titles(titles):
    """新闻标题里的比分 -> {frozenset(队名对): {队名: 得分}}。

    标题比分顺序按「客-主」惯例，但投票按队名归属存，不依赖主客顺序，
    与 ESPN 比对时逐队核对，避免主客写反误判。
    """
    votes = {}
    for title, _when, _link in titles or []:
        if re.search(r"半场|第一节|第二节|第三节|上半场|下半场", title):
            continue  # 非终场比分不投票
        for m in _CN_SCORE_TITLE_RE.finditer(title):
            t1, s1, s2, t2 = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
            if t1 == t2 or s1 == s2:
                continue
            votes[frozenset((t1, t2))] = {t1: s1, t2: s2}
    return votes


def _fetch_hupu_scores(report_date):
    """虎扑 NBA 页当日结构化完赛比分。日期对不上/失败返回 {}。"""
    resp = requests.get("https://nba.hupu.com/", headers=_CN_NEWS_UA,
                        timeout=20)
    resp.raise_for_status()
    resp.encoding = "utf-8"
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ",
                  resp.text, flags=re.S)
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text))
    m = re.search(r"(\d{1,2})月(\d{1,2})日\s*共\d+场比赛", text)
    if not m or (int(m.group(1)), int(m.group(2))) != (
            report_date.month, report_date.day):
        log(f"虎扑比分日期与战报日{report_date}对不上，本期不参与互校")
        return {}
    votes = {}
    team_alt = "|".join(map(re.escape, _CN_TEAM_NAMES))
    # 「奇才 102 篮网 105 数据 奇才(客) 篮网(主)」后若跟节次/剩余时间
    # 说明还在打（第三节 剩2:27），只收已完赛的
    for g in re.finditer(
            rf"({team_alt})\s+(\d{{2,3}})\s+({team_alt})\s+(\d{{2,3}})\s*数据\s*"
            rf"\1\(客\)\s*\3\(主\)\s*(第[一二三四]节|加时|剩\s*\d+:\d+)?",
            text):
        if g.group(5):
            continue
        t1, s1, t2, s2 = g.group(1), int(g.group(2)), g.group(3), int(g.group(4))
        if t1 != t2 and s1 != s2:
            votes[frozenset((t1, t2))] = {t1: s1, t2: s2}
    return votes


def cross_check_scores(finals, report_date, stale_days=0):
    """ESPN 比分与中文源互校，就地修正 finals 的比分/胜负。

    返回互校摘要字符串（日志与数据源状态用）。任何中文源失败都静默
    跳过该源；全部失败以 ESPN 为准。回退旧比赛日（stale）时中文源
    当日比分对不上，跳过互校避免误改。
    """
    if not finals:
        return "无完赛，跳过互校"
    if stale_days:
        log("赛果为回退旧比赛日，中文源当日比分对不上，跳过比分互校")
        note_source("比分交叉验证", "回退旧比赛日，跳过（以ESPN为准）")
        return "回退旧比赛日，跳过互校"
    sources = []
    try:
        votes = _fetch_hupu_scores(report_date)
        sources.append(("虎扑比分", votes))
        log(f"虎扑结构化比分：{len(votes)} 场")
    except Exception as e:  # noqa: BLE001
        log(f"虎扑比分抓取失败，本期不参与互校: {e}")
    for label, fn in (("直播吧标题", _fetch_zhibo8_titles),
                      ("虎扑标题", _fetch_hupu_titles),
                      ("新浪标题", _fetch_sina_titles)):
        try:
            votes = _score_votes_from_titles(fn())
            sources.append((label, votes))
            log(f"{label}比分投票：{len(votes)} 场")
        except Exception as e:  # noqa: BLE001
            log(f"{label}抓取失败，本期不参与互校: {e}")
    if not any(v for _n, v in sources):
        note_source("比分交叉验证", "中文源无可用比分，以ESPN为准")
        return "中文源无可用比分，以ESPN为准"
    checked = agreed = corrected = disputed = 0
    for g in finals:
        pair = frozenset((g["away"]["cn"], g["home"]["cn"]))
        try:
            espn = {g["away"]["cn"]: int(g["away"]["score"]),
                    g["home"]["cn"]: int(g["home"]["score"])}
        except (TypeError, ValueError):
            continue
        cn_votes = [(name, v[pair]) for name, v in sources if pair in v]
        if not cn_votes:
            continue
        checked += 1
        tally = {}
        for _name, vote in cn_votes:
            key = tuple(sorted(vote.items()))
            tally[key] = tally.get(key, 0) + 1
        espn_votes = 1 + tally.get(tuple(sorted(espn.items())), 0)
        best_key, best_n = max(tally.items(), key=lambda kv: kv[1])
        best = dict(best_key)
        if best == espn:
            agreed += 1
            continue
        if best_n > espn_votes:
            # 多数一致（中文源共识压过 ESPN）：采纳并改胜负
            log(f"比分互校修正 {game_line(g)} -> 中文源共识 {best}"
                f"（{best_n} 票 vs ESPN {espn_votes} 票，"
                f"来源 {[n for n, v in cn_votes if v == best]}）")
            g["away"]["score"] = str(best[g["away"]["cn"]])
            g["home"]["score"] = str(best[g["home"]["cn"]])
            g["away"]["winner"] = best[g["away"]["cn"]] > best[g["home"]["cn"]]
            g["home"]["winner"] = not g["away"]["winner"]
            corrected += 1
        else:
            disputed += 1
            log(f"警告：比分互校不一致 {game_line(g)}，中文源 "
                f"{[(n, v) for n, v in cn_votes]} 未形成多数，保留 ESPN")
    summary = (f"互校{checked}场，一致{agreed}，修正{corrected}，"
               f"存疑保留ESPN{disputed}")
    note_source("比分交叉验证", summary)
    log(f"比分交叉验证：{summary}")
    return summary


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
            streak_n = 0  # 带符号：正=连胜场次，负=连败场次（含 1）
            if m:
                streak_n = int(m.group(2)) * (1 if m.group(1) == "W" else -1)
                if int(m.group(2)) >= 2:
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
                "streak": streak_cn, "streak_n": streak_n,
                "last10": stats.get("Last Ten Games") or "",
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


# ---------- 国内转播标注（腾讯直播，借鉴 loomy 06） ----------
# 实测（2026-12-21）：直播吧根页 www.zhibo8.com 服务端渲染近几日
# 赛程，每场 <li label="湖人,步行者,NBA,..." data-time="2026-12-22
# 11:00"> 带转播标注锚文本（腾讯视频/CCTV5/劲爆体育/互动直播等），
# 部分条目在内嵌 JS 字符串里以 \uXXXX 转义，解析前先还原。虎扑
# 赛程页、新浪赛程均无转播标注；腾讯体育站为 JS 壳页。只标抓到的
# 腾讯视频场次，抓不到/海外 Actions IP 被限流时静默省略、不编造、
# 不阻塞出刊。
def parse_zhibo8_broadcasts(page):
    """直播吧根页 HTML -> [{when, teams, channels}]（仅 NBA 场次）。"""
    page = re.sub(r"\\u([0-9a-fA-F]{4})",
                  lambda m: chr(int(m.group(1), 16)), page or "")
    page = page.replace("\\/", "/")
    team_names = set(TEAM_CN.values())
    out = []
    for m in re.finditer(
            r'<li label="([^"]*)"[^>]*data-time="(\d{4}-\d{2}-\d{2} '
            r'\d{2}:\d{2})"[^>]*>(.*?)</li>', page, re.S):
        label, when_s, body = m.groups()
        if "NBA" not in label:
            continue
        teams = frozenset(t for t in label.split(",") if t in team_names)
        if len(teams) != 2:
            continue
        text = _cn_clean(body)
        channels = [c for c in ("腾讯视频", "CCTV5", "劲爆体育", "互动直播")
                    if c in text]
        out.append({"when": when_s, "teams": teams, "channels": channels})
    return out


def annotate_cn_broadcasts(upcoming):
    """给预告场次标注国内转播（g['cn_tv']，目前只标腾讯视频）。

    按对阵双方中文名 + 北京时间开球时刻与直播吧赛程条目匹配；
    任一步失败静默返回，标注缺失不影响出刊。
    """
    for g in upcoming or []:
        g.setdefault("cn_tv", [])
    if not upcoming:
        return
    try:
        resp = requests.get("https://www.zhibo8.com/",
                            headers=_CN_NEWS_UA, timeout=15)
        resp.raise_for_status()
        entries = parse_zhibo8_broadcasts(
            resp.content.decode("utf-8", errors="replace"))
    except Exception as e:  # noqa: BLE001
        note_source("直播吧(转播标注)", f"抓取失败: {e}")
        log(f"直播吧转播标注抓取失败，本期省略腾讯标注: {e}")
        return
    hit = 0
    for g in upcoming:
        pair = frozenset((g["away"]["cn"], g["home"]["cn"]))
        when_s = ""
        try:
            dt = datetime.strptime(g["date_utc"], "%Y-%m-%dT%H:%MZ") \
                .replace(tzinfo=timezone.utc).astimezone(BEIJING)
            when_s = dt.strftime("%Y-%m-%d %H:%M")
        except (ValueError, TypeError):
            pass
        for e in entries:
            if e["teams"] == pair and (not when_s or e["when"] == when_s):
                if e["channels"]:
                    g["cn_tv"] = list(e["channels"])
                    if "腾讯视频" in e["channels"]:
                        hit += 1
                break
    note_source("直播吧(转播标注)",
                f"抓取成功，赛程条目{len(entries)}场，腾讯标注{hit}场")
    log(f"国内转播标注：直播吧赛程 {len(entries)} 场，"
        f"预告 {len(upcoming)} 场中腾讯视频 {hit} 场，国内转播标注共 "
        f"{sum(1 for g in upcoming if g.get('cn_tv'))} 场")


def fetch_yang_hansen(finals, upcoming, report_date=None):
    """杨瀚森动态。返回 {"text": 说明, "has_news": 是否有值得单列板块的消息}。

    用户规则：当天没有中国球员/杨瀚森消息时不要硬加板块。判定：
    开拓者本比赛日有比赛（出场或未出场都算消息）→ has_news；
    无比赛但伤病名单预计复出日就在今明两天 → has_news（复出临近）；
    其余情况（无比赛、伤情无新变化）→ 无消息，整块省略，
    下一场赛程信息由明日预告板块顺带交代，不单独凑板块。
    """
    game = next(
        (g for g in finals if BLAZERS_ABBR in (g["home"]["abbr"], g["away"]["abbr"])),
        None,
    )
    if game is None:
        inj = fetch_yang_injury()
        if inj and inj["return_date"] and report_date is not None:
            try:
                ret = datetime.strptime(inj["return_date"][:10], "%Y-%m-%d").date()
            except ValueError:
                ret = None
            if ret and abs((ret - report_date).days) <= 1:
                return {
                    "text": (f"开拓者本比赛日没有比赛。杨瀚森伤病名单状态为"
                             f"{inj['status']}（{inj['reason']}），"
                             f"预计 {inj['return_date']} 复出，复出临近。"),
                    "has_news": True,
                }
        pool = list(upcoming)
        if report_date is not None:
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
        # 无比赛日不单独成板块；但其他中国球员有消息时，杨瀚森
        # 「待命 + 下一场」是栏目里最有用的语境（loomy 2026-12-21
        # 即如此处理），模板层会把这段并入 04，单独无消息仍省略。
        if nxt:
            venue = "主场迎战" if nxt["home"]["abbr"] == BLAZERS_ABBR else "客场挑战"
            opp = (nxt["away"] if nxt["home"]["abbr"] == BLAZERS_ABBR
                   else nxt["home"])["cn"]
            status = (f"伤病名单状态为{inj['status']}（{inj['reason']}）"
                      if inj else "不在伤病名单，进入大名单待命")
            text = (f"杨瀚森随开拓者备战下一场，{beijing_tipoff(nxt)}，"
                    f"开拓者{venue}{opp}；本比赛日开拓者无比赛，"
                    f"他{status}。")
        else:
            text = "本比赛日开拓者没有比赛，杨瀚森无出场数据。"
        log("杨瀚森本日无比赛、无新消息，中国球员板块整块省略（不硬加）。")
        return {"text": text, "has_news": False}
    score_line = game_line(game)
    try:
        data = fetch_json(SUMMARY_URL, params={"event": game["event_id"]})
    except Exception as e:  # noqa: BLE001
        log(f"杨瀚森数据抓取失败: {e}")
        return {"text": f"开拓者本场 {score_line}。杨瀚森个人数据接口未更新，暂无数据。",
                "has_news": True}
    for team in (data.get("boxscore") or {}).get("players") or []:
        for stat_block in team.get("statistics") or []:
            names = stat_block.get("names") or []
            for athlete in stat_block.get("athletes") or []:
                if str((athlete.get("athlete") or {}).get("id")) == YANG_HANSEN_ID:
                    if athlete.get("didNotPlay"):
                        reason = injury_cn(athlete.get("reason") or "")
                        if english_heavy(reason):
                            # COACH'S DECISION 等英文原因一律中文化，不上版英文
                            reason = ("教练决定" if "coach" in reason.lower()
                                      else "")
                        inj = fetch_yang_injury()
                        if inj and (not reason or reason == "教练决定"):
                            reason = inj["reason"]
                        suffix = f"（{reason}）" if reason else "（教练决定）"
                        text = f"开拓者本场 {score_line}。杨瀚森未出场{suffix}。"
                        if inj and inj["return_date"]:
                            text += f"伤病名单预计 {inj['return_date']} 复出。"
                        return {"text": text, "has_news": True}
                    stats = dict(zip(names, athlete.get("stats") or []))
                    return {
                        "text": (
                            f"开拓者本场 {score_line}。杨瀚森出场 {stats.get('MIN', '?')} 分钟，"
                            f"得到 {stats.get('PTS', '?')} 分、{stats.get('REB', '?')} 篮板、"
                            f"{stats.get('AST', '?')} 助攻、{stats.get('BLK', '?')} 盖帽，"
                            f"投篮 {stats.get('FG', '?')}，正负值 {stats.get('+/-', '?')}。"
                        ),
                        "has_news": True,
                    }
    inj = fetch_yang_injury()
    if inj:
        text = (f"开拓者本场 {score_line}。杨瀚森未进入本场出场名单，"
                f"伤病名单状态为{inj['status']}（{inj['reason']}），无个人数据。")
        if inj["return_date"]:
            text += f"预计 {inj['return_date']} 复出。"
        return {"text": text, "has_news": True}
    return {"text": f"开拓者本场 {score_line}。杨瀚森未进入本场出场名单，无个人数据。",
            "has_news": True}


# ---------- 中国球员海外动态（杨瀚森之外） ----------
# 用户规则（2026-12-19）：中国球员栏目不只有杨瀚森，WNBA 中国女篮
# 球员、在美高/美国职业联赛（G League、NCAA 等）的中国球员有真实
# 资讯也一并放进栏目；没有就按原规则省略，不编造、不硬凑。
# 数据源：ESPN WNBA 赛果/boxscore + WNBA/NCAA/NBA 新闻关键词筛选
# （按球员英文名匹配）+ 直播吧/虎扑/新浪体育中文新闻（按球员中文名筛选，
# 2026-12-19 用户批准接入，补美高/NCAA/WNBA 中国球员中文资讯；
# 实测两源公开页无登录可抓，见 fetch_chinese_cn_news 注释）。
# 抓不到就不放，不编造。
CHINESE_PLAYERS = [
    # (中文名, 英文名匹配词, 所属/联赛说明)
    ("李月汝", ("Li Yueru", "Yueru Li"), "WNBA达拉斯飞翼"),
    # 2026-12-21 核实：韩旭 WNBA 赛季后转战 WNBL 吉朗毒液，
    # 杨舒予 WNBL 悉尼火焰，王思雨 WNBL 墨尔本南部飞翼，
    # 张王来 WNBL 吉朗毒液；静态标注带 WNBL，分组按条目语境走
    ("韩旭", ("Han Xu", "Xu Han"), "WNBA纽约自由人/WNBL吉朗毒液"),
    ("李梦", ("Li Meng", "Meng Li"), "中国女篮"),
    ("杨舒予", ("Yang Shuyu", "Shuyu Yang"), "WNBL悉尼火焰"),
    ("王思雨", ("Wang Siyu", "Siyu Wang"), "WNBL墨尔本南部飞翼"),
    ("张王来", ("Zhang Wanglai", "Wanglai Zhang"), "WNBL吉朗毒液"),
    ("张子宇", ("Zhang Ziyu", "Ziyu Zhang"), "中国女篮"),
    ("邓雨婷", ("Deng Yuting", "Yuting Deng"), "NCAA俄克拉荷马州立大学"),
    ("冉珂嘉", ("Ran Kejia", "Kejia Ran"), "NCAA泽维尔大学"),
    ("张笑", ("Zhang Xiao", "Xiao Zhang"), "NCAA爱荷华州立大学"),
    ("王芙蕖", ("Wang Fuqu", "Fuqu Wang"), "NCAA西北大学"),
    ("邹雨霏", ("Zou Yufei", "Yufei Zou"), "NCAA达特茅斯学院"),
    ("崔永熙", ("Cui Yongxi", "Yongxi Cui"), "G League"),
    ("赵维伦", ("Zhao Weilun", "Weilun Zhao"), "NJCAA佛罗里达西南州立学院"),
    ("淡厚然", ("Dan Houran", "Houran Dan"), "NCAA夏威夷大学"),
    ("曾凡博", ("Zeng Fanbo", "Fanbo Zeng"), "G League"),
    # 2026-12-21 loomy 有、我们漏掉的海外中国球员：黄秋实日本 B 联赛
    # 30+10、林葳 NCAA 俄勒冈大学 11 分，追踪名单此前未收录
    ("黄秋实", ("Huang Qiushi", "Qiushi Huang"), "日本B联赛"),
    ("赵柏清", ("Zhao Baiqing", "Baiqing Zhao"), "日本B联赛秋田北部喜悦"),
    ("林葳", ("Lin Wei", "Wei Lin"), "NCAA俄勒冈大学"),
    # 2026-12-21 用户批准扩围，名单经当日公开报道核实
    # （2026-27 赛季 NCAA 中国球员 18 人名单：男篮 13、女篮 5；
    # 美高张懿赵杰 Wasatch Academy）。只追踪、不编造：有真实
    # 资讯才进栏目，没有就省略。庞清方因签证问题出场不明，未收录。
    ("王俊杰", ("Wang Junjie", "Junjie Wang", "Barry Wang"), "NCAA马萨诸塞大学"),
    ("张博源", ("Zhang Boyuan", "Boyuan Zhang"), "NCAA路易斯维尔大学"),
    ("郇斯楠", ("Huan Sinan", "Sinan Huan"), "NCAA普渡大学"),
    ("郇斯枫", ("Huan Sifeng", "Sifeng Huan"), "NCAA马里兰大学巴尔的摩郡分校"),
    ("朱正", ("Zhu Zheng", "Zheng Zhu"), "NCAA西卡罗来纳大学"),
    ("李信仪", ("Li Xinyi", "Xinyi Li"), "NCAA长岛大学"),
    ("于泓凯", ("Yu Hongkai", "Hongkai Yu"), "NCAA瓦尔帕莱索大学"),
    ("吴天昊", ("Wu Tianhao", "Tianhao Wu"), "NCAA密西西比河谷州立大学"),
    ("洪麦", ("Hong Mai", "Mai Hong"), "NCAA田纳西大学马丁分校"),
    ("张懿赵杰", ("Zhang Yizhaojie", "Yizhaojie Zhang"), "美高Wasatch Academy"),
]
CHINESE_NEWS_SOURCES = [
    ("WNBA", "https://site.api.espn.com/apis/site/v2/sports/basketball/wnba/news"),
    ("NCAA女篮", "https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball/news"),
    ("NCAA男篮", "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/news"),
]
WNBA_API = "https://site.api.espn.com/apis/site/v2/sports/basketball/wnba"

# ---------- 直播吧 / 虎扑 / 新浪体育中文新闻（中国球员资讯补充源） ----------
# 实测结论（2026-12-19 本地无登录抓取）：
# - 直播吧 news.zhibo8.com/nba/ 新闻列表页 200、服务端渲染，
#   标题链接形如 //news.zhibo8.com/nba/YYYY-MM-DD/<id>native.htm，
#   日期在 URL 里；中国球员（杨瀚森/韩旭/李月汝/曾凡博/赵维伦等）
#   标题覆盖好，含 WNBL/NJCAA 等 ESPN 没有的中文资讯。
# - 虎扑 voice.hupu.com/nba 与 /cba 新闻列表页 200、服务端渲染，
#   条目链接 /bbs/<id>，标题后带来源与相对时间（X小时前/X天前）；
#   /cba 频道有赵维伦（NJCAA）、曾凡博等中国球员条目。
# - 新浪体育（2026-12-19 用户批准接入）：PC 频道页 sports.sina.com.cn/nba/
#   与 basketball/nba/ 均为精选旧闻、无当日列表；手机站 sports.sina.cn/nba
#   （跳转 nba.sina.cn）200、服务端渲染当日新闻列表，标题链接形如
#   sports.sina.cn/nba/other/YYYY-MM-DD/detail-<id>.d.html，日期在 URL 里，
#   标题后带评论数与「NBA综合」分类后缀需剥离。中文编辑视角，中国球员
#   与球星原话覆盖接地气；同一批标题还供 03 联盟资讯精选（见
#   _sina_star_items）。列表只有当日约 20 条，72 小时窗口内以当日为主。
# Actions 出口 IP 为海外机房 IP，三源有被限流/拦截的可能；故短超时、
# 每源每天只请求 1 次（新浪标题列表模块级缓存，中国球员与联盟资讯
# 共用同一次请求）、失败静默回退 ESPN 源，不影响出刊。只抓公开标题，
# 不绕登录/验证码。
_CN_NEWS_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
               "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 "
               "Safari/537.36",
               "Accept-Language": "zh-CN,zh;q=0.9"}
# 中文名追踪名单：杨瀚森 + 海外中国球员（中文源按中文名匹配）
CHINESE_TRACKED_CN = [("杨瀚森", "NBA开拓者")] + [
    (cn, league) for cn, _ens, league in CHINESE_PLAYERS]
# 八卦/社媒/周边类标题不进栏目（只留比赛数据、出战状态、伤情恢复、
# 签约动态、本人表态等实质资讯）
_CN_NEWS_BAD = re.compile(
    r"社媒|晒|写真|点赞|女友|2K|海报|合影|能力值|集锦|门票|周边|"
    r"生日快乐|颜值|穿搭|发型|纹身|豪车|豪宅|"
    # 半场战报是上一场的过程帖（2026-12-21 杨瀚森条误选半场战报，
    # 挤掉了当日待命/下一场语境），不进栏目
    r"半场战报|战报-|赛前更新|前队友")
_CN_NEWS_SCORE = [
    (re.compile(r"砍下|得到|拿下|贡献|首发|出场|两双|三双|篮板|助攻|"
                r"\d+\s*分"), 30),                       # 比赛数据
    (re.compile(r"出战|缺阵|伤|恢复|复出|存疑|报销|手术"), 25),  # 状态/伤情
    (re.compile(r"签约|加盟|转会|续约|签下|合同"), 25),          # 签约动态
    (re.compile(r"谈|表示|专访|采访|回应|表态"), 15),            # 本人表态
    (re.compile(r"动态"), 10),
    (re.compile(r"低估|榜单|入选|排名|最佳阵容|全明星"), 28),  # 资讯价值条（林葳被列入低估榜）
    (re.compile(r"空砍|两双|三双"), 30),
]


def _cn_clean(text):
    text = html_lib.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    # 标题里的 🔥🏀🚨 等表情符号不上版（2026-12-21 杨瀚森条带 🔥）
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]", "", text)
    return re.sub(r"\s+", " ", text).strip()


# 汇总帖（女篮周报/留洋一览等）把多名球员多场比赛打包，拆不出
# 单场核心数据，宁缺毋滥整条不进 04（2026-12-21 按 loomy 单场
# 1-2 句口径）；单场数据条（得分/篮板/对阵结果）才入选。
_CN_NEWS_SUMMARY = re.compile(r"汇总|周报|一览|盘点|留洋球员周")


def _cn_news_item(title, source, when, link):
    """标题命中追踪球员且非八卦类时组装资讯条目，否则 None。"""
    if not title or len(title) < 8 or _CN_NEWS_BAD.search(title):
        return None
    if _CN_NEWS_SUMMARY.search(title):
        # 汇总帖例外：只涉及一名追踪球员且带单场数据（如韩旭 WNBL
        # 26分10篮板被打包进留洋汇总）时保留，核心数据拆得出来
        _hits = [cn for cn, _l in CHINESE_TRACKED_CN if cn in title]
        if not (len(_hits) == 1 and re.search(r"(?:2\d|[3-9]\d)\s*分", title)):
            return None
    hits = [(cn, league) for cn, league in CHINESE_TRACKED_CN
            if cn in title]
    if not hits:
        return None
    cn, league = hits[0]
    # 条目实际联赛语境优先于球员静态联赛（曾凡博 CBA 条、杨舒予 WNBL 条）
    league = _league_context(title) or league
    # 评分取最高类别（不叠加，避免「谈+恢复」压过当日出战状态），
    # 再加时效分：24 小时内 +20、48 小时内 +10
    score = max([w for pat, w in _CN_NEWS_SCORE if pat.search(title)]
                or [0])
    age_h = (datetime.now(timezone.utc) - when).total_seconds() / 3600
    score += 20 if age_h <= 24 else 10 if age_h <= 48 else 0
    return {"player": cn, "league": league, "source": source,
            "headline": title, "description": "", "link": link,
            "when": when, "score": score,
            "summary_cn": f"据{source}报道：{title}。"}


_ZHIBO8_TITLES_CACHE = None
_HUPU_TITLES_CACHE = None


def _fetch_zhibo8_titles():
    """直播吧 NBA 新闻标题列表（模块级缓存）：[(title, when, link)]。"""
    global _ZHIBO8_TITLES_CACHE
    if _ZHIBO8_TITLES_CACHE is not None:
        return _ZHIBO8_TITLES_CACHE
    try:
        resp = requests.get("https://news.zhibo8.com/nba/",
                            headers=_CN_NEWS_UA, timeout=20)
        resp.raise_for_status()
    except Exception:
        _ZHIBO8_TITLES_CACHE = []
        raise
    resp.encoding = resp.apparent_encoding or "utf-8"
    items, seen = [], set()
    for m in re.finditer(
            r'<a[^>]+href="((?:https?:)?//news\.zhibo8\.com/nba/'
            r'(\d{4}-\d{2}-\d{2})/[^"]+)"[^>]*>(.*?)</a>',
            resp.text, re.S):
        link, date_s, raw = m.groups()
        try:
            day = datetime.strptime(date_s, "%Y-%m-%d").date()
        except ValueError:
            continue
        title = _cn_clean(raw)
        if len(title) < 8 or title in seen:
            continue
        seen.add(title)
        when = datetime(day.year, day.month, day.day, tzinfo=BEIJING)
        items.append((title, when,
                      link if link.startswith("http") else f"https:{link}"))
    _ZHIBO8_TITLES_CACHE = items
    return items


def _fetch_zhibo8_cn_news(cutoff_date):
    """直播吧 NBA 新闻列表：按追踪球员中文名筛选标题。"""
    items = []
    for title, when, link in _fetch_zhibo8_titles():
        if when.date() < cutoff_date:
            continue
        item = _cn_news_item(title, "直播吧", when, link)
        if item:
            items.append(item)
    return items


def _fetch_hupu_titles():
    """虎扑新闻标题列表（NBA + CBA 频道，模块级缓存）。

    返回 [(title, when, link)]；单频道失败跳过该频道，两频道都失败
    且无标题时抛异常由调用方记录。标题带相对时间（X小时前/X天前）。
    """
    global _HUPU_TITLES_CACHE
    if _HUPU_TITLES_CACHE is not None:
        return _HUPU_TITLES_CACHE
    items, seen, errors = [], set(), []
    for channel in ("nba", "cba"):
        try:
            resp = requests.get(f"https://voice.hupu.com/{channel}",
                                headers=_CN_NEWS_UA, timeout=20)
            resp.raise_for_status()
            resp.encoding = resp.apparent_encoding or "utf-8"
            page = resp.text
        except Exception as e:  # noqa: BLE001
            errors.append(f"{channel}: {e}")
            log(f"虎扑新闻 {channel} 频道抓取失败，本期跳过: {e}")
            continue
        for m in re.finditer(r'<a[^>]+href="(/bbs/\d+)"[^>]*>(.*?)</a>',
                             page, re.S):
            link, raw = m.groups()
            text = _cn_clean(raw)
            tm = re.match(
                r"^(.*?)(?:虎扑篮球|虎扑|微博|X|YouTube|直播吧|新浪体育|"
                r"ESPN)\s*(\d+)\s*(分钟|小时|天)前\s*(?:\d+回复)?$", text)
            if not tm:
                continue
            title, num, unit = tm.group(1).strip(), int(tm.group(2)), tm.group(3)
            delta = {"分钟": timedelta(minutes=num),
                     "小时": timedelta(hours=num),
                     "天": timedelta(days=num)}[unit]
            when = datetime.now(timezone.utc) - delta
            if len(title) < 8 or title in seen:
                continue
            seen.add(title)
            items.append((title, when, f"https://voice.hupu.com{link}"))
    _HUPU_TITLES_CACHE = items
    if not items and errors:
        raise RuntimeError("虎扑新闻两频道均失败: " + "; ".join(errors))
    return items


def _fetch_hupu_cn_news(cutoff):
    """虎扑新闻列表（NBA + CBA 频道）：按中文名筛选中国球员资讯。"""
    items = []
    for title, when, link in _fetch_hupu_titles():
        if when < cutoff:
            continue
        item = _cn_news_item(title, "虎扑", when, link)
        if item:
            items.append(item)
    return items


_SINA_TITLES_CACHE = None


def _fetch_sina_titles():
    """新浪体育手机站 NBA 当日新闻标题列表（模块级缓存，只请求一次）。

    返回 [(title, when, link)]；失败抛异常由调用方静默跳过。
    """
    global _SINA_TITLES_CACHE
    if _SINA_TITLES_CACHE is not None:
        return _SINA_TITLES_CACHE
    try:
        resp = requests.get("https://sports.sina.cn/nba",
                            headers=_CN_NEWS_UA, timeout=20)
        resp.raise_for_status()
    except Exception:
        _SINA_TITLES_CACHE = []  # 失败也缓存，避免同一期重复等超时
        raise
    resp.encoding = "utf-8"  # 手机站为 UTF-8，apparent_encoding 会误判
    items, seen = [], set()
    for m in re.finditer(
            r'<a[^>]+href="(https?://sports\.sina\.cn/[^"]*?/'
            r'(\d{4}-\d{2}-\d{2})/detail-[^"]+)"[^>]*>(.*?)</a>',
            resp.text, re.S):
        link, date_s, raw = m.groups()
        try:
            day = datetime.strptime(date_s, "%Y-%m-%d").date()
        except ValueError:
            continue
        title = _cn_clean(raw)
        # 剥离尾部评论数与分类后缀，如「… 20 NBA综合」「… NBA综合」
        title = re.sub(r"(?:\s+\d+)?\s+(NBA综合|综合)\s*$", "", title).strip()
        title = re.sub(r"[\U0001F300-\U0001FAFF☀-➿]", "", title).strip()
        if len(title) < 8 or title in seen:
            continue
        seen.add(title)
        when = datetime(day.year, day.month, day.day, tzinfo=BEIJING)
        items.append((title, when, link.split("?")[0]))
    _SINA_TITLES_CACHE = items
    return items


def _fetch_sina_cn_news(cutoff_date):
    """新浪体育 NBA 新闻列表：按追踪球员中文名筛选标题。"""
    items = []
    for title, when, link in _fetch_sina_titles():
        if when.date() < cutoff_date:
            continue
        item = _cn_news_item(title, "新浪体育", when, link)
        if item:
            items.append(item)
    return items


def fetch_chinese_cn_news(hours=72, limit=3):
    """直播吧+虎扑+新浪体育中文新闻里的中国球员资讯（近 hours 小时）。

    每名球员只取评分最高的一条（比赛数据/出战状态优先，八卦类已
    过滤），按评分与时间排序取 limit 条。任一源失败静默跳过，
    全部失败返回 []，不影响出刊。
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    cutoff_date = (datetime.now(BEIJING) - timedelta(hours=hours)).date()
    pool = []
    for label, fn, arg in (("直播吧", _fetch_zhibo8_cn_news, cutoff_date),
                           ("虎扑", _fetch_hupu_cn_news, cutoff),
                           ("新浪体育", _fetch_sina_cn_news, cutoff_date)):
        try:
            got = fn(arg)
            pool += got
            note_source(f"{label}(中国球员)", f"抓取成功，候选{len(got)}条")
            log(f"中国球员中文新闻源 {label}：候选 {len(got)} 条"
                f"{[(i['player'], i['headline'][:24]) for i in got[:3]] if got else ''}")
        except Exception as e:  # noqa: BLE001
            note_source(f"{label}(中国球员)", f"抓取失败: {e}")
            log(f"中国球员中文新闻源 {label} 抓取失败，本期跳过: {e}")
    # 同标题去重（三源转载同一条时保留先到的直播吧版），每人一条
    best = {}
    for item in pool:
        key = item["player"]
        rank = (item["score"], item["when"])
        if key not in best or rank > (best[key]["score"], best[key]["when"]):
            best[key] = item
    items = sorted(best.values(),
                   key=lambda i: (i["score"], i["when"]), reverse=True)
    return items[:limit]


def _chinese_wnba_games(game_day):
    """WNBA 当日完赛里中国球员的 boxscore 数据。休赛期/无数据返回 []。"""
    items = []
    try:
        data = fetch_json(f"{WNBA_API}/scoreboard",
                          params={"dates": game_day.strftime("%Y%m%d")})
    except Exception as e:  # noqa: BLE001
        log(f"WNBA 赛果抓取失败，本期省略: {e}")
        return items
    wnba_players = {en: (cn, league) for cn, ens, league in CHINESE_PLAYERS
                    if league.startswith("WNBA") for en in ens}
    for event in data.get("events") or []:
        comp = (event.get("competitions") or [{}])[0]
        if not ((comp.get("status") or {}).get("type") or {}).get("completed"):
            continue
        try:
            summary = fetch_json(f"{WNBA_API}/summary",
                                 params={"event": event.get("id")})
        except Exception:  # noqa: BLE001
            continue
        for team in (summary.get("boxscore") or {}).get("players") or []:
            team_name = (team.get("team") or {}).get("displayName", "")
            for block in team.get("statistics") or []:
                names = block.get("names") or []
                for athlete in block.get("athletes") or []:
                    disp = (athlete.get("athlete") or {}).get("displayName", "")
                    if disp not in wnba_players:
                        continue
                    cn, league = wnba_players[disp]
                    if athlete.get("didNotPlay"):
                        text = f"{cn}（{league}）本场未出场。"
                    else:
                        stats = dict(zip(names, athlete.get("stats") or []))
                        text = (f"{cn}（{league}）本场出场 {stats.get('MIN', '?')} 分钟，"
                                f"得到 {stats.get('PTS', '?')} 分、{stats.get('REB', '?')} 篮板、"
                                f"{stats.get('AST', '?')} 助攻。")
                    items.append({"player": cn, "league": league, "source": "WNBA赛果",
                                  "headline": "", "description": "",
                                  "summary_cn": text})
    return items


def yang_cn_context():
    """中文源里杨瀚森的人味上下文标题（主帅评价/时隔复出/队记表态）。

    杨瀚森本场已有数据时中文新闻条会被去重跳过，主帅盛赞传球这类
    上下文随之丢失（2026-12-22 loomy 有、我们没有）。单独扫标题
    缓存取一条最有信息量的，取不到返回空串，不编造。"""
    best, best_score = "", -1
    for fn in (_fetch_zhibo8_titles, _fetch_hupu_titles, _fetch_sina_titles):
        try:
            titles = fn()
        except Exception:  # noqa: BLE001
            continue
        for title, _when, _link in titles:
            if "杨瀚森" not in title or _CN_NEWS_BAD.search(title):
                continue
            score = 0
            for pat, w in ((r"主帅|诺里|盛赞|夸|称赞", 30),
                           (r"时隔\d+天|复出", 25),
                           (r"队记|拓记|球迷|网友", 15),
                           (r"传球|妙传", 15)):
                if re.search(pat, title):
                    score += w
            if score > best_score and score >= 15:
                best, best_score = title, score
    return best


def fetch_chinese_players(game_day, hours=72, limit=4, yang_has_news=False):
    """中国球员当日资讯：WNBA 赛果 + 直播吧/虎扑/新浪体育中文新闻 + ESPN 新闻。

    只放真实抓到的资讯（近 hours 小时），抓不到返回 []，栏目按原
    规则省略。合并去重：WNBA boxscore 数据优先，其次中文新闻
    （含杨瀚森，他本比赛日已有出场/伤情消息时不重复放中文新闻条），
    ESPN 英文新闻补位；同一球员只放一条。失败不影响出刊。
    """
    items = _chinese_wnba_games(game_day)
    for item in fetch_chinese_cn_news(hours=hours, limit=limit + 3):
        if yang_has_news and item["player"] == "杨瀚森":
            continue  # 杨瀚森本日消息已由 yang 板块覆盖，不重复
        items.append(item)
    seen_headlines = {i["headline"] for i in items if i.get("headline")}
    seen_players = {i["player"] for i in items}
    espn_items = []
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    sources = list(CHINESE_NEWS_SOURCES)
    articles_by_source = []
    for label, url in sources:
        try:
            data = fetch_json(url, params={"limit": 50})
            articles_by_source.append((label, data.get("articles") or []))
        except Exception as e:  # noqa: BLE001
            log(f"中国球员资讯源 {label} 抓取失败，本期跳过: {e}")
    nba_articles = fetch_news_articles()
    if nba_articles:
        articles_by_source.append(("NBA", nba_articles))
    for label, articles in articles_by_source:
        for article in articles:
            headline = article.get("headline", "")
            description = article.get("description", "")
            if (not headline or headline in seen_headlines
                    or _CN_NEWS_SUMMARY.search(headline)):
                continue
            try:
                when = datetime.strptime(article.get("published", ""),
                                         "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if when < cutoff:
                continue
            text = f"{headline} {description}"
            for cn, ens, league in CHINESE_PLAYERS:
                if cn in seen_players:
                    continue  # 已有 boxscore/中文新闻条，同一球员不重复
                if any(re.search(rf"\b{re.escape(en)}\b", text) for en in ens):
                    seen_headlines.add(headline)
                    seen_players.add(cn)
                    espn_items.append({
                        "player": cn, "league": league,
                        "source": f"ESPN {label}",
                        "headline": headline, "description": description,
                        "summary_cn": (f"据 ESPN {label} 报道，{cn}（{league}）有新动态，"
                                       "具体细节以 ESPN 原文为准。"),
                    })
                    break
    # 女篮/WNBL 条优先保位（韩旭26+10曾被 NCAA 数据条挤掉）
    items.sort(key=lambda i: (0 if re.search(r"WNBL|WNBA|女篮", i.get("league", "") + i.get("headline", "")) else 1,))
    items = (items + espn_items)[:limit]
    log(f"中国球员资讯：{len(items)} 条"
        f"{[(i['player'], i['source']) for i in items] if items else ''}")
    return items


def chinese_has_news(data):
    """中国球员栏目判定：杨瀚森或任一海外中国球员有当日资讯即出现。"""
    return bool(data["yang"]["has_news"] or data.get("chinese_players"))


def _league_context(text):
    """从条目文本判定实际联赛语境，判定不了返回 None。

    球员静态所属联赛不可靠：曾凡博静态标 G League，但「常规赛第15轮
    最佳阵容」是 CBA 语境（2026-12-20 误分到 NCAA · 校园与青年赛场）；杨舒予
    静态标中国女篮，条目实际是 WNBL。顺序：具体联赛（WNBL/WCBA）先于
    易混淆的 WNBA/CBA，CBA 语境先于标题里可能误带的【G League】标签。
    """
    t = text or ""
    if re.search(r"(?<![A-Za-z])WNBL(?![A-Za-z])", t, re.IGNORECASE):
        return "WNBL"
    if re.search(r"(?<![A-Za-z])WCBA(?![A-Za-z])", t, re.IGNORECASE):
        return "WCBA"
    if (re.search(r"(?<![A-Za-z])CBA(?![A-Za-z])", t, re.IGNORECASE)
            or re.search(r"常规赛第\d+轮|第\d+轮最佳阵容", t)):
        return "CBA"
    if re.search(r"(?<![A-Za-z])WNBA(?![A-Za-z])", t, re.IGNORECASE):
        return "WNBA"
    if re.search(r"B联赛|日本B|海外联赛", t):
        return "海外联赛"
    if re.search(r"(?<![A-Za-z])(?:NJCAA|NCAA)(?![A-Za-z])|美高|大学", t, re.IGNORECASE):
        return "NCAA"
    if re.search(r"G\s*League|发展联盟", t, re.IGNORECASE):
        return "G League"
    if re.search(r"(?<![A-Za-z])NBA(?![A-Za-z])", t, re.IGNORECASE):
        return "NBA"
    return None


def chinese_group(league, text=""):
    """中国球员子标题分组：先按条目实际联赛语境，再按球员静态联赛。

    拿不准用中性名（如静态「中国女篮」且条目无联赛语境 ->「女篮
    动态」），不错标 WNBA/NCAA。
    """
    league = league or ""
    ctx = _league_context(text) or _league_context(league)
    if ctx == "WNBL":
        return "WNBL · 海外女篮"
    if ctx == "WCBA":
        return "WCBA · 国内联赛"
    if ctx == "CBA":
        return "CBA · 国内联赛"
    if ctx == "WNBA":
        return "WNBA · 海外女篮"
    if ctx == "海外联赛":
        return "海外联赛"
    if ctx in ("NCAA", "G League"):
        return "NCAA · 校园与青年赛场"
    if ctx == "NBA":
        return "NBA 赛场"
    if "女篮" in league:
        return "女篮动态"
    return "NBA 赛场"


SEC4_GROUPS = ("NBA 赛场", "海外联赛", "WNBA · 海外女篮",
               "WNBL · 海外女篮", "女篮动态", "NCAA · 校园与青年赛场",
               "CBA · 国内联赛", "WCBA · 国内联赛")


def normalize_sec4_paras(paras, data):
    """sec4 段落规范化：分组按球员所属联赛强制归位、补来源标注。

    LLM 写的【分组】前缀不可靠（2026-12-20 曾凡博条分组疑似错位、
    条目缺来源标注）：只要段落提到追踪球员，就按该球员联赛定分组，
    并在缺来源时按资讯条目的 source 补「（来源：X）」。
    """
    league_of = {cn: league for cn, _, league in CHINESE_PLAYERS}
    source_of = {i["player"]: i.get("source") or ""
                 for i in (data.get("chinese_players") or [])}
    # 条目原文（标题+摘要）供联赛语境判定：LLM 转述可能丢掉 WNBL/CBA
    # 等语境词，原文里还在
    item_text_of = {i["player"]: f"{i.get('headline', '')} "
                    f"{i.get('summary_cn', '')}"
                    for i in (data.get("chinese_players") or [])}
    out = []
    for para in paras or []:
        para = re.sub(r"（COACH'S DECISION）", "（教练决定）", para,
                      flags=re.IGNORECASE)
        m = re.match(r"【([^】]+)】\s*(.*)", para, re.DOTALL)
        body = m.group(2) if m else para
        body = re.sub(r"^【[^】]{2,20}】\s*", "", body)
        body = re.sub(r"(据[^，。]{1,12}报道：)【[^】]{2,20}】\s*",
                      r"\1", body)
        # 提到的追踪球员（长名优先），决定分组与来源
        mentioned = [cn for cn in sorted(league_of, key=len, reverse=True)
                     if cn in body]
        if mentioned:
            group = chinese_group(
                league_of[mentioned[0]],
                f"{body} {item_text_of.get(mentioned[0], '')}")
        elif m and m.group(1).strip() in SEC4_GROUPS:
            group = m.group(1).strip()
        else:
            group = "NBA 赛场"
        # 来源标注：正文已写「据X报道/来源：X」则不重复补
        src = source_of.get(mentioned[0], "") if mentioned else ""
        if "杨瀚森" in body and group == "NBA 赛场":
            src = src or "ESPN比赛数据"
        if src and not re.search(r"来源[:：]|据[^，。]{1,12}报道", body):
            body = body.rstrip("。") + f"。（来源：{src}）"
        out.append(f"【{group}】{body}")
    # 按分组顺序排（NBA -> WNBA -> NCAA · 校园与青年赛场），组内保持原序
    order = {g: i for i, g in enumerate(SEC4_GROUPS)}
    out.sort(key=lambda p: order.get(
        re.match(r"【([^】]+)】", p).group(1), 99))
    return out


# 卡04 篇幅分级（借鉴 loomy）：杨瀚森 2-3 句；WNBA/海外女篮 1-2 句
# 只报核心数据与纪录不展开过程；其他中国球员精简（≤2 句）。
SEC4_WOMEN_GROUPS = ("WNBA · 海外女篮", "WNBL · 海外女篮",
                     "女篮动态", "WCBA · 国内联赛")


def _sentence_count(text):
    """句数：按句末标点计，来源标注（来源：X）不计句。"""
    t = re.sub(r"（来源：[^）]*）", "", text or "")
    return len([s for s in re.split(r"[。！？!?]", t) if s.strip()])


def _trim_sentences(text, max_sentences):
    """截到最多 max_sentences 句，保留尾部来源标注。"""
    m = re.search(r"（来源：[^）]*）\s*$", text or "")
    suffix = m.group(0) if m else ""
    body = (text[:m.start()] if m else text or "").strip()
    parts = [s for s in re.split(r"(?<=[。！？!?])", body) if s.strip()]
    if len(parts) <= max_sentences:
        return text
    return "".join(parts[:max_sentences]).rstrip() + suffix


def sec4_length_ok(paras):
    """卡04 篇幅分级校验：杨瀚森段 ≤3 句（全段合计），女篮/其他 ≤2 句/段。"""
    yang_sentences = 0
    for para in paras or []:
        m = re.match(r"【([^】]+)】\s*(.*)", para, re.DOTALL)
        group, body = (m.group(1), m.group(2)) if m else ("", para)
        n = _sentence_count(body)
        if "杨瀚森" in body:
            yang_sentences += n
            if yang_sentences > 3:
                return False
        elif group in SEC4_WOMEN_GROUPS or n > 2:
            if n > 2:
                return False
    return True


def trim_sec4_paras(paras):
    """模板 sec4 篇幅分级截断：女篮/其他段 ≤2 句，杨瀚森段合计 ≤3 句。"""
    out, yang_left = [], 3
    for para in paras or []:
        m = re.match(r"【([^】]+)】\s*(.*)", para, re.DOTALL)
        if not m:
            out.append(para)
            continue
        group, body = m.group(1), m.group(2)
        if "杨瀚森" in body:
            body = _trim_sentences(body, max(1, yang_left))
            yang_left -= _sentence_count(body)
        else:
            body = _trim_sentences(body, 2)
        out.append(f"【{group}】{body}")
    return out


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


def fetch_injuries(hours=72, limit=40):
    """近 hours 小时内更新的伤病动态（已中文化）。失败返回 None。
    返回的是候选池，真正上版前由 major_injuries 过滤。"""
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


# 重大伤病判定：用户明确不想看伤病罗列（2026-12-19），联盟资讯里
# 最多保留 1-2 条真正重大的球星伤病（明星球员长期缺阵/赛季报销级），
# 普通伤病一条不列。杨瀚森本人伤情只进中国球员板块，不进这里。
SEVERE_INJURY_WORDS = ("手术", "跟腱", "骨折", "脑震荡")


def major_injuries(injuries, cap=2):
    """从伤病候选池里只挑重大球星伤病，最多 cap 条。

    标准（代码层过滤，不靠 LLM 自觉）：球员在中文名映射表内（有知名度）
    且状态为缺阵，且预计复出在 14 天以后，或伤情含手术/跟腱/骨折/脑震荡
    等重伤关键词。按预计复出日远近排序。injuries 为 None 时原样返回。
    """
    if injuries is None:
        return None
    known = set(PLAYER_CN.values())
    today = datetime.now(timezone.utc).date()
    picked = []
    for inj in injuries:
        if inj["player"] == "杨瀚森" or inj["player"] not in known:
            continue
        if inj["status"] != "缺阵":
            continue
        ret = inj.get("return_date") or ""
        long_term = False
        try:
            long_term = (datetime.strptime(ret, "%Y-%m-%d").date() - today).days >= 14
        except ValueError:
            pass
        severe = any(w in (inj.get("reason") or "") for w in SEVERE_INJURY_WORDS)
        if long_term or severe:
            picked.append((ret or "9999-12-31", inj))
    picked.sort(key=lambda x: x[0], reverse=True)
    out = [inj for _, inj in picked[:cap]]
    log(f"伤病过滤：候选 {len(injuries)} 条，重大球星伤病保留 {len(out)} 条"
        f"（上限 {cap}，普通伤病不列）。")
    return out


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


_NEWS_CACHE = None


def fetch_news_articles():
    """ESPN 新闻列表（进程内缓存，交易/球星/话题分类共用一次抓取）。失败返回 None。"""
    global _NEWS_CACHE
    if _NEWS_CACHE is not None:
        return _NEWS_CACHE
    try:
        data = fetch_json(NEWS_URL, params={"limit": 50})
    except Exception as e:  # noqa: BLE001
        log(f"新闻抓取失败，本期省略新闻类板块: {e}")
        return None
    _NEWS_CACHE = data.get("articles") or []
    return _NEWS_CACHE


def fetch_trades(hours=48, limit=5):
    """交易/签约消息，区分官宣与传闻，附中文转述。失败返回 None。宁缺毋滥。"""
    articles = fetch_news_articles()
    if articles is None:
        return None
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    items = []
    for article in articles:
        headline = article.get("headline", "")
        description = article.get("description", "")
        categories = " ".join(
            c.get("description", "") for c in article.get("categories") or []
        ).lower()
        if ("fantasy" in categories or not TRADE_KEYWORDS.search(headline)
                or is_generic_roundup_headline(headline)):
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
            "subhead": news_subhead(headline, description, "交易"),
            "source": "ESPN",
            "summary_cn": trade_summary_cn(headline, description, label),
        })
    # 具体消息优先，汇总盘点靠后；同类按时间倒序
    items.sort(key=lambda x: (x["roundup"], -x["when"].timestamp()))
    return items[:limit]


# ---------- 球星资讯 / 球迷话题（少比赛日填补篇幅） ----------
# 用户规则：比赛场次少或没有（季后赛间隙/休赛期）时，增加球星相关
# 资讯（代言变动、中国行等）与国内大V言论话题，整体篇幅保持不变。
# 来源评估：ESPN 新闻接口在 GitHub Actions 可稳定抓取，球星资讯从
# 其中分类筛选（排除 fantasy、集锦、赛前预告、赛后战报类）；
# 国内大V言论（微博/X）需登录且反爬，Actions 环境无法稳定抓取，
# 不硬上、不编造引语——改为两条真实来源：① ESPN 话题类报道
# （球迷/舆论反应）编辑转述并标明；② 可选环境变量 NEWS_RSS_URLS
# （逗号分隔的公开 RSS，如自建 RSSHub 的大V/媒体订阅），配了才抓，
# 条目标注来源名。抓不到就宁缺毋滥。

STAR_KEYWORDS = re.compile(
    r"\b(endorse|endorsement|sneaker|shoe deal|signature shoe|apparel|"
    r"brand deal|partnership|china|chinese|tour|camp|foundation|charity|"
    r"business|commercial|advertis\w*|jersey sales|all-star voting|"
    r"hall of fame|retire|retirement|documentary|podcast|fined|fine|"
    r"suspend\w*|expansion|preseason games|overseas|global games|"
    r"mvp|award|milestone|all-star|comeback|record-breaking|historic)\b",
    re.IGNORECASE,
)
TEAM_KEYWORDS = re.compile(
    r"\b(head coach|coach|general manager|front office|ownership|owner|"
    r"arena|stadium|jersey|uniform|rebrand|relocat\w*|expansion|"
    r"draft lottery|salary cap|luxury tax|training camp|preseason|"
    r"schedule release|christmas day|all-star weekend|play-in|"
    r"retire.*jersey|jersey retirement|banner|championship parade)\b",
    re.IGNORECASE,
)
TOPIC_KEYWORDS = re.compile(
    r"\b(reacts|reaction|reactions|social media|twitter|fans|viral|"
    r"debate|buzz|meme|troll\w*)\b",
    re.IGNORECASE,
)
# 非资讯类标题模式：集锦、赛前预告、赛后战报（比分型）、榜单盘点。
# 赛后战报句式（战胜/险胜/准三双帮助类 recap）必须过滤——联盟资讯只留
# 场外动态，2026-12-19 曾把战报标题误标「传闻」上版。
NON_NEWS_PATTERNS = re.compile(
    r"(game highlights|highlights$|\bvs\.?\b|takes on|visits|faces|hosts|"
    r"following|looks to|aims|seeks|rankings|fantasy|bets to make|"
    r"scores \d+|drops \d+|pours in|rout|beat the|beats|rally to beat|"
    r"\b(beat|defeated|topped|edged|routed|downed|outlasted)\b|"
    r"top the|edge the|edges|defeat|defeats|downs|hold off|holds off|"
    r"triple-double|double-double|near triple|"
    r"help(s|ed)? .{0,40}\b(beat|win|defeat|top|edge)\b|"
    r"lead(s)? .{0,40}\b(past|over|to (a )?win)\b|"
    r"win over|victory over|comeback win|game-winner|buzzer|"
    r"preview|what to watch|power rankings)",
    re.IGNORECASE,
)
# 中文战报句式（LLM 写进 sec3 的条目过滤用）
RECAP_CN_PATTERNS = re.compile(
    r"(准三双|三双).{0,6}(帮助|率队|带领)|"
    r"(帮助|率领|带领).{0,12}(战胜|击败|险胜|大胜|逆转)|"
    r"(战胜|险胜|大胜|击败|逆转了|绝杀)")

# 泛泛汇总/roundup 帖（2026-12-20「NBA buzz: Latest on trades, news,
# roster moves and intel...」被当话题条上版）：没有具体人物/事件，
# 不进 03。trade grades 是具体交易评级，不在此列。
GENERIC_ROUNDUP_PATTERNS = re.compile(
    r"(\bnba buzz\b|\blatest on\b|\brumor mill\b|\broundup\b|"
    r"\btrade tracker\b|\broster moves and intel\b|"
    r"\beverything you need to know\b|\bwhat we know\b|"
    r"交易汇总|动态汇总|新闻汇总|汇总帖|盘点帖)",
    re.IGNORECASE)


def is_generic_roundup_headline(headline):
    """泛泛的汇总/roundup 类标题（中英文）返回 True。"""
    return bool(GENERIC_ROUNDUP_PATTERNS.search(headline or ""))


def sec3_item_ok(item):
    """03 条目校验：[标签] 中文小标题：内容（来源：X）。

    2026-12-20 两条坏条目都漏过旧校验（只要求半数条目有小标题冒号，
    「NBA buzz：」也算结构）：现逐条要求小标题为中文表述（英文缩写
    NBA/MVP 等除外）、正文非大段英文、带来源标注、非汇总帖措辞。
    """
    m = re.match(r"\[(官宣|传闻|伤病|球星·官宣|球星·传闻|话题|"
                 r"球队·官宣|球队·传闻)\]\s*([^：:]{2,20})[：:]\s*(.+)",
                 item or "", re.DOTALL)
    if not m:
        return False
    subhead, body = m.group(2).strip(), m.group(3)
    if english_heavy(subhead) or english_heavy(item):
        return False
    # 小标题须有中文（纯英文小标题如「NBA buzz」不合格；「MVP动态」合格）
    if not re.search(r"[\u4e00-\u9fff]", subhead):
        return False
    if is_generic_roundup_headline(item):
        return False
    return bool(re.search(r"来源[:：]|据[^，。]{1,12}报道", body))


def news_subhead(headline, description, kind):
    """03 条目加粗小标题：人物/球队 + 动态类型，如「伦纳德的膝盖」式
    短标题的模板近似——用涉及人物或球队名打头，不编造细节。"""
    text = f"{headline} {description}"
    players = players_mentioned(text, limit=1)
    teams = teams_mentioned(text)
    who = players[0] if players else (teams[0] if teams else "联盟")
    if kind == "话题":
        return f"{who}话题"
    if kind == "球队":
        return f"{who}动态"
    type_cn = next((cn for pat, cn in STAR_TYPE_CN if pat.search(text)), "")
    short = type_cn.split("/")[0].replace("动态", "").strip()
    return f"{who}{short}" if short else f"{who}动态"
STAR_TYPE_CN = [
    (re.compile(r"endorse|sneaker|shoe|apparel|brand deal|partnership|"
                r"commercial|advertis", re.I), "代言/商业合作动态"),
    (re.compile(r"china|chinese|tour|camp|overseas|global games|"
                r"preseason games", re.I), "中国行/海外活动相关动态"),
    (re.compile(r"foundation|charity", re.I), "公益慈善动态"),
    (re.compile(r"fined|fine|suspend", re.I), "联盟处罚动态"),
    (re.compile(r"expansion", re.I), "联盟扩军动态"),
    (re.compile(r"hall of fame|retire", re.I), "名人堂/退役相关动态"),
    (re.compile(r"documentary|podcast", re.I), "纪录片/播客等场外动态"),
    (re.compile(r"jersey sales|all-star voting", re.I), "球衣销量/全明星票选动态"),
]


def players_mentioned(text, limit=3):
    """新闻文本里出现的球员中文名（按映射表长词优先匹配）。"""
    found = []
    for en, cn in sorted(PLAYER_CN.items(), key=lambda kv: -len(kv[0])):
        if cn in found:
            continue
        if re.search(rf"\b{re.escape(en)}\b", text):
            found.append(cn)
            if len(found) >= limit:
                break
    return found


def star_summary_cn(headline, description, label, kind):
    """模板模式球星/话题资讯中文转述句：只转述类型与涉及人物/球队，
    不编造细节；具体内容以 ESPN 原文为准（LLM 模式会翻译全文要点）。"""
    text = f"{headline} {description}"
    players = players_mentioned(text)
    teams = teams_mentioned(text)
    who = "、".join(players) or ("、".join(teams[:2]) + "相关" if teams else "联盟")
    if kind == "话题":
        return (f"ESPN 报道了围绕{who}的球迷/舆论话题，国内球迷圈也在热议；"
                "本条为编辑转述，不冒充大V原话，具体以 ESPN 原文为准。")
    if kind == "球队":
        return (f"据 ESPN 报道，{who}有球队动态更新，目前标注为「{label}」，"
                "具体细节以 ESPN 原文与球队官方发布为准。")
    type_cn = next((cn for pat, cn in STAR_TYPE_CN if pat.search(text)),
                   "场外资讯动态")
    return (f"据 ESPN 报道，{who}有{type_cn}，目前标注为「{label}」，"
            "具体细节以 ESPN 原文与官方发布为准。")


# 新浪标题进 03 联盟资讯的精选规则：只留重要球队/球星场外动态，
# 过滤赛后战报、国内联赛（CBA/WCBA 等非 NBA）、八卦周边。
_SINA_STAR_KW = re.compile(
    r"交易|签约|续约|合同|加盟|转会|买断|裁掉|解雇|下课|聘任|主帅|"
    r"教练|管理层|总经理|老板|收购|市值|扩军|球馆|球衣|退役|名人堂|"
    r"代言|中国行|全明星|处罚|罚款|禁赛|调查|官宣|官方|宣布|"
    r"首轮|选秀|状元|MVP|奖项|入选|伤停|手术|报销|复出|"
    r"里程碑|历史第|超越|道歉|回应|直言|坦言|表态|伤病报告|"
    r"出战成疑|确定出战|缺阵|回归|伤缺|扭伤|骨挫伤|评估|空缺|"
    r"内部|气氛紧张|不愿解雇|交易市场|报价|收购方案|扩军")
_SINA_TEAM_KW = re.compile(
    r"解雇|下课|聘任|主帅|教练|管理层|总经理|老板|收购|市值|扩军|"
    r"球馆|球衣|球队|官方宣布|官宣")
_SINA_NON_NBA = re.compile(
    r"CBA|WCBA|NBL|同曦|英励|篮协|中国男篮|中国女篮|国足|中超|"
    r"胜负彩|竞彩|赔率|盘口|"
    # 国内联赛球队加盟/动态不进 NBA 联盟资讯（2026-12-21「宁波男篮
    # 官方：刘懿霆正式加盟」误入 03，旧过滤只认 CBA 字样）
    r"宁波男篮|新疆男篮|浙江男篮|广东男篮|辽宁男篮|北京男篮|"
    r"上海男篮|山东男篮|山西男篮|青岛男篮|深圳男篮|广州男篮|"
    r"北控男篮|吉林男篮|天津男篮|江苏男篮|福建男篮|四川男篮|"
    r"南京男篮|宁波队|男篮官方|女篮官方|"
    # 标题党/调侃帖（「俄克拉荷马的悲惨世界！教练比球员还多」）
    r"悲惨世界|太惨了|教练比球员还多|薪资专家|知名梗|调侃")
_SINA_RECAP = re.compile(
    r"砍下|狂砍|得到\d+分|拿下\d+分|贡献\d+分|\d+分\d+板|"
    r"战胜|击败|险胜|大胜|逆转|绝杀|不敌|负于|连败|连胜|连克|"
    r"轻取|力克|半场战报|战报-|三双|两双|准绝杀|压哨")


def _cn_star_score(title):
    """03 中文条重要性分：伤病/合同/交易/里程碑/管理层优先，
    「谈/表示」类日常表态降权。2026-12-21 旧逻辑只按时间取前几条，
    新浪的标题党与日常表态挤掉了直播吧的恩比德伤情、Stein 合同
    空缺等重要条目。"""
    score = 0
    for pat, w in (
            (r"解约|终止合作|终止代言|分道扬镳", 95),       # 耐克解约杜兰特级
            (r"赛季报销|十字韧带|跟腱断裂|韧带撕裂", 92),   # 米切尔双韧带级
            (r"第\d{3,4}记三分|3000记|里程碑|历史第\d|队史第\d", 88),
            (r"交易升温|最为积极|积极追求|报价.*首轮|两个首轮", 78),
            (r"伤缺|扭伤|骨挫伤|手术|报销|一周后.*评估|重新评估", 55),
            (r"合同空缺|正式合同|交易市场|报价|收购|扩军|市值", 62),
            (r"解雇|下课|聘任|主帅|管理层|内部气氛|不愿解雇", 48),
            (r"里程碑|历史第|超越.*队史|队史.*第", 42),
            (r"签约|续约|加盟|转会|买断|裁掉|官宣|官方宣布", 38),
            (r"处罚|罚款|禁赛|调查|退役|名人堂|全明星", 34),
            (r"Stein|Amick|Shams|Woj|名记|队记", 14),
            (r"缺阵|出战成疑|伤病报告|复出|回归", 22),
            (r"代言|中国行|签约.*品牌|品牌.*签约", 60),
            (r"谈|表示|直言|坦言", -22),
            (r"心碎|痛苦倒地|狂笑|嘲讽|震撼", -24),
            (r"为何|若无|会是多少|假如", -45),  # 假设分析帖不是大事本身  # 煽情/调侃帖
            (r"^[^：:]{2,6}：.*全明星球员", -18),  # 教练日常夸人
            (r"旧将|回忆|此前|曾考虑|以前", -16),
            (r"预警", -6)):
        if re.search(pat, title):
            score += w
    if any(len(cn) >= 2 and cn in title
           for cn in set(PLAYER_CN.values())):
        score += 10  # 涉及知名球星
    return score


def _cn_subhead(title, who):
    """03 小标题：人物+事件，不截断成「克莱距300」式半截话。"""
    for pat, fmt in (
            (r"里程碑", "{who}里程碑"),
            (r"伤缺|扭伤|骨挫伤|缺阵|评估", "{who}伤情"),
            (r"合同空缺|正式合同", "合同空缺"),
            (r"内部|气氛紧张|不愿解雇|解雇|下课", "{who}内部动态"),
            (r"收购|扩军", "收购与扩军"),
            (r"交易市场|报价", "{who}交易动态"),
            (r"解约|终止合作", "{who}代言解约"),
            (r"赛季报销|十字韧带", "{who}赛季报销"),
            (r"第\d+记三分|3000", "{who}里程碑"),
            (r"签约|续约|加盟", "{who}签约动态")):
        if re.search(pat, title):
            return fmt.format(who=who or "联盟")
    if who:
        return f"{who}动态"
    seg = re.split(r"[：:！!]", title)
    head = (seg[1] if len(seg) > 1 and len(seg[0]) <= 8 else seg[0]).strip()
    return head[:12] or "联盟动态"


def _cn_star_items(source, titles, cutoff):
    """中文标题里精选的球队/球星动态（03 联盟资讯中文源）。

    与 ESPN 源同一精选标准：命中重要关键词、非战报/非国内联赛/非八卦
    才入选，宁缺毋滥；官宣/传闻按标题措辞标注。中文源优先入桶，
    ESPN 只补位（2026-12-21 用户反馈英文太多后强化）。
    """
    star, team = [], []
    for title, when, link in titles:
        if when < cutoff:
            continue
        if (_SINA_NON_NBA.search(title) or _SINA_RECAP.search(title)
                or RECAP_CN_PATTERNS.search(title)
                or _CN_NEWS_BAD.search(title)
                or re.search(r"你认为|你觉得|会签哪个|哪个品牌|投票|"
                             r"选哪个|哪家品牌|互动话题", title)
                or re.search(r"采访|完整版|赛后|登机照|晒照", title)
                or english_heavy(title)
                or is_generic_roundup_headline(title)
                or not _SINA_STAR_KW.search(title)):
            continue
        if any(cn in title for cn, _league in CHINESE_TRACKED_CN):
            continue  # 中国球员资讯归 04 板块，不在 03 重复
        label = ("官宣" if re.search(r"官宣|官方|宣布|确认|解约|终止合作|"
                                     r"赛季报销|正式签约", title)
                 and not re.search(r"美媒|曝|传闻|考虑|可能|或将|有望", title)
                 else "传闻")
        kind = "球队" if _SINA_TEAM_KW.search(title) else "球星"
        who_cands = [(title.index(cn), cn)
                     for cn in set(PLAYER_CN.values())
                     if len(cn) >= 2 and cn in title]
        who = min(who_cands)[1] if who_cands else ""
        if not who:  # 无球星名时用球队名作小标题主语（骑士内部动态）
            team_cands = [(title.index(cn), cn)
                          for cn in set(TEAM_CN.values()) if cn in title]
            who = min(team_cands)[1] if team_cands else ""
        item = {"when": when, "label": label, "kind": kind,
                "headline": title, "description": "",
                "keyword_hit": True, "subhead": _cn_subhead(title, who),
                "source": source, "score": _cn_star_score(title),
                "summary_cn": f"据{source}报道：{title}。"}
        (team if kind == "球队" else star).append(item)
    # 重要性优先、时间次之；候选池放大，跨源合并时再统一排序截断
    star.sort(key=lambda x: (-x["score"], -x["when"].timestamp()))
    team.sort(key=lambda x: (-x["score"], -x["when"].timestamp()))
    return star[:8], team[:6]


def _sina_star_items(cutoff):
    """新浪体育中文动态（03）；失败静默返回空桶并记录源状态。"""
    try:
        titles = _fetch_sina_titles()
    except Exception as e:  # noqa: BLE001
        note_source("新浪体育(联盟资讯)", f"抓取失败: {e}")
        log(f"新浪体育标题抓取失败，本期跳过该源: {e}")
        return [], []
    star, team = _cn_star_items("新浪体育", titles, cutoff)
    note_source("新浪体育(联盟资讯)",
                f"标题{len(titles)}条，候选球星{len(star)}/球队{len(team)}条")
    log(f"新浪体育联盟资讯候选：球星 {len(star)} 条、球队 {len(team)} 条"
        f"{[i['headline'][:24] for i in (star + team)[:3]]}")
    return star, team


def _zhibo8_hupu_star_items(cutoff):
    """直播吧/虎扑中文动态（03 补充源，与中国球员资讯共用标题缓存）。"""
    star, team = [], []
    for source, fn in (("直播吧", _fetch_zhibo8_titles),
                       ("虎扑", _fetch_hupu_titles)):
        try:
            titles = fn()
        except Exception as e:  # noqa: BLE001
            note_source(f"{source}(联盟资讯)", f"抓取失败: {e}")
            log(f"{source}联盟资讯标题抓取失败，本期跳过该源: {e}")
            continue
        s_items, t_items = _cn_star_items(source, titles, cutoff)
        note_source(f"{source}(联盟资讯)",
                    f"标题{len(titles)}条，候选球星{len(s_items)}/球队{len(t_items)}条")
        log(f"{source}联盟资讯候选：球星 {len(s_items)} 条、球队 {len(t_items)} 条")
        star += s_items
        team += t_items
    return star, team


def fetch_star_news(hours=72, limit=10):
    """联盟资讯精选：重要球队动态 + 球星动态 + 话题类报道。

    用户规则（2026-12-19）：联盟资讯不以「交易传闻」为纲，只选取比较
    重要的球队与球星信息资讯，宁缺毋滥——球星/球队条必须命中关键词
    （代言、中国行、处罚、扩军、教练/管理层、球馆、球衣等）才入选，
    普通新闻不凑数。交易类由 fetch_trades 单独处理后并入同一板块。
    返回 {"star": [...], "team": [...], "topic": [...]}，每条含
    label（官宣/传闻）、headline/description、summary_cn。
    ESPN 与新浪两源都无内容才返回 None。
    """
    articles = fetch_news_articles()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    star, team, topic = [], [], []
    # 中文源（新浪/直播吧/虎扑）先行入桶，ESPN 只补位；ESPN 接口
    # 失败时中文源仍可独立支撑 03 板块。2026-12-20 新浪条目未入选：
    # 旧排序按时间倒序，ESPN 精确时间戳压过新浪的当日零点时间，
    # 中文条沉底；现改为中文源优先排序（见下方 sort）。
    sina_star, sina_team = _sina_star_items(cutoff)
    cn_star, cn_team = _zhibo8_hupu_star_items(cutoff)
    star += sina_star + cn_star
    team += sina_team + cn_team
    if articles is None:
        if not (star or team):
            return None
        articles = []
    for article in articles:
        headline = article.get("headline", "")
        description = article.get("description", "")
        categories = " ".join(
            c.get("description", "") for c in article.get("categories") or []
        ).lower()
        if ("fantasy" in categories or NON_NEWS_PATTERNS.search(headline)
                or is_generic_roundup_headline(headline)):
            continue
        if TRADE_KEYWORDS.search(headline):
            continue  # 交易类已在 fetch_trades 处理，避免重复
        try:
            when = datetime.strptime(article.get("published", ""),
                                     "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if when < cutoff:
            continue
        text = f"{headline} {description}"
        label = ("官宣" if OFFICIAL_MARKERS.search(text)
                 and not RUMOR_MARKERS.search(headline) else "传闻")
        if TOPIC_KEYWORDS.search(headline):
            kind, bucket = "话题", topic
        elif TEAM_KEYWORDS.search(text) and not STAR_KEYWORDS.search(text):
            kind, bucket = "球队", team
        elif STAR_KEYWORDS.search(text):
            kind, bucket = "球星", star
        else:
            continue  # 非重要动态不入选，宁缺毋滥
        bucket.append({
            "when": when, "label": label, "kind": kind,
            "headline": headline, "description": description,
            "keyword_hit": True,
            "subhead": news_subhead(headline, description, kind),
            "source": "ESPN", "score": 30,  # ESPN 补位基准分，中文重要条优先
            "summary_cn": star_summary_cn(headline, description, label, kind),
        })
    # 重要性分优先（中文源重要条 > ESPN 补位 > 日常表态），
    # 同分中文源优先、时间倒序；同标题去重（三源转载只留一条）。
    # 2026-12-21：只按来源/时间排会让新浪日常条挤掉直播吧重要条。
    def cn_first(items):
        seen, out = set(), []
        for it in sorted(items, key=lambda x: (
                -x.get("score", 30), x.get("source") == "ESPN",
                -x["when"].timestamp())):
            if it["headline"] in seen:
                continue
            seen.add(it["headline"])
            out.append(it)
        return out
    star, team, topic = cn_first(star), cn_first(team), cn_first(topic)
    note_source("ESPN(联盟资讯)",
                f"候选球星{sum(1 for i in star if i['source']=='ESPN')}/"
                f"球队{sum(1 for i in team if i['source']=='ESPN')}/"
                f"话题{len(topic)}条")
    return {"star": star[:limit], "team": team[:6], "topic": topic[:6]}


def fetch_topic_rss(limit=4):
    """可选：公开 RSS 话题源（国内大V/媒体订阅等），配了 NEWS_RSS_URLS 才抓。

    每条标注来源（feed 标题），只引用真实抓到的标题，不改写成引语。
    未配置返回 []；抓取/解析失败逐条跳过并记录日志，不影响出刊。
    """
    urls = [u.strip() for u in os.environ.get("NEWS_RSS_URLS", "").split(",")
            if u.strip()]
    if not urls:
        return []
    import xml.etree.ElementTree as ET

    items = []
    for url in urls:
        try:
            resp = requests.get(url, timeout=20,
                                headers={"User-Agent": "Mozilla/5.0"})
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
        except Exception as e:  # noqa: BLE001
            log(f"话题 RSS 抓取失败（{url}），本期跳过该源: {e}")
            continue
        channel = root.find("channel")
        source = ""
        if channel is not None:
            source = (channel.findtext("title") or "").strip()
        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            if not title:
                continue
            when = datetime.now(timezone.utc)
            pub = (item.findtext("pubDate") or "").strip()
            if pub:
                try:
                    from email.utils import parsedate_to_datetime
                    parsed = parsedate_to_datetime(pub)
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=timezone.utc)
                    when = parsed
                except (TypeError, ValueError):
                    pass
            items.append({
                "when": when, "label": "话题",
                "kind": "话题", "headline": title,
                "description": (item.findtext("description") or "").strip(),
                "source": source or "RSS订阅",
                "subhead": source or "球迷话题",
                "summary_cn": f"据「{source or 'RSS订阅'}」公开动态：{title}",
            })
            if len(items) >= limit:
                return items
    log(f"话题 RSS 共抓到 {len(items)} 条")
    return items


# ---------- 真实引语（05 板块，能找到才加） ----------
# 用户补充（2026-12-19）：大V引语能找到就加上。渠道评估：微博/X 需
# 登录反爬，Actions 环境不硬上；可稳定抓取的真实来源只有
# ① NEWS_RSS_URLS 公开 RSS（如自建 RSSHub 的大V/媒体订阅，标题/摘要
# 里的中文引语+署名）；② ESPN 话题报道标题/摘要里偶现的英文引述
# （实测多数时候没有）。只提取真实抓到且带署名的引语，绝不编造；
# 找不到维持「编辑一句话」短评。
_QUOTE_PATTERNS = [
    # 大史点评：“……” / 张三表示：“……”
    (re.compile(r"([\u4e00-\u9fffA-Za-z0-9_·]{2,20}?)(?:点评|表示|发文|直言|坦言|说)?"
                r"[：:]\s*“([^”]{6,120})”"), "cn"),
    # “……”——大史
    (re.compile(r"“([^”]{6,120})”\s*——\s*([\u4e00-\u9fffA-Za-z0-9_·]{2,20})"), "cn_rev"),
    # "..." said LeBron James
    (re.compile(r'"([^"]{15,200})"\s*,?\s*(?:said|says)\s+'
                r"([A-Z][a-zA-Z.'-]+(?: [A-Z][a-zA-Z.'-]+){0,2})"), "en_rev"),
    # LeBron James said: "..."
    (re.compile(r"([A-Z][a-zA-Z.'-]+(?: [A-Z][a-zA-Z.'-]+){0,2})\s+"
                r'(?:said|says)[,:]?\s*"([^"]{15,200})"'), "en"),
]


def extract_quote(text, source):
    """从一段真实抓取文本里提取带署名的引语，提取不到返回 None。"""
    for pattern, kind in _QUOTE_PATTERNS:
        m = pattern.search(text or "")
        if not m:
            continue
        if kind in ("cn", "en"):
            author, quote = m.group(1).strip(), m.group(2).strip()
        else:
            quote, author = m.group(1).strip(), m.group(2).strip()
        if author in ("ESPN", "据", "报道", "消息", "来源"):
            continue
        return {"quote": quote, "author": player_cn(author),
                "source": source, "lang": "zh" if kind.startswith("cn") else "en"}
    return None


# ---------- 虎扑 / 微博大V 真实评论（2026-12-19 用户要求扩展） ----------
# 实测结论（2026-12-19 本地无登录抓取）：
# - 微博直抓不可行：搜索页/移动 API 被访客系统（Sina Visitor System）
#   拦截，weibo.com/ajax 返回 403；不绕登录/验证码。
# - RSSHub 公共实例：rsshub.app 被 Cloudflare 403、rssforever 503/
#   超时、pseudoyu 连接失败；rsshub.woodland.cafe 实测可用，微博
#   /weibo/user/:uid 与虎扑路由均返回真实 RSS。公共实例随时可能失效，
#   故多实例轮换、短超时、失败静默回退；可用环境变量 RSSHUB_BASES
#   （逗号分隔）换成自建实例，稳定性最好。
# - 虎扑直抓可行：bbs.hupu.com/vote（湿乎乎的话题）与帖子页均为
#   服务端渲染公开页，无登录可抓列表与「这些回帖亮了」高亮回复。
# 只抓公开内容、低频（每天一次、每源个位数请求）、正常 UA。
_HUPU_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
            "Accept-Language": "zh-CN,zh;q=0.9"}
# 微博 NBA 大V名单（UID 2026-12-19 经 RSSHub 关键词流逐一核实为本人
# 账号；「苏群球评札记」等剪辑/粉丝号未收录，避免张冠李戴）
WEIBO_DAV = [
    ("段冉", "6061301960"), ("殳海", "1641501402"),
    ("孔祥宇", "2459367145"), ("管维佳", "2764429123"),
    ("麦穗丰", "2160563472"), ("球圈赵探长", "6814464850"),
    ("说球的王子星", "1197196873"),
]
_RSSHUB_DEFAULT_BASES = ["https://rsshub.woodland.cafe",
                         "https://rsshub.app",
                         "https://rsshub.rssforever.com"]
_QUOTE_BAD_WORDS = ["傻逼", "煞笔", "妈的", "尼玛", "卧槽", "挖槽",
                    "http", "www.", "加微信", "私聊", "代购", "博彩"]


def _quote_clean(text):
    text = html_lib.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    text = re.sub(r"#([^#]{1,30})#", r"\1", text)          # 去话题井号
    text = re.sub(r"\[[^\]]{1,8}\]", "", text)              # 去表情包标记
    text = re.sub(r"(的微博视频|视频无法显示[^。]*|请前往[^。]*)", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]", "", text)
    # 微博话题尾巴「火箭vs猛龙 NBA」不是引语正文（2026-12-21 段冉条）
    text = re.sub(r"\s*[\u4e00-\u9fff]{2,4}\s*vs\s*[\u4e00-\u9fff]{2,4}"
                  r"\s*NBA\s*$", "", text, flags=re.IGNORECASE)
    # 微博平台尾巴整串清洗（2026-12-22 段冉条带「CBA NBA 微博视频
    # 精选大赏 微博视频号迎新计划 NBA 段冉在线」上版）
    text = re.sub(r"\s*(CBA|NBA|微博视频精选大赏|微博视频号迎新计划|"
                  r"视频号迎新计划|精选大赏|微博视频|视频号|"
                  r"[\u4e00-\u9fffA-Za-z0-9_]{2,10}在线)(\s+|$)", " ", text)
    text = re.sub(r"\s*(CBA|NBA)\s*$", "", text)
    return re.sub(r"\s+", " ", text).strip(" 。")


def _quote_ok(text, min_len=10, max_len=110):
    return (min_len <= len(text) <= max_len
            and not any(w in text for w in _QUOTE_BAD_WORDS))


def _relevance_keywords(finals, scorers):
    kws = {"杨瀚森", "NBA"}
    for g in finals or []:
        for side in ("away", "home"):
            if (g.get(side) or {}).get("cn"):
                kws.add(g[side]["cn"])
    for s in scorers or []:
        if s.get("name"):
            kws.add(s["name"])
    return kws


def fetch_hupu_quotes(finals, scorers, hours=48, max_threads=4):
    """虎扑湿乎乎的话题：与当日比赛相关的热帖里抓高亮回复作引语。"""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    kws = _relevance_keywords(finals, scorers)
    try:
        resp = requests.get("https://bbs.hupu.com/vote", headers=_HUPU_UA,
                            timeout=20)
        resp.raise_for_status()
        list_html = resp.text
    except Exception as e:  # noqa: BLE001
        log(f"虎扑列表抓取失败，本期跳过虎扑引语: {e}")
        return []
    threads = []
    for item in re.findall(r'<li class="bbs-sl-web-post-body">(.*?)</li>',
                           list_html, re.S):
        href = re.search(r'href="/(\d+)\.html"', item)
        title_m = re.search(r'class="p-title"[^>]*>(.*?)</a>', item, re.S)
        datum_m = re.search(r'post-datum">\s*(\d+)\s*/', item)
        if not href or not title_m:
            continue
        title = _quote_clean(title_m.group(1))
        replies = int(datum_m.group(1)) if datum_m else 0
        hits = sum(1 for k in kws if k != "NBA" and k in title)
        score = hits * 100 + min(replies, 500) / 10
        if title.startswith("[赛后]"):
            score += 30
        if hits and replies >= 10:
            threads.append((score, href.group(1), title))
    threads.sort(reverse=True)
    quotes = []
    for _score, tid, title in threads[:max_threads]:
        url = f"https://bbs.hupu.com/{tid}.html"
        try:
            resp = requests.get(url, headers=_HUPU_UA, timeout=20)
            resp.raise_for_status()
            page = resp.text
        except Exception as e:  # noqa: BLE001
            log(f"虎扑帖子 {tid} 抓取失败，跳过: {e}")
            continue
        # 只取「这些回帖亮了」高亮区，没有则整页回帖区兜底
        seg = page
        start = page.find("这些回帖亮了")
        if start >= 0:
            end = page.find("全部回帖", start)
            seg = page[start:end if end > start else start + 200000]
        for m in re.finditer(
                r'post-reply-list-user-info-top-name"[^>]*>([^<]+)</a>'
                r'<span class="post-reply-list-user-info-top-time">'
                r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})</span>'
                r'.*?thread-content-detail"><p>(.*?)</p>'
                r'.*?亮了\(<!-- -->(\d+)<!-- -->\)', seg, re.S):
            author, when_s, content, lights = m.groups()
            try:
                when = datetime.strptime(
                    when_s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=BEIJING)
            except ValueError:
                continue
            text = _quote_clean(content)
            if (when < cutoff or int(lights) < 15
                    or not _quote_ok(text, min_len=8, max_len=90)):
                continue
            quotes.append({"quote": text, "author": author.strip(),
                           "source": "虎扑湿乎乎的话题", "lang": "zh",
                           "when": when, "link": url,
                           "lights": int(lights), "thread": title})
    quotes.sort(key=lambda q: -q["lights"])
    log(f"虎扑引语候选：{len(quotes)} 条"
        f"{[(q['author'], q['lights']) for q in quotes[:3]] if quotes else ''}")
    return quotes[:3]


def fetch_weibo_quotes(finals, scorers, hours=48):
    """微博 NBA 大V评论：经 RSSHub 公共实例 /weibo/user/:uid 抓取。

    微博直抓被访客系统拦截（实测），不绕登录；公共实例多路轮换，
    全部失败静默返回 []。RSSHUB_BASES 可覆盖为自建实例（最稳）。
    """
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime

    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    kws = _relevance_keywords(finals, scorers)
    bases = [b.strip().rstrip("/") for b in
             os.environ.get("RSSHUB_BASES", "").split(",") if b.strip()] \
        or _RSSHUB_DEFAULT_BASES
    quotes = []
    for name, uid in WEIBO_DAV:
        root = None
        for base in bases:
            try:
                resp = requests.get(f"{base}/weibo/user/{uid}",
                                    headers=_HUPU_UA, timeout=15)
                if resp.status_code != 200 or b"<rss" not in resp.content[:300]:
                    continue
                root = ET.fromstring(resp.content)
                break
            except Exception:  # noqa: BLE001
                continue
        if root is None:
            log(f"微博大V {name} 经 RSSHub 抓取失败，本期跳过")
            continue
        for item in root.iter("item"):
            desc = item.findtext("description") or ""
            if "转发 @" in desc or "转发@" in desc:
                continue  # 只引本人原话，不引转发
            try:
                when = parsedate_to_datetime(item.findtext("pubDate") or "")
                if when.tzinfo is None:
                    when = when.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                continue
            if when < cutoff:
                continue
            text = _quote_clean(desc)
            if text.endswith(name):
                text = text[:-len(name)].strip(" 。")
            hits = sum(1 for k in kws if k != "NBA" and k in text)
            if not hits or not _quote_ok(text):
                continue
            quotes.append({"quote": text, "author": name,
                           "source": "新浪微博", "lang": "zh",
                           "when": when, "link": item.findtext("link") or "",
                           "_hits": hits})
    quotes.sort(key=lambda q: (-q["_hits"], -q["when"].timestamp()))
    for q in quotes:
        q.pop("_hits", None)
    log(f"微博大V引语候选：{len(quotes)} 条"
        f"{[q['author'] for q in quotes[:3]] if quotes else ''}")
    return quotes[:3]


def fetch_real_quotes(topic_rss, star_news, finals=None, scorers=None,
                      hours=48):
    """近 hours 小时真实引语候选：虎扑高亮回复 + 微博大V + RSS + ESPN。

    中文真实评论优先（虎扑/微博），抓不到维持编辑一句话，绝不编造。
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    hupu_q, weibo_q = [], []
    try:
        hupu_q = fetch_hupu_quotes(finals, scorers, hours=hours)
    except Exception as e:  # noqa: BLE001
        log(f"虎扑引语抓取异常，跳过: {e}")
    try:
        weibo_q = fetch_weibo_quotes(finals, scorers, hours=hours)
    except Exception as e:  # noqa: BLE001
        log(f"微博引语抓取异常，跳过: {e}")
    # 微博大V与虎扑高亮混合入选，避免单一来源占满候选池
    quotes = weibo_q[:2] + hupu_q[:2] + weibo_q[2:] + hupu_q[2:]
    for item in topic_rss or []:
        if item.get("when") and item["when"] < cutoff:
            continue
        q = extract_quote(f"{item['headline']} {item.get('description', '')}",
                          item.get("source") or "RSS订阅")
        if q:
            q["when"] = item.get("when")
            quotes.append(q)
    for bucket in ("topic", "star"):
        for item in ((star_news or {}).get(bucket) or []):
            if item.get("when") and item["when"] < cutoff:
                continue
            q = extract_quote(f"{item['headline']} {item.get('description', '')}",
                              "ESPN")
            if q:
                q["when"] = item.get("when")
                quotes.append(q)
    # 背景匹配不上当日比赛的引语直接弃用（2026-12-22 背景对错比赛）
    if finals:
        quotes = [q for q in quotes
                  if sec5_background(q["quote"], finals, scorers,
                                     q.get("thread", ""))]
    seen, deduped = set(), []
    for q in quotes:
        key = (q["author"], q["quote"][:40])
        if key not in seen:
            seen.add(key)
            deduped.append(q)
    # 与当日比赛/球星相关性优先、短引语优先（2026-12-21 扩军长帖
    # 仅因含 NBA 入选，挤掉当日比赛相关引语）
    rel_kws = _relevance_keywords(finals, scorers) - {"NBA"}
    deduped.sort(key=lambda q: (
        -sum(1 for k in rel_kws if k in q["quote"]) * 20
        + len(q["quote"]) / 5
        + max(0, len(q["quote"]) - 42)))
    log(f"真实引语候选：{len(deduped)} 条"
        f"{[q['author'] for q in deduped] if deduped else '（无，05 板块用编辑一句话）'}")
    return deduped[:4]



def second_quote_sentence(quotes, used_author, current_len=0):
    """05 第二条真实引语（loomy 引语+背景后再引一条球评）：取与
    第一条不同作者的中文真实引语，署名+来源齐全；找不到或版面
    超长返回空串，维持单引语，绝不编造。"""
    for q in quotes or []:
        if q.get("lang") != "zh" or q.get("author") == used_author:
            continue
        text = (q.get("quote") or "").strip()
        if not (8 <= len(text) <= 60) or not q.get("author") or not q.get("source"):
            continue
        lights = f"，{q['lights']}亮" if q.get("lights") else ""
        sent = (f"另一边，{q['author']}在{q['source']}写道："
                f"“{text}”（来源：{q['source']}{lights}，真实抓取的公开引述）。")
        if current_len + len(sent) > 300:
            return ""
        return sent
    return ""


def sec5_background(quote_text, finals, scorers, thread=""):
    """05 背景段素材：引语涉及的当日对阵/球星语境，只用真实数据。

    引语或帖子标题提到两队 -> 附该场比分；提到一队 -> 附该队本场；
    提到得分榜球星 -> 附其数据与所在比赛；都对不上返回空串，
    调用方用来源语境兜底，不编造过程细节。
    """
    # 引语正文优先于帖子标题：标题涉及别场时不能拿来当背景
    # （2026-12-23 引语谈湖人、背景却写76人vs黄蜂）
    for text in (quote_text or "", thread or ""):
        for g in finals or []:
            if g["away"]["cn"] in text and g["home"]["cn"] in text:
                return f"这句出自{game_line(g)}一战之后"
        for g in finals or []:
            if g["away"]["cn"] in text or g["home"]["cn"] in text:
                return f"背景是本比赛日的{game_line(g)}"
        for sc in scorers or []:
            if sc.get("name") and sc["name"] in text:
                return (f"背景是{sc['name']}本场{stat_line_cn(sc)}"
                        f"（{sc.get('game', '')}）")
    return ""


def filler_budget(n_games, yang_has_news):
    """篇幅预算：比赛越少、资讯填补越多；中国球员板块省略时再多补，
    增补与省略互相抵消，整体长图高度与六板块满配时接近。"""
    # 伤病最多 2 条重大球星伤病（用户不想看伤病罗列），腾出的篇幅
    # 由球星资讯/话题补上，总篇幅不变。
    if n_games >= 8:
        budget = {"star": 3, "topic": 2, "injuries": 2}
    elif n_games >= 5:
        budget = {"star": 5, "topic": 3, "injuries": 2}
    elif n_games >= 1:
        budget = {"star": 6, "topic": 3, "injuries": 2}
    else:  # 无比赛日：资讯为主力
        budget = {"star": 8, "topic": 4, "injuries": 2}
    if not yang_has_news and n_games < 8:
        budget["star"] += 2
    return budget


# ---------- 叙述生成（模板 / 可选 LLM） ----------

def player_lines(finals):
    """合并每场两队 leaders/rating，得到球员全面数据行。

    每人含 points/rebounds/assists（抓到哪项有哪项，缺项为 None，
    不编造）、team、game、triple_double/near_triple 标记。
    """
    lines = {}
    for g in finals:
        for side in (g["away"], g["home"]):
            def row(name):
                return lines.setdefault(name, {
                    "name": name, "team": side["cn"], "game": game_line(g),
                    "points": None, "rebounds": None, "assists": None,
                    "blocks": None, "steals": None,
                })
            for cat in ("points", "rebounds", "assists"):
                for leader in (side.get("stat_leaders") or {}).get(cat) or []:
                    row(leader["name"])[cat] = leader["value"]
            for name, line in (side.get("rating_lines") or {}).items():
                r = row(name)
                for cat, val in line.items():
                    if r.get(cat) is None:
                        r[cat] = val
    for g in finals:
        for nm, fg in (g.get("shooting") or {}).items():
            if nm in lines:
                lines[nm]["shooting"] = fg
    for r in lines.values():
        cats = [r[c] for c in ("points", "rebounds", "assists", "blocks", "steals")
                if r[c] is not None]
        r["triple_double"] = sum(1 for v in cats if v >= 10) >= 3
        main = [r[c] for c in ("points", "rebounds", "assists") if r[c] is not None]
        r["near_triple"] = (not r["triple_double"] and len(main) == 3
                            and sum(1 for v in main if v >= 10) == 2
                            and min(main) >= 8)
    return lines


def stat_line_cn(r):
    """如「31分、11篮板、9助攻」，只写抓到的数据项。"""
    bits = []
    if r.get("points") is not None:
        bits.append(f"{r['points']}分")
    if r.get("rebounds") is not None:
        bits.append(f"{r['rebounds']}篮板")
    if r.get("assists") is not None:
        bits.append(f"{r['assists']}助攻")
    # 盖帽/抢断只在亮眼时写（loomy「字母哥33+10+6+6帽」式）
    if (r.get("blocks") or 0) >= 3:
        bits.append(f"{r['blocks']}盖帽")
    if (r.get("steals") or 0) >= 3:
        bits.append(f"{r['steals']}抢断")
    return "、".join(bits)


def top_scorers(finals, limit=8):
    lines = player_lines(finals)
    rows = [r for r in lines.values() if r["points"] is not None]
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



def fetch_game_stories(finals):
    """ESPN 单场 summary 故事数据：节次比分 + 逐回合比分算最大领先/
    落后、交替领先次数、末节得分（借鉴 loomy「领先16分遭逆转」式
    注记）。只抓当日完赛场次、短超时不重试，单场失败静默跳过，
    注记回退原有写法，不阻塞出刊。只写数据能证明的过程。"""
    got = 0
    for g in finals or []:
        if not g.get("event_id"):
            continue
        try:
            data = requests.get(SUMMARY_URL, params={"event": g["event_id"]},
                                headers=HEADERS, timeout=8).json()
            comp = (data.get("header", {}).get("competitions") or [{}])[0]
            lines = {}
            for c in comp.get("competitors") or []:
                lines[c.get("homeAway")] = [
                    int(float(x.get("displayValue") or 0))
                    for x in c.get("linescores") or []]
            winner_home = bool(g["home"]["winner"])
            max_lead_w = max_deficit_w = lead_changes = 0
            prev_sign = 0
            for play in data.get("plays") or []:
                hs, as_ = play.get("homeScore"), play.get("awayScore")
                if hs is None or as_ is None:
                    continue
                diff = (hs - as_) if winner_home else (as_ - hs)
                max_lead_w = max(max_lead_w, diff)
                max_deficit_w = max(max_deficit_w, -diff)
                sign = (diff > 0) - (diff < 0)
                if sign and prev_sign and sign != prev_sign:
                    lead_changes += 1
                if sign:
                    prev_sign = sign
            def q4(side):
                ls = lines.get(side) or []
                return sum(ls[3:]) if len(ls) > 3 else None
            # 球队总篮板（注记「篮板54:26碾压」）+ 高分球员命中数
            for team in (data.get("boxscore") or {}).get("teams") or []:
                abbr = (team.get("team") or {}).get("abbreviation", "")
                for st in team.get("statistics") or []:
                    if st.get("name") == "totalRebounds":
                        for side in ("away", "home"):
                            if g[side]["abbr"] == abbr:
                                try:
                                    g[side]["team_rebounds"] = int(float(st.get("displayValue") or 0))
                                except (TypeError, ValueError):
                                    pass
            shooting = {}
            for team in (data.get("boxscore") or {}).get("players") or []:
                for block in team.get("statistics") or []:
                    names = block.get("names") or []
                    for ath in block.get("athletes") or []:
                        stats = dict(zip(names, ath.get("stats") or []))
                        fg = str(stats.get("FG") or "")
                        m_fg = re.match(r"(\d+)-(\d+)", fg)
                        try:
                            pts = int(stats.get("PTS") or 0)
                        except ValueError:
                            pts = 0
                        if m_fg and pts >= 25:
                            nm = player_cn((ath.get("athlete") or {}).get("displayName", ""))
                            shooting[nm] = f"{m_fg.group(2)}投{m_fg.group(1)}中"
            g["shooting"] = shooting
            g["story"] = {
                "max_lead_winner": max_lead_w,
                "max_deficit_winner": max_deficit_w,
                "lead_changes": lead_changes,
                "q4_winner": q4("home" if winner_home else "away"),
                "q4_loser": q4("away" if winner_home else "home"),
                "linescores": lines,
            }
            got += 1
        except Exception as e:  # noqa: BLE001
            log(f"单场 summary 抓取失败跳过 {g.get('event_id')}: {e}")
    if finals:
        note_source("ESPN单场summary", f"{got}/{len(finals)}场")
        log(f"单场故事数据：{got}/{len(finals)} 场")
    return finals


def story_phrase(g):
    """由 summary 数据生成一句过程故事（无显著故事返回空串）。"""
    st = g.get("story") or {}
    if not st:
        return ""
    diff = margin(g) or 0
    deficit = st.get("max_deficit_winner") or 0
    lead = st.get("max_lead_winner") or 0
    q4w, q4l = st.get("q4_winner"), st.get("q4_loser")
    if deficit >= 15:
        return f"一度落后{deficit}分完成逆转"
    if deficit >= 10 and diff <= 10:
        return f"曾落后{deficit}分逆转取胜"
    if q4w is not None and q4l is not None and q4w - q4l >= 12 and diff <= 12:
        return f"末节打出{q4w}-{q4l}攻势带走比赛"
    if lead >= 15 and diff <= 3:
        return f"最多领先{lead}分末节险些被翻盘"
    if (st.get("lead_changes") or 0) >= 15 and diff <= 5:
        return f"全场{st['lead_changes']}次交替领先"
    if lead >= 25:
        return f"最多领先{lead}分"
    return ""


def game_note(g, standings):
    """单场一句话看点（模板版，不用 LLM）：胜负定性 + 双方得分王 +
    连胜/连败背景，一句说完。2026-12-21 对比 loomy：旧版每场
    2-3 句、每场重复胜方排名战绩，01 板块臃肿且套话；loomy 每场
    一句、只留最有故事的背景。排名信息在 06 预告里已有，不重复。
    standings 为赛后排名，streak_n 已含本场结果。"""
    a, h = g["away"], g["home"]
    diff = margin(g)
    winner = a if a["winner"] else h if h["winner"] else None
    loser = h if winner is a else a if winner is h else None
    if not winner or diff is None:
        return ""
    story0 = story_phrase(g)
    w_reb = winner.get("team_rebounds")
    l_reb = loser.get("team_rebounds")
    venue = "主场" if winner is h else "客场"
    if w_reb and l_reb and w_reb - l_reb >= 15:
        head = f"{winner['cn']}篮板{w_reb}:{l_reb}碾压{loser['cn']}"
    elif story0 and diff > 3:
        head = f"{winner['cn']}{venue}{story0}"
    elif diff <= 3:
        head = f"{winner['cn']}{diff}分险胜{loser['cn']}"
    elif diff >= 25:
        head = f"{winner['cn']}{venue}{diff}分大胜{loser['cn']}"
    elif diff >= 15:
        head = f"{winner['cn']}{venue}轻取{loser['cn']}"
    else:
        head = f"{winner['cn']}{venue}拿下{loser['cn']}"
    leader_bits = []
    for side in (winner, loser):
        if side["leaders"]:
            ld = side["leaders"][0]
            bit = f"{ld['name']}{ld['points']}分"
            # 胜方领袖高分时带全面数据（loomy「字母哥33+10+6+6帽
            # 攻防通吃」），不再每场机械报两个得分王分数
            if side is winner and ld["points"] >= 27:
                line = (side.get("rating_lines") or {}).get(ld["name"]) or {}
                extra = [line[k] for k in ("rebounds", "assists")
                         if line.get(k) is not None]
                if extra:
                    bit = (f"{ld['name']}{ld['points']}+"
                           + "+".join(str(x) for x in extra))
                    if (line.get("blocks") or 0) >= 3:
                        bit += f"+{line['blocks']}帽"
            leader_bits.append(bit)
    w_n = (standings.get(winner["abbr"]) or {}).get("streak_n", 0)
    l_n = (standings.get(loser["abbr"]) or {}).get("streak_n", 0)
    if l_n <= -4:
        bg = f"{loser['cn']}吞下{-l_n}连败"
    elif w_n >= 4:
        bg = f"{winner['cn']}豪取{w_n}连胜"
    elif l_n == -3:
        bg = f"{loser['cn']}3连败"
    elif w_n == 3:
        bg = f"{winner['cn']}3连胜"
    elif w_n == 1 and l_n == -1:
        bg = f"{winner['cn']}止血并终结{loser['cn']}连胜"
    elif w_n == 1:
        bg = f"{winner['cn']}止血重回胜轨"
    elif l_n == -1:
        bg = f"{loser['cn']}连胜终结"
    elif w_n == 2:
        bg = f"{winner['cn']}2连胜"
    else:
        bg = ""
    bits = [head]
    story = story0
    if story and story not in head:
        bits.append(story)
    if leader_bits:
        bits.append("、".join(leader_bits))
    # 极端排名语境（loomy「国王跌至4胜23负」「稳坐东部第一」）
    # 优先于弱背景（2连胜/止血/连胜终结），长连胜/连败仍优先
    w_st = standings.get(winner["abbr"]) or {}
    l_st = standings.get(loser["abbr"]) or {}
    extreme = ""
    if (l_st.get("seed") or 0) >= 14 and l_st.get("record"):
        extreme = (f"{loser['cn']}跌至"
                   f"{l_st['record'].replace('-', '胜')}负")
    elif w_st.get("seed") == 1 and w_st.get("conf"):
        extreme = f"{winner['cn']}稳坐{w_st['conf']}第一"
    weak_bg = bg.endswith(("2连胜", "重回胜轨", "连胜终结")) \
        or "止血并终结" in bg
    if story and weak_bg:
        pass  # 已有过程故事，弱背景不再堆叠，保持一句话
    elif extreme and (not bg or weak_bg):
        bits.append(extreme)
    elif bg:
        bits.append(bg)
    return "，".join(bits) + "。"

def clean_cn_body(text):
    """中文标题转正文清洗：去 & 符号、标题党感叹前缀、记者前缀改
    「据X报道，」。loomy 条目是改写句，我们模板直接用标题，
    至少不把「很伤！…&…」原样上版。"""
    t = (text or "").replace("&", "、").replace("＆", "、")
    t = re.sub(r"^[^，。：！!]{1,6}[！!]\s*", "", t)
    t = re.sub(r"^(Stein|Amick|Shams|Woj|队记|名记)[:：]\s*",
               r"据\1报道，", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def rewrite_cn(text, max_len=110):
    """模板改写句：规则清洗 + 结构重组，把新闻标题尽量改成 1-2 句
    叙述（loomy 每条是改写句）。能做的：去标签/感叹前缀、冒号标题
    改陈述句、分号并列改逗号分句、常见标题动词规范化、补句号、
    超长按分句截断。做不到真正的语义改写（那靠 LLM），不编造
    标题之外的信息。"""
    t = clean_cn_body(text)
    t = re.sub(r"^[【\[][^】\]]{1,12}[】\]]\s*", "", t)
    t = re.sub(r"[【\[][^】\]]{1,12}[】\]]", "", t)
    t = t.replace("；", "，").replace(";", "，")
    # 「人物谈X：内容」->「人物谈X，内容」；「人物：内容」->「人物表示，内容」
    m = re.match(r"^([^，。：:]{2,16})[：:]\s*(.+)$", t)
    if m and not re.search(r"\d\s*$", m.group(1)):
        subj, rest = m.group(1), m.group(2)
        if re.search(r"(谈|聊|回应|评价|展望)$", subj) or "谈" in subj:
            t = f"{subj}时表示，{rest}"
        elif re.search(r"(宣布|确认|官宣|公布|表示|称)$", subj):
            t = f"{subj}，{rest}"
        else:
            t = f"{subj}，{rest}"
    # 标题式省略补全（只补语法不补事实）
    t = re.sub(r"^(今日|昨日|今晚|昨晚)", "本比赛日", t)
    t = re.sub(r"，+", "，", t).strip(" ，。")
    if len(t) > max_len:
        cut = t[:max_len]
        idx = max(cut.rfind("，"), cut.rfind("。"))
        t = cut[:idx] if idx > max_len * 0.5 else cut
        t = t.rstrip(" ，。")
    if t and not t.endswith(("。", "！", "？")):
        t += "。"
    return t


def template_narrative(report_date, data):
    """数据驱动的中文叙述（无 LLM 时的默认内容）。

    内容规则（用户定）：①当天无中国球员/杨瀚森消息时整块省略该板块，
    不写「今日无消息」凑数；②比赛少/无比赛时用球星资讯（代言、中国行
    等）与球迷话题填补；③整体篇幅保持不变——填补条数由 filler_budget
    按比赛场次与板块省略情况增减，比赛多时维持原六板块。
    """
    finals, scorers, standings = data["finals"], data["scorers"], data["standings"]
    yang, yang_has_news = data["yang"]["text"], data["yang"]["has_news"]
    chinese_players = data.get("chinese_players") or []
    has_chinese = yang_has_news or bool(chinese_players)
    star_news = (data.get("star_news") or {}).get("star") or []
    team_news = (data.get("star_news") or {}).get("team") or []
    topic_news = list((data.get("star_news") or {}).get("topic") or [])
    topic_news += data.get("topic_rss") or []
    n = len(finals)
    budget = filler_budget(n, has_chinese)
    close = [g for g in finals if (margin(g) or 99) <= 5]
    blowouts = [g for g in finals if (margin(g) or 0) >= 20]
    top = scorers[0] if scorers else None

    stale_note = ""
    if data["stale_days"]:
        stale_note = (f"（北京时间今天的比赛尚未打完，以下为最近一个比赛日"
                      f"美东{data['game_day'].month}月{data['game_day'].day}日的赛果）")
    elif data["pending"]:
        stale_note = f"（另有 {data['pending']} 场尚未结束，未计入本期）"

    # 一句话总结（无杨瀚森消息时不提他，不硬加）
    if n == 0:
        summary_bits = ["今日无比赛，联盟与球星资讯汇总"]
    else:
        summary_bits = [f"一夜{n}场"]
        if top:
            summary_bits.append(f"{top['name']} {top['points']}分领跑全场")
        if close:
            summary_bits.append(f"{len(close)}场打到最后5分以内")
    if yang_has_news:
        if "未出场" in yang or "未进入" in yang:
            summary_bits.append("杨瀚森本场未出场")
        elif "复出临近" in yang:
            summary_bits.append("杨瀚森复出临近")
        else:
            summary_bits.append("杨瀚森本场有出场")
    elif chinese_players:
        summary_bits.append("、".join(i["player"] for i in chinese_players[:2])
                            + "有海外动态")
    summary = "，".join(summary_bits) + "。" + stale_note

    # 01 今日赛果（无比赛日改为资讯导语，不冒充赛果）
    if n == 0:
        sec1_head = "今日无比赛：季后赛间隙/休赛期，资讯先行"
        sec1_intro = ("这个比赛日全联盟没有安排比赛（或比赛尚未开打），"
                      "本期以球星场外资讯、联盟动态与球迷话题为主，"
                      "篇幅与有比赛日保持一致；下一比赛日赛程见明日预告。")
    else:
        # 标题先抓连胜/连败故事（loomy「绿军9连胜，雄鹿快船双双
        # 7连败」），没有长连胜/连败才退回得分王+险胜比分
        streaks = []
        for g in finals:
            for side in (g["away"], g["home"]):
                sn = (standings.get(side["abbr"]) or {}).get("streak_n", 0)
                streaks.append((sn, side["cn"]))
        hot = sorted([x for x in streaks if x[0] >= 5], reverse=True)
        cold = sorted([x for x in streaks if x[0] <= -5])
        head_bits = []
        _close1 = [g for g in finals if (margin(g) or 99) <= 2]
        if _close1:
            _g = min(_close1, key=lambda x: margin(x) or 99)
            _w = _g["home"] if _g["home"]["winner"] else _g["away"]
            _sn = (standings.get(_w["abbr"]) or {}).get("streak_n", 0)
            head_bits.append(f"{_w['cn']}{margin(_g)}分险胜"
                             + (f"{_sn}连胜" if _sn >= 3 else ""))
        if hot and not head_bits:
            head_bits.append(f"{hot[0][1]}{hot[0][0]}连胜")
        if len(cold) >= 2 and cold[0][0] == cold[1][0]:
            head_bits.append(
                f"{cold[0][1]}{cold[1][1]}{-cold[0][0]}连败")
        elif cold:
            head_bits.append(f"{cold[0][1]}{-cold[0][0]}连败")
        if head_bits:
            sec1_head = "，".join(head_bits[:2])
        else:
            sec1_head = f"一夜{n}场"
            if top:
                sec1_head += f"：{top['name']} {top['points']}分最高"
            if close:
                g = min(close, key=lambda x: margin(x) or 99)
                sec1_head += (f"，{g['away']['cn']}与{g['home']['cn']}"
                              f"只差{margin(g)}分")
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

    # 02 球星表现（无比赛日改为球星资讯段落，与 03 不重复堆同一条）
    star_in_sec2 = []
    if scorers:
        forty = [s for s in scorers if s["points"] >= 40]
        triples = [s for s in scorers if s.get("triple_double")]
        if len(scorers) >= 2 and scorers[1]["points"] == top["points"]:
            _tied = [x["name"] for x in scorers if x["points"] == top["points"]]
            sec2_head = (f"{'、'.join(_tied[:3])}同砍{top['points']}分")
            if len(scorers) > len(_tied):
                _nxt = scorers[len(_tied)]
                sec2_head = (f"{_nxt['name']}{_nxt['points']}分，"
                             + sec2_head) if _nxt["points"] >= 35 else sec2_head
        elif top["points"] >= 40:
            sec2_head = f"{top['name']} {top['points']}分一夜封神"
        elif False:
            sec2_head = (f"{top['name']}、{scorers[1]['name']}同砍"
                         f"{top['points']}分")
            if len(scorers) >= 3:
                sec2_head += f"，{scorers[2]['name']}{scorers[2]['points']}分紧随"
        elif len(scorers) >= 2:
            sec2_head = (f"{top['name']} {top['points']}分领跑，"
                         f"{scorers[1]['name']}{scorers[1]['points']}分紧随其后")
        else:
            sec2_head = f"{top['name']} {top['points']}分领跑得分榜"
        if triples and triples[0]["name"] != top["name"]:
            sec2_head += f"，{triples[0]['name']}砍下三双"
        # 3-4 人叙事段落：全面数据（得分/篮板/助攻）+ 三双/准三双点评，
        # 不再是得分榜复述；其余人选一句带过，篇幅与原来接近。
        # 一整段密排（loomy 卡02 原文：一段覆盖约 10 人，先胜方
        # 叙事、再「遗憾的一方同样抢眼」转折，比分只在该场首现；
        # 旧版两段+每人括号比分，读起来像数据表）
        winner_cns = {g["away"]["cn"] if g["away"]["winner"]
                      else g["home"]["cn"] for g in finals
                      if g["away"]["winner"] or g["home"]["winner"]}
        verbs = ["砍下", "交出", "拿下", "贡献", "得到", "轰下"]
        seen_games = set()
        def hero_bit(i, sc):
            line = stat_line_cn(sc)
            tag = ("，三双到手" if sc.get("triple_double")
                   else "，准三双" if sc.get("near_triple") else "")
            ctx = ""
            if sc.get("game") and sc["game"] not in seen_games:
                seen_games.add(sc["game"])
                ctx = f"（{sc['game']}）"
            _fg = f"{sc['shooting']}" if sc.get("shooting") else ""
            if i == 0:
                return (f"当晚最高分属于{sc['team']}的{sc['name']}，"
                        f"{_fg}{verbs[0]}{line}{tag}{ctx}")
            return (f"{sc['team']}的{sc['name']}"
                    f"{verbs[i % len(verbs)]}{line}{tag}{ctx}")
        heroes = scorers[:8]
        win_heroes = [x for x in heroes if x["team"] in winner_cns]
        lose_heroes = [x for x in heroes if x["team"] not in winner_cns]
        ordered = win_heroes + lose_heroes if win_heroes else heroes
        bits, idx = [], 0
        for sc in ordered:
            if lose_heroes and sc is lose_heroes[0] and win_heroes:
                bits.append("遗憾的一方同样抢眼：" + hero_bit(idx, sc))
            else:
                bits.append(hero_bit(idx, sc))
            idx += 1
        para = "；".join(bits) + "。"
        # 密度补强：命中数（summary boxscore）与篮板/助攻王，数据有才写
        _lines = player_lines(finals)
        _reb = max((r for r in _lines.values() if r.get("rebounds")),
                   key=lambda r: r["rebounds"], default=None)
        if _reb and _reb["rebounds"] >= 15 and _reb["name"] not in para:
            para += f"篮板方面，{_reb['team']}的{_reb['name']}摘下{_reb['rebounds']}个篮板。"
        if forty:
            para += f"全晚共有{len(forty)}人得分达到40分。"
        paras = [para]
    elif n == 0 and star_news:
        star_in_sec2 = star_news[:4]
        sec2_head = "无比赛日，球星场外动态先看"
        paras = [f"[{s['label']}] {s['summary_cn']}" for s in star_in_sec2]
    else:
        sec2_head = "球星数据未更新"
        paras = ["本比赛日球星数据接口未更新，暂时无法排出得分榜。"]

    # 03 联盟资讯：精选重要球队动态 + 球星动态（含交易，但不以交易
    # 传闻为纲、不设交易标题）+ 话题 + 重大伤病，总量封顶保篇幅。
    trades, injuries = data["trades"], data["injuries"]
    sec3_items = []

    def structured(label, item):
        """03 条目统一结构：「[标签] 加粗小标题：内容（来源：X）」。

        正文不再重复「据X报道：」——尾部已有（来源：X），旧版
        「据新浪体育报道：…（来源：新浪体育）」每条重复一遍。"""
        body = re.sub(r"^(据\s*[^，。：]{2,12}报道[，：:]|ESPN 报道了)",
                      "", item["summary_cn"])
        body = rewrite_cn(body)
        body = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]", "", body).strip()
        source = item.get("source") or "ESPN"
        subhead = item.get("subhead") or "联盟动态"
        return f"[{label}] {subhead}：{body.rstrip(chr(12290))}。（来源：{source}）"

    # 选条按重要性分跨桶统一排（球队/球星/交易），同一球星只留
    # 一条（恩比德一天五条伤情标题只取最重要一条）；话题条只在
    # 重要条不足时补位，不再用泛泛话题凑数（2026-12-21 对比 loomy：
    # 我们 7 条里混着标题党/日常表态/泛话题，loomy 5 条全是重要动态）
    pool = []
    if trades:
        pool += [(45, t["label"], t) for t in trades[:3]]
    pool += [(s.get("score", 30), f"球队·{s['label']}", s)
             for s in team_news]
    star_fill = [s for s in star_news if s not in star_in_sec2]
    pool += [(s.get("score", 30), f"球星·{s['label']}", s)
             for s in star_fill]
    # 日常表态降权（主帅夸球员/球员谈对手，loomy 不收这类弱条）
    pool = [(sc - 18 if re.search(r"主帅[:：]|谈[^，。]{0,12}[:：]",
                                  it.get("headline", ""))
             and not re.search(r"交易|伤|合同|签约", it.get("headline", ""))
             else sc, lb, it) for sc, lb, it in pool]
    pool.sort(key=lambda x: -x[0])
    # loomy 忙日 5 条全是重要动态；我们旧版 6+伤病=7 条混入弱条
    target = 6 if n >= 8 else 6 if n >= 5 else 8
    seen_who, seen_cluster = set(), set()
    for _score, label, item in pool:
        if len(sec3_items) >= target:
            break
        # 同记者+同球队只留一条（Amick 两条骑士条角度相近）
        _rep = next((r for r in ("Stein", "Amick", "Shams", "Woj")
                     if r in item.get("headline", "")), "")
        _team = next((cn for cn in set(TEAM_CN.values())
                      if cn in item.get("headline", "")), "")
        if _rep and _team:
            if (_rep, _team) in seen_cluster:
                continue
            seen_cluster.add((_rep, _team))
        _wc = [(item.get("headline", "").index(cn), cn)
               for cn in set(PLAYER_CN.values())
               if len(cn) >= 2 and cn in item.get("headline", "")]
        who = min(_wc)[1] if _wc else ""
        _mile = re.search(r"(\d{4,5})\s*(?:记三分|分里程碑|分)", item.get("headline", ""))
        if _mile and ("mile" + _mile.group(1)) in seen_cluster:
            continue  # 同一里程碑多源重复只留一条
        if _mile:
            seen_cluster.add("mile" + _mile.group(1))
        if who and who in seen_who:
            continue
        if who:
            seen_who.add(who)
        sec3_items.append(structured(label, item))
    # 官宣/传闻尽量都有：全传闻且池里有官宣条时换入一条
    if sec3_items and all("传闻" in i.split("]")[0] for i in sec3_items):
        for _sc, _lb, _it in pool:
            if "官宣" in _lb and not any(_it.get("headline", "")[:12] in i
                                         for i in sec3_items):
                sec3_items[-1] = structured(_lb, _it)
                break
    if len(sec3_items) < 5:
        for s in topic_news[:budget["topic"]]:
            if len(sec3_items) >= 6:
                break
            sec3_items.append(structured("话题", s))
    # 伤病只列重大球星伤病（已由 major_injuries 过滤，最多 2 条），
    # 不罗列普通伤病名单、不写溢出说明。
    inj_cap = max(0, min(budget["injuries"],
                         (6 if n >= 5 else 13) - len(sec3_items)))
    if injuries:
        # 已有该球星伤情新闻条时不再重复伤病名单条（恩比德两条并存）
        fresh_inj = [i for i in injuries
                     if not any(i["player"] in x for x in sec3_items)]
        for inj in fresh_inj[:inj_cap]:
            ret = f"，预计{inj['return_date']}复出" if inj["return_date"] else ""
            reason = f"（{inj['reason']}）" if inj["reason"] else ""
            sec3_items.append(f"[伤病] {inj['player']}伤情：{inj['team']}"
                              f"{inj['status']}{reason}{ret}。（来源：ESPN伤病名单）")
    sec3_items = [i for i in sec3_items if not english_heavy(i)]
    if not sec3_items:
        if trades is None and injuries is None and data.get("star_news") is None:
            sec3_items = ["新闻与伤病接口暂时不可用，本期省略这一板块内容。"]
        else:
            sec3_items = ["近两日无重要的球队与球星动态，联盟暂时风平浪静。"]
    subheads = [re.sub(r"^\[[^\]]+\]\s*([^：:]+)[：:].*", r"\1", i)
                for i in sec3_items
                if i.startswith("[") and "：" in i]
    if len(subheads) >= 2:
        sec3_head = f"{subheads[0]}，{subheads[1]}"
    elif subheads:
        sec3_head = subheads[0]
    elif trades:
        sec3_head = "球队动态精选，官宣传闻分开看"
    else:
        sec3_head = "联盟暂时风平浪静，动态从简"

    # 04 中国球员追踪：杨瀚森 + WNBA/NCAA/G League 等海外中国球员，
    # 任一有当日资讯即出现；全无消息整块省略（编号由版式自适应）。
    # 只写中国球员本身，绝不放全联盟伤病名单。
    if has_chinese:
        # 标题带具体数据（loomy「杨瀚森待命，黄秋实30+10、林葳11分」），
        # 数据从资讯标题里提取，提不到不编
        data_bits = []
        for i in chinese_players[:3]:
            m = re.search(r"(\d+)分(\d+)板", i.get("headline", ""))
            m1 = re.search(r"(?:得到|砍下|拿下)(\d+)分", i.get("headline", ""))
            if m:
                data_bits.append(f"{i['player']}{m.group(1)}+{m.group(2)}")
            elif m1:
                data_bits.append(f"{i['player']}{m1.group(1)}分")
        if yang_has_news and ("未出场" in yang or "未进入" in yang):
            sec4_head = "杨瀚森本场未出场"
        elif yang_has_news and "复出临近" in yang:
            sec4_head = "杨瀚森复出临近"
        elif yang_has_news:
            sec4_head = "杨瀚森本场出场数据"
        elif chinese_players:
            sec4_head = "杨瀚森待命"
        else:
            sec4_head = "中国球员海外动态"
        if data_bits:
            sec4_head += "，" + "、".join(data_bits[:2])
        # 子标题按联赛分组：段落以【分组】开头，版式层渲染红色子标题。
        # 杨瀚森无比赛但其他中国球员有消息时，并入「待命+下一场」
        # 语境段；全无消息时整块省略的规则不变（has_chinese 已判定）
        _yctx = yang_cn_context() if yang_has_news else ""
        _yang_text = yang
        if _yctx and _yctx[:10] not in yang:
            _yang_text = yang.rstrip("。") + f"；据中文源报道，{rewrite_cn(_yctx).rstrip('。')}。"
        sec4_paras = [f"【NBA 赛场】{_yang_text}"]
        for i in chinese_players:
            # 杨瀚森待命语境段已交代未出场/下一场，同一信息的战报
            # 标题条不再重复（旧版待命段+「开拓者力克黄蜂杨瀚森
            # 未登场」两条并存）；主帅/本人表态条保留，是新信息
            if (i["player"] == "杨瀚森" and not yang_has_news
                    and re.search(r"未登场|未出场|战报|力克|不敌|击败",
                                  i.get("headline", ""))
                    and not re.search(r"谈|主帅|诺里|表态",
                                      i.get("headline", ""))):
                continue
            body = i["summary_cn"]
            m_src = re.match(r"^(据[^，。：]{2,12}报道[，：:])\s*(.*)$", body)
            if m_src:
                body = m_src.group(1) + rewrite_cn(m_src.group(2))
            else:
                body = rewrite_cn(body)
            sec4_paras.append(
                f"【{chinese_group(i['league'], i.get('headline', '') + i['summary_cn'])}】"
                f"{body}")
        # 篇幅分级（借鉴 loomy）：杨瀚森合计 2-3 句，排名背景并入
        # 杨瀚森段作一句，不再单独成段；女篮/其他每段 ≤2 句。
        por = standing_phrase(standings, BLAZERS_ABBR) if yang_has_news else ""
        if por and sec4_paras and _sentence_count(sec4_paras[0]) < 3:
            sec4_paras[0] = (sec4_paras[0].rstrip("。")
                             + f"，开拓者目前{por}。")
        sec4_paras = trim_sec4_paras(normalize_sec4_paras(sec4_paras, data))
    else:
        sec4_head, sec4_paras = None, None

    # 05 球迷热评·一句话：有真实抓到的大V/球迷引语就用引号体+署名；
    # 没有维持编辑一句话短评（带具体比赛/人物，不套话、不冒充原话）。
    # 模板模式只直接用中文引语（英文引语留给 LLM 忠实翻译）。
    topic_used = topic_news[:budget["topic"]]
    zh_quotes = [q for q in (data.get("quotes") or [])
                 if q.get("lang") == "zh" and len(q.get("quote", "")) <= 75]
    # 引语作标题，优先短而有力的一条（loomy 标题一句；旧版选到
    # 50+ 字长句作标题，占两行还抓不住重点）
    # 只在与当日比赛同等相关的引语里挑短的，避免短但无关的
    # 引语上标题（实测「他捂着的是哪个膝盖」挤掉字母哥相关引语）
    _rel = {g[s_]["cn"] for g in finals for s_ in ("away", "home")}
    _rel |= {x["name"] for x in scorers}
    def _hits(q):
        return sum(1 for k in _rel if k and k in q["quote"])
    real_quote = None
    if zh_quotes:
        top_hits = _hits(zh_quotes[0])
        real_quote = (next((q for q in zh_quotes[:3]
                            if len(q["quote"]) <= 42
                            and _hits(q) >= top_hits), None)
                      or zh_quotes[0])
    if real_quote:
        # loomy 式版式：引语作标题，背景段交代对阵/事件语境，
        # 署名收尾；背景只用当日真实比分/数据，不编造过程
        quote = f"“{real_quote['quote']}”"
        bg = sec5_background(real_quote["quote"], finals,
                             data.get("scorers") or [],
                             real_quote.get("thread", ""))
        if bg:
            lights = (f"，这条评论拿到{real_quote['lights']}亮"
                      if real_quote.get("lights") else "")
            sec5_para = (f"{bg}。{real_quote['author']}在"
                         f"{real_quote['source']}留下这句点评{lights}"
                         f"（来源：{real_quote['source']}，真实抓取的公开引述）。")
        elif real_quote.get("thread"):
            sec5_para = (f"这条评论出自{real_quote['source']}热帖"
                         f"《{real_quote['thread'][:40]}》，"
                         f"{real_quote['author']}的回复被球迷顶上高亮"
                         f"（来源：{real_quote['source']}，真实抓取的公开引述）。")
        else:
            sec5_para = (f"{real_quote['author']}在{real_quote['source']}"
                         "谈到本比赛日的比赛时留下这句"
                         f"（来源：{real_quote['source']}，真实抓取的公开引述）。")
        sec5_para += second_quote_sentence(
            data.get("quotes"), real_quote["author"], len(sec5_para))
    elif top and top["points"] >= 40:
        quote = f"“{top['name']}这一夜砍下{top['points']}分，{top['team']}的比赛基本被他一个人接管了。”"
    elif close:
        g = min(close, key=lambda x: margin(x) or 99)
        quote = f"“{game_line(g)}，就差{margin(g)}分，这场球看到最后手心都是汗。”"
    elif top:
        quote = f"“今晚的头条属于{top['name']}，{top['points']}分，全场最高。”"
    elif topic_used:
        quote = "“没比赛的日子，球迷的热闹都在话题里。”"
    else:
        quote = "“比赛打完，故事留到明天继续讲。”"
    if not real_quote:
        bg = sec5_background(quote, finals, data.get("scorers") or [])
        sec5_para = ((f"{bg}。这是编辑基于当日赛果的一句话点评，"
                      "不冒充球迷/大V原话。") if bg else
                     "编辑一句话，基于当日赛果与公开报道；话题条目为"
                     "编辑转述，不冒充球迷/大V原话。")

    # 06 明日预告
    upcoming = data["upcoming"]
    if upcoming:
        def strength(g):
            # 焦点战权重：胜场 + 全美直播 + 长连胜/连败故事。
            # 2026-12-21 旧版只算胜场，太阳/森林狼与步行者/湖人同分
            # 时选了前者，漏掉全美直播的湖人主场（loomy 标题即湖人）
            total = 0
            for s in (g["away"], g["home"]):
                st = standings.get(s["abbr"]) or {}
                try:
                    total += int(st.get("wins") or 0)
                except ValueError:
                    pass
                total += min(abs(st.get("streak_n", 0)), 7)
            if g.get("national_tv"):
                total += 8
            return total
        focus = max(upcoming, key=strength)
        when_word = "下一比赛日" if n == 0 else "明天"
        sec6_head = (f"{when_word}{len(upcoming)}场：{focus['home']['cn']}"
                     f"主场迎{focus['away']['cn']}")
        # 分析条（学 loomy 结构）：焦点战 / 二番战 / 连胜与连败 /
        # 全美直播，数据现成才写，抓不到不编（CCTV5 不写）。
        # 分析条学 loomy 三条整合：焦点战（含转播）/ 连胜与止颓
        # （对阵配对、双边势头、带开球时间）/ 腾讯或二番战。
        # 旧版焦点/连胜/全美/腾讯四条并列，信息碎且重复。
        sec6_bullets = []
        focus_bits = []
        for s_ in (focus["away"], focus["home"]):
            phrase = standing_phrase(standings, s_["abbr"])
            if phrase:
                focus_bits.append(f"{s_['cn']}目前{phrase}")
        tv_bits = []
        if focus.get("national_tv"):
            tv_bits.append("/".join(focus["national_tv"]) + "全美直播")
        for _ch in focus.get("cn_tv") or []:
            tv_bits.append(_ch if _ch.endswith("直播") else f"{_ch}直播")
        if focus_bits:
            _stars = {"湖人": "东契奇", "勇士": "库里", "独行侠": "弗拉格",
                      "雷霆": "亚历山大", "活塞": "坎宁安", "掘金": "约基奇",
                      "凯尔特人": "塔图姆", "尼克斯": "布伦森",
                      "雄鹿": "字母哥", "太阳": "布克", "森林狼": "爱德华兹",
                      "马刺": "文班亚马", "火箭": "申京", "快船": "哈登"}
            _sa = _stars.get(focus["away"]["cn"])
            _sh = _stars.get(focus["home"]["cn"])
            _duel = f"，{_sa}与{_sh}的对话是最大看点" if _sa and _sh else ""
            sec6_bullets.append(
                f"焦点战：{beijing_tipoff(focus)}，"
                f"{focus['away']['cn']}客场挑战{focus['home']['cn']}"
                + (f"（{'、'.join(tv_bits)}）" if tv_bits else "")
                + "，" + "；".join(focus_bits) + _duel + "。")
            # 排名暗线：焦点队与身后球队胜场差 ≤1 时点明
            for _s in (focus["away"], focus["home"]):
                _st = standings.get(_s["abbr"]) or {}
                if not (_st.get("conf") and _st.get("seed") and _st.get("wins") is not None):
                    continue
                _below = [v for v in standings.values()
                          if v.get("conf") == _st["conf"]
                          and v.get("seed") == _st["seed"] + 1]
                if _below and _below[0].get("wins") is not None:
                    _gap = int(_st["wins"]) - int(_below[0]["wins"])
                    if _gap <= 1:
                        sec6_bullets.append(
                            f"排名暗线：{_s['cn']}只领先身后球队{_gap}个胜场，"
                            f"本场结果可能影响{_st['conf']}第{_st['seed']}的位置。")
                        break
        # 二番战：预告对阵与本比赛日对阵相同（主客互换也算）
        final_pairs = {frozenset((g["away"]["abbr"], g["home"]["abbr"])): g
                       for g in finals}
        rematches = []
        for g in upcoming:
            prev = final_pairs.get(frozenset((g["away"]["abbr"],
                                              g["home"]["abbr"])))
            if prev:
                rematches.append(
                    f"{g['away']['cn']}与{g['home']['cn']}两天内二番战，"
                    f"上一场{game_line(prev)}")
        # 连胜与止颓：按对阵配对，双边势头都写（≥2 即写，
        # loomy「4连胜太阳遇到2连败森林狼」），带开球时间
        matchup_bits = []
        for g in sorted(upcoming, key=lambda gg: -sum(
                abs((standings.get(x["abbr"]) or {}).get("streak_n", 0))
                for x in (gg["away"], gg["home"]))):
            if g is focus:
                continue
            notes = []
            for s_ in (g["away"], g["home"]):
                sn = (standings.get(s_["abbr"]) or {}).get("streak_n", 0)
                if sn >= 2:
                    notes.append(f"{sn}连胜的{s_['cn']}")
                elif sn <= -2:
                    notes.append(f"{-sn}连败的{s_['cn']}")
            if notes and max(abs((standings.get(x["abbr"]) or {})
                                 .get("streak_n", 0))
                             for x in (g["away"], g["home"])) >= 3:
                tm = re.search(r"(\d{2}:\d{2})", beijing_tipoff(g))
                matchup_bits.append(
                    f"{tm.group(1) if tm else ''} {g['away']['cn']} vs "
                    f"{g['home']['cn']}，{'遇到'.join(notes)}"
                    if len(notes) == 2 else
                    f"{tm.group(1) if tm else ''} {g['away']['cn']} vs "
                    f"{g['home']['cn']}，{notes[0]}"
                    + ("坐镇主场" if notes[0].endswith(g["home"]["cn"])
                       else "客场出战"))
        if matchup_bits:
            sec6_bullets.append("连胜与止颓：" + "；".join(matchup_bits[:3]) + "。")
        if rematches and len(sec6_bullets) < 3:
            sec6_bullets.append("二番战：" + "；".join(rematches[:2]) + "。")
        # 腾讯直播（直播吧标注，抓不到不写）；焦点战已含的不重复
        tencent = [g for g in upcoming if g is not focus
                   and (g.get("cn_tv") or [])
                   and not any(g["away"]["cn"] in b and g["home"]["cn"] in b
                               for b in matchup_bits)]
        if tencent and len(sec6_bullets) < 3:
            bits = []
            for g in tencent[:3]:
                tm = re.search(r"(\d{2}:\d{2})", beijing_tipoff(g))
                a_st = standings.get(g["away"]["abbr"]) or {}
                h_st = standings.get(g["home"]["abbr"]) or {}
                ctx = ""
                for s_, st in ((g["away"], a_st), (g["home"], h_st)):
                    sn = st.get("streak_n", 0)
                    if sn >= 3:
                        ctx = f"，{sn}连胜的{s_['cn']}"
                        break
                    if sn <= -3:
                        ctx = f"，{-sn}连败的{s_['cn']}"
                        break
                bits.append(f"{tm.group(1) if tm else ''} "
                            f"{g['away']['cn']} vs {g['home']['cn']}"
                            f"（{'、'.join(g.get('cn_tv') or [])}）{ctx}")
            sec6_bullets.append("国内直播：" + "；".join(bits) + "。")
        # 全美直播非焦点场次并入焦点条尾，不单独成条
        national = [g for g in upcoming if g is not focus
                    and g.get("national_tv")]
        if national and sec6_bullets:
            sec6_bullets[0] = sec6_bullets[0].rstrip("。") + (
                "；全美直播还有" + "、".join(
                    f"{g['away']['cn']} @ {g['home']['cn']}"
                    f"（{'/'.join(g['national_tv'])}）"
                    for g in national[:2]) + "。")
        yang_next = next((g for g in upcoming
                          if BLAZERS_ABBR in (g["home"]["abbr"],
                                              g["away"]["abbr"])), None)
        if yang_next and len(sec6_bullets) < 3:
            sec6_bullets.append(
                f"开拓者赛程：{yang_next['away']['cn']} @ "
                f"{yang_next['home']['cn']}，{beijing_tipoff(yang_next)}。")
        sec6_bullets = sec6_bullets[:3]
        sec6_para = (" ".join(sec6_bullets)
                     if sec6_bullets else "具体对阵与北京时间开球时间见下。")
    else:
        sec6_head = "近期暂无赛程"
        sec6_bullets = []
        sec6_para = "联盟停赛期，未来两周暂无比赛安排，有新赛程公布后再恢复预告。"

    return {
        "summary": summary,
        "sec1_headline": sec1_head, "sec1_intro": sec1_intro,
        "game_notes": [game_note(g, standings) for g in finals],
        "sec2_headline": sec2_head, "sec2_paras": paras,
        "sec3_headline": sec3_head, "sec3_items": sec3_items,
        "sec4_headline": sec4_head, "sec4_paras": sec4_paras,
        "sec5_quote": quote, "sec5_para": sec5_para,
        "sec6_headline": sec6_head, "sec6_para": sec6_para,
        "sec6_bullets": sec6_bullets,
        "source": "template",
    }


# 通用词标题黑名单：LLM 写出这类标题说明没做编辑化，回退模板数据标题
GENERIC_HEADLINES = {
    "今日赛况", "今日赛果", "球星动态", "球星表现", "交易传闻", "交易市场",
    "伤病情况", "伤病动态", "明日赛程", "明日预告", "联盟资讯", "中国球员",
    "球迷热评", "比赛综述", "赛果汇总", "动态精选", "场外速览", "一人之夜",
}
# sec5 套话黑名单
CLICHE_WORDS = ("精彩纷呈", "表现出色", "精彩绝伦", "不容错过", "拭目以待",
                "令人期待", "值得关注", "火力全开", "状态火热")


def is_generic_headline(text):
    t = re.sub(r"[\s·：:，,。！!？?「」『』\"'“”]", "", text or "")
    if t in GENERIC_HEADLINES:
        return True
    # 「今日/明日/球星/联盟/交易/伤病 + 不超过4字」也算通用词标题
    return bool(re.match(r"^(今日|明日|球星|联盟|交易|伤病).{0,4}$", t))


def llm_narrative(report_date, data, fallback):
    """可选 LLM 叙述：配置了 LLM_API_KEY 才调用，失败回退模板。

    只把结构化数据喂给模型，要求只用给定数据、不编造、区分官宣/传闻，
    返回 JSON；逐字段校验，缺失字段用模板兜底。
    """
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    if not api_key:
        log("未配置 LLM_API_KEY，使用模板叙述。")
        note_source("LLM叙述", "未配置LLM_API_KEY，走模板")
        out = dict(fallback); out["source"] = "template（未配置LLM_API_KEY）"
        return out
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
            "away_stat_leaders": g["away"].get("stat_leaders"),
            "home_stat_leaders": g["home"].get("stat_leaders"),
            "away_standing": standing_phrase(data["standings"], g["away"]["abbr"]),
            "home_standing": standing_phrase(data["standings"], g["home"]["abbr"]),
            "story": g.get("story") or {},
        } for g in data["finals"]],
        # 全面数据行：points/rebounds/assists 缺项为 null，不得编造；
        # triple_double/near_triple 已由代码识别
        "top_scorers": data["scorers"],
        "trades": [{"label": t["label"], "headline_en": t["headline"],
                    "description_en": t["description"]}
                   for t in (data["trades"] or [])],
        "injuries": [{k: inj[k] for k in ("team", "player", "status", "reason", "return_date")}
                     for inj in (data["injuries"] or [])],
        "yang_hansen": data["yang"]["text"],
        "yang_has_news": data["yang"]["has_news"],
        "yang_context_cn": yang_cn_context() if data["yang"]["has_news"] else "",
        # headline 可能是中文（直播吧/虎扑）或英文（ESPN），source 标明出处
        "chinese_players": [{"player": i["player"], "league": i["league"],
                             "source": i["source"],
                             "headline": i["headline"],
                             "description": i["description"],
                             "summary_cn": i["summary_cn"]}
                            for i in (data.get("chinese_players") or [])],
        "chinese_has_news": chinese_has_news(data),
        "games_count": len(data["finals"]),
        "filler_budget": filler_budget(len(data["finals"]),
                                       chinese_has_news(data)),
        "team_news": [{"label": s["label"], "headline": s["headline"],
                       "description": s["description"],
                       "source": s.get("source", "ESPN")}
                      for s in ((data.get("star_news") or {}).get("team") or [])],
        "star_news": [{"label": s["label"], "headline": s["headline"],
                       "description": s["description"],
                       "source": s.get("source", "ESPN")}
                      for s in ((data.get("star_news") or {}).get("star") or [])],
        "topic_news": [{"headline_en": s["headline"],
                        "description_en": s["description"],
                        "source": s.get("source", "ESPN")}
                       for s in ((data.get("star_news") or {}).get("topic") or [])]
                      + [{"headline_en": s["headline"], "description_en": "",
                          "source": s.get("source", "RSS订阅")}
                         for s in (data.get("topic_rss") or [])],
        # 真实引语候选（抓到的才有，空数组=没有，不要编造大V引语）
        "real_quotes": [{"quote": q["quote"], "author": q["author"],
                         "source": q["source"], "lang": q["lang"]}
                        for q in (data.get("quotes") or [])],
        "upcoming": [{"away": g["away"]["cn"], "home": g["home"]["cn"],
                      "tipoff": beijing_tipoff(g),
                      "away_standing": standing_phrase(data["standings"], g["away"]["abbr"]),
                      "home_standing": standing_phrase(data["standings"], g["home"]["abbr"]),
                      "national_tv": g.get("national_tv") or [],
                      "cn_tv": g.get("cn_tv") or []}
                     for g in data["upcoming"]],
    }
    prompt = (
        "你是 NBA 中文战报编辑。只能使用下面 JSON 里的数据写叙述，禁止编造"
        "球员归属与胜负：每场胜负以比分高低为准（away_score/home_score），"
        "不得把胜队写成负队、不得把客队写成主场；球员属于哪支球队、得"
        "了多少分以 finals/top_scorers 数据为准，不得张冠李戴、不得把别"
        "场的球员写进本场；sec4 只写 yang_hansen 与 chinese_players 的内容，不要把伤病名单"
        "塞进 sec4。"
        "比分、数据、伤病、交易细节；交易消息必须保留给定的官宣/传闻标注，"
        "英文新闻要翻译转述成中文，不要贴英文标题。球员、球队一律用中文"
        "常用译名（如 Tyrese Maxey 写马克西、Joel Embiid 写恩比德、"
        "Jamal Murray 写贾马尔·穆雷、Giannis Antetokounmpo 写字母哥），"
        "不确定的用音译，不要保留英文原名；一句话总结、板块标题、正文"
        "全部用中文，JSON 里不要出现英文人名。内容规则：①chinese_has_news 为 false 时，当天没有中国球员消息，sec4_headline 与 sec4_paras 必须返回空字符串和空数组，整块省略，不要写「今日无消息」凑数，summary 里也不要提中国球员；chinese_has_news 为 true 时 sec4 写杨瀚森（yang_has_news 为 true 时写本场，false 时写 yang_hansen 里的待命/下一场语境一句）和 chinese_players 里的中国球员（WNBA/NCAA/G League/美高等；headline 为中文时是直播吧/虎扑/新浪体育新闻标题，按标题内容改写成 1-2 句叙述并标明来源，如「据新浪体育报道」，不要原样抄标题；为英文时是 ESPN 新闻，翻译改写），只写给定资讯、不要编造标题之外的细节；②比赛场次少或为 0 时（看 games_count），用 star_news 球星资讯（代言变动、中国行、海外活动、处罚、扩军等）与 topic_news 球迷话题填补 sec3，条数不超过 filler_budget 给的 star/topic 上限，球星条以[球星·官宣]或[球星·传闻]开头（保留给定 label），话题条以[话题]开头并标明来源、编辑转述不冒充大V/球迷原话；games_count 为 0 时 sec1 写无比赛导语、sec2 改写球星场外动态；③整体篇幅与有比赛日保持一致，填补是补空缺不是加长，sec3_items 忙日（games_count≥8）5 条左右、最多 6 条，少比赛日才放宽到 13 条；④伤病内容用户不想看罗列：injuries 数据已只保留重大球星伤病，sec3 里[伤病]条最多 2 条、只能写 injuries 里给的人，不要自行补充其他球员伤情；sec4 只写中国球员本人（杨瀚森及 chinese_players 里的球员，他们的伤情/复出可以写），绝不放全联盟伤病名单或其他球员伤病；⑤sec3 联盟资讯是精选的重要球队动态+球星动态（team_news 球队条以[球队·官宣]/[球队·传闻]开头、star_news 球星条以[球星·官宣]/[球星·传闻]开头、trades 交易只是其中一部分以[官宣]/[传闻]开头且最多 3 条），sec3_headline 不要用「交易传闻」「交易市场」类标题，只选重要的、宁缺毋滥，官宣/传闻标注保留。⑥sec1_headline 可用 finals.story 的过程数据（max_deficit_winner=胜方最大落后、max_lead_winner=胜方最大领先、lead_changes=交替领先次数、q4_winner/q4_loser=末节得分）写逆转/翻盘故事，只写数据能证明的，story 为空不要编过程；板块小标题必须编辑化：sec1/sec2/sec3/sec4/sec6_headline 都要写成「人物+事件」式编辑标题，如「马克西压哨止血，老鹰19分逆转掘金」「31分的马克西、32分的沃克，和写进失误栏的那记三双」，严禁「今日赛况」「球星动态」「交易传闻」「伤病情况」「明日赛程」这类通用词标题。⑦sec2 写一整段密排叙事（不是得分榜复述、不要拆成多段）：先胜方球星、再用「遗憾的一方同样抢眼」转折写输球方高分，比分只在该场首次出现时写，盖帽/抢断≥3 时写进数据行：用 top_scorers 的全面数据（points/rebounds/assists，null 的项不要写），triple_double 为 true 的写三双、near_triple 为 true 的写准三双，没有三双数据不要硬写三双；不要把多人写成「今日得分王」；多人同为最高分时标题写「同砍X分」、标签语境是今日群星，严禁一人之夜式标题与正文矛盾。⑧sec3 每条统一结构「[标签] 小标题：内容（来源：X）」，X 用条目 source 字段（ESPN/新浪体育等）；优先选用中文源（新浪体育/直播吧/虎扑）条目，ESPN 英文条目只补位且必须把小标题和内容全部翻译成中文，严禁把英文 headline 原样抄成小标题、严禁保留英文人名（Mike Brown 写迈克·布朗）；headline 为中文时也要改写成 1-2 句叙述（换句式、补主语谓语，不要原样抄标题、不要标题腔），为英文时翻译并改写，小标题是人物/球队+事件短语；sec3 优先代言解约/签约、赛季报销/重伤、里程碑、交易升温等大事，投票互动帖不收；条数忙日6条、尽量用满 filler_budget，不要只写一两条；只写场外动态，严禁把赛后战报（战胜/险胜/准三双帮助某队等）写进 sec3。⑨sec4_paras 每段以【NBA 赛场】/【WNBA · 海外女篮】/【WNBL · 海外女篮】/【NCAA · G League】/【CBA · 国内联赛】等分组前缀开头，按条目实际联赛语境归组（CBA 语境不要放 NCAA · 校园与青年赛场，WNBL 条目标 WNBL），每段必须带来源标注（据X报道或（来源：X），X 用条目 source 字段，杨瀚森条目标 ESPN比赛数据）；篇幅分级：杨瀚森相关合计 2-3 句，WNBA/海外女篮每段 1-2 句只报核心数据与纪录（得分/篮板/对阵结果）不展开过程细节，其他中国球员每段不超过 2 句，杨瀚森不用彩色高亮式夸张表述。⑩sec5：real_quotes 非空时必须用其中一条真实引语（中文原样引用、英文忠实翻译），sec5_quote 用引号体作标题、sec5_para 写背景段（2-3 句：先交代引语涉及的当日对阵比分/事件语境，只用 finals/top_scorers 数据，再以「作者在X留下这句（来源：X，真实抓取的公开引述）」收尾），不得改写引语内容、不得换作者、不得编造背景细节；real_quotes 有两条以上不同作者时，背景段末尾再引第二条真实引语（「另一边，作者在来源写道：“引语”（来源：X，真实抓取的公开引述）。」），版面总长控制在 300 字内；real_quotes 为空时 sec5 是「编辑一句话」短评，同样标题+背景段式，必须带具体比赛或人物，严禁「精彩纷呈」「表现出色」等套话，绝不编造大V/球迷引语或署名。⑪sec6 除赛程外给 sec6_bullets 分析条（3 条字符串）：焦点战（带开球时间、排名/连胜，转播标注并入本条：national_tv 写全美直播、cn_tv 含腾讯视频写腾讯视频直播，cn_tv 为空严禁写国内转播；cn_tv 含 CCTV5/劲爆体育/互动直播时如实标注，不要编造未标注的频道）、连胜与止颓（按对阵配对、双边势头都写、带开球时间）、腾讯直播或二番战（upcoming 对阵与 finals 相同才写二番战并附上一场比分）。文风像体育报纸：密排、叙述段落、每板块先一句话"
        "小标题再正文。只返回 JSON，不要解释，字段如下："
        "summary（一句话总结）, sec1_headline, sec1_intro（一段）, "
        "game_notes（与 finals 等长的字符串数组，每场1-2句点评）, "
        "sec2_headline, sec2_paras（字符串数组）, sec3_headline, "
        "sec3_items（字符串数组，每条以[官宣]/[传闻]/[球队·官宣]/[球队·传闻]/[球星·官宣]/[球星·传闻]/[伤病]/[话题]开头）, "
        "sec4_headline, sec4_paras（字符串数组，每段带【分组】前缀）, "
        "sec5_quote（带中文引号的编辑一句话）, sec5_para, sec6_headline, "
        "sec6_para, sec6_bullets（分析条字符串数组，3条）。\n"
        + json.dumps(payload_data, ensure_ascii=False)
    )
    parsed, last_err = None, None
    for attempt in (1, 2):
        try:
            resp = requests.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": model, "temperature": 0.4,
                      "max_tokens": 4096,
                      "messages": [{"role": "user", "content": prompt}]},
                timeout=180,
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            content = re.sub(r"^```(?:json)?|```$", "",
                             content.strip(), flags=re.MULTILINE)
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError:
                # GLM 偶发在 JSON 前后带解释文字：截取最外层大括号再解析
                i, j = content.find("{"), content.rfind("}")
                if i < 0 or j <= i:
                    raise
                parsed = json.loads(content[i:j + 1])
            break
        except Exception as e:  # noqa: BLE001
            last_err = e
            log(f"LLM 叙述第{attempt}次调用失败: {type(e).__name__}: {e}")
    if parsed is None:
        reason = f"{type(last_err).__name__}: {last_err}"[:160]
        log(f"LLM 叙述两次失败，回退模板叙述，原因: {reason}")
        note_source("LLM叙述", f"调用失败走模板（{reason}）")
        out = dict(fallback)
        out["source"] = f"template（LLM失败：{reason}）"
        return out
    note_source("LLM叙述", f"已调用{model}")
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
    # game_notes 始终用模板版：2026-12-19 实测 LLM 多次把胜负/主客写反，
    # 单场点评是纯数据叙述，模板版准确且不输文采，不冒这个险。
    # sec4 校验：有杨瀚森消息时正文必须提到他，否则（LLM 塞了伤病名单等）回退模板
    if chinese_has_news(data):
        sec4_text = "".join(out.get("sec4_paras") or [])
        tracked = ["杨瀚森"] + [i["player"] for i in (data.get("chinese_players") or [])]
        if not any(name in sec4_text for name in tracked):
            log("警告：LLM 的 sec4 未提任何中国球员，回退模板 sec4。")
            out["sec4_headline"] = fallback["sec4_headline"]
            out["sec4_paras"] = fallback["sec4_paras"]
    # sec4 伤病名单校验：正文出现 2 名以上其他球员（塞了全联盟伤病
    # 名单的典型特征）则回退模板 sec4；杨瀚森本人伤情不受影响。
    if chinese_has_news(data) and out.get("sec4_paras"):
        sec4_text = "".join(out["sec4_paras"])
        tracked = {"杨瀚森"} | {cn for cn, _, _ in CHINESE_PLAYERS}
        others = [cn for cn in set(PLAYER_CN.values())
                  if cn not in tracked and len(cn) >= 2 and cn in sec4_text]
        if len(others) >= 2:
            log(f"警告：LLM sec4 疑似塞入伤病名单（提到{others[:5]}），回退模板 sec4。")
            out["sec4_headline"] = fallback["sec4_headline"]
            out["sec4_paras"] = fallback["sec4_paras"]
    # sec2 校验：提到的得分数字须能在 top_scorers 里找到对应球员，
    # 出现数据里没有的「XX分」且球员名不在榜单时整段回退模板
    if data["scorers"]:
        scorer_names = {sc["name"] for sc in data["scorers"]}
        sec2_text = "".join(out.get("sec2_paras") or [])
        claimed = set(re.findall(r"([\u4e00-\u9fffA-Za-z·]{2,12}?)(?:砍下|得到|贡献|拿下)(\d+)分", sec2_text))
        scorer_pts = {str(sc["points"]) for sc in data["scorers"]}
        bad = [(n, pts) for n, pts in claimed
               if pts not in scorer_pts
               and not any(n.endswith(sn) or sn.endswith(n) for sn in scorer_names)]
        if bad:
            log(f"警告：LLM sec2 出现榜单外球员得分 {bad}，回退模板 sec2。")
            out["sec2_headline"] = fallback["sec2_headline"]
            out["sec2_paras"] = fallback["sec2_paras"]
    # 标题编辑化校验：通用词标题回退模板数据标题（逐板块）
    for key in ("sec1_headline", "sec2_headline", "sec3_headline",
                "sec4_headline", "sec6_headline"):
        if out.get(key) and (is_generic_headline(out[key])
                             or english_heavy(out[key])):
            log(f"警告：LLM {key} 是通用词/英文标题「{out[key]}」，回退模板标题。")
            out[key] = fallback.get(key)
    # sec2 三双校验：数据里没有三双却写了三双（准三双除外）则回退
    if data["scorers"]:
        sec2_text = "".join(out.get("sec2_paras") or [])
        has_triple = any(s.get("triple_double") for s in data["scorers"])
        if not has_triple and re.search(r"(?<!准)三双", sec2_text):
            log("警告：LLM sec2 写了数据里没有的三双，回退模板 sec2。")
            out["sec2_headline"] = fallback["sec2_headline"]
            out["sec2_paras"] = fallback["sec2_paras"]
    # sec5 校验：①有真实引语时必须用上且署名对得上，否则回退模板
    # （模板已用中文真引语）；②无真引语时命中套话、不带具体球队/人物、
    # 或出现编造署名（——某人）则回退模板编辑一句话。
    sec5_text = f"{out.get('sec5_quote') or ''}{out.get('sec5_para') or ''}"
    real_quotes = data.get("quotes") or []
    if real_quotes:
        if (not any(q["author"] in sec5_text for q in real_quotes)
                or len(out.get("sec5_para") or "") < 30):
            log("警告：LLM sec5 未使用真实引语/署名对不上/无背景段，回退模板 sec5。")
            out["sec5_quote"] = fallback["sec5_quote"]
            out["sec5_para"] = fallback["sec5_para"]
        # 双引语补齐：LLM 只用一条时代码补第二条真实引语
        _sec5_now = f"{out.get('sec5_quote') or ''}{out.get('sec5_para') or ''}"
        _used = next((q["author"] for q in real_quotes
                      if q["author"] in _sec5_now), "")
        if _used and not any(q["author"] in (out.get("sec5_para") or "")
                             for q in real_quotes if q["author"] != _used):
            out["sec5_para"] = (out.get("sec5_para") or "") + \
                second_quote_sentence(real_quotes, _used,
                                      len(out.get("sec5_para") or ""))
    else:
        cliche = [w for w in CLICHE_WORDS if w in sec5_text]
        specific = True
        if data["finals"]:
            names = {s["name"] for s in data["scorers"]}
            names |= {g[s]["cn"] for g in data["finals"] for s in ("away", "home")}
            specific = any(nm and nm in sec5_text for nm in names)
        fake_attr = bool(re.search(r"——\s*(?!编辑一句话|编辑点评)"
                                   r"[\u4e00-\u9fffA-Za-z0-9_·]{2,20}", sec5_text))
        if cliche or not specific or fake_attr:
            log(f"警告：LLM sec5 套话{cliche}/无具体比赛人物/疑似编造署名"
                f"{fake_attr}，回退模板 sec5。")
            out["sec5_quote"] = fallback["sec5_quote"]
            out["sec5_para"] = fallback["sec5_para"]
    # sec6 分析条：接受 LLM 的 sec6_bullets（2-4 条、每条够具体），
    # 否则用模板分析条；sec6_para 与 bullets 保持一致
    bullets = parsed.get("sec6_bullets")
    if (isinstance(bullets, list) and 2 <= len(bullets) <= 4
            and all(isinstance(x, str) and len(x.strip()) >= 8 for x in bullets)
            and not (any("CCTV" in x for x in bullets)
                     and not any("CCTV5" in (g.get("cn_tv") or [])
                                 for g in data["upcoming"]))):
        out["sec6_bullets"] = [x.strip() for x in bullets]
        out["sec6_para"] = " ".join(out["sec6_bullets"])
    else:
        out["sec6_bullets"] = fallback.get("sec6_bullets") or []
        if out["sec6_bullets"]:
            out["sec6_para"] = " ".join(out["sec6_bullets"])
    # sec4 分组归位/来源标注/英文原因中文化（normalize 内处理
    # COACH'S DECISION 等），之后再做英文校验
    if chinese_has_news(data) and out.get("sec4_paras"):
        out["sec4_paras"] = normalize_sec4_paras(out["sec4_paras"], data)
        # 补标后仍有段落缺来源（提到资讯外球员/泛泛段落）则回退模板
        if any(not re.search(r"来源[:：]|据[^，。]{1,12}报道", para)
               for para in out["sec4_paras"]):
            log("警告：LLM sec4 补标后仍缺来源标注，回退模板 sec4。")
            out["sec4_headline"] = fallback["sec4_headline"]
            out["sec4_paras"] = normalize_sec4_paras(
                fallback["sec4_paras"] or [], data)
    # sec4 篇幅分级校验：杨瀚森合计 >3 句或女篮/其他段 >2 句回退模板
    if chinese_has_news(data) and out.get("sec4_paras") and not sec4_length_ok(
            out["sec4_paras"]):
        # 篇幅超限先裁剪保留 LLM 文案，不整段回退（旧校验过严，
        # 是 GLM 文案被模板替换的常见原因之一）
        log("警告：LLM sec4 篇幅超分级上限，裁剪后保留。")
        out["sec4_paras"] = trim_sec4_paras(out["sec4_paras"])
    if chinese_has_news(data) and out.get("sec4_paras") and any(
            english_heavy(p) for p in out["sec4_paras"]):
        log("警告：LLM sec4 含大段英文，回退模板 sec4。")
        out["sec4_headline"] = fallback["sec4_headline"]
        out["sec4_paras"] = fallback["sec4_paras"]
    if not chinese_has_news(data):
        # 无消息整块省略，不信任模型自觉，强制清空
        out["sec4_headline"], out["sec4_paras"] = None, None
    if isinstance(out.get("sec3_items"), list):
        # 战报过滤 + 条目校验：sec3 只留场外动态，每条须中文小标题+
        # 来源标注+非汇总帖（2026-12-20 英文标题/汇总帖/缺来源三漏）
        before = len(out["sec3_items"])
        out["sec3_items"] = [
            item for item in out["sec3_items"]
            if (item.startswith("[伤病]") or not RECAP_CN_PATTERNS.search(item))
            and sec3_item_ok(item)]
        if len(out["sec3_items"]) < before:
            log(f"警告：LLM sec3 剔除 {before - len(out['sec3_items'])} 条"
                "战报式/英文标题/缺来源/汇总帖条目。")
        # 剔除后或条数太少时，用模板中文条目补位（中文源优先已在
        # 模板排序里体现），宁可少放也不把英文原文塞进日报
        fallback_items = [i for i in (fallback.get("sec3_items") or [])
                          if not english_heavy(i)]
        target = min(len(fallback_items), 8)
        if len(out["sec3_items"]) < target:
            have = {re.sub(r"^\[[^\]]+\]\s*([^：:]+)[：:].*", r"\1", i)
                    for i in out["sec3_items"]}
            for item in fallback_items:
                if len(out["sec3_items"]) >= target:
                    break
                sub = re.sub(r"^\[[^\]]+\]\s*([^：:]+)[：:].*", r"\1", item)
                if sub not in have:
                    out["sec3_items"].append(item)
                    have.add(sub)
            log(f"LLM sec3 已用模板中文条目补位至 {len(out['sec3_items'])} 条。")
        if not out["sec3_items"] and fallback.get("sec3_items"):
            log("警告：LLM sec3 过滤后为空，回退模板 sec3。")
            out["sec3_items"] = fallback["sec3_items"]
            out["sec3_headline"] = fallback["sec3_headline"]
        # 结构校验已由 sec3_item_ok 逐条完成（旧「半数有冒号」校验
        # 曾放过英文小标题条目，2026-12-20），此处不再放宽。
        # 伤病条封顶 2 条（代码层过滤，不靠模型自觉），其余条目保留
        kept, inj_n = [], 0
        for item in out["sec3_items"]:
            if item.startswith("[伤病]"):
                inj_n += 1
                if inj_n > 2:
                    continue
            kept.append(item)
        if inj_n > 2:
            log(f"警告：LLM sec3 伤病条 {inj_n} 条超上限，已砍到 2 条。")
        out["sec3_items"] = kept[:13]  # 篇幅封顶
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
  /* 胜方队名加粗（借鉴 loomy，扫读更快）：800 字重 + 纯白，负方保持灰蓝 */
  .g-line .team.win { color:#FFFFFF; font-weight:800; }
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
    # loomy 每场注记至多一处红色强调（连胜/逆转等故事词）；旧版
    # 每个「X分」都加粗，一场 3-4 处红字反而没重点（HTML 原文对比）
    out = re.sub(r"(\d+连胜|\d+连败|险胜|狂胜|三双)",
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
    """组装长图 HTML。板块动态编号：中国球员板块无消息时整块省略，
    后续板块编号自动顺延，不出现空板块；颜色按板块类型保持红/蓝交替感。"""
    date_dot = f"{report_date.year}.{report_date.month:02d}.{report_date.day:02d}"
    weekday = WEEKDAY_CN[report_date.weekday()]
    finals = data["finals"]
    eyebrow_games = f"全联盟{len(finals)}场" if finals else "今日无比赛 · 资讯版"
    parts = [
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">'
        f"<title>NBA每日战报 · 长图</title><style>{CSS}</style></head><body>"
        '<div class="poster">',
        # 标题横幅
        '<div class="banner"><div class="eyebrow">'
        f'<span class="date">{date_dot} · {weekday} · {eyebrow_games}</span>'
        '<span class="edition"><i class="dot"></i>NBA版</span></div>'
        '<div class="main-title">NBA 每日战报</div>'
        '<div class="main-sub">DAILY RECAP · 赛场速递</div>'
        '<div class="brand"><b>NBA</b><span>DAILY</span></div></div>',
        '<div class="cards">',
    ]
    num = 0

    def next_num():
        nonlocal num
        num += 1
        return num

    # 今日赛果（红签）：标题 + 逐场比分牌 + 来源行；无比赛日放资讯导语
    body = f'<div class="c-title">{esc(nar["sec1_headline"])}</div>'
    if finals:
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
        tag1 = f"今日赛果 · {len(finals)}场全结束"
    else:
        body += f'<div class="c-body">{esc(nar["sec1_intro"])}</div>'
        tag1 = "今日赛果 · 无比赛"
    src1 = "ESPN · 虎扑 · 直播吧 · 新浪体育（比分交叉验证，多数一致为准；单场过程据 ESPN summary）"
    if data["stale_days"]:
        gd = data["game_day"]
        src1 = (f"北京时间今天的比赛尚未打完，以下为最近一个比赛日"
                f"（美东{gd.month}月{gd.day}日）赛果 · " + src1)
    elif data["pending"]:
        src1 = f"另有 {data['pending']} 场尚未结束，未计入本期 · " + src1
    body += ('<div class="c-divider" style="margin-top:14px"></div>'
             f'<div class="c-src">{esc(src1)}</div>')
    parts.append(card(next_num(), tag1, body))

    # 球星表现/动态（蓝签）：标题 + 叙述段落
    body = f'<div class="c-title">{esc(nar["sec2_headline"])}</div>'
    for para in nar["sec2_paras"]:
        body += f'<div class="c-body">{esc(para)}</div>'
    body += ('<div class="c-divider"></div>'
             '<div class="c-src">ESPN 技术统计与得分/篮板/助攻榜 · 球星资讯据公开报道</div>')
    # 标签与内容相符：40+ 独秀才「一人之夜」，群星夜用「今日群星」
    _top_pts = max((x.get("points") or 0)
                   for x in (data.get("scorers") or [{}]))
    _n40 = sum(1 for x in (data.get("scorers") or [])
               if (x.get("points") or 0) >= 40)
    sec2_tag = ("球星表现 · 一人之夜" if _top_pts >= 40 and _n40 == 1
                else "球星表现 · 今日群星") if finals else "球星动态 · 场外速览"
    parts.append(card(next_num(), sec2_tag, body, blue=True))

    # 联盟资讯（红签）：标题 + 红点列表，官宣/传闻/伤病/球星/话题加粗前缀
    body = f'<div class="c-title">{esc(nar["sec3_headline"])}</div><ul class="c-list">'
    for item in nar["sec3_items"]:
        m = re.match(r"\[(官宣|传闻|伤病|球星·官宣|球星·传闻|话题|"
                     r"球队·官宣|球队·传闻)\]\s*(.*)", item, re.DOTALL)
        if m:
            rest = m.group(2)
            # 「小标题：内容」的小标题一并加粗
            sub = re.match(r"([^：:]{2,20})[：:]\s*(.*)", rest, re.DOTALL)
            if sub:
                body += (f"<li><b>{m.group(1)} · {esc(sub.group(1))}：</b>"
                         f"{esc(sub.group(2))}</li>")
            else:
                body += f"<li><b>{m.group(1)}：</b>{esc(rest)}</li>"
        else:
            body += f"<li>{esc(item)}</li>"
    body += ('</ul><div class="c-divider"></div>'
             '<div class="c-src">新浪体育 · 直播吧 · 虎扑中文源优先，ESPN 补位 · 官宣/传闻分开标注，'
             '标注「传闻」者未经官方证实</div>')
    parts.append(card(next_num(), "联盟资讯 · 场外速览", body))

    # 中国球员（蓝签）：无消息整块省略（不硬加），有消息才出现
    if nar.get("sec4_paras"):
        body = f'<div class="c-title">{esc(nar["sec4_headline"])}</div>'
        # 子标题按联赛分组渲染（红色 c-sub）：NBA / WNBA·海外女篮 /
        # NCAA · 校园与青年赛场，段落【分组】前缀决定归组
        current_group = None
        for para in nar["sec4_paras"]:
            m = re.match(r"【([^】]+)】\s*(.*)", para, re.DOTALL)
            group, text = (m.group(1), m.group(2)) if m else ("NBA 赛场", para)
            if group != current_group:
                cls = "c-sub first" if current_group is None else "c-sub"
                body += f'<div class="{cls}">{esc(group)}</div>'
                current_group = group
            body += f'<div class="c-body">{esc(text)}</div>'
        body += ('<div class="c-divider"></div>'
                 '<div class="c-src">ESPN 比赛数据 · 直播吧/虎扑/新浪体育留洋动态</div>')
        parts.append(card(next_num(), "中国球员 · 追踪", body, blue=True))

    # 球迷热评（红签）：引语/点评句做标题，背景段做正文（loomy 式）
    sec5_src = ("真实引语 · 虎扑高亮回复/微博大V公开评论，背景据当日赛果"
                if "真实抓取的公开引述" in (nar.get("sec5_para") or "")
                else "编辑点评 · 基于当日赛果与公开报道")
    body = (f'<div class="c-title">{esc(nar["sec5_quote"])}</div>'
            f'<div class="c-body">{esc(nar["sec5_para"])}</div>'
            '<div class="c-divider"></div>'
            f'<div class="c-src">{esc(sec5_src)}</div>')
    parts.append(card(next_num(), "球迷热评 · 一句话", body))

    parts.append("</div>")

    # 明日预告（蓝签，样本中此卡在 .cards 之外，单独 margin）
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
            _short = {"腾讯视频": "腾讯", "CCTV5": "CCTV5",
                      "劲爆体育": "劲爆", "互动直播": "互动"}
            tv_tag = (" ·" + "/".join(_short.get(c, c)
                     for c in (g.get("cn_tv") or []))) if g.get("cn_tv") else ""
            body += (f'<div class="g"><span class="t">{esc(tm.group(1) if tm else "")}</span>'
                     f'{esc(g["away"]["cn"])} vs {esc(g["home"]["cn"])}'
                     f'{esc(tv_tag)}</div>')
        body += "</div></div>"
        # 分析条：焦点战/二番战/连胜与连败/全美直播，标签加粗
        bullets = nar.get("sec6_bullets") or [nar["sec6_para"]]
        body += '<ul class="c-list">'
        for bullet in bullets:
            m = re.match(r"([^：:]{2,8})[：:]\s*(.*)", bullet, re.DOTALL)
            if m:
                body += f"<li><b>{esc(m.group(1))}：</b>{esc(m.group(2))}</li>"
            else:
                body += f"<li>{esc(bullet)}</li>"
        body += "</ul>"
    else:
        tag6 = "明日预告"
        body += f'<div class="c-body">{esc(nar["sec6_para"])}</div>'
    body += ('<div class="c-divider"></div>'
             '<div class="c-src">ESPN 赛程 · 直播吧转播标注（含腾讯/CCTV5/劲爆/互动）· 开赛时间已换算北京时间</div>')
    parts.append(card(next_num(), tag6, body, blue=True, style="margin:15px 34px 0;"))

    # 页脚（样本三段式小字，来源按实际数据如实写）
    gen_time = datetime.now(BEIJING).strftime("%Y-%m-%d %H:%M")
    parts.append(
        '<div class="footer">'
        "<p>信息来源：ESPN 公开接口（赛果、排名、伤病名单与新闻）、新浪体育、虎扑、"
        "直播吧；赛果与明日赛程经多站交叉核对（多数一致为准），交易与球星资讯已标注"
        "官宣/传闻，传闻未经官方证实；球迷引语为真实抓取的公开评论并署名，"
        "话题为编辑转述，不冒充大V原话；球员姓名为中文常用译名，未收录者保留英文原名。</p>"
        "<p>本简报内容均整理自公开报道，仅供休闲参考，不构成任何投资或决策建议；"
        "如有疏漏或出入，以官方发布为准。</p>"
        f"<p>出品日期：{report_date.year}年{report_date.month}月{report_date.day}日"
        f"（北京时间）· {'常规赛版' if report_date.month in (10,11,12,1,2,3,4) else '季后赛版' if report_date.month in (5,6) else '休赛期版'}"
        f" · NBA每日战报 · 生成时间 {gen_time} · "
        f"历史战报 github.com/{REPO}/tree/{BRANCH}/nba</p>"
        "</div></div></body></html>"
    )
    # 每源抓取/入选状态摘要随归档保存（HTML 注释，不显示在长图里）
    if SOURCE_STATUS:
        status_text = "；".join(f"{k}={v}" for k, v in SOURCE_STATUS.items())
        # 叙述来源一并归档（模板/LLM），方便核对某期为何文风不同
        parts.append(f"<!-- 数据源状态: {esc(status_text)}；"
                     f"叙述来源={esc(nar.get('source', ''))} -->")
    return "\n".join(parts)


def build_text(report_date, data, nar, link):
    """纯文本版（邮件正文）：板块编号与长图一致动态顺延。"""
    lines = [
        f"NBA 每日战报｜{report_date.year}年{report_date.month}月{report_date.day}日"
        f"（{WEEKDAY_CN[report_date.weekday()]}）",
        f"一句话总结：{nar['summary']}",
    ]
    num = 0

    def head(title):
        nonlocal num
        num += 1
        lines.extend(["", f"【{num:02d} {title}】"])

    head("今日赛果")
    lines += [nar["sec1_headline"], nar["sec1_intro"]]
    for g, note in zip(data["finals"], nar["game_notes"]):
        lines.append(f"- {game_line(g)}。{note}")
    head("球星表现 · 今日群星" if data["finals"] else "球星动态 · 场外速览")
    lines.append(nar["sec2_headline"])
    lines += nar["sec2_paras"]
    for i, s in enumerate(data["scorers"], 1):
        lines.append(f"{i}. {s['name']}（{s['team']}）{stat_line_cn(s)}｜{s['game']}")
    head("联盟资讯 · 场外速览")
    lines.append(nar["sec3_headline"])
    lines += [f"- {item}" for item in nar["sec3_items"]]
    if nar.get("sec4_paras"):  # 无中国球员消息时整块省略
        head("中国球员 · 追踪")
        lines.append(nar["sec4_headline"])
        current_group = None
        for para in nar["sec4_paras"]:
            m = re.match(r"【([^】]+)】\s*(.*)", para, re.DOTALL)
            group, text = (m.group(1), m.group(2)) if m else ("NBA 赛场", para)
            if group != current_group:
                lines.append(f"【{group}】")
                current_group = group
            lines.append(text)
    head("球迷热评 · 一句话")
    lines += [nar["sec5_quote"], nar["sec5_para"]]
    head("明日预告")
    lines.append(nar["sec6_headline"])
    if data["upcoming"]:
        for g in data["upcoming"]:
            tv = f"，全美直播{'/'.join(g['national_tv'])}" if g.get("national_tv") else ""
            if g.get("cn_tv"):
                tv += "，国内直播" + "/".join(g["cn_tv"])
            lines.append(f"- {g['away']['cn']} @ {g['home']['cn']}（{beijing_tipoff(g)}{tv}）")
    lines += [f"- {b}" for b in (nar.get("sec6_bullets") or [nar["sec6_para"]])]
    lines += ["", f"完整版（含长图）：{link}",
              "数据来源：ESPN 公开接口，自动生成；传闻未经官方证实；话题为编辑转述。"]
    return "\n".join(lines)


def collect_data(report_date):
    result = fetch_results(report_date)
    finals, upcoming = result["finals"], result["upcoming"]
    # 比分交叉验证须在球星榜/杨瀚森/叙述之前，修正后的比分全程一致
    cross_check_scores(finals, report_date, result["stale_days"])
    fetch_game_stories(finals)
    annotate_cn_broadcasts(upcoming)
    scorers = top_scorers(finals)
    yang = fetch_yang_hansen(finals, upcoming, report_date)
    chinese_players = fetch_chinese_players(
        result["game_day"], yang_has_news=yang["has_news"])
    injuries = major_injuries(fetch_injuries())
    trades = fetch_trades()
    star_news = fetch_star_news()
    topic_rss = fetch_topic_rss()
    quotes = fetch_real_quotes(topic_rss, star_news, finals, scorers)
    standings = fetch_standings()
    data = {
        **result, "scorers": scorers, "yang": yang,
        "injuries": injuries, "trades": trades, "standings": standings,
        "star_news": star_news, "topic_rss": topic_rss, "quotes": quotes,
        "chinese_players": chinese_players,
    }
    log(f"数据采集完成：赛果 {len(finals)} 场（美东{result['game_day']}，"
        f"回退 {result['stale_days']} 天，未结束 {result['pending']} 场），"
        f"球星榜 {len(scorers)} 人，伤病 {len(injuries) if injuries else 0} 条，"
        f"交易 {len(trades) if trades else 0} 条，"
        f"球星资讯 {len(star_news['star']) if star_news else 0} 条，"
        f"球队动态 {len(star_news.get('team') or []) if star_news else 0} 条，"
        f"话题 {len(star_news['topic']) if star_news else 0}+RSS{len(topic_rss)} 条，"
        f"杨瀚森有消息={yang['has_news']}，海外中国球员资讯 {len(chinese_players)} 条，"
        f"预告 {len(upcoming)} 场（美东{result['upcoming_day']}）")
    if SOURCE_STATUS:
        log("数据源状态摘要：" + "；".join(
            f"{k}={v}" for k, v in SOURCE_STATUS.items()))
    return data


# ---------- 渲染长图 ----------

def _png_dimensions(png_path):
    """读 PNG IHDR 宽高（不依赖 PIL）。"""
    import struct
    with open(png_path, "rb") as f:
        head = f.read(24)
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


def _png_pixel_problems(png_path):
    """像素自检（借鉴 loomy 绿边扫描）：纯绿哨兵像素、四边裁切迹象。

    PIL 不可用时只做尺寸检查（requirements 已含 pillow，Actions 环境
    有）；返回问题列表，空 = 通过。
    """
    problems = []
    dims = _png_dimensions(png_path)
    if not dims:
        return ["PNG 文件头异常"]
    width, height = dims
    if width != 1920:  # 960px 海报 × device_scale_factor 2
        problems.append(f"图片宽度 {width} != 1920")
    if height < 2000:
        problems.append(f"图片高度 {height} 过小，疑似截断")
    try:
        from PIL import Image
    except ImportError:
        log("PIL 不可用，出图自检跳过像素扫描（仅查尺寸）")
        return problems
    im = Image.open(png_path).convert("RGB")
    # 纯绿哨兵像素扫描（旧版绿色底残留/裁切露出哨兵色即判失败）
    small = im.resize((480, max(1, im.height * 480 // im.width)))
    raw = small.tobytes()
    green = sum(1 for i in range(0, len(raw) - 2, 3)
                if raw[i + 1] > 200 and raw[i] < 80 and raw[i + 2] < 80)
    if green:
        problems.append(f"发现 {green} 个纯绿哨兵像素（缩放图）")
    # 页脚完整：底部 240px（缩放前）内应有页脚文字的非底色像素，
    # 且最底一行应为海报底色 #0A1226（没被裁切到文字中间）
    bg = (10, 18, 38)
    bottom = im.crop((0, max(0, im.height - 240), im.width, im.height))
    raw = bottom.resize((480, 60)).tobytes()
    non_bg = sum(1 for i in range(0, len(raw) - 2, 3)
                 if sum(abs(raw[i + j] - bg[j]) for j in range(3)) > 60)
    if non_bg < 50:
        problems.append("底部区域无页脚文字像素，疑似页脚缺失/截断")
    last_row = [im.getpixel((x, im.height - 1))
                for x in range(0, im.width, 40)]
    if any(sum(abs(a - b) for a, b in zip(px, bg)) > 60 for px in last_row):
        problems.append("图片最底行非海报底色，疑似裁切到内容中间")
    return problems


def _dom_problems(page):
    """DOM 自检：标题溢出、海报宽度、页脚位置。返回问题列表。"""
    return page.evaluate("""() => {
      const problems = [];
      const poster = document.querySelector('.poster');
      if (!poster) return ['找不到 .poster'];
      if (Math.abs(poster.getBoundingClientRect().width - 960) > 1)
        problems.push('海报宽度不是 960px: ' + poster.getBoundingClientRect().width);
      document.querySelectorAll('.main-title,.c-title,.g-line,.tag')
        .forEach(el => {
          if (el.scrollWidth > el.clientWidth + 2)
            problems.push('元素横向溢出: ' + el.className + ' '
              + el.textContent.slice(0, 24));
        });
      const footer = document.querySelector('.footer');
      if (!footer) problems.push('找不到页脚 .footer');
      else {
        const fr = footer.getBoundingClientRect();
        const pr = poster.getBoundingClientRect();
        if (fr.bottom > pr.bottom + 2) problems.push('页脚超出海报底部');
        if (!footer.textContent.includes('出品日期'))
          problems.push('页脚缺少出品日期');
      }
      if (document.documentElement.scrollWidth > 962)
        problems.push('页面横向溢出: ' + document.documentElement.scrollWidth);
      return problems;
    }""")


def render_png(html_path, png_path):
    """渲染长图 + 出图自检（借鉴 loomy）。

    自检：DOM 查标题溢出/海报宽度/页脚完整，像素查尺寸/绿边/底部
    裁切。失败日志报警并重渲染一次，仍失败抛错标红，不假成功。
    """
    from playwright.sync_api import sync_playwright

    last_problems = []
    for attempt in (1, 2):
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(
                viewport={"width": 960, "height": 1200},
                device_scale_factor=2,
            )
            page.goto(html_path.resolve().as_uri(), wait_until="networkidle")
            problems = _dom_problems(page)
            page.screenshot(path=str(png_path), full_page=True)
            browser.close()
        size = png_path.stat().st_size
        if size < 10_000:
            problems.append(f"PNG 仅 {size} 字节，疑似空白/截断")
        problems += _png_pixel_problems(png_path)
        if not problems:
            dims = _png_dimensions(png_path)
            log(f"长图已生成并通过出图自检：{png_path}"
                f"（{dims[0]}x{dims[1]}，{size/1024:.0f} KB）")
            return
        last_problems = problems
        log(f"警告：出图自检第 {attempt} 次未通过：{problems}"
            + ("，重渲染一次" if attempt == 1 else ""))
    raise RuntimeError(f"长图出图自检两次未通过，不假成功：{last_problems}")


def make_push_image(png_path, push_path):
    """推送压缩图：720px 宽 + 128 色量化 PNG，目标 <800KB。

    全图 PNG 1920px 宽、3MB+，微信 PushPlus 页里加载不出来（2026-12-19
    实测）；960px JPEG 在 12 场比赛日也有 1.1MB。720px 量化 PNG 约
    680KB 且文字可读，点开再看全图。文件名 nba-YYYY-MM-DD-push.png
    匹配 workflow 的 git add nba/nba-*.png，无需改 workflow。
    """
    from PIL import Image

    im = Image.open(png_path).convert("RGB")
    w = 720
    small = im.resize((w, im.height * w // im.width), Image.LANCZOS)
    small.quantize(colors=128, method=Image.MEDIANCUT).save(
        push_path, optimize=True)
    size = push_path.stat().st_size
    log(f"推送压缩图已生成：{push_path}（{small.width}x{small.height}，"
        f"{size/1024:.0f} KB）")
    return push_path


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


def send_pushplus(report_date, summary, png_link, push_link):
    token = os.environ.get("PUSHPLUS_TOKEN", "").strip()
    if not token:
        raise RuntimeError("PushPlus 未发送：缺少 Secret PUSHPLUS_TOKEN")
    title = f"NBA日报 {report_date:%Y-%m-%d}"
    _wait_cdn_image(push_link)
    # html 模板：微信推送里直接显示长图。图片文件名带日期、每天不重名，
    # 再带确定性的日期参数 ?v=YYYYMMDD 防 CDN 旧缓存（同日补跑覆盖时
    # 链接保持稳定，不用随机数）。
    img_src = f"{push_link}?v={report_date:%Y%m%d}"
    html_content = (
        f"<p>{html_lib.escape(summary)}</p>"
        # 点图/按钮打开全尺寸 PNG 长图（微信内可放大）。不要链 .html：
        # jsdelivr 对 html 返回 text/plain，点开是源码（2026-12-19 实测）。
        f'<p><a href="{png_link}"><img src="{img_src}" style="width:100%" '
        f'alt="NBA日报长图（点图看大图）"></a></p>'
        f'<p style="text-align:center">'
        f'<a href="{png_link}" style="display:inline-block;padding:10px 28px;'
        f'background:#1D428A;color:#ffffff;text-decoration:none;'
        f'border-radius:6px;font-size:16px">打开完整战报大图</a></p>'
        f'<p>大图链接：<a href="{png_link}">{png_link}</a></p>'
    )
    try:
        result = _pushplus_post(token, title, html_content, "html")
        log(f"PushPlus 已推送长图（html 模板，code=200，流水号 {result.get('data')}）")
        return
    except Exception as e:  # noqa: BLE001
        log(f"警告：PushPlus html 模板发送失败（{e}），回退文本模板重发一次")
    # 回退文本模板，保证推送到达；回退也失败则抛错标红，不假成功
    result = _pushplus_post(token, title, f"{summary}\n\n完整战报大图：{png_link}", "txt")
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
    push_path = out_dir / f"nba-{report_date:%Y-%m-%d}-push.png"
    link = f"https://cdn.jsdelivr.net/gh/{REPO}@{BRANCH}/nba/{html_path.name}"
    png_link = f"https://cdn.jsdelivr.net/gh/{REPO}@{BRANCH}/nba/{png_path.name}"
    push_link = f"https://cdn.jsdelivr.net/gh/{REPO}@{BRANCH}/nba/{push_path.name}"
    text_path = out_dir / f".nba-{report_date:%Y-%m-%d}.txt"  # 正文缓存（不提交）

    if not args.send_only:
        data = collect_data(report_date)
        nar = llm_narrative(report_date, data, template_narrative(report_date, data))
        log(f"叙述来源：{nar['source']}")
        out_dir.mkdir(parents=True, exist_ok=True)
        html_path.write_text(build_html(report_date, data, nar), encoding="utf-8")
        log(f"HTML 已生成：{html_path}")
        render_png(html_path, png_path)
        make_push_image(png_path, push_path)
        text = build_text(report_date, data, nar, png_link)
        text_path.write_text(
            json.dumps({"summary": nar["summary"], "text": text}, ensure_ascii=False),
            encoding="utf-8",
        )
        log(f"大图链接：{png_link}（HTML 归档：{link}，jsdelivr 打开为源码，勿推送）")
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
        text = f"{summary}\n\n完整战报大图：{png_link}"

    errors = []
    for name, fn in [
        ("邮件", lambda: send_email(report_date, text, html_path, png_path)),
        ("PushPlus", lambda: send_pushplus(report_date, summary, png_link, push_link)),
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
