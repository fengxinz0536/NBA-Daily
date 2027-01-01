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
   用球星资讯（代言、中国行等）与球迷话题填补；版面弹性化
   （比赛少球星展开、比赛多赛果紧凑，长图高度逐日变）。
   话题条为 ESPN 话题报道的编辑转述（标明来源、不冒充原话），或可选
   NEWS_RSS_URLS 公开 RSS 订阅。05 板块真实引语来源（近 48 小时）：
   虎扑湿乎乎的话题高亮回复（直抓公开页）、微博 NBA 大V评论（微博
   RSS 中文引语、ESPN 英文引述（微博/RSSHub 渠道已于 2026-12-28
   按用户指令停用）；抓到就用引号体+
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
   LLM_API_KEY / LLM_BASE_URL / LLM_MODEL，则调用智谱 GLM（OpenAI
   兼容接口，默认 glm-4-flash 免费版）生成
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
   重发一次，两次都失败才标红）。推送只有 PushPlus 一个渠道
   （2026-12-18 用户定版，不要邮件）；同日重复运行靠发送标记
   幂等跳过（NBA_FORCE_SEND=1 可强制重发）。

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
    LLM_API_KEY / LLM_BASE_URL / LLM_MODEL（可选，不填走模板叙述；
      只填 KEY 时默认智谱 GLM 免费版，不会误配付费供应商）
    NBA_TIME_BUDGET_SEC（可选，生成阶段全局时间预算秒，默认 720）
    NBA_FORCE_SEND=1（可选，绕过同日已发送标记强制重发）
PushPlus 未配置或推送失败：打印明确错误并以非零状态退出，绝不假成功。
"""

import argparse
import hashlib
import html as html_lib
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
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
    "Jamal Murray": "默里", "Aaron Gordon": "阿隆·戈登",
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
    "Keegan Murray": "基根·默里", "Lauri Markkanen": "马尔卡宁",
    "Keyonte George": "基昂特·乔治", "Walker Kessler": "凯斯勒",
    "Deni Avdija": "阿夫迪亚", "Shaedon Sharpe": "夏普",
    "Scoot Henderson": "亨德森", "Yang Hansen": "杨瀚森",
    "Josh Giddey": "吉迪", "Nikola Vucevic": "武切维奇",
    "Coby White": "科比·怀特", "Alex Sarr": "萨尔",
    "Bilal Coulibaly": "库利巴利", "Khris Middleton": "米德尔顿",
    "Cam Thomas": "卡梅伦·托马斯", "Nic Claxton": "克拉克斯顿",
    "Kyle Anderson": "李凯尔", "Gary Payton II": "佩顿二世",
    "Tim Hardaway Jr.": "小蒂姆·哈达威", "Collin Sexton": "塞克斯顿",
    "Dejounte Murray": "德章泰·默里", "Zion Williamson": "锡安",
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
    "Darius Acuff Jr.": "小达里厄斯·埃卡夫",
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
    "Jabari Walker": "贾巴里·沃克", "Kris Murray": "克里斯·默里",
    "Cody Williams": "科迪·威廉姆斯", "Brice Sensabaugh": "森萨博",
    "Isaiah Collier": "科利尔", "Kyle Filipowski": "菲利波夫斯基",
    "Ben Simmons": "本·西蒙斯", "Cam Johnson": "卡梅伦·约翰逊",
    "Day'Ron Sharpe": "夏普", "Ziaire Williams": "扎伊尔·威廉姆斯",
    "Noah Clowney": "克洛尼", "Keon Johnson": "基翁·约翰逊",
    "AJ Dybantsa": "AJ·迪班萨", "Max Christie": "克里斯蒂",
    # 2026-12-24 期怪译名补齐（音译兜底逐字母硬拼的八人）
    "Luguentz Dort": "多尔特", "Isaiah Joe": "以赛亚·乔",
    "Buddy Hield": "希尔德", "Nate Bittle": "比特",
    "Aday Mara": "马拉", "Jeremiah Fears": "费尔斯",
    "Obi Toppin": "托平", "Darius Acuff": "达里厄斯·埃卡夫",
    "Jaden Springer": "斯普林格", "Tre Johnson": "特雷·约翰逊",
    # 历史名（里程碑条残留英文 2026-12-27 Dale Ellis）
    "Dale Ellis": "戴尔·埃利斯", "Scottie Pippen": "皮蓬",
    "Michael Jordan": "乔丹", "Kobe Bryant": "科比",
    "Wilt Chamberlain": "张伯伦", "Kareem Abdul-Jabbar": "贾巴尔",
    "Shaquille O'Neal": "奥尼尔", "Tim Duncan": "邓肯",
    "Dirk Nowitzki": "诺维茨基", "Vince Carter": "卡特",
    "Ray Allen": "雷·阿伦", "Reggie Miller": "雷吉·米勒",
    "Gary Payton": "加里·佩顿", "Gary Trent": "加里·特伦特",
    "Robert Williams III": "罗威", "Robert Williams": "罗威",
    # 2026-12-28 loomy 译名对齐：伦德博格（音译兜底曾拼成勒恩德博尔格）
    "Yaxel Lendeborg": "伦德博格", "Iffe Lundberg": "伦德博格",
}


def _norm_name(name):
    """去掉重音符号并统一空白，便于匹配 ESPN 姓名写法差异。"""
    import unicodedata
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip()


_PLAYER_CN_NORM = {_norm_name(k): v for k, v in PLAYER_CN.items()}
_UNMAPPED_NAMES = set()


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
        en_base = re.sub(r"\s+(Jr\.|Sr\.|II|III|IV)$", "", _norm_name(en))
        if en_base.split()[-1:] == [surname]:
            return cn.split("·")[-1]
    _UNMAPPED_NAMES.add(name)  # 归档注释留痕，次日照单补映射表
    # 姓氏音译兜底（2026-12-23 AJ Dybantsa 裸奔英文上版）：映射与
    # 同姓都 miss 时逐音节音译，宁可音译不准也不上版英文原名
    return _transliterate_surname(surname) or name


_SYLLABLE_CN = [
    ("sch", "施"), ("sh", "什"), ("ch", "奇"), ("th", "斯"), ("ph", "夫"),
    ("ck", "克"), ("gh", "格"), ("qu", "奎"), ("x", "克斯"), ("j", "杰"),
    ("z", "兹"), ("v", "维"), ("y", "伊"), ("w", "韦"),
]
_VOWEL_CN = {"a": "阿", "e": "埃", "i": "伊", "o": "奥", "u": "乌"}
_CONS_CN = {"b": "布", "c": "克", "d": "德", "f": "弗", "g": "格",
            "h": "赫", "k": "克", "l": "尔", "m": "马", "n": "恩",
            "p": "普", "r": "尔", "s": "斯", "t": "特"}
# 辅音+元音音节表（do->多、ma->马、jo->乔、to->托、fe->费），
# 替代旧「辅音字+吞元音」的生硬拼法
_CV_CN = {"do": "多", "ma": "马", "jo": "乔", "to": "托", "fe": "费",
          "ba": "巴", "ka": "卡", "la": "拉", "na": "纳", "pa": "帕",
          "ra": "拉", "sa": "萨", "ta": "塔", "wa": "瓦", "za": "扎",
          "be": "贝", "de": "德", "ge": "格", "ke": "克", "le": "勒",
          "me": "梅", "ne": "内", "pe": "佩", "re": "雷", "se": "塞",
          "te": "特", "bi": "比", "di": "迪", "gi": "吉", "ki": "基",
          "li": "李", "mi": "米", "ni": "尼", "pi": "皮", "ri": "里",
          "si": "西", "ti": "蒂", "bo": "博", "go": "戈", "ko": "科",
          "lo": "洛", "mo": "莫", "no": "诺", "po": "波", "ro": "罗",
          "so": "索", "wo": "沃", "bu": "布", "du": "杜", "gu": "古",
          "ku": "库", "lu": "卢", "mu": "穆", "nu": "努", "pu": "普",
          "ru": "鲁", "su": "苏", "tu": "图", "ha": "哈", "he": "赫",
          "hi": "希", "ho": "霍", "hu": "胡", "ja": "贾", "je": "杰",
          "ji": "吉", "ju": "朱", "va": "瓦", "ve": "韦", "vi": "维",
          "vo": "沃", "vu": "武"}


def cn_names_in_text(text):
    """正文里已知英文球员名替换为中文译名（历史名残留拦截）。"""
    t = text or ""
    # 旧译名/音译兜底怪名归一到常用译名（2026-12-28 loomy 对比）
    for _old, _new in (("勒恩德博尔格", "伦德博格"),
                       ("贾马尔·穆雷", "默里"), ("贾马尔·默里", "默里"),
                       ("基根·穆雷", "基根·默里"),
                       ("德章泰·穆雷", "德章泰·默里"),
                       ("克里斯·穆雷", "克里斯·默里")):
        t = t.replace(_old, _new)
    for en, cn in sorted(PLAYER_CN.items(), key=lambda kv: -len(kv[0])):
        if en in t:
            t = re.sub(rf"(?<![A-Za-z]){re.escape(en)}(?![A-Za-z])", cn, t)
    return t


def _transliterate_surname(surname):
    """英文姓氏粗音译（兜底用）：按辅音+元音音节切分映射汉字。"""
    t = re.sub(r"[^A-Za-z]", "", surname or "").lower()
    if len(t) < 2:
        return ""
    t = re.sub(r"([bcdfghjklmnpqrstvwxz])\1+", r"\1", t)  # pp/tt 合并
    # 元音组合先行占位，避免逐个出字（Fears 的 ea、Hield 的 ie）
    _ph = {}
    for i, (digraph, cn) in enumerate((("ea", "伊"), ("ie", "伊"),
                                       ("ee", "伊"), ("oo", "乌"),
                                       ("ou", "奥"))):
        if digraph in t:
            key = chr(0xE000 + i)
            _ph[key] = cn
            t = t.replace(digraph, key)
    out, i = [], 0
    while i < len(t):
        matched = False
        for pat, cn in _SYLLABLE_CN:
            if t.startswith(pat, i):
                out.append(cn); i += len(pat); matched = True; break
        if matched:
            # 辅音后跟元音时吞掉元音（音节已含韵母近似）
            if i < len(t) and t[i] in _VOWEL_CN and out[-1] not in ("伊",):
                i += 1
            continue
        c = t[i]
        if c in _ph:
            out.append(_ph[c]); i += 1
        elif c in _VOWEL_CN:
            out.append(_VOWEL_CN[c]); i += 1
        elif c in _CONS_CN:
            pair = t[i:i + 2]
            if pair in _CV_CN:
                out.append(_CV_CN[pair]); i += 2
            else:
                out.append(_CONS_CN[c]); i += 1
                if i < len(t) and t[i] in _VOWEL_CN:
                    i += 1
        else:
            i += 1
    return "".join(out)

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
    # 失败态不被后续空结果的「成功」覆盖（审计9）：同源先失败后成功
    # 时保留失败记录并附注，避免归档注释把故障洗成正常。
    old = SOURCE_STATUS.get(name, "")
    if ("失败" in old or "异常" in old) and "成功" in status \
            and "失败" not in status:
        SOURCE_STATUS[name] = f"{old}（后续{status}）"
    else:
        SOURCE_STATUS[name] = status


# ---------- 全局时间预算（工程审计10） ----------
# workflow timeout-minutes=20，安装依赖+Chromium 约占数分钟；生成阶段
# 给 720s 预算（NBA_TIME_BUDGET_SEC 可调）。可选采集阶段在剩余时间
# 不足时跳过并记录，先出刊再说，绝不被硬杀到无归档无通知。
_BUDGET = {"deadline": None, "total": None}


def start_time_budget(seconds=None):
    if seconds is None:
        try:
            seconds = int(os.environ.get("NBA_TIME_BUDGET_SEC", "720"))
        except ValueError:
            seconds = 720
    _BUDGET["total"] = seconds
    _BUDGET["deadline"] = time.monotonic() + seconds
    log(f"全局时间预算 {seconds}s（超时跳过可选采集，先出刊）")
    return seconds


def budget_remaining():
    if _BUDGET["deadline"] is None:
        return None
    return _BUDGET["deadline"] - time.monotonic()


def budget_ok(min_remaining, stage):
    """剩余预算够跑 stage 才 True；不够则记录并返回 False（跳过）。"""
    left = budget_remaining()
    if left is None or left >= min_remaining:
        return True
    log(f"时间预算剩余 {left:.0f}s < {min_remaining}s，跳过可选阶段：{stage}")
    note_source("时间预算", f"剩余{left:.0f}s跳过{stage}")
    return False


def _capped_timeout(default):
    left = budget_remaining()
    if left is None:
        return default
    return max(3, min(default, int(left)))


def _anchor_dt(report_date=None):
    """时间窗锚点：补跑（report_date 早于北京今天）锚定战报日 14:30，
    不混入当日新闻；当日运行用当前时间（审计6）。"""
    now = datetime.now(timezone.utc)
    if report_date is None:
        return now
    today_bj = datetime.now(BEIJING).date()
    if report_date >= today_bj:
        return now
    return datetime(report_date.year, report_date.month, report_date.day,
                    14, 30, tzinfo=BEIJING)


def _get_with_retry(url, headers=None, timeout=20):
    """GET：超时/连接错误/5xx 重试 1 次；429 与其他 4xx 不重试（审计9）。"""
    last = None
    for attempt in (1, 2):
        try:
            resp = requests.get(url, headers=headers or HEADERS,
                                timeout=timeout)
            if getattr(resp, "status_code", 200) >= 500 and attempt == 1:
                log(f"抓取 {url} 返回 {resp.status_code}，重试 1 次")
                continue
            resp.raise_for_status()
            return resp
        except (requests.Timeout, requests.ConnectionError) as e:
            last = e
            if attempt == 1:
                log(f"抓取 {url} 超时/连接失败，重试 1 次: {e}")
                continue
            raise
    raise last  # pragma: no cover


# 英文占比校验：03/04 不得出现英文标题/大段英文（2026-12-20 用户
# 反馈「传闻部分英文内容太多」——LLM 把英文 headline 原样当小标题）。
# 允许的英文缩写（NBA/MVP/G League 等）先剔除再算占比。
_EN_ALLOWED = re.compile(
    r"\b(NBA|WNBA|MVP|NCAA|ESPN|WNBL|NJCAA|CBA|G\s*League|"
    r"NBA\s*TV|ABC|TNT|NBC|Prime\s*Video|Peacock|CCTV5\+?)\b", re.IGNORECASE)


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
            resp = requests.get(url, params=params, headers=HEADERS,
                                timeout=_capped_timeout(30))
            if resp.status_code == 429:
                # 限流不重试，越重试越封（审计9）
                raise RuntimeError(f"抓取被限流 429，不重试: {url}")
            resp.raise_for_status()
            return resp.json()
        except RuntimeError:
            raise
        except Exception as e:  # noqa: BLE001
            last_err = e
            status = getattr(getattr(e, "response", None), "status_code", None)
            log(f"抓取失败（第 {attempt}/{retries} 次）{url} params={params}: {e}")
            if status and 400 <= status < 500:
                break  # 4xx 重试无意义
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
                    stat_leaders[cat].append({"name": cn, "value": num,
                                              "display": str(val)})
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
        # pre/in/post：预告只收未开赛（审计11），进行中不混入明日预告
        "state": status.get("state") or ("post" if status.get("completed")
                                         else "pre"),
        "detail": status.get("shortDetail") or status.get("detail") or "",
        "date_utc": event.get("date", ""),
        "national_tv": national,
    }


def fetch_scoreboard(day):
    data = fetch_json(SCOREBOARD_URL, params={"dates": day.strftime("%Y%m%d"), "limit": 50})
    return [parse_game(e) for e in data.get("events") or []]


_CN_TO_ABBR = {}
for _abbr, _cn in TEAM_CN.items():
    _CN_TO_ABBR.setdefault(_cn, _abbr)


def _cn_game(away_cn, away_score, home_cn, home_score):
    """中文源比分构造的最小赛果 dict（形状与 parse_game 一致）。"""
    def side(cn, score, other):
        return {"abbr": _CN_TO_ABBR.get(cn, ""), "cn": cn,
                "score": str(score), "record": "",
                "winner": score > other, "leaders": [],
                "stat_leaders": {"points": [], "rebounds": [],
                                 "assists": []},
                "rating_lines": {}}
    return {"event_id": "", "away": side(away_cn, away_score, home_score),
            "home": side(home_cn, home_score, away_score),
            "completed": True, "state": "post", "detail": "中文源赛果",
            "date_utc": "", "national_tv": [], "cn_fallback": True}


def cn_fallback_finals(report_date):
    """ESPN scoreboard 挂掉时的最小兜底（工程审计9）：用虎扑结构化
    比分 + 直播吧/虎扑/新浪标题比分构造赛果，至少赛果板块能出刊。
    球星数据/排名/预告缺失则相应板块降级，绝不编造。返回 finals 列表
    （可能为空）。标题比分按「客-主」惯例；虎扑结构化带主客标注优先。"""
    games = {}
    try:
        for pair, vote in _fetch_hupu_scores(report_date).items():
            (t1, s1), (t2, s2) = sorted(vote.items())
            games[pair] = (t1, s1, t2, s2)
    except Exception as e:  # noqa: BLE001
        log(f"中文源兜底：虎扑比分失败 {e}")
    for label, fn in (("直播吧", _fetch_zhibo8_titles),
                      ("虎扑", _fetch_hupu_titles),
                      ("新浪", _fetch_sina_titles)):
        try:
            for pair, vote in _score_votes_from_titles(
                    fn(), report_date).items():
                if pair not in games:
                    (t1, s1), (t2, s2) = vote.items()
                    games[pair] = (t1, s1, t2, s2)
        except Exception as e:  # noqa: BLE001
            log(f"中文源兜底：{label}标题失败 {e}")
    finals = [_cn_game(a, sa, h, sh) for a, sa, h, sh in games.values()]
    log(f"中文源兜底构造赛果 {len(finals)} 场")
    return finals


def fetch_results(report_date):
    """按战报日期（北京时间）确定赛果日与预告日。

    目标赛果日 = 美东 report_date-1（北京时间当天凌晨至上午打完的比赛）。
    该日赛程为空（圣诞夜/全明星周末等联盟休战日）→ 按无比赛日出刊，
    绝不回退重发上一比赛日赛果（2026-12-25 期险些重发 12-23 的 15 场）；
    该日有赛程但尚无完赛（提前手动运行）→ 回退最近完赛日并标记 stale。
    预告取美东 report_date 当晚（北京时间次日凌晨）未开赛的比赛，
    没有则往后找最近一天。
    返回 dict：game_day/finals/pending/stale_days/upcoming_day/upcoming。
    """
    target_day = report_date - timedelta(days=1)
    game_day, finals, pending, stale = None, [], 0, 0
    try:
        target_games = fetch_scoreboard(target_day)
    except Exception as e:  # noqa: BLE001
        # ESPN 单点兜底（工程审计9）：scoreboard 挂了用中文源构造
        # 赛果出刊，预告/球星数据降级，不整期停刊。
        log(f"ESPN scoreboard 抓取失败（{e}），启用中文源赛果兜底")
        note_source("ESPN比分", f"scoreboard失败启用中文源兜底: {e}")
        finals = cn_fallback_finals(report_date)
        return {"game_day": target_day, "finals": finals, "pending": 0,
                "stale_days": 0, "upcoming_day": None, "upcoming": [],
                "espn_fallback": bool(finals)}
    log(f"赛果候选日 美东{target_day}：共 {len(target_games)} 场，"
        f"已完赛 {sum(1 for g in target_games if g['completed'])} 场")
    if not target_games:
        # 联盟休战日：无比赛日出刊（01/02 改资讯、04 待命+下一场、
        # 06 圣诞大战预告），不拿上一比赛日冒充本期赛果。
        game_day, finals, stale, pending = target_day, [], 0, 0
        log(f"目标比赛日美东{target_day}赛程为空，联盟休战日，"
            "按无比赛日处理，本期以联盟/球星资讯为主")
    for back in range(0, 5) if game_day is None else ():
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
        try:
            _sb = fetch_scoreboard(day)
        except Exception as e:  # noqa: BLE001
            log(f"预告 scoreboard 抓取失败（美东{day}）：{e}，本期无预告")
            break
        games = [g for g in _sb
                 if g.get("state", "pre") == "pre" and not g["completed"]]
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


def _score_votes_from_titles(titles, report_date=None):
    """新闻标题里的比分 -> {frozenset(队名对): {队名: 得分}}。

    标题比分顺序按「客-主」惯例，但投票按队名归属存，不依赖主客顺序，
    与 ESPN 比对时逐队核对，避免主客写反误判。report_date 给定时只收
    战报日（北京时间）标题，旧闻比分不投票（审计7）。
    """
    votes = {}
    for _t in titles or []:
        title, _when, _link = _t[:3]
        if report_date is not None and _when is not None:
            try:
                if _when.astimezone(BEIJING).date() != report_date:
                    continue
            except (AttributeError, ValueError):
                pass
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


_CHECK_SOURCE_DISPLAY = {"虎扑比分": "虎扑", "虎扑标题": "虎扑",
                         "直播吧标题": "直播吧", "新浪标题": "新浪体育"}


def sec1_check_sources(finals):
    """L. 01 赛果实际参与比分互校的中文源（无则空列表）。"""
    out = []
    for g in finals or []:
        for n in g.get("cn_check_sources") or []:
            if n not in out:
                out.append(n)
    return sorted(out, key=lambda x: ("新浪体育", "虎扑", "直播吧").index(x)
                  if x in ("新浪体育", "虎扑", "直播吧") else 9)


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
    _seen_titles = set()  # 跨源同题转载只算一票（审计7）
    for label, fn in (("直播吧标题", _fetch_zhibo8_titles),
                      ("虎扑标题", _fetch_hupu_titles),
                      ("新浪标题", _fetch_sina_titles)):
        try:
            fresh = []
            for _t in fn():
                _key = re.sub(r"\s+", "", _t[0])
                if _key in _seen_titles:
                    continue
                _seen_titles.add(_key)
                fresh.append(_t)
            votes = _score_votes_from_titles(fresh, report_date)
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
        # L. 记下真正参与本场比分互校的中文源（01 卡来源行/页脚按此写）
        g["cn_check_sources"] = sorted(
            {_CHECK_SOURCE_DISPLAY.get(n, n) for n, _v in cn_votes},
            key=lambda x: ("新浪体育", "虎扑", "直播吧").index(x)
            if x in ("新浪体育", "虎扑", "直播吧") else 9)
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
               f"存疑保留ESPN{disputed}，参与源="
               f"{'/'.join(sec1_check_sources(finals)) or '无'}")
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
    if len(out) != 30:
        # 30 队校验（审计11）：不全时记录异常，叙述仍可用已有部分
        note_source("ESPN排名", f"异常：仅{len(out)}队（应为30队）")
        log(f"警告：排名数据只有 {len(out)} 队（应为 30 队），可能不完整")
    else:
        note_source("ESPN排名", "抓取成功，30队齐全")
    return out


def _standings_snapshot_comment(standings):
    """本期排名快照编码进归档注释，供次日算排名异动（零 workflow
    改动，同 ESPN 新闻池机制）。只存 conf/seed/胜负，体积小。"""
    import base64
    if not standings:
        return ""
    snap = {abbr: [st.get("conf", ""), st.get("seed"),
                   st.get("wins"), st.get("losses")]
            for abbr, st in standings.items()}
    raw = json.dumps(snap, ensure_ascii=False).encode()
    return "排名快照=" + base64.b64encode(raw).decode()


def _load_prev_standings(report_date, out_dir="nba"):
    """读往期归档 HTML 注释里的排名快照（战报日之前最近一期）。

    无快照（首期/旧归档）返回 {}，排名异动行不出现，不编造昨日
    排名。"""
    import base64
    try:
        files = sorted(Path(out_dir).glob("nba-*.html"))
    except Exception:  # noqa: BLE001
        return {}
    for f in reversed(files):
        m = re.match(r"nba-(\d{4}-\d{2}-\d{2})\.html$", f.name)
        if not m or m.group(1) >= str(report_date):
            continue
        try:
            mm = re.search(r"排名快照=([A-Za-z0-9+/=]+)",
                           f.read_text(encoding="utf-8",
                                       errors="ignore"))
            if not mm:
                continue
            snap = json.loads(base64.b64decode(mm.group(1)).decode())
        except Exception:  # noqa: BLE001 损坏静默跳过
            continue
        return {abbr: {"conf": v[0], "seed": v[1], "wins": v[2],
                       "losses": v[3]}
                for abbr, v in snap.items()
                if isinstance(v, list) and len(v) == 4}
    return {}


def ranking_movement_line(finals, standings, prev_standings):
    """01 排名异动行（2026-12-29 老梦拍板）：只报当日出赛球队跨
    季后赛直通区（前6）/附加赛区（前10）/登顶或排名升降≥3位的
    异动，有异动才出现，无异动/无昨日快照返回空串。"""
    if not finals or not standings or not prev_standings:
        return ""
    played = []
    for g in finals:
        for side in (g["away"], g["home"]):
            if side["abbr"] not in played:
                played.append(side["abbr"])
    events = []  # (优先级, 文案)
    for abbr in played:
        now = standings.get(abbr) or {}
        prev = prev_standings.get(abbr) or {}
        seed, pseed = now.get("seed"), prev.get("seed")
        conf = now.get("conf") or prev.get("conf") or ""
        if not seed or not pseed or seed == pseed or not conf:
            continue
        name = team_cn(abbr)
        if pseed > 1 and seed == 1:
            events.append((0, f"{name}登顶{conf}"))
        elif pseed == 1 and seed > 1:
            events.append((0, f"{name}跌至{conf}第{seed}，让出榜首"))
        elif pseed > 6 and seed <= 6:
            events.append(
                (1, f"{name}升至{conf}第{seed}，挤进季后赛直通区"))
        elif pseed <= 6 and seed > 6:
            events.append(
                (1, f"{name}跌至{conf}第{seed}，掉出季后赛直通区"))
        elif pseed > 10 and seed <= 10:
            events.append(
                (2, f"{name}升至{conf}第{seed}，重返附加赛区"))
        elif pseed <= 10 and seed > 10:
            events.append(
                (2, f"{name}跌至{conf}第{seed}，跌出附加赛区"))
        elif abs(seed - pseed) >= 3:
            events.append(
                (3, f"{name}{conf}排名{'升' if seed < pseed else '跌'}"
                    f"至第{seed}"))
    if not events:
        return ""
    events.sort(key=lambda x: x[0])
    return "排名异动：" + "；".join(t for _p, t in events[:2]) + "。"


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


def upcoming_beijing_date(upcoming):
    """预告首场北京时间日期（无则 None）。"""
    for g in upcoming or []:
        try:
            return datetime.strptime(g["date_utc"], "%Y-%m-%dT%H:%MZ") \
                .replace(tzinfo=timezone.utc).astimezone(BEIJING).date()
        except (ValueError, TypeError, KeyError):
            continue
    return None


def relative_day_word(report_date, upcoming):
    """预告相对称呼按实际间隔：明天/后天/M月D日（跳休赛日不得把
    后天叫明天，2026-12-24 圣诞大战12-26被称明天）。"""
    d = upcoming_beijing_date(upcoming)
    if d is None or report_date is None:
        return "下一比赛日", "下一比赛日"
    delta = (d - report_date).days
    if delta <= 1:
        return "明天", "明日"
    if delta == 2:
        return "后天", "后日"
    return f"{d.month}月{d.day}日", f"{d.month}月{d.day}日"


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
        # 转播别名扩表（审计11）：腾讯体育/咪咕/CCTV5+ 等归一化；
        # CCTV5+ 须先于 CCTV5 判定，避免被吞
        _alias = (("腾讯视频", ("腾讯视频", "腾讯体育")),
                  ("CCTV5+", ("CCTV5+", "CCTV-5+", "CCTV5＋")),
                  ("CCTV5", ("CCTV5", "CCTV-5")),
                  ("咪咕", ("咪咕视频", "咪咕")),
                  ("劲爆体育", ("劲爆体育",)),
                  ("互动直播", ("互动直播",)))
        channels = []
        for canon, names in _alias:
            if canon == "CCTV5" and "CCTV5+" in channels:
                text = text.replace("CCTV5+", "").replace("CCTV-5+", "")
            if any(nm in text for nm in names):
                channels.append(canon)
        out.append({"when": when_s, "teams": teams, "channels": channels})
    return out


def display_cn_tv(game):
    """转播标注展示口径：互动直播默认不标（15场全标成噪音，
    2026-12-23），腾讯/CCTV5/劲爆/咪咕优先展示。"""
    return [c for c in (game.get("cn_tv") or []) if c != "互动直播"]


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
        resp = _get_with_retry("https://www.zhibo8.com/",
                               headers=_CN_NEWS_UA, timeout=15)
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


def _yang_next_game(upcoming, report_date=None):
    """开拓者下一场（北京时间+对手），抓不到返回空串不编造。"""
    pool = list(upcoming or [])
    if report_date is not None:
        for day in (report_date - timedelta(days=1), report_date,
                    report_date + timedelta(days=1),
                    report_date + timedelta(days=2)):
            try:
                pool += [g for g in fetch_scoreboard(day)
                         if g.get("state", "pre") == "pre"
                         and not g["completed"]]
            except Exception as e:  # noqa: BLE001
                log(f"杨瀚森下一场补查失败（美东{day}）: {e}")
    pool.sort(key=lambda g: g["date_utc"])
    nxt = next((g for g in pool
                if BLAZERS_ABBR in (g["home"]["abbr"], g["away"]["abbr"])),
               None)
    if not nxt:
        return ""
    venue = "主场迎战" if nxt["home"]["abbr"] == BLAZERS_ABBR else "客场挑战"
    opp = (nxt["away"] if nxt["home"]["abbr"] == BLAZERS_ABBR
           else nxt["home"])["cn"]
    return f"下一场{beijing_tipoff(nxt)}，开拓者{venue}{opp}。"


def _clock_seconds(disp):
    try:
        m, sec = str(disp).split(":")
        return int(m) * 60 + int(sec)
    except (ValueError, AttributeError):
        return None


def _yang_play_context(summary):
    """逐回合算杨瀚森精确出场时长/登场背景（2026-12-27 实际
    3分20秒，boxscore MIN 只给整数3，版面写成3分钟不精确）。
    返回 (时长文本, 背景句)；无逐回合返回 ("", "")。"""
    plays = (summary or {}).get("plays") or []
    if not plays:
        return "", ""
    id_name = {}
    for team in ((summary.get("boxscore") or {}).get("players") or []):
        for sb in team.get("statistics") or []:
            for a in sb.get("athletes") or []:
                ath = a.get("athlete") or {}
                if ath.get("id"):
                    id_name[str(ath["id"])] = ath.get("displayName", "")
    total, entered, first = 0, None, None
    assist_bit = ""
    fouls_before = {}
    for pl in plays:
        text = pl.get("text") or ""
        period = (pl.get("period") or {}).get("number") or 0
        clock = _clock_seconds((pl.get("clock") or {}).get("displayValue"))
        if clock is None:
            continue
        stamp = (period, -clock)
        parts = [str((x.get("athlete") or {}).get("id"))
                 for x in pl.get("participants") or []]
        if first is None and "foul" in text.lower() and parts:
            fouls_before[parts[0]] = fouls_before.get(parts[0], 0) + 1
        if "Yang Hansen enters the game" in text:
            entered = (period, clock)
            if first is None:
                replaced = ""
                m = re.search(r"for (.+)$", text)
                if m:
                    replaced = player_cn(m.group(1).strip())
                trouble = [player_cn(id_name.get(i, ""))
                           for i, n in fouls_before.items() if n >= 3
                           and id_name.get(i)]
                first = (period, clock, replaced, trouble)
        elif "enters the game for Yang Hansen" in text and entered:
            if entered[0] == period:
                total += entered[1] - clock
            entered = None
        elif entered and "Yang Hansen assists" in text and not assist_bit:
            scorer = re.sub(r"\s+makes.*$", "", text)
            gap = entered[1] - clock if entered[0] == period else None
            assist_bit = (f"登场{gap}秒后助攻{player_cn(scorer)}命中"
                          if gap is not None and 0 <= gap <= 120
                          else f"助攻{player_cn(scorer)}命中")
    if entered:  # 打到节末/终场未被换下
        total += entered[1]
    if not total and not first:
        return "", ""
    dur = f"{total // 60}分{total % 60:02d}秒" if total else ""
    bits = []
    if first:
        period, clock, replaced, trouble = first
        cn_period = {1: "第一节", 2: "第二节", 3: "第三节",
                     4: "第四节"}.get(period, f"第{period}节")
        bit = f"{cn_period}还剩{clock // 60}分{clock % 60:02d}秒时"
        if trouble:
            bit += f"{'、'.join(trouble[:2])}均已3犯，"
        bit += "杨瀚森被换上"
        if replaced:
            bit += f"替下{replaced}"
        bits.append(bit)
    if assist_bit:
        bits.append(assist_bit)
    return dur, "，".join(bits)


_GLEAGUE_TEAM_CN = {
    "SXF": "苏福尔斯天空力量", "RCITY": "撕裂之城混音队",
    "MXC": "墨西哥城船长", "SCW": "圣克鲁斯勇士", "AUS": "奥斯汀马刺",
    "SAN": "圣迭戈快船", "RGV": "里奥格兰德河谷毒蛇",
    "VALLEY": "山谷太阳", "MCC": "汽车城巡航", "NOB": "诺布尔斯维尔轰鸣",
    "CAP": "首都城Go-Go", "CPS": "大学公园天鹰", "WIS": "威斯康星鹿群",
    "DEL": "特拉华蓝衣", "LIN": "长岛篮网", "WES": "威斯特切斯特尼克斯",
    "GRD": "大急流城黄金", "CLC": "克利夫兰冲锋", "WCB": "风城公牛",
    "GBO": "格林斯博罗蜂群", "STO": "斯托克顿国王", "IWA": "爱荷华狼",
    "SLC": "盐湖城星", "OKL": "俄克拉荷马城蓝", "MHU": "孟菲斯拼搏",
    "CVL": "科切拉山谷湖人", "MNE": "缅因凯尔特人", "RAP": "猛龙905",
    "OSC": "奥西奥拉魔术", "LAK": "湖畔中队",
}


def yang_assignment_context(report_date=None, hours=48):
    """中文源下放/召回硬扫描（2026-12-29：下放标题被克林根伤退
    上下文条以评分压过，sec4 写成待命备战）。只认杨瀚森/小杨 +
    下放/召回，返回 (标题, '下放'|'召回')，无则 ('', '')。"""
    anchor = _anchor_dt(report_date)
    cutoff = anchor - timedelta(hours=hours)
    best, best_kind, best_when = "", "", None
    for fn in (_fetch_sina_titles, _fetch_zhibo8_titles,
               _fetch_hupu_titles, _fetch_tencent_titles):
        try:
            titles = fn()
        except Exception:  # noqa: BLE001
            continue
        for _t in titles:
            title, when, _link = _t[:3]
            if when is not None and not (
                    cutoff <= when <= anchor + timedelta(hours=12)):
                continue
            if not re.search(r"杨瀚森|小杨", title):
                continue
            m = re.search(r"下放|召回", title)
            if not m or _CN_NEWS_BAD.search(title):
                continue
            # 同日多条取最新；官方条优先于转述条
            _rank = (when or cutoff, 1 if "官方" in title else 0)
            if best_when is None or _rank > best_when:
                best, best_kind, best_when = title, m.group(0), _rank
    return best, best_kind


def fetch_remix_next_game(report_date=None):
    """混音队下一场（ESPN G League scoreboard，slug nba-development，
    2026-12-29 实测）。返回中文句，抓不到返回空串不编造。"""
    anchor = _anchor_dt(report_date)
    base = report_date or datetime.now(BEIJING).date()
    cands = []
    for delta in range(-1, 8):
        day = base + timedelta(days=delta)
        try:
            data = fetch_json(
                "https://site.api.espn.com/apis/site/v2/sports/"
                "basketball/nba-development/scoreboard",
                params={"dates": day.strftime("%Y%m%d")}, retries=1)
        except Exception as e:  # noqa: BLE001
            log(f"混音队赛程抓取失败（美东{day}）: {e}")
            continue
        for event in data.get("events") or []:
            comp = (event.get("competitions") or [{}])[0]
            sides = comp.get("competitors") or []
            abbrs = [((s.get("team") or {}).get("abbreviation") or "")
                     for s in sides]
            if "RCITY" not in abbrs:
                continue
            try:
                tip = datetime.strptime(
                    event.get("date") or "", "%Y-%m-%dT%H:%MZ").replace(
                        tzinfo=timezone.utc)
            except ValueError:
                continue
            if tip <= anchor:
                continue
            home = next((s for s in sides
                         if s.get("homeAway") == "home"), {})
            away = next((s for s in sides
                         if s.get("homeAway") == "away"), {})
            is_home = ((home.get("team") or {}).get("abbreviation")
                       == "RCITY")
            opp_abbr = ((away if is_home else home).get("team") or {}
                        ).get("abbreviation") or ""
            opp = _GLEAGUE_TEAM_CN.get(opp_abbr, "发展联盟对手")
            venue = "主场迎战" if is_home else "客场挑战"
            bj = tip.astimezone(BEIJING)
            cands.append((tip, f"混音队下一场北京时间{bj:%m月%d日 %H:%M}，"
                                f"{venue}{opp}"))
    if not cands:
        return ""
    return min(cands)[1]


# ---------- 杨瀚森发展联盟数据（2026-12-30 重构·数据层） ----------
# 12-30 期 04 只写「杨瀚森未出场」，漏掉他当天发展联盟首秀 22 分
# 6 板 3 帽：旧代码只读 NBA boxscore，根本没有 G League 数据。
# ESPN G League 公开接口（slug nba-development）有完整 boxscore，
# 与 NBA 同一球员 ID（5217746，2026-12-30 实测）。抓不到静默降级，
# 诊断注释记录。
GLEAGUE_API = ("https://site.api.espn.com/apis/site/v2/sports/basketball/"
               "nba-development")
GLEAGUE_CN_PLAYERS = [
    # (中文名, ESPN 球员 ID 或 None, 英文名匹配)
    ("杨瀚森", YANG_HANSEN_ID, "Yang Hansen"),
    ("曾凡博", None, "Fanbo Zeng"),
]


def _gleague_team_cn(abbr):
    return _GLEAGUE_TEAM_CN.get(abbr or "", "发展联盟球队")


def _gleague_half_points(summary, athlete_id, name_en):
    """逐回合统计上/下半场得分；无逐回合返回 None。"""
    plays = (summary or {}).get("plays") or []
    first = second = 0
    seen = False
    for pl in plays:
        if not pl.get("scoringPlay"):
            continue
        parts = [str((x.get("athlete") or {}).get("id"))
                 for x in pl.get("participants") or []]
        text = pl.get("text") or ""
        if parts:
            mine = bool(athlete_id) and parts[0] == str(athlete_id)
        else:
            mine = text.startswith(name_en + " makes")
        if not mine:
            continue
        val = int(pl.get("scoreValue") or 0)
        period = (pl.get("period") or {}).get("number") or 0
        seen = True
        if period <= 2:
            first += val
        else:
            second += val
    return (first, second) if seen else None


def fetch_gleague_lines(report_date, players=None):
    """报告日对应的美东前 1-2 天 G League 完赛场次里中国球员数据。

    返回 [{player, team_cn, opp_cn, team_score, opp_score, win, home,
    starter, stats{}, halves, tip_bj, date_us}]，失败返回 []。"""
    players = players or GLEAGUE_CN_PLAYERS
    base = report_date or datetime.now(BEIJING).date()
    out, errs = [], []
    for delta in (1, 2):
        day = base - timedelta(days=delta)
        try:
            sb = fetch_json(f"{GLEAGUE_API}/scoreboard",
                            params={"dates": day.strftime("%Y%m%d")},
                            retries=2)
        except Exception as e:  # noqa: BLE001
            errs.append(f"美东{day}赛程失败:{type(e).__name__}")
            continue
        for event in sb.get("events") or []:
            comp = (event.get("competitions") or [{}])[0]
            if not (((comp.get("status") or {}).get("type") or {})
                    .get("completed")):
                continue
            try:
                summ = fetch_json(f"{GLEAGUE_API}/summary",
                                  params={"event": event.get("id")},
                                  retries=1)
            except Exception as e:  # noqa: BLE001
                errs.append(f"场次{event.get('id')}失败:{type(e).__name__}")
                continue
            sides = comp.get("competitors") or []
            for team in (summ.get("boxscore") or {}).get("players") or []:
                abbr = (team.get("team") or {}).get("abbreviation") or ""
                for sblock in team.get("statistics") or []:
                    names = sblock.get("names") or sblock.get("labels") or []
                    for a in sblock.get("athletes") or []:
                        ath = a.get("athlete") or {}
                        hit = next((pl for pl in players
                                    if (pl[1] and str(ath.get("id")) == pl[1])
                                    or ath.get("displayName") == pl[2]), None)
                        if not hit or a.get("didNotPlay"):
                            continue
                        stats = dict(zip(names, a.get("stats") or []))
                        if not stats.get("MIN") or stats.get("MIN") in ("0", "--"):
                            continue
                        me = next((s for s in sides if ((s.get("team") or {})
                                   .get("abbreviation")) == abbr), {})
                        opp = next((s for s in sides if s is not me), {})
                        try:
                            tip = datetime.strptime(
                                event.get("date") or "", "%Y-%m-%dT%H:%MZ"
                            ).replace(tzinfo=timezone.utc).astimezone(BEIJING)
                        except ValueError:
                            tip = None
                        ts, os_ = int(me.get("score") or 0), int(opp.get("score") or 0)
                        out.append({
                            "player": hit[0], "team_cn": _gleague_team_cn(abbr),
                            "opp_cn": _gleague_team_cn(
                                (opp.get("team") or {}).get("abbreviation")),
                            "team_score": ts, "opp_score": os_, "win": ts > os_,
                            "home": me.get("homeAway") == "home",
                            "starter": bool(a.get("starter")), "stats": stats,
                            "halves": _gleague_half_points(
                                summ, str(ath.get("id")), hit[2]),
                            "tip_bj": tip, "date_us": day.isoformat()})
    note_source("发展联盟(中国球员)",
                (f"抓取完成，{len(out)}条出场数据" if out else "无出场数据")
                + (f"；失败：{'；'.join(errs[:3])}" if errs else ""))
    out.sort(key=lambda x: x["tip_bj"] or datetime.min.replace(tzinfo=BEIJING),
             reverse=True)
    return out


def gleague_sentence(line, debut=False):
    """发展联盟出场一句话（全部数字来自 boxscore）。"""
    s = line["stats"]
    fg = s.get("FG", "")
    three = s.get("3PT", "")
    shoot = ""
    m = re.match(r"(\d+)-(\d+)$", fg or "")
    if m:
        shoot = f"{m.group(2)}投{m.group(1)}中"
        m3 = re.match(r"(\d+)-(\d+)$", three or "")
        if m3 and int(m3.group(2)) > 0:
            shoot += f"（三分{m3.group(2)}中{m3.group(1)}）"
    when = (f"北京时间{line['tip_bj'].month}月{line['tip_bj'].day}日"
            if line.get("tip_bj") else "")
    venue = "主场" if line["home"] else "客场"
    result = "大胜" if line["win"] and line["team_score"] - line["opp_score"] >= 20 \
        else ("战胜" if line["win"] else "不敌")
    if line["win"]:
        game = (f"{line['team_cn']}{venue}{line['team_score']}:{line['opp_score']}"
                f"{result}{line['opp_cn']}")
    else:
        game = (f"{line['team_cn']}{venue}{line['team_score']}:{line['opp_score']}"
                f"不敌{line['opp_cn']}")
    role = "首发" if line["starter"] else "替补"
    tag = "发展联盟首秀" if debut else "发展联盟出战"
    bits = [f"{s.get('PTS', '?')}分", f"{s.get('REB', '?')}篮板"]
    for key, unit, th in (("AST", "助攻", 1), ("STL", "抢断", 2),
                          ("BLK", "盖帽", 1)):
        try:
            if int(s.get(key) or 0) >= th:
                bits.append(f"{s[key]}{unit}")
        except ValueError:
            pass
    text = (f"{line['player']}{when}{tag}：{game}，他{role}{s.get('MIN', '?')}分钟，"
            f"{shoot + '，' if shoot else ''}拿下{'、'.join(bits)}")
    h = line.get("halves")
    if h and h[0] == 0 and h[1] >= 10:
        text += f"，上半场0分、下半场独得{h[1]}分"
    elif h and h[1] == 0 and h[0] >= 10:
        text += f"，得分全部来自上半场"
    return text + "。"


def gleague_headline(line, recalled=False):
    s = line["stats"]
    bits = f"{s.get('PTS', '?')}分{s.get('REB', '?')}板"
    try:
        if int(s.get("BLK") or 0) >= 3:
            bits += f"{s['BLK']}帽"
    except ValueError:
        pass
    head = f"{line['player']}发展联盟砍{bits}"
    return head + ("后被召回" if recalled else "")


def _gleague_debut_hint(name, report_date=None, hours=48):
    """中文源标题点明「首秀/首战」才写首秀，不靠猜。"""
    anchor = _anchor_dt(report_date)
    cutoff = anchor - timedelta(hours=hours)
    for fn in (_fetch_sina_titles, _fetch_zhibo8_titles,
               _fetch_hupu_titles, _fetch_tencent_titles):
        try:
            titles = fn()
        except Exception:  # noqa: BLE001
            continue
        for _t in titles:
            title, when = _t[0], _t[1]
            if when is not None and not (cutoff <= when <= anchor + timedelta(hours=12)):
                continue
            if name in title and re.search(r"发展联盟|混音|G联赛", title) \
                    and re.search(r"首秀|首战|首次出战|第一场", title):
                return True
    return False


def assignment_sentence(kind, title=""):
    """下放/召回事实句：不把中文标题原文（问句/感叹标题党）搬上版。"""
    others = []
    m = re.search(r"召回(.{2,12}?)[！!。，]?$", title or "") or re.search(
        r"下放(.{2,12}?)[！!。，]?$", title or "")
    if m:
        others = [x for x in re.split(r"和|与|、", m.group(1))
                  if x and x != "杨瀚森" and re.fullmatch(r"[\u4e00-\u9fff·]{2,6}", x)]
    who = "杨瀚森" + ("和" + "、".join(others[:2]) if others else "")
    lead = "开拓者官方" if "官方" in (title or "") else "据中文源报道，开拓者"
    if kind == "召回":
        return f"{lead}已将{who}从发展联盟召回。"
    if kind == "下放":
        return f"{lead}已将{who}下放至发展联盟混音队。"
    return ""


def _fetch_yang_hansen_nba(finals, upcoming, report_date=None):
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
        # 下放/召回硬规则（2026-12-29）：中文源一出现即当日大事，
        # 优先于伤情/待命语境，禁被「随队备战待命」覆盖。
        _assign_title, _assign_kind = yang_assignment_context(report_date)
        if _assign_kind:
            _remix = (fetch_remix_next_game(report_date)
                      if _assign_kind == "下放" else "")
            _next = _yang_next_game(upcoming, report_date)
            _text = ("开拓者今日无比赛。"
                     + assignment_sentence(_assign_kind, _assign_title))
            if _remix:
                _text += _remix + "。"
            if _next:
                _text += _next
            return {"text": _text, "has_news": True,
                    "assignment": _assign_kind,
                    "assignment_title": _assign_title,
                    "remix_next": _remix}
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
                    pool += [g for g in fetch_scoreboard(day)
                             if g.get("state", "pre") == "pre"
                             and not g["completed"]]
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
        _ctx = yang_cn_context(report_date)
        if _ctx and re.search(r"下放|混音|召回|官宣.{0,10}杨瀚森", _ctx):
            # 下放发展联盟是当日大事，无比赛也不能整块省略
            return {"text": (f"开拓者今日无比赛。据中文源报道，"
                             f"{rewrite_cn(_ctx).rstrip('。')}。{text}"),
                    "has_news": True}
        log("杨瀚森本日无比赛、无新消息，中国球员板块整块省略（不硬加）。")
        return {"text": text, "has_news": False}
    score_line = game_line(game)
    try:
        data = fetch_json(SUMMARY_URL, params={"event": game["event_id"]})
    except Exception as e:  # noqa: BLE001
        log(f"杨瀚森数据抓取失败: {e}")
        return {"text": (f"本场{score_line}。杨瀚森个人数据接口"
                         f"未更新，暂无数据。{_yang_next_game(upcoming, report_date)}"),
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
                        text = f"本场{score_line}。杨瀚森未出场{suffix}。"
                        if inj and inj["return_date"]:
                            text += f"伤病名单预计 {inj['return_date']} 复出。"
                        text += _yang_next_game(upcoming, report_date)
                        return {"text": text, "has_news": True}
                    stats = dict(zip(names, athlete.get("stats") or []))
                    _dur, _bg = _yang_play_context(data)
                    _min = _dur or f"{stats.get('MIN', '?')}分钟"
                    _text = (
                        f"本场{score_line}，杨瀚森出场{_min}，"
                        f"得到{stats.get('PTS', '?')}分、{stats.get('REB', '?')}篮板、"
                        f"{stats.get('AST', '?')}助攻、{stats.get('BLK', '?')}盖帽，"
                        f"投篮{stats.get('FG', '?')}，正负值{stats.get('+/-', '?')}。")
                    if _bg:
                        _text += _bg + "。"
                    _text += _yang_next_game(upcoming, report_date)
                    return {"text": _text, "has_news": True}
    inj = fetch_yang_injury()
    if inj:
        text = (f"本场{score_line}。杨瀚森未进入本场出场名单，"
                f"伤病名单状态为{inj['status']}（{inj['reason']}），无个人数据。")
        if inj["return_date"]:
            text += f"预计 {inj['return_date']} 复出。"
        text += _yang_next_game(upcoming, report_date)
        return {"text": text, "has_news": True}
    return {"text": (f"本场{score_line}。杨瀚森未进入本场出场名单，"
                     f"无个人数据。{_yang_next_game(upcoming, report_date)}"),
            "has_news": True}



def yang_box_status(summary):
    """从 ESPN NBA summary 的 box score 判定杨瀚森出场/DNP。
    返回 ("dnp", 原因) / ("play", 分钟, 得分) / ("absent", "") / None（无数据）。"""
    if not summary:
        return None
    found_team = False
    for team in (summary.get("boxscore") or {}).get("players") or []:
        found_team = True
        for stat_block in team.get("statistics") or []:
            names = stat_block.get("names") or []
            for athlete in stat_block.get("athletes") or []:
                if str((athlete.get("athlete") or {}).get("id")) != YANG_HANSEN_ID:
                    continue
                if athlete.get("didNotPlay"):
                    reason = injury_cn(athlete.get("reason") or "")
                    if english_heavy(reason):
                        reason = ("教练决定" if "coach" in reason.lower()
                                  else "")
                    return ("dnp", reason or "教练决定")
                stats = dict(zip(names, athlete.get("stats") or []))
                return ("play", stats.get("MIN", "?"), stats.get("PTS", "?"))
    return ("absent", "") if found_team else None


def recall_day_game_sentence(game, status):
    """召回当天 NBA 比赛的出场/未出场句（G：召回当天有比赛必须写）。"""
    if not game or not status:
        return ""
    por = game["home"] if game["home"]["abbr"] == BLAZERS_ABBR else game["away"]
    opp = game["away"] if por is game["home"] else game["home"]
    try:
        won = int(por["score"]) > int(opp["score"])
    except (TypeError, ValueError):
        won = None
    verb = "击败" if won else "不敌" if won is False else "对阵"
    res = f"召回当天开拓者{por['score']}:{opp['score']}{verb}{opp['cn']}"
    if status[0] == "dnp":
        return res + f"，杨瀚森全场未出场（{status[1]}）"
    if status[0] == "play":
        return res + f"，杨瀚森出场{status[1]}分钟、得到{status[2]}分"
    if status[0] == "absent":
        return res + "，杨瀚森未进入出场名单"
    return ""


def _yang_recall_day_game(line, report_date, finals=None):
    """G League 比赛日（含）之后、报告日之前开拓者已完赛的 NBA 比赛
    （召回当天那场）：抓 scoreboard + summary 判定出场/DNP。
    找不到返回 ("", None)。"""
    try:
        start = datetime.strptime(line.get("date_us") or "", "%Y-%m-%d").date()
    except ValueError:
        return "", None
    end = (report_date - timedelta(days=1)) if report_date else start
    day = start
    found = None
    while day <= end and (day - start).days <= 2 and found is None:
        try:
            games = fetch_scoreboard(day)
        except Exception as e:  # noqa: BLE001
            log(f"召回当天开拓者比赛查询失败（美东{day}）：{e}")
            games = []
        for g in games:
            if BLAZERS_ABBR in (g["home"]["abbr"], g["away"]["abbr"]) \
                    and g.get("completed") and found is None:
                found = g  # 召回当天 = G 联赛比赛日起开拓者第一场已完赛 NBA 比赛
        day += timedelta(days=1)
    if found is None:
        return "", None
    try:
        summary = fetch_json(SUMMARY_URL, params={"event": found["event_id"]})
    except Exception as e:  # noqa: BLE001
        log(f"召回当天 box score 抓取失败：{e}")
        return "", found
    return recall_day_game_sentence(found, yang_box_status(summary)), found


_YANG_STANDBY_RE = re.compile(
    r"[^。；]*(?:随开拓者备战|进入大名单待命|待命备战|本比赛日开拓者无比赛)[^。；]*[。；]?")


def strip_yang_standby(text):
    """有发展联盟出场数据时剔除 NBA 待命措辞分句（数据优先）。"""
    t = _YANG_STANDBY_RE.sub("", text or "")
    return re.sub(r"[；，]\s*。", "。", t).replace("；；", "；")


def yang_ingame_injury_clause(report_date=None, hours=30):
    """杨瀚森本场场上伤情（2027-01-01 G联赛崴脚未写）：只认中文源当日
    标题里「杨瀚森 + 崴脚/扭伤/受伤」的事实，并按标题是否写明无碍措辞。
    这是他本人状态的一句交代，不是伤病名单。取不到返回空串。"""
    anchor = _anchor_dt(report_date)
    cutoff = anchor - timedelta(hours=hours)
    hits = []
    for src, fn in (("新浪体育", _fetch_sina_titles), ("直播吧", _fetch_zhibo8_titles),
                    ("虎扑", _fetch_hupu_titles)):
        try:
            titles = fn() or []
        except Exception:  # noqa: BLE001
            continue
        for _t in titles:
            title, when = _t[0], _t[1]
            if ("杨瀚森" in title and cutoff <= when <= anchor + timedelta(hours=12)
                    and re.search(r"崴脚|扭伤|受伤|伤退|脚踝", title)):
                hits.append((title, src))
    if not hits:
        return ""
    srcs = "、".join(sorted({s for _t, s in hits},
                           key=lambda x: (x != "新浪体育", x)))
    part = ("崴脚" if any("崴脚" in t for t, _s in hits) else
            "扭伤" if any("扭伤" in t for t, _s in hits) else "受伤")
    if any(re.search(r"无碍|无大碍|没有大碍|无恙|并无大碍", t) for t, _s in hits):
        return f"比赛中他一度{part}，据{srcs}报道并无大碍。"
    if any("伤退" in t for t, _s in hits):
        return f"比赛中他{part}伤退（据{srcs}报道），伤情待进一步消息。"
    return f"比赛中他{part}（据{srcs}报道），伤情待进一步消息。"


def fetch_yang_hansen(finals, upcoming, report_date=None):
    """杨瀚森动态（2026-12-30 重构）：NBA 出场/DNP + 发展联盟数据 +
    下放/召回，四件事一件不漏，全部由代码按事实拼句。"""
    yang = _fetch_yang_hansen_nba(finals, upcoming, report_date)
    gl = []
    if budget_ok(200, "发展联盟数据"):
        try:
            gl = [x for x in fetch_gleague_lines(report_date)
                  if x["player"] == "杨瀚森"]
        except Exception as e:  # noqa: BLE001
            note_source("发展联盟(中国球员)", f"异常降级：{type(e).__name__}")
            gl = []
    if not gl:
        return yang
    line = gl[0]
    _title, _kind = ("", "")
    try:
        _title, _kind = yang_assignment_context(report_date)
    except Exception:  # noqa: BLE001
        pass
    debut = False
    try:
        debut = _gleague_debut_hint("杨瀚森", report_date)
    except Exception:  # noqa: BLE001
        pass
    base = yang.get("text") or ""
    game = next((g for g in finals or []
                 if BLAZERS_ABBR in (g["home"]["abbr"], g["away"]["abbr"])), None)
    nba_bits = []
    recalled = _kind == "召回"
    if recalled:
        nba_bits.append(assignment_sentence("召回", _title).rstrip("。"))
    if game is not None:
        por = game["home"] if game["home"]["abbr"] == BLAZERS_ABBR else game["away"]
        opp = game["away"] if por is game["home"] else game["home"]
        try:
            won = int(por["score"]) > int(opp["score"])
        except (TypeError, ValueError):
            won = None
        res = (f"当晚开拓者{por['score']}:{opp['score']}"
               f"{'击败' if won else '不敌' if won is False else '对阵'}{opp['cn']}")
        m_dnp = re.search(r"杨瀚森未(?:出场|进入本场出场名单)(?:（([^）]*)）)?", base)
        m_play = re.search(r"杨瀚森出场([^，]+)，得到([^，]+分)", base)
        if m_play:
            res += f"，他NBA出场{m_play.group(1)}、得到{m_play.group(2)}"
        elif m_dnp:
            res += f"，他未出场（{m_dnp.group(1) or '教练决定'}）"
        nba_bits.append(res)
    recall_game = ""
    if game is None and recalled:
        try:
            recall_game, _rg = _yang_recall_day_game(line, report_date, finals)
        except Exception as e:  # noqa: BLE001
            log(f"召回当天比赛判定失败：{e}")
            recall_game = ""
        if recall_game:
            nba_bits.append(recall_game)
            note_source("杨瀚森召回当天", recall_game)
    # 下一场只取赛程分句，丢掉「本比赛日开拓者无比赛…进入大名单待命」
    # （2027-01-01 当天已在发展联盟出战，NBA 待命措辞与数据矛盾）
    m_next = re.search(r"下一场[^。；]*", base)
    parts = [gleague_sentence(line, debut=debut)]
    _inj = ""
    try:
        _inj = yang_ingame_injury_clause(report_date)
    except Exception as e:  # noqa: BLE001
        log(f"杨瀚森场上伤情检索失败：{e}")
    if _inj:
        parts.append(_inj)
        note_source("杨瀚森场上伤情", _inj)
    if nba_bits:
        parts.append("，".join(nba_bits) + "。")
    if m_next:
        parts.append(m_next.group(0).rstrip("，；") + "。")
    yang.update({
        "text": "".join(parts), "has_news": True, "gleague": line,
        "gleague_debut": debut,
        "gleague_headline": gleague_headline(line, recalled=recalled),
        "recall_game": recall_game,
    })
    if _kind:
        yang.update({"assignment": _kind, "assignment_title": _title})
    return yang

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
    ("崔永熙", ("Cui Yongxi", "Yongxi Cui"), "CBA广东队"),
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
    # 2026-12-25 多源核实（新浪/直播吧/虎扑/懂球帝）：16岁中锋赵博新
    # 将加盟塞尔维亚梅加（KK Mega Basket），尚待俱乐部官宣；U17世青赛
    # 场均3.6盖帽。只追踪真实资讯，不把传闻写成官宣。
    ("赵博新", ("Zhao Boxin", "Boxin Zhao"), "留洋塞尔维亚梅加青年队"),
    # 2026-12-28 loomy 有、我们漏：刘浩鑫美高 Link Academy 邀请赛；
    # 已核实（虎扑留洋周报/上海久事送四名青年赴美高，Link Academy）
    ("刘浩鑫", ("Liu Haoxin", "Haoxin Liu"), "美高Link Academy"),
    # 2026-12-30 loomy 有、我们漏：张宇辰美高 EYBL 赛场（虎扑/直播吧留洋报道）
    ("张宇辰", ("Zhang Yuchen", "Yuchen Zhang"), "美高EYBL"),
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
    (re.compile(r"留洋|加盟.{0,12}(梅加|欧洲|塞尔维亚|青年队)"), 45),  # 留洋加盟大事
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
_CN_NEWS_SUMMARY = re.compile(r"汇总|周报|一览|盘点|留洋球员周|本周海外|海外球员战绩|战绩&赛程|战绩与赛程|留洋动态周|一周留洋")


def _split_summary_clauses(title):
    """汇总帖按球员拆条（审计6）：韩旭26+10 被打包进留洋汇总曾漏抓。
    按分句切分，每名追踪球员取含其名字且带数据/状态的分句。"""
    clauses = [c.strip() for c in re.split(r"[；;。|｜/、，,]", title)
               if c.strip()]
    out = {}
    for cn, _league in CHINESE_TRACKED_CN:
        for clause in clauses:
            if cn in clause and re.search(
                    r"\d+\s*分|\d+\s*篮板|两双|三双|出战|缺阵|首发|签约|加盟",
                    clause):
                out[cn] = clause if len(clause) >= 8 else f"{cn}：{clause}"
                break
    return out


def _cn_news_items(title, source, when, link):
    """标题 -> 资讯条目列表（汇总帖拆条后可多条），无命中返回 []。"""
    if not title or len(title) < 8 or _CN_NEWS_BAD.search(title):
        return []
    if _CN_NEWS_SUMMARY.search(title):
        # 汇总帖整条过滤（2026-12-28：拆条曾致韩旭/冉珂嘉旧闻
        # 分组错位+重复行，宁缺毋滥只留单场核心数据条）
        return []
    item = _cn_news_item(title, source, when, link)
    return [item] if item else []


_WOMEN_TRACKED_CN = {"李月汝", "韩旭", "李梦", "杨舒予", "王思雨",
                     "张王来", "张子宇", "邓雨婷", "冉珂嘉", "张笑",
                     "王芙蕖", "邹雨霏"}


def _uncertain_women_item(player, text, league=""):
    """女篮宁缺毋滥（2026-12-28「王思雨？WNBL某球员与主教练不和」
    身份带问号、无比赛数据占保位）：身份不确定且无单场数据/官宣
    的女篮条直接过滤，不占保位名额。"""
    t = text or ""
    is_women = (player in _WOMEN_TRACKED_CN
                or bool(re.search(r"WNBL|WNBA|女篮", league + t)))
    if not is_women:
        return False
    # 2026-12-29 收紧：无单场数据且非官宣一律过滤（王思雨未来式
    # 「将按违约条例裁掉」身份确定也过滤，不占保位）
    has_data = bool(re.search(
        r"\d+\s*分|\d+\s*(?:个)?篮板|\d+\s*(?:次)?助攻|两双|三双|"
        r"首发|出战\d|出场\d|\d+\s*分钟", t))
    has_official = bool(re.search(
        r"官宣|正式签约|正式加盟|官方宣布|球队宣布|俱乐部宣布", t))
    return not (has_data or has_official)


def _cn_news_item(title, source, when, link):
    """标题命中追踪球员且非八卦类时组装资讯条目，否则 None。"""
    if not title or len(title) < 8 or _CN_NEWS_BAD.search(title):
        return None
    if _CN_NEWS_SUMMARY.search(title):
        return None
    hits = [(cn, league) for cn, league in CHINESE_TRACKED_CN
            if cn in title]
    if not hits:
        return None
    cn, league = hits[0]
    if _uncertain_women_item(cn, title, league):
        return None  # 女篮身份不确定传闻不进04、不占保位
    # 条目实际联赛语境优先于球员静态联赛（曾凡博 CBA 条、杨舒予 WNBL 条）
    league = _league_context(title) or league
    # 评分取最高类别（不叠加，避免「谈+恢复」压过当日出战状态），
    # 再加时效分：24 小时内 +20、48 小时内 +10
    score = max([w for pat, w in _CN_NEWS_SCORE if pat.search(title)]
                or [0])
    age_h = (datetime.now(timezone.utc) - when).total_seconds() / 3600
    # 时效严格化（2026-12-23 王俊杰昨日旧闻挤掉当日李信仪/朱正）：
    # 36h 以上数据条大幅降权，当日条优先
    score += 20 if age_h <= 24 else 5 if age_h <= 36 else -18
    _min = re.search(r"(?:出战|出场|上阵)(\d+)分钟", title)
    if _min and int(_min.group(1)) <= 5:
        score -= 20  # 4分钟边角条不占名额（郇斯楠 2026-12-23）
    return {"player": cn, "league": league, "source": source,
            "headline": title, "description": "", "link": link,
            "when": when, "score": score,
            "summary_cn": f"据{source}报道：{title}。"}


_ZHIBO8_TITLES_CACHE = None
_HUPU_TITLES_CACHE = None


class _CacheError:
    """标题缓存的错误态（审计9）：失败也缓存，同轮不再重复等超时，
    且错误不被后续空结果洗成成功。"""
    def __init__(self, msg):
        self.msg = msg


def _cache_get(cache):
    if isinstance(cache, _CacheError):
        raise RuntimeError(cache.msg)
    return cache


def _check_title_count(source, items, minimum=5):
    """标题数低于阈值判异常（审计9）：页面结构变了/被拦截时
    宁可报失败也不拿残缺列表当成功。"""
    if len(items) < minimum:
        raise RuntimeError(f"{source}标题仅{len(items)}条，低于阈值{minimum}，判异常")
    return items


def _fetch_zhibo8_titles():
    """直播吧 NBA 新闻标题列表（模块级缓存）：[(title, when, link)]。"""
    global _ZHIBO8_TITLES_CACHE
    if _ZHIBO8_TITLES_CACHE is not None:
        return _cache_get(_ZHIBO8_TITLES_CACHE)
    try:
        resp = _get_with_retry("https://news.zhibo8.com/nba/",
                               headers=_CN_NEWS_UA, timeout=20)
    except Exception as e:
        _ZHIBO8_TITLES_CACHE = _CacheError(f"直播吧标题抓取失败: {e}")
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
    try:
        _check_title_count("直播吧", items)
    except Exception as e:
        _ZHIBO8_TITLES_CACHE = _CacheError(str(e))
        raise
    _ZHIBO8_TITLES_CACHE = items
    return items


def _fetch_zhibo8_cn_news(cutoff_date):
    """直播吧 NBA 新闻列表：按追踪球员中文名筛选标题。"""
    items = []
    for title, when, link in _fetch_zhibo8_titles():
        if when.date() < cutoff_date:
            continue
        items += _cn_news_items(title, "直播吧", when, link)
    return items


def _parse_hupu_title(text):
    """虎扑列表条目「标题+来源后缀 X小时前」通用解析（审计5）。

    旧白名单漏约 18% 来源（新媒体名/记者名）。通用正则：相对时间前
    的最后一个来源词（英文词或 2-10 字中文词，可带空格分隔）剥离，
    标题至少保留 8 字。返回 (title, num, unit) 或 None。"""
    m = re.match(r"^(.*?)\s*(\d+)\s*(分钟|小时|天)前\s*(?:\d+回复)?$",
                 text or "")
    if not m:
        return None
    body, num, unit = m.group(1).strip(), int(m.group(2)), m.group(3)
    # 已知来源直接剥
    body2 = re.sub(r"(?:虎扑篮球|虎扑|微博|X|YouTube|直播吧|新浪体育|ESPN)$",
                   "", body).strip()
    if body2 != body and len(body2) >= 8:
        return body2, num, unit
    # 通用：空格分隔的来源词
    m2 = re.match(r"^(.*\S)\s+([A-Za-z][A-Za-z0-9._-]{1,24}|"
                  r"[\u4e00-\u9fff]{2,10})$", body)
    if m2 and len(m2.group(1)) >= 8:
        return m2.group(1).strip(), num, unit
    # 通用：无空格，来源以媒体后缀词结尾
    m3 = re.match(r"^(.*[\u4e00-\u9fff0-9）】》])"
                  r"([\u4e00-\u9fff]{0,6}(?:体育|篮球|新闻|日报|晚报|"
                  r"时报|媒体|记者|资讯|频道|观察|专栏))$", body)
    if m3 and len(m3.group(1)) >= 8:
        return m3.group(1).strip(), num, unit
    # 英文来源无空格粘连
    m4 = re.match(r"^(.*[\u4e00-\u9fff）】》])([A-Za-z][A-Za-z0-9._-]{1,24})$",
                  body)
    if m4 and len(m4.group(1)) >= 8:
        return m4.group(1).strip(), num, unit
    return None


def _fetch_hupu_titles():
    """虎扑新闻标题列表（NBA + CBA 频道，模块级缓存）。

    返回 [(title, when, link)]；单频道失败跳过该频道，两频道都失败
    且无标题时抛异常由调用方记录。标题带相对时间（X小时前/X天前）。
    """
    global _HUPU_TITLES_CACHE
    if _HUPU_TITLES_CACHE is not None:
        return _cache_get(_HUPU_TITLES_CACHE)
    items, seen, errors = [], set(), []
    for channel in ("nba", "cba"):
        try:
            resp = _get_with_retry(f"https://voice.hupu.com/{channel}",
                                   headers=_CN_NEWS_UA, timeout=20)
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
            parsed = _parse_hupu_title(text)
            if not parsed:
                continue
            title, num, unit = parsed
            delta = {"分钟": timedelta(minutes=num),
                     "小时": timedelta(hours=num),
                     "天": timedelta(days=num)}[unit]
            when = datetime.now(timezone.utc) - delta
            if len(title) < 8 or title in seen:
                continue
            seen.add(title)
            items.append((title, when, f"https://voice.hupu.com{link}"))
    if not items and errors:
        _HUPU_TITLES_CACHE = _CacheError(
            "虎扑新闻两频道均失败: " + "; ".join(errors))
        raise RuntimeError(_HUPU_TITLES_CACHE.msg)
    try:
        _check_title_count("虎扑", items)
    except Exception as e:
        _HUPU_TITLES_CACHE = _CacheError(str(e))
        raise
    _HUPU_TITLES_CACHE = items
    return items


def _fetch_hupu_cn_news(cutoff):
    """虎扑新闻列表（NBA + CBA 频道）：按中文名筛选中国球员资讯。"""
    items = []
    for title, when, link in _fetch_hupu_titles():
        if when < cutoff:
            continue
        items += _cn_news_items(title, "虎扑", when, link)
    return items


_SINA_TITLES_CACHE = None


def _fetch_sina_titles():
    """新浪体育手机站 NBA 当日新闻标题列表（模块级缓存，只请求一次）。

    返回 [(title, when, link)]；失败抛异常由调用方静默跳过。
    """
    global _SINA_TITLES_CACHE
    if _SINA_TITLES_CACHE is not None:
        return _cache_get(_SINA_TITLES_CACHE)
    try:
        resp = _get_with_retry("https://sports.sina.cn/nba",
                               headers=_CN_NEWS_UA, timeout=20)
    except Exception as e:
        _SINA_TITLES_CACHE = _CacheError(f"新浪标题抓取失败: {e}")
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
    try:
        _check_title_count("新浪体育", items)
    except Exception as e:
        _SINA_TITLES_CACHE = _CacheError(str(e))
        raise
    _SINA_TITLES_CACHE = items
    return items


def _fetch_sina_cn_news(cutoff_date):
    """新浪体育 NBA 新闻列表：按追踪球员中文名筛选标题。"""
    items = []
    for title, when, link in _fetch_sina_titles():
        if when.date() < cutoff_date:
            continue
        items += _cn_news_items(title, "新浪体育", when, link)
    return items


# ---------- 腾讯体育 + NBA中国官方（2026-12-23 老梦要求增加） ----------
_TENCENT_TITLES_CACHE = None


def _parse_tencent_titles(page):
    """腾讯体育页面 HTML -> [(title, when, link)]：解析带日期的
    新闻链接（qq.com/a/YYYYMMDD/、news.qq.com/rain/a/ 等）。"""
    items, seen = [], set()
    for m in re.finditer(
            r'<a[^>]+href="((?:https?:)?//[^"]*(?:qq\.com)[^"]*)"[^>]*>(.*?)</a>',
            page or "", re.S):
        link, raw = m.groups()
        title = _cn_clean(raw)
        if len(title) < 10 or title in seen:
            continue
        dm = re.search(r"(20\d{2})(\d{2})(\d{2})", link)
        if dm:
            try:
                day = datetime(int(dm.group(1)), int(dm.group(2)),
                               int(dm.group(3))).date()
            except ValueError:
                continue
            when = datetime(day.year, day.month, day.day, tzinfo=BEIJING)
        else:
            when = datetime.now(BEIJING).replace(hour=0, minute=0,
                                                 second=0, microsecond=0)
        seen.add(title)
        items.append((title, when,
                      link if link.startswith("http") else f"https:{link}"))
    return items


# RSSHub 渠道停用（2026-12-28 老梦指令）：微博大V/腾讯微博/
# NBA中国官方微博三路不再抓取，代码保留、默认关；
# 设环境变量 RSSHUB_ENABLED=1 才恢复。热评只靠虎扑，
# 资讯靠直播吧/虎扑/语鲸NBA官方/新浪独有。
RSSHUB_ENABLED = os.environ.get("RSSHUB_ENABLED", "").strip() == "1"
_RSSHUB_DEAD = set()
_RSSHUB_DEADLINE = [None]
_RSSHUB_CACHE = {}
_RSSHUB_HEALTH = {}  # base -> [成功数, 失败数]（本轮健康缓存）


def _rsshub_bases():
    env = [b.strip().rstrip("/") for b in
           os.environ.get("RSSHUB_BASES", "").split(",") if b.strip()]
    # 2026-12-26 实测 25 个公共实例微博路由：以下 6 家返回有效
    # RSS（cups 间歇人机验证页靠内容校验兜底、wudifeixue 冷启动
    # 慢放最后），其余 403/503/超时；健康排序会把成功实例提前
    defaults = globals().get("_RSSHUB_DEFAULT_BASES") or [
        "https://rsshub.woodland.cafe",
        "https://rsshub-balancer.virworks.moe",
        "https://rsshub.ktachibana.party",
        "https://rss.peachyjoy.top",
        "https://rsshub.cups.moe",
        "https://rss.wudifeixue.com"]
    seen, out = set(), []
    for b in env + list(defaults):  # env优先、默认补后（自建挂了有兜底）
        if b not in seen:
            seen.add(b); out.append(b)
    # 健康缓存排序：本轮成功过的实例排前、失败多的靠后，快速切换
    # 不再每次从死实例开始试（2026-12-26 来源优化）
    def _health_key(b):
        ok, bad = _RSSHUB_HEALTH.get(b, (0, 0))
        return (0 if ok else 1, bad, out.index(b))
    return sorted(out, key=_health_key)


def _rsshub_health_note():
    if not _RSSHUB_HEALTH:
        return "本轮未调用"
    return "，".join(
        f"{b.split('//')[-1]}成功{ok}/失败{bad}"
        for b, (ok, bad) in sorted(_RSSHUB_HEALTH.items()))


def _rsshub_weibo(uid):
    """共享 RSSHub 微博抓取：多实例轮换+熔断+退避重试+全局预算。

    2026-12-24 两新源全失败根源：名义三实例实际只有一个活实例，
    且瞬时超时零重试。超时/5xx 同实例重试2次（退避3s/8s），
    403/404 立即熔断；整轮预算180s（2026-12-25实测9个微博号单号5-13s，90s会误杀后排），三源共用熔断集与UID缓存。"""
    import time as _time
    if not RSSHUB_ENABLED:
        raise RuntimeError("RSSHub渠道已停用（2026-12-28老梦指令）")
    if uid in _RSSHUB_CACHE:
        return _RSSHUB_CACHE[uid]
    if _RSSHUB_DEADLINE[0] is None:
        _RSSHUB_DEADLINE[0] = _time.monotonic() + 180
    errors = []
    for base in _rsshub_bases():
        if base in _RSSHUB_DEAD:
            errors.append(f"{base} 本轮已熔断")
            continue
        for attempt, timeout in enumerate(((5, 25), (5, 15), (5, 15))):
            if _time.monotonic() > _RSSHUB_DEADLINE[0]:
                errors.append("RSSHub整轮预算180s耗尽")
                raise RuntimeError("; ".join(errors))
            try:
                resp = requests.get(f"{base}/weibo/user/{uid}",
                                    headers=_CN_NEWS_UA, timeout=timeout)
            except Exception as e:  # noqa: BLE001
                errors.append(f"{base} 第{attempt+1}次: {e}")
                if attempt < 2:
                    _time.sleep(3 if attempt == 0 else 8)
                    continue
                _RSSHUB_DEAD.add(base)
                break
            if resp.status_code == 200 and b"<rss" in resp.content[:300]:
                _RSSHUB_HEALTH.setdefault(base, [0, 0])[0] += 1
                _RSSHUB_CACHE[uid] = resp.content
                return resp.content
            _RSSHUB_HEALTH.setdefault(base, [0, 0])[1] += 1
            errors.append(f"{base} {resp.status_code}")
            if resp.status_code in (403, 404):
                _RSSHUB_DEAD.add(base)
                break
            if attempt < 2:
                _time.sleep(3 if attempt == 0 else 8)
                continue
            _RSSHUB_DEAD.add(base)
    raise RuntimeError("; ".join(errors))


def _tencent_author_label(item, el=None):
    """腾讯频道条目署名区分（2026-12-29 诚实化）：作者为腾讯
    官方账号才署「腾讯体育」，自媒体企鹅号署「腾讯企鹅号」，
    不把企鹅号洗白成官方。作者字段缺失按企鹅号保守处理。"""
    author = (item or {}).get("author") or (el or {}).get("author") or ""
    if isinstance(author, list):
        author = author[0] if author else ""
    if isinstance(author, dict):
        author = author.get("name") or ""
    author = str(author).strip()
    if re.search(r"腾讯体育|腾讯新闻|腾讯NBA|腾讯网", author):
        return "腾讯体育"
    return "腾讯企鹅号"


def _parse_tencent_channel_jsonld(page):
    """腾讯NBA频道页 JSON-LD ItemList ->
    [(title, when, link, source_label)]。
    2026-12-28 实测 20 条，含 datePublished/摘要/作者（多为
    企鹅号），免登录；正文页 rain/a 200 可读。"""
    items, seen = [], set()
    for m in re.finditer(
            r'<script type="application/ld\+json">(.*?)</script>',
            page or "", re.S):
        try:
            data = json.loads(m.group(1))
        except (ValueError, TypeError):
            continue
        elements = ((data.get("mainEntity") or {})
                    .get("itemListElement") or [])
        for el in elements:
            item = el.get("item") or {}
            title = _cn_clean(el.get("name") or item.get("name") or "")
            link = el.get("url") or item.get("url") or ""
            if len(title) < 8 or title in seen:
                continue
            if re.search(r"十佳球|五佳球|精彩回顾|集锦|回放|直播预告|"
                         r"付费场|解说：", title):
                continue
            try:
                when = datetime.fromisoformat(
                    item.get("datePublished") or "")
            except ValueError:
                continue
            if when.tzinfo is None:
                when = when.replace(tzinfo=BEIJING)
            seen.add(title)
            items.append((title, when, link,
                          _tencent_author_label(item, el)))
    return items


def _fetch_tencent_titles():
    """腾讯体育 NBA 资讯标题（模块级缓存）：公开页服务端渲染优先，
    短超时、失败抛异常由调用方静默降级，不绕登录/验证码。"""
    global _TENCENT_TITLES_CACHE
    if _TENCENT_TITLES_CACHE is not None:
        return _cache_get(_TENCENT_TITLES_CACHE)
    errors = []
    try:
        resp = _get_with_retry("https://new.qq.com/ch/nba/",
                               headers=_CN_NEWS_UA, timeout=20)
        resp.encoding = "utf-8"
        items = _parse_tencent_channel_jsonld(resp.text)
        if len(items) >= 5:
            _TENCENT_TITLES_CACHE = items
            return items
        errors.append(f"腾讯NBA频道JSON-LD仅{len(items)}条")
    except Exception as e:  # noqa: BLE001
        errors.append(f"腾讯NBA频道: {e}")
    for url in ("https://sports.qq.com/nba/",
                "https://sports.qq.com/"):
        try:
            resp = requests.get(url, headers=_CN_NEWS_UA, timeout=8)
            resp.encoding = resp.apparent_encoding or "utf-8"
            items = _parse_tencent_titles(resp.text)
            # 只留 NBA 相关标题（页面混排足球等）
            items = [i for i in items if re.search(
                r"NBA|湖人|勇士|火箭|凯尔特人|尼克斯|独行侠|快船|太阳|"
                r"开拓者|雷霆|掘金|马刺|杨瀚森|詹姆斯|库里|杜兰特|"
                r"东契奇|约基奇|字母哥|哈登|恩比德|文班|弗拉格|中国球员|"
                r"女篮|WNBA|NCAA", i[0])]
            if len(items) >= 5:
                _TENCENT_TITLES_CACHE = items
                return items
            errors.append(f"{url} 仅{len(items)}条NBA标题")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{url}: {e}")
    # 网页版为 JS 壳无服务端标题（实测 0 条）：改走腾讯体育官方
    # 微博（UID 5500545510，微博认证「腾讯体育官方微博」）经
    # RSSHub，与大V/NBA中国同机制，公开内容不绕登录
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime
    try:
        if RSSHUB_ENABLED:
            root = ET.fromstring(_rsshub_weibo("5500545510"))
            items, seen = [], set()
            for item in root.iter("item"):
                text = _quote_clean(item.findtext("description") or "").replace("楊瀚森", "杨瀚森")
                if len(text) < 10 or "转发" in text or text[:40] in seen:
                    continue
                # 腾讯微博宣传内容过滤（2026-12-26）：只留事件/资讯
                if re.search(r"宣传片|混剪|集锦|预告片|花絮|海报|壁纸|"
                             r"抽奖|购票|会员|直播预告|回放|五佳球|"
                             r"十佳球|高光时刻|精彩瞬间", text):
                    continue
                try:
                    when = parsedate_to_datetime(
                        item.findtext("pubDate") or "")
                    if when.tzinfo is None:
                        when = when.replace(tzinfo=timezone.utc)
                except (TypeError, ValueError):
                    continue
                seen.add(text[:40])
                items.append((text[:90], when,
                              item.findtext("link") or ""))
            if items:
                _TENCENT_TITLES_CACHE = items
                return items
            errors.append("RSSHub 无条目")
        else:
            errors.append("RSSHub渠道已停用，未走腾讯微博")
    except Exception as e:  # noqa: BLE001
        errors.append(f"RSSHub: {e}")
    _TENCENT_TITLES_CACHE = _CacheError("腾讯体育抓取失败: " + "; ".join(errors))
    raise RuntimeError(_TENCENT_TITLES_CACHE.msg)


def _fetch_tencent_cn_news(cutoff_date):
    items = []
    for _t in _fetch_tencent_titles():
        title, when, link = _t[:3]
        label = _t[3] if len(_t) > 3 else "腾讯企鹅号"
        if when.astimezone(BEIJING).date() < cutoff_date:
            continue
        items += _cn_news_items(title, label, when, link)
    return items


NBA_CHINA_WEIBO_UID = "1883881851"  # NBA官方微博（NBA中国运营）


def _parse_nba_china_rss(xml_bytes, cutoff):
    """RSSHub 微博 RSS -> 官方资讯条目：只留事件类（扩军/处罚/
    官宣/里程碑/签约/伤情），集锦/战报类过滤；官方源权重顶格。"""
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime
    root = ET.fromstring(xml_bytes)
    items = []
    for item in root.iter("item"):
        desc = _quote_clean(item.findtext("description") or "")
        title = _quote_clean(item.findtext("title") or "") or desc[:60]
        text = title if len(title) >= 10 else desc
        if len(text) < 10 or "转发" in desc:
            continue
        if re.search(r"宣传片|混剪|集锦|预告片|花絮|海报|壁纸|抽奖|"
                     r"购票|五佳球|十佳球|高光时刻|精彩瞬间", text):
            continue  # 官方宣传内容不进资讯池
        try:
            when = parsedate_to_datetime(item.findtext("pubDate") or "")
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        if when < cutoff:
            continue
        event, _base = classify_event(text)
        if event is None or _SINA_RECAP.search(text):
            continue
        label = ("官宣" if event in ("扩军官方", "里程碑", "停赛处罚",
                                     "签约", "解约", "重伤")
                 else classify_label(text))
        entry = {"when": when, "label": label, "kind": "球队",
                 "headline": text[:90], "description": desc[:300],
                 "link": item.findtext("link") or "", "event": event,
                 "keyword_hit": True,
                 "subhead": _cn_subhead(text, "NBA官方"),
                 "source": "NBA中国官方", "score": 0,
                 "summary_cn": f"据NBA中国官方报道：{text[:90]}。"}
        entry["source_bonus"] = 30  # 官方源权重顶格（重评分不冲掉）
        _score_news_item(entry)
        items.append(entry)
    return items


def fetch_nba_china_official(cutoff):
    """NBA中国官方微博经 RSSHub 抓取（共享轮换/重试/熔断）；
    失败静默返回 [] 并记录源状态，不掩盖失败。"""
    try:
        items = _parse_nba_china_rss(
            _rsshub_weibo(NBA_CHINA_WEIBO_UID), cutoff)
        note_source("NBA中国官方", f"抓取成功，候选{len(items)}条")
        log(f"NBA中国官方候选：{len(items)} 条")
        return items
    except Exception as e:  # noqa: BLE001
        note_source("NBA中国官方", f"抓取失败: {e}"[:160])
        log(f"NBA中国官方抓取失败，本期跳过: {e}")
        return []


# ---------- 语鲸 NBAToday 公众号频道（2026-12-26 老梦要求测试接入） ----------
# 实测：频道页是 SPA 空壳，但其公开 API 无需登录可直调——
# POST api-public.lingowhale.com/api/lingowhale/v1/feed/subscription
# {sort_type:2, limit:20, filter_unread:false, channel_ids:[频道id],
# cursor:""} 返回标题/pub_time/摘要/原文公众号链接；正文经
# entry_detail/get 可取全文。等于绕开微信公众号自动发现难题
# （12-25 审计：公众号列表抓取被墙），拿到 NBA 官方新闻账号
# NBAToday 的更新。注意 pub_time 是语鲸批量入库时间（每日北京
# 下午约 15 点一批、4-5 条），非公众号原始发布时间，时效衰减
# 按入库时间计偏保守。海外 Actions IP 未验证：短超时+重试1次+
# 静默降级，不绕登录/验证码；失败只记归档注释不影响出刊。
LINGOWHALE_NBATODAY_CHANNEL = "67ebe34fb6f14cf63ddd81be"
_LINGOWHALE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36",
    "Origin": "https://h5.lingowhale.com",
    "Referer": "https://h5.lingowhale.com/channel?id="
               + LINGOWHALE_NBATODAY_CHANNEL,
    "Web-Site": "h5", "imei": "IMEI-APP-H5"}
# 官方活动营销/周边不进资讯池（圣诞夜限定菜单类）
_LINGOWHALE_PROMO = re.compile(
    r"限定菜单|餐厅活动|抽奖|购票|周边上新|商城|优惠券|打卡活动|"
    r"粉丝见面|应援|壁纸|海报|集锦|混剪|五佳球|十佳球")


def _parse_lingowhale_feed(feed_list, cutoff, anchor=None):
    """语鲸 feed_list -> 官方资讯条目：只留事件/官方榜单类，
    活动营销与战报特稿过滤；官方源高权重，Shams 转述仍标传闻。"""
    anchor = anchor or datetime.now(timezone.utc)
    items = []
    for raw in feed_list or []:
        title = _cn_clean(raw.get("title") or "")
        if len(title) < 8 or _LINGOWHALE_PROMO.search(title):
            continue
        try:
            when = datetime.fromtimestamp(int(raw.get("pub_time") or 0),
                                          tz=timezone.utc)
        except (TypeError, ValueError, OSError):
            continue
        if when < cutoff or when > anchor + timedelta(hours=12):
            continue
        event, _base = classify_event(title)
        if event is None or _SINA_RECAP.search(title) \
                or _SINA_NON_NBA.search(title) \
                or english_heavy(title):
            continue
        if event in ("表态", "管理层") and re.search(
                r"谈|表示|采访|坦言|直言", title):
            continue  # 官方采访表态特稿不占资讯位
        if any(cn in title for cn, _league in CHINESE_TRACKED_CN):
            continue  # 中国球员资讯归 04 板块
        # 官方账号发布：榜单/官宣类判官宣，名记转述仍传闻
        if re.search(r"Shams|Stein|名记|记者|曝|据悉|可能|或将", title):
            label = "传闻"
        elif event in ("官方榜单", "扩军官方", "里程碑", "退役名人堂",
                       "管理层变动", "全明星结果", "停赛处罚",
                       "联盟重罚") or "官方" in title:
            label = "官宣"
        else:
            label = classify_label(title)
        abstract = _cn_clean(re.sub(r"</?hl>", "",
                                    raw.get("abstract") or ""))
        who_cands = [(title.index(cn), cn)
                     for cn in set(PLAYER_CN.values())
                     if len(cn) >= 2 and cn in title]
        who = min(who_cands)[1] if who_cands else ""
        if not who:
            team_cands = [(title.index(cn), cn)
                          for cn in set(TEAM_CN.values()) if cn in title]
            who = min(team_cands)[1] if team_cands else ""
        entry = {"when": when, "label": label, "kind": "球队",
                 "headline": title, "description": abstract[:300],
                 "link": raw.get("orig_url") or "",
                 "event": event, "keyword_hit": True,
                 "subhead": _cn_subhead(title, who),
                 "source": "NBA官方", "score": 0,
                 "summary_cn": f"据NBA官方报道：{title}。"}
        entry["source_bonus"] = 25  # 官方源高权重（略低于官方微博30：批量入库时效差）
        _score_news_item(entry, anchor=anchor)
        items.append(entry)
    return items


def fetch_lingowhale_nbatoday(cutoff, anchor=None):
    """语鲸 NBAToday 频道经公开 API 抓取（免登录）；失败静默
    返回 [] 并记录源状态，不掩盖失败。"""
    url = ("https://api-public.lingowhale.com"
           "/api/lingowhale/v1/feed/subscription")
    payload = {"sort_type": 2, "limit": 20, "filter_unread": False,
               "channel_ids": [LINGOWHALE_NBATODAY_CHANNEL],
               "cursor": ""}
    last = None
    for attempt in (1, 2):
        try:
            resp = requests.post(url, json=payload,
                                 headers=_LINGOWHALE_HEADERS,
                                 timeout=(5, 20))
            resp.raise_for_status()
            body = resp.json()
            if body.get("code") != 0:
                raise RuntimeError(f"API code={body.get('code')} "
                                   f"{body.get('msg', '')}")
            feed = (body.get("data") or {}).get("feed_list") or []
            items = _parse_lingowhale_feed(feed, cutoff, anchor)
            note_source("语鲸NBAToday",
                        f"抓取成功，标题{len(feed)}条，候选{len(items)}条"
                        "（官方公众号，版面显示NBA官方）")
            log(f"语鲸NBAToday候选：{len(items)} 条"
                f"{[i['headline'][:24] for i in items[:3]]}")
            return items
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt == 1:
                log(f"语鲸NBAToday抓取失败，重试 1 次: {e}")
    note_source("语鲸NBAToday", f"抓取失败: {last}"[:160])
    log(f"语鲸NBAToday抓取失败，本期跳过: {last}")
    return []


WOMEN_CN = {"李月汝", "韩旭", "李梦", "杨舒予", "王思雨", "张王来",
            "张子宇", "邓雨婷", "冉珂嘉", "张笑", "王芙蕖", "邹雨霏"}


def _is_women_item(item):
    """女篮条判定：球员名单优先（NCAA 女篮 league 只写 NCAA，
    旧正则只认 WNBL/WNBA/女篮字样，邓雨婷等从未保位）。"""
    return (item.get("player") in WOMEN_CN
            or bool(re.search(r"WNBL|WNBA|女篮",
                              item.get("league", "")
                              + item.get("headline", ""))))


def sec4_item_qualifies(item):
    """04 上版门槛（2026-12-29 老梦拍板取消保位配额）：只上里程碑
    /单场核心数据/重大去留，周最佳阵容入选、美高低分、泛动态等
    填充条不再占位。杨瀚森硬保位不在此列（单独板块逻辑）。

    单场核心数据：职业/NCAA/WNBL/WNBA 层级有得分+篮板/助攻/
    抢断/盖帽/出场分钟等成行数据；美高/青年邀请赛层级须 ≥20 分
    或生涯/赛季新高，避免 13 分稀释板块。
    """
    text = (f"{item.get('headline', '')} {item.get('summary_cn', '')} "
            f"{item.get('description', '')}")
    league = item.get("league", "") or ""
    if item.get("source") == "WNBA赛果":
        return True  # boxscore 单场数据
    if re.search(r"生涯新高|赛季新高|刷新.{0,8}(纪录|新高)|里程碑|"
                 r"历史第\d|队史第\d|首位|首个|突破\d{3,}|"
                 r"入选.{0,10}(全明星|国家队|集训名单)|"
                 # 2026-12-30 老梦批差距清单：联盟/分区级荣誉（如冉珂嘉入选
                 # 大东区周最佳阵容）算里程碑，可上版；时效仍按发布日 48h
                 r"(?:入选|当选|荣膺|获评).{0,14}(?:周最佳|月最佳|最佳阵容|最佳球员|最佳新人)|"
                 r"加盟|正式签约|签约加盟|转会|下放|召回|"
                 r"裁掉|解约|终止合同", text):
        # 裁人解约类另有负面双源门把关，单源传闻进不到这里
        return True
    pts = [int(x) for x in re.findall(r"(\d+)\s*分(?!钟)", text)]
    top_pts = max(pts) if pts else 0
    has_line = bool(re.search(
        r"\d+\s*(篮板|助攻|抢断|盖帽|分钟)|两双|三双|"
        r"\d+\s*投\s*\d+\s*中|\d+\s*\+\s*\d+", text))
    youth = bool(re.search(r"美高|青年|邀请赛|U1[678]|高中", league + text))
    if youth:
        # 美高/EYBL 单场数据（2026-12-30 差距清单：loomy 有张懿赵杰16分）
        # 门槛降到 15 分成行数据（12-29 定的 13 分邀请赛仍不上，宁缺毋滥）
        return top_pts >= 15 and has_line
    return top_pts >= 8 and has_line


def fetch_chinese_cn_news(hours=48, limit=3, report_date=None):
    """直播吧+虎扑+新浪体育中文新闻里的中国球员资讯（近 hours 小时）。

    每名球员只取评分最高的一条（比赛数据/出战状态优先，八卦类已
    过滤），按评分与时间排序取 limit 条。任一源失败静默跳过，
    全部失败返回 []，不影响出刊。
    """
    anchor = _anchor_dt(report_date)
    cutoff = anchor - timedelta(hours=hours)
    cutoff_date = (anchor.astimezone(BEIJING) - timedelta(hours=hours)).date()
    pool = []
    # 新浪优先（2026-12-28）：新浪先入池，同题取新浪版
    _srcs = [("新浪体育", _fetch_sina_cn_news, cutoff_date),
             ("直播吧", _fetch_zhibo8_cn_news, cutoff_date),
             ("虎扑", _fetch_hupu_cn_news, cutoff),
             ("腾讯体育", _fetch_tencent_cn_news, cutoff_date)]
    for label, fn, arg in _srcs:
        try:
            got = fn(arg)
            if label != "新浪体育" and pool:
                _seen = {(i["player"], _title_key(i["headline"]))
                         for i in pool if i.get("source") == "新浪体育"}
                got = [i for i in got
                       if (i["player"], _title_key(i["headline"]))
                       not in _seen]
            pool += got
            note_source(f"{label}(中国球员)", f"抓取成功，候选{len(got)}条")
            log(f"中国球员中文新闻源 {label}：候选 {len(got)} 条"
                f"{[(i['player'], i['headline'][:24]) for i in got[:3]] if got else ''}")
        except Exception as e:  # noqa: BLE001
            note_source(f"{label}(中国球员)", f"抓取失败: {e}")
            log(f"中国球员中文新闻源 {label} 抓取失败，本期跳过: {e}")
    # 窗口上界：补跑不混入战报日之后的新闻（审计6）
    pool = [i for i in pool if i["when"] <= anchor + timedelta(hours=12)]
    # 48h 新鲜度硬过滤（2026-12-26/27 韩旭12-21、冉珂嘉12-24
    # 旧闻连占两期）：日期型源（直播吧/新浪 when=当日零点）按
    # 日期算，只留战报日与前一日；精确时间源（虎扑）按小时算。
    _bj_day = anchor.astimezone(BEIJING).date()
    _before = len(pool)
    pool = [i for i in pool if (
        i["when"].astimezone(BEIJING).date() >= _bj_day - timedelta(days=1)
        if i.get("source") in ("直播吧", "新浪体育", "腾讯体育",
                               "腾讯企鹅号")
        else i["when"] >= cutoff)]
    if _before != len(pool):
        note_source("中国球员新鲜度",
                    f"48h过滤剔除旧闻{_before - len(pool)}条")
    # 04 负面动态双源门（2026-12-29 王思雨裁人传闻单源连上两天）：
    # 同一球员同一负面核心须有至少两个独立来源，或官方宣布，才上版。
    _neg_sources = {}
    for _i in pool:
        _neg = _negative_cn_event(
            f"{_i.get('headline', '')} {_i.get('summary_cn', '')}")
        if _neg:
            _neg_sources.setdefault((_i["player"], _neg), set()).add(
                _i.get("source") or "")
    _before_neg = len(pool)
    _kept_pool = []
    for _i in pool:
        _neg = _negative_cn_event(
            f"{_i.get('headline', '')} {_i.get('summary_cn', '')}")
        _srcs = _neg_sources.get((_i["player"], _neg), set()) if _neg else set()
        _i["negative_event"] = _neg
        _i["corroborating_sources"] = sorted(x for x in _srcs if x)
        _i["official"] = _is_official_cn_item(_i)
        if _neg and not _i["official"] and len(_srcs) < 2:
            continue
        _kept_pool.append(_i)
    pool = _kept_pool
    if _before_neg != len(pool):
        note_source("中国球员负面双源门",
                    f"单源负面动态剔除{_before_neg - len(pool)}条")
    # 每人允许数据+语境 2 条合并（审计6）：按评分取前 2 条不同标题，
    # 第二条并入 summary_cn，不占名额
    by_player = {}
    for item in sorted(pool, key=lambda i: (i["score"], i["when"]),
                       reverse=True):
        lst = by_player.setdefault(item["player"], [])
        if any(item["headline"] == x["headline"] for x in lst):
            continue
        if len(lst) < 2:
            lst.append(item)
    merged = []
    for player, lst in by_player.items():
        main = dict(lst[0])
        if len(lst) > 1:
            extra = lst[1]["headline"]
            # 碎片标题（「手感冰凉！」式感叹短句）不合并，避免截断感
            if len(extra) < 14 or re.match(r"^[^，。]{2,8}[！!]$", extra):
                extra = ""
            if extra and extra[:12] not in main["summary_cn"]:
                main["summary_cn"] = (main["summary_cn"].rstrip("。")
                                      + f"；{extra}。")
                main["headline"] = main["headline"] + "；" + extra
        merged.append(main)
    # 取消保位配额（2026-12-29）：不分男女篮按分排序，里程碑/
    # 单场核心数据门槛过滤填充条，杨瀚森条保留供上下文判定
    merged.sort(key=lambda i: (-i["score"], -i["when"].timestamp()))
    _qualified = [i for i in merged
                  if i.get("player") == "杨瀚森"
                  or sec4_item_qualifies(i)]
    _kept = _qualified[:limit]
    note_source("中国球员门槛",
                f"候选{len(merged)}条，门槛过滤"
                f"{len(merged) - len(_qualified)}条，"
                f"入选{len(_kept)}条（无保位配额）")
    return _kept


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


def _yang_cn_context_cands(report_date=None, hours=48):
    """中文源里杨瀚森的人味上下文标题（主帅评价/时隔复出/队记表态）。

    杨瀚森本场已有数据时中文新闻条会被去重跳过，主帅盛赞传球这类
    上下文随之丢失（2026-12-22 loomy 有、我们没有）。单独扫标题
    缓存取一条最有信息量的，取不到返回空串，不编造。"""
    cands = []
    anchor = _anchor_dt(report_date)
    cutoff = anchor - timedelta(hours=hours)
    for fn in (_fetch_sina_titles, _fetch_zhibo8_titles,
               _fetch_hupu_titles, _fetch_tencent_titles):
        try:
            titles = fn()
        except Exception:  # noqa: BLE001
            continue
        for _t in titles:
            title, _when, _link = _t[:3]
            if _when is not None and not (
                    cutoff <= _when <= anchor + timedelta(hours=12)):
                continue  # 72h 窗 + 锚定战报日（审计6）
            if _CN_NEWS_BAD.search(title):
                continue
            # 背景条标题未必带杨瀚森：克林根/罗威伤退是他的机会
            # 背景、拓媒鸣不平是人味上下文（2026-12-28 两样都漏了）
            _is_bg = bool(
                re.search(r"(克林根|罗威).{0,14}(伤退|扭伤|缺阵|休战|"
                          r"不会回归|伤情)", title)
                or re.search(r"(拓媒|拓记|队记).{0,20}(吉祥物|鸣不平|"
                             r"质疑|轮换|出场时间)", title)
                or "不是球队吉祥物" in title or "不是吉祥物" in title)
            if "杨瀚森" not in title and not _is_bg:
                continue
            # 趣味向条目不进04正文（网友打趣/小狗训练/翻译梗）
            if re.search(r"网友打趣|小狗|狗狗|翻译|队医|趣闻|搞笑|梗", title):
                continue
            score = 0
            for pat, w in ((r"下放|混音|发展联盟", 42),
                           (r"(克林根|罗威).{0,14}(伤退|扭伤|缺阵|休战)", 38),
                           (r"吉祥物|鸣不平", 36),
                           (r"主帅|诺里|盛赞|夸|称赞", 30),
                           (r"时隔\d+天|复出", 25),
                           (r"队记|拓记|拓媒|跟队", 22),
                           (r"轮换|出场时间|上场时间|质疑.{0,8}轮换|轮换顺位", 24),
                           (r"交易模拟|模拟.{0,6}交易|三换一", 20),
                           (r"传球|妙传", 15)):
                if re.search(pat, title):
                    score += w
            if score >= 15:
                cands.append((score, title, _link))
    cands.sort(key=lambda c: -c[0])
    return cands



_TITLEBAIT = re.compile(r"[？?！!]|^[^，。：:]{1,10}[：:]|一天双赛|太.{0,4}了|竟然|震惊|"
                        r"虐菜|没有什么挑战")


def is_titlebait(title):
    """问句/感叹/「某某：」言论式标题——不可原样上版（2026-12-30）。"""
    return bool(_TITLEBAIT.search(title or ""))


def body_fact_sentence(body, must_any, max_len=90):
    """从正文里取第一句含主体、陈述语气的事实句；取不到返回空串。"""
    if not body:
        return ""
    for sent in re.split(r"(?<=[。！？!?])", body):
        sent = _cn_clean(sent).strip(" 　")
        if not (12 <= len(sent) <= max_len):
            continue
        if re.search(r"[？?！!]", sent):
            continue
        if not any(k in sent for k in must_any):
            continue
        if re.search(r"责任编辑|版权|点击|扫码|关注|下载", sent):
            continue
        return sent if sent.endswith("。") else sent + "。"
    return ""


def extract_facts(title, body):
    """正文事实抽取（2026-12-30 重构·数据层）：主体/事件/状态/数字/时间。
    只做抽取不做创作，供 03/04 写作以事实为准、LLM payload 引用。"""
    text = f"{title or ''} {body or ''}"
    status = ("传闻" if re.search(r"据悉|消息人士|传闻|曝|或将|有望|"
                                r"待官宣|尚未官宣|尚待|知情人士", text)
              else "官宣" if re.search(r"官方(宣布|确认|消息|公布)|官宣|正式(签约|宣布)", text)
              else "")
    numbers = re.findall(r"\d+(?:\.\d+)?(?:分|篮板|助攻|盖帽|抢断|亿美元|万美元|年|"
                         r"次|场|胜|负|天|周|号签|%)", text)[:8]
    when = re.findall(r"(?:北京时间)?\d{1,2}月\d{1,2}日|今天|昨天|今日|明日", text)[:2]
    subjects = []
    for cn in list(TEAM_CN.values()):
        if cn and cn in text and cn not in subjects:
            subjects.append(cn)
    first_sent = body_fact_sentence(body, subjects or [""]) if body else ""
    return {"status": status, "numbers": numbers, "when": when,
            "subjects": subjects[:4], "fact": first_sent}


def yang_cn_context(report_date=None, hours=48):
    """杨瀚森人味上下文（主帅评价/队记表态/伤退背景），返回可上版的
    事实句。2026-12-30 起：标题党/言论式标题必须有正文支撑，取正文
    陈述句改写；正文取不到就不上（12-30「媒体人：…就是虐菜」「一天
    双赛？…」原样上版）。陈述式干净标题在正文抓不到时可降级用。"""
    try:
        cands = _yang_cn_context_cands(report_date, hours)
    except Exception:  # noqa: BLE001
        return ""
    for _score, title, link in cands[:4]:
        must = ["杨瀚森", "小杨"]
        if not re.search(r"杨瀚森|小杨", title):
            must = [w for w in ("克林根", "罗威", "开拓者") if w in title] or ["开拓者"]
        body = ""
        if link and str(link).startswith("http"):
            body = fetch_article_body(link, timeout=6)
        fact = body_fact_sentence(body, must)
        if fact:
            return fact
        if not is_titlebait(title):
            return title
        log(f"杨瀚森上下文标题无正文支撑、不上版：{title}")
    return ""


def cn_item_fact_check(item):
    """中国球员条目正文核实（2026-12-30）：标题党/言论式标题必须有
    正文事实支撑，改用正文陈述句；正文取不到就不上，不把标题原文
    搬上版。干净陈述标题保持原样。"""
    head = item.get("headline") or ""
    if not head or not is_titlebait(head):
        return item
    body = item.get("description") or ""
    if len(body) < 60 and str(item.get("link") or "").startswith("http"):
        body = fetch_article_body(item["link"], timeout=6)
    fact = body_fact_sentence(body, [item.get("player") or ""])
    if not fact:
        # 只是「手感不错！」式感叹前缀、主体是陈述+数据的，剥前缀后保留
        _clean = re.sub(r"^[^，。：！!？?]{1,12}[！!]\s*", "", head)
        if (_clean != head and not is_titlebait(_clean)
                and (item.get("player") or "") in _clean):
            fact = _clean.rstrip("。") + "。"
        else:
            log(f"中国球员条目无正文支撑、不上版：{head}")
            return None
    src = re.sub(r"^ESPN.*", "ESPN", item.get("source") or "中文媒体")
    item = dict(item)
    item["summary_cn"] = f"据{src}报道，{fact}"
    item["facts"] = extract_facts(head, body)
    return item

_CN_DATE_RE = re.compile(
    r"(?:(20\d{2})年)?(?<!\d)(1[0-2]|0?[1-9])月(3[01]|[12]\d|0?[1-9])日")


def cn_text_dates(text, ref_date):
    """正文/标题里的明确日期（X月Y日 / YYYY年X月Y日），无年份按战报日
    推年（晚于战报日 1 天以上视为上一年）。"""
    out = []
    for m in _CN_DATE_RE.finditer(text or ""):
        y = int(m.group(1)) if m.group(1) else ref_date.year
        try:
            d = date(y, int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
        if not m.group(1) and d > ref_date + timedelta(days=1):
            try:
                d = date(y - 1, d.month, d.day)
            except ValueError:
                continue
        out.append(d)
    return out


def cn_item_stale(item, ref_date, days=2):
    """04 海外中国球员条目时效判定（2026-12-30 冉珂嘉 12-24 旧闻漏网：
    直播吧列表日期是当天，正文写的事件却是 12 月 24 日）。
    正文/标题出现的明确日期全部早于战报日 days 天 → 旧闻；
    条目无发布时间：有明确日期按日期判，无日期无法判定 → 不上。"""
    text = " ".join(str(v) for k, v in item.items()
                    if isinstance(v, str) and k not in ("link", "url", "source"))
    dates = cn_text_dates(text, ref_date)
    cutoff = ref_date - timedelta(days=days)
    if dates:
        return max(dates) < cutoff
    return not item.get("when")


def fetch_chinese_players(game_day, hours=48, limit=4, yang_has_news=False,
                          report_date=None):
    """中国球员当日资讯：WNBA 赛果 + 直播吧/虎扑/新浪体育中文新闻 + ESPN 新闻。

    只放真实抓到的资讯（近 hours 小时），抓不到返回 []，栏目按原
    规则省略。合并去重：WNBA boxscore 数据优先，其次中文新闻
    （含杨瀚森，他本比赛日已有出场/伤情消息时不重复放中文新闻条），
    ESPN 英文新闻补位；同一球员只放一条。失败不影响出刊。
    """
    items = _chinese_wnba_games(game_day)
    _ref_bj = _anchor_dt(report_date).astimezone(BEIJING).date()
    _stale_n = 0
    for item in fetch_chinese_cn_news(hours=hours, limit=limit + 3,
                                      report_date=report_date):
        if item["player"] != "杨瀚森" and cn_item_stale(item, _ref_bj):
            _stale_n += 1
            log(f"04 事件日期旧闻剔除：{item['player']} {item.get('headline', '')[:24]}")
            continue
        if item["player"] == "杨瀚森":
            # 有比赛日由 yang 板块覆盖；无比赛日写待命+下一场，
            # 上一场旧闻不得充数（2026-12-23 误用昨日篮网条）
            continue
        items.append(item)
    seen_headlines = {i["headline"] for i in items if i.get("headline")}
    seen_players = {i["player"] for i in items}
    espn_items = []
    anchor = _anchor_dt(report_date)
    cutoff = anchor - timedelta(hours=hours)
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
            if when < cutoff or when > anchor + timedelta(hours=12):
                continue
            text = f"{headline} {description}"
            for cn, ens, league in CHINESE_PLAYERS:
                if cn in seen_players:
                    continue  # 已有 boxscore/中文新闻条，同一球员不重复
                if _uncertain_women_item(cn, text, league):
                    continue
                if any(re.search(rf"\b{re.escape(en)}\b", text) for en in ens):
                    seen_headlines.add(headline)
                    seen_players.add(cn)
                    espn_items.append({
                        "score": -20,  # ESPN 弱化：只补位不抢中文源位
                        "player": cn, "league": league,
                        "source": f"ESPN {label}",
                        "headline": headline, "description": description,
                        "summary_cn": (f"据 ESPN {label} 报道，{cn}（{league}）有新动态，"
                                       "具体细节以 ESPN 原文为准。"),
                    })
                    break
    if _stale_n:
        note_source("中国球员事件日期", f"正文日期早于48h剔除{_stale_n}条")
    # 取消保位配额（2026-12-29）：ESPN 补位条同过里程碑/单场
    # 核心数据门槛（泛动态条无数据自然出局），按分排序截断
    pool = [i for i in items + espn_items
            if sec4_item_qualifies(i)
            and not _uncertain_women_item(
                i.get("player", ""),
                f"{i.get('headline', '')} {i.get('summary_cn', '')}",
                i.get("league", ""))
            # 负面双源门终检：ESPN 补位等单源负面条同样不上；
            # 中文池已标注 corroborating_sources/official 的按标注放行
            and (not _negative_cn_event(
                    f"{i.get('headline', '')} {i.get('summary_cn', '')}")
                 or i.get("official") or _is_official_cn_item(i)
                 or len(i.get("corroborating_sources") or []) >= 2)]
    # 同人去重：每名球员只留最高分一条（汇总拆条/多源曾致同人
    # 两行重复，2026-12-26/27）
    _best = {}
    for i in pool:
        cur = _best.get(i["player"])
        if cur is None or i.get("score", 0) > cur.get("score", 0):
            _best[i["player"]] = i
    pool = list(_best.values())
    pool.sort(key=lambda i: -i.get("score", 0))
    _checked = []
    for i in pool[:limit + 3]:
        i = cn_item_fact_check(i)
        # 正文补抓后再判一次事件日期：列表标题常不带日期，日期只在
        # 正文里（冉珂嘉 12-24 旧闻 12-30 才上直播吧列表）
        if i and i.get("player") != "杨瀚森" and cn_item_stale(i, _ref_bj):
            _stale_n += 1
            log(f"04 正文事件日期旧闻剔除：{i['player']} {i.get('summary_cn', '')[:30]}")
            note_source("中国球员事件日期", f"正文日期早于48h剔除{_stale_n}条")
            continue
        if i:
            _checked.append(i)
    items = _checked[:limit]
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
    if re.search(r"梅加|塞尔维亚|青年队|留洋|欧洲青年|KK Mega", t):
        return "留洋青年"
    if re.search(r"B联赛|日本B|海外联赛", t):
        return "海外联赛"
    if re.search(r"(?<![A-Za-z])(?:NJCAA|NCAA)(?![A-Za-z])|美高|大学", t, re.IGNORECASE):
        return "NCAA"
    if re.search(r"G\s*League|发展联盟", t, re.IGNORECASE):
        return "G League"
    if re.search(r"(?<![A-Za-z])NBA(?![A-Za-z])", t, re.IGNORECASE):
        return "NBA"
    return None


def chinese_group(league, text="", player=""):
    """中国球员子标题分组：先按条目实际联赛语境，再按球员静态联赛。

    拿不准用中性名（如静态「中国女篮」且条目无联赛语境 ->「女篮
    动态」），不错标 WNBA/NCAA。
    """
    league = league or ""
    # 名册硬分组（2026-12-28）：韩旭 WNBL、崔永熙 CBA、冉珂嘉
    # NCAA女篮、赵博新留洋青年，不被条目语境词带偏
    _roster = {"韩旭": "WNBL · 海外女篮", "崔永熙": "CBA · 国内联赛",
               "冉珂嘉": "NCAA · 海外女篮", "邓雨婷": "NCAA · 海外女篮",
               "赵博新": "留洋 / 青年赛场", "杨舒予": "WNBL · 海外女篮",
               "王思雨": "WNBL · 海外女篮", "张王来": "WNBL · 海外女篮"}
    if player in _roster:
        return _roster[player]
    ctx = _league_context(text) or _league_context(league)
    if ctx == "WNBL":
        return "WNBL · 海外女篮"
    if ctx == "WCBA":
        return "WCBA · 国内联赛"
    if ctx == "CBA":
        return "CBA · 国内联赛"
    if ctx == "WNBA":
        return "WNBA · 海外女篮"
    if ctx == "留洋青年":
        return "留洋 / 青年赛场"
    if ctx == "海外联赛":
        return "海外联赛"
    if ctx in ("NCAA", "G League"):
        if player in WOMEN_CN:
            return "NCAA · 海外女篮"
        return "NCAA · 校园与青年赛场"
    if ctx == "NBA":
        return "NBA 赛场"
    if "女篮" in league:
        return "女篮动态"
    return "NBA 赛场"


SEC4_GROUPS = ("NBA 赛场", "海外联赛", "留洋 / 青年赛场", "WNBA · 海外女篮",
               "WNBL · 海外女篮", "NCAA · 海外女篮", "女篮动态",
               "NCAA · 校园与青年赛场",
               "CBA · 国内联赛", "WCBA · 国内联赛")


def strip_titlebait_sentences(text):
    """04 终检（2026-12-30）：引号外的问句/感叹句是标题原文残留
    （「一天双赛？开拓者官方，已召回…！」），整句删除。"""
    if not text or not re.search(r"[？?！!]", text):
        return text
    sents, cur, depth = [], "", 0
    for ch in text:
        cur += ch
        if ch in "「“":
            depth += 1
        elif ch in "」”" and depth:
            depth -= 1
        elif ch in "。！？!?" and depth == 0:
            sents.append(cur)
            cur = ""
    if cur:
        sents.append(cur)
    out = []
    for sent in sents:
        bare = re.sub(r"「[^」]*」|“[^”]*”", "", sent)
        if re.search(r"[？?！!]", bare):
            log(f"04终检删除标题党残句：{sent.strip()}")
            continue
        out.append(sent)
    return "".join(out)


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
    _seen_para = set()
    for para in paras or []:
        para = re.sub(r"开拓者本场\s*开拓者", "本场开拓者", para)
        para = re.sub(r"（COACH'S DECISION）", "（教练决定）", para,
                      flags=re.IGNORECASE)
        para = re.sub(r"(据[^，。：]{2,12}报道[：:])\s*\1", r"\1", para)
        para = cn_names_in_text(para)
        _key = re.sub(r"[\s，。；：:、·【】（）()]", "",
                      re.sub(r"^【[^】]+】", "", para))
        if _key in _seen_para:
            continue  # 同段重复行剔除（2026-12-27 女篮两条各重复）
        _seen_para.add(_key)
        m = re.match(r"【([^】]+)】\s*(.*)", para, re.DOTALL)
        body = m.group(2) if m else para
        body = re.sub(r"^【[^】]{2,20}】\s*", "", body)
        body = re.sub(r"(据[^，。]{1,12}报道：)【[^】]{2,20}】\s*",
                      r"\1", body)
        # 提到的追踪球员（长名优先），决定分组与来源
        mentioned = [cn for cn in sorted(league_of, key=len, reverse=True)
                     if cn in body]
        # 女篮无单场数据且非官宣整段剔除（LLM 转述丢数据同理）
        if mentioned and mentioned[0] != "杨瀚森" and _uncertain_women_item(
                mentioned[0], body, league_of.get(mentioned[0], "")):
            continue
        # 负面动态双源门（LLM 终检）：对应资讯条未双源/官宣时，
        # 不得靠改写把单源裁人/不和传闻带上版
        if mentioned and mentioned[0] != "杨瀚森" \
                and _negative_cn_event(body):
            _item = next((i for i in (data.get("chinese_players") or [])
                          if i.get("player") == mentioned[0]), None)
            if not (_item and (_item.get("official")
                               or _is_official_cn_item(_item)
                               or len(_item.get(
                                   "corroborating_sources") or []) >= 2)):
                continue
        if mentioned:
            group = chinese_group(
                league_of[mentioned[0]],
                f"{body} {item_text_of.get(mentioned[0], '')}",
                player=mentioned[0])
        elif m and m.group(1).strip() in SEC4_GROUPS:
            group = m.group(1).strip()
        else:
            group = "NBA 赛场"
        # 来源标注：正文已写「据X报道/来源：X」则不重复补
        body = scrub_display_sources(body)
        src = display_source(
            source_of.get(mentioned[0], "") if mentioned else "")
        if src and not re.search(r"来源[:：]|据[^，。]{1,12}报道", body):
            body = body.rstrip("。") + f"。（来源：{src}）"
        body = strip_titlebait_sentences(body)
        if not re.sub(r"（来源[:：][^）]*）", "", body).strip(" 。"):
            continue
        out.append(f"【{group}】{body}")
    # 按分组顺序排（NBA -> WNBA -> NCAA · 校园与青年赛场），组内保持原序
    order = {g: i for i, g in enumerate(SEC4_GROUPS)}
    out.sort(key=lambda p: order.get(
        re.match(r"【([^】]+)】", p).group(1), 99))
    return out


# 卡04 篇幅分级（借鉴 loomy）：杨瀚森 2-3 句；WNBA/海外女篮 1-2 句
# 只报核心数据与纪录不展开过程；其他中国球员精简（≤2 句）。
SEC4_WOMEN_GROUPS = ("WNBA · 海外女篮", "WNBL · 海外女篮",
                     "NCAA · 海外女篮", "女篮动态", "WCBA · 国内联赛")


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
    ("Anterior Cruciate Ligament", "前十字韧带"), ("ACL", "前十字韧带"),
    ("MCL", "内侧副韧带"), ("Meniscus", "半月板"),
    ("Ligament", "韧带"), ("Rupture", "断裂"), ("Tear", "撕裂"),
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
    ("Pectoral", "胸肌"), ("Nose", "鼻部"), ("Not Specified", "未明确"),
    ("Ruptured", "断裂"), ("Torn", "撕裂"),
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


_INJURIES_RAW_CACHE = None


def _fetch_injuries_raw():
    """伤病接口原始数据进程内缓存（审计9）：fetch_injuries 与
    fetch_yang_injury 共用一次抓取，失败态也缓存。"""
    global _INJURIES_RAW_CACHE
    if _INJURIES_RAW_CACHE is not None:
        if isinstance(_INJURIES_RAW_CACHE, _CacheError):
            raise RuntimeError(_INJURIES_RAW_CACHE.msg)
        return _INJURIES_RAW_CACHE
    try:
        _INJURIES_RAW_CACHE = fetch_json(INJURIES_URL)
    except Exception as e:
        _INJURIES_RAW_CACHE = _CacheError(f"伤病接口抓取失败: {e}")
        raise
    return _INJURIES_RAW_CACHE


def fetch_injuries(hours=72, limit=250, report_date=None):
    """近 hours 小时内更新的伤病动态（已中文化）。失败返回 None。
    候选池放大到 250（审计1：旧 limit=40 在 major 过滤前截断，
    72h 实际 69 条，米切尔 ACL 被截掉）；cap 在评分后。"""
    try:
        data = _fetch_injuries_raw()
    except Exception as e:  # noqa: BLE001
        log(f"伤病数据抓取失败，本期省略: {e}")
        return None
    anchor = _anchor_dt(report_date)
    cutoff = anchor - timedelta(hours=hours)
    items = []
    for team in data.get("injuries") or []:
        team_name = TEAM_FULL_CN.get(team.get("displayName", ""), team.get("displayName", ""))
        for inj in team.get("injuries") or []:
            try:
                when = datetime.strptime(inj.get("date", ""), "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if when < cutoff or when > anchor + timedelta(hours=12):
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
                "player_en": (inj.get("athlete") or {}).get("displayName", ""),
                "status": INJURY_STATUS_CN.get(inj.get("status", ""), inj.get("status", "")),
                "reason": reason,
                # 英文 details 原文供重伤判定（ACL/MCL/rupture 等，审计1）
                "details_en": " ".join(str(details.get(k, "")) for k in
                                       ("type", "detail", "side")),
                "return_date": details.get("returnDate", ""),
            })
    items.sort(key=lambda x: x["when"], reverse=True)
    return items[:limit]


# 重大伤病判定：用户明确不想看伤病罗列（2026-12-19），联盟资讯里
# 最多保留 1-2 条真正重大的球星伤病（明星球员长期缺阵/赛季报销级），
# 普通伤病一条不列。杨瀚森本人伤情只进中国球员板块，不进这里。
SEVERE_INJURY_WORDS = ("手术", "跟腱", "骨折", "脑震荡", "韧带", "半月板",
                       "断裂", "撕裂", "报销")
# 英文 details 重伤词（审计1）：ACL/MCL/rupture/season-ending/OFS
SEVERE_INJURY_EN = re.compile(
    r"\b(ACL|MCL|PCL|LCL|rupture|ruptured|season[- ]ending|OFS|"
    r"out for (the )?season|achilles|fracture|surgery|meniscus|"
    r"ligament)\b", re.IGNORECASE)


def _injury_score(inj, anchor=None):
    """重大伤病评分（审计1）：球星层级 + 重伤词（中英）+ 复出时长
    + 新近度，各维封顶。"""
    anchor = anchor or datetime.now(timezone.utc)
    score = _person_tier(inj.get("player", ""))  # 超巨20/球星12/普通0
    en = inj.get("details_en", "")
    cn_text = inj.get("reason", "")
    if re.search(r"\bACL\b|achilles|rupture|season[- ]ending|OFS|"
                 r"out for (the )?season", en, re.IGNORECASE) or \
            re.search(r"跟腱断裂|十字韧带|赛季报销", cn_text):
        score += 45
    elif SEVERE_INJURY_EN.search(en) or \
            any(w in cn_text for w in SEVERE_INJURY_WORDS):
        score += 30
    ret = inj.get("return_date") or ""
    try:
        days = (datetime.strptime(ret, "%Y-%m-%d").date()
                - anchor.date()).days
        score += min(25, max(0, days // 7 * 5))  # 复出越远越高，封顶25
    except ValueError:
        if re.search(r"season|OFS", en, re.IGNORECASE):
            score += 25
    when = inj.get("when")
    if when is not None:
        age_h = (anchor - when).total_seconds() / 3600
        score += 15 if age_h <= 24 else 8 if age_h <= 48 else 0
    return score


def major_injuries(injuries, cap=2, report_date=None):
    """评分制挑重大球星伤病（审计1），cap 在评分后。

    入选线：状态缺阵、非杨瀚森、评分 ≥55（超巨重伤/球星赛季报销级）；
    普通伤病一条不列。injuries 为 None 时原样返回。"""
    if injuries is None:
        return None
    anchor = _anchor_dt(report_date)
    picked = []
    for inj in injuries:
        if inj["player"] == "杨瀚森" or inj["status"] != "缺阵":
            continue
        inj["score"] = _injury_score(inj, anchor)
        # 球星层级门槛：超巨55分线，普通知名球员须赛季报销级(>=90)
        _tier = _person_tier(inj["player"])
        if inj["score"] >= 55 and (_tier >= 20 or inj["score"] >= 90):
            picked.append(inj)
    picked.sort(key=lambda x: -x["score"])
    out = picked[:cap]
    log(f"伤病过滤：候选 {len(injuries)} 条，重大球星伤病保留 {len(out)} 条"
        f"（上限 {cap}，评分 {[(i['player'], i['score']) for i in out]}）。")
    return out


def fetch_yang_injury():
    """单独查杨瀚森在伤病名单里的状态（不受近三日/条数上限影响）。无则 None。"""
    try:
        data = _fetch_injuries_raw()  # 与 fetch_injuries 共用缓存（审计9）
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
            return (f"报道披露了 {player_cn(m.group(1).strip())} 从{frm[0]}交易至{to[0]}的细节，"
                    f"目前按「{label}」处理，等待球队官方确认。")
    if re.search(r"trade grades|trade tracker", headline, re.IGNORECASE):
        names = re.findall(r":\s*([A-Z][a-zA-Z.'-]+(?: [A-Z][a-zA-Z.'-]+){1,3})", headline)
        names = [n for n in names if not re.search(
            r"\b(Every|deal|deals|season|more)\b", n)]
        extra = f"，涉及 {player_cn(names[0].strip())} 等人" if names else ""
        return (f"媒体发布本赛季交易评级与汇总{extra}"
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
        return (f"据报道，{team_part}与{person}完成续约/延长合同，"
                f"目前标注为「{label}」。")
    if re.search(r"\bwaiv", text, re.IGNORECASE):
        return (f"据报道，{teams_str or '相关球队'}有裁员/买断动态，"
                f"目前标注为「{label}」，等待官方确认。")
    if re.search(r"\bsign", text, re.IGNORECASE):
        return (f"据报道，{teams_str or '相关球队'}有签约动态，"
                f"目前标注为「{label}」，等待官方确认。")
    return (f"据报道，{teams_str or '联盟'}出现交易相关动态，"
            f"目前标注为「{label}」，等待官方确认。")


_NEWS_CACHE = None


def _espn_pool_minimal(articles):
    """ESPN 文章精简字段（落盘拼池用，控制归档注释体积）。"""
    out = []
    for a in articles or []:
        out.append({
            "headline": a.get("headline", ""),
            "description": (a.get("description") or "")[:300],
            "published": a.get("published", ""),
            "categories": [{"description": c.get("description", "")}
                           for c in a.get("categories") or []],
            "links": {"web": {"href": ((a.get("links") or {})
                                       .get("web") or {}).get("href", "")}},
        })
    return out


def _load_espn_archive_pool(out_dir="nba", keep_hours=96):
    """从往期归档 HTML 注释读 ESPN 新闻池（2026-12-26 来源优化）。

    ESPN news 50 条只覆盖约 18h，72h 窗口后半段靠中文源。workflow
    只提交 nba/*.html/png，改不了 workflow 加状态文件，故池子随
    归档 HTML 注释落盘、次日 checkout 后读回拼池——零 workflow 改动。
    """
    import base64
    pool, seen = [], set()
    try:
        files = sorted(Path(out_dir).glob("nba-*.html"))[-3:]
    except Exception:  # noqa: BLE001
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(hours=keep_hours)
    for f in files:
        try:
            m = re.search(r"ESPN新闻池=([A-Za-z0-9+/=]+)",
                          f.read_text(encoding="utf-8", errors="ignore"))
            if not m:
                continue
            arts = json.loads(base64.b64decode(m.group(1)).decode())
        except Exception:  # noqa: BLE001 旧归档无池/损坏静默跳过
            continue
        for a in arts:
            key = a.get("headline", "")
            if not key or key in seen:
                continue
            try:
                when = datetime.strptime(
                    a.get("published", ""), "%Y-%m-%dT%H:%M:%SZ"
                ).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if when < cutoff:
                continue
            seen.add(key)
            pool.append(a)
    return pool


def _espn_pool_comment():
    """本期 ESPN 池（新抓+往期拼池）编码进归档注释供次日读回。"""
    import base64
    if not _NEWS_CACHE:
        return ""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=96)
    keep = []
    for a in _espn_pool_minimal(_NEWS_CACHE):
        try:
            when = datetime.strptime(
                a.get("published", ""), "%Y-%m-%dT%H:%M:%SZ"
            ).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if when >= cutoff:
            keep.append(a)
    if not keep:
        return ""
    raw = json.dumps(keep[:120], ensure_ascii=False).encode()
    return "ESPN新闻池=" + base64.b64encode(raw).decode()


def fetch_news_articles():
    """ESPN 新闻列表（进程内缓存）+ 往期归档池拼 72h。

    失败时若有归档池仍返回池子（降级不空），全无返回 None。"""
    global _NEWS_CACHE
    if _NEWS_CACHE is not None:
        return _NEWS_CACHE
    fresh = None
    try:
        data = fetch_json(NEWS_URL, params={"limit": 50})
        fresh = data.get("articles") or []
    except Exception as e:  # noqa: BLE001
        log(f"ESPN 新闻抓取失败，尝试归档池降级: {e}")
    pool = _load_espn_archive_pool()
    if fresh is None and not pool:
        return None
    merged, seen = [], set()
    for a in (fresh or []) + pool:
        key = a.get("headline", "")
        if key and key not in seen:
            seen.add(key)
            merged.append(a)
    _NEWS_CACHE = merged
    note_source("ESPN新闻池",
                f"新抓{len(fresh or [])}条+归档池{len(pool)}条"
                f"拼得{len(merged)}条")
    return _NEWS_CACHE


def fetch_trades(hours=48, limit=5, report_date=None):
    """交易/签约消息，区分官宣与传闻，附中文转述。失败返回 None。宁缺毋滥。"""
    articles = fetch_news_articles()
    if articles is None:
        return None
    anchor = _anchor_dt(report_date)
    cutoff = anchor - timedelta(hours=hours)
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
        if when < cutoff or when > anchor + timedelta(hours=12):
            continue
        label = classify_label(f"{headline} {description}")
        roundup = bool(re.search(r"trade grades|trade tracker", headline, re.IGNORECASE))
        items.append({
            "when": when, "label": label, "headline": headline,
            "description": description, "roundup": roundup,
            "subhead": news_subhead(headline, description, "交易"),
            "source": "ESPN", "kind": "交易",
            "link": ((article.get("links") or {}).get("web") or {}).get("href", ""),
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
    r"mvp|award|milestone|all-star|comeback|record-breaking|historic|"
    r"terminat\w*|part ways|split|hof|national team|punishment|"
    r"suspension|all-star voting results|voting results)\b",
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
_MILESTONE_EN = re.compile(
    r"(milestone|all-time|passes|surpasses|record-breaking|"
    r"\d+(st|nd|rd|th) (player|in|on)|career (high|record)|"
    r"hall of fame)", re.IGNORECASE)


def is_milestone_headline(headline):
    """里程碑类标题：NON_NEWS 战报模式不得误杀（审计2）。"""
    return bool(_MILESTONE_EN.search(headline or ""))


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
    # 新格式（2026-12-23 老梦要求去啰嗦标签）：「小标题：内容
    # （来源：X）」，传闻在小标题后加（传闻）；旧 [标签] 格式兼容
    m = re.match(r"(?:\[(?:官宣|传闻|伤病|球星·官宣|球星·传闻|话题|"
                 r"球队·官宣|球队·传闻)\]\s*)?([^：:]{2,24})[：:]\s*(.+)",
                 item or "", re.DOTALL)
    if not m:
        return False
    subhead, body = m.group(1).strip(), m.group(2)
    if english_heavy(subhead) or english_heavy(item):
        return False
    # 小标题须有中文（纯英文小标题如「NBA buzz」不合格；「MVP动态」合格）
    if not re.search(r"[\u4e00-\u9fff]", subhead):
        return False
    if is_generic_roundup_headline(item):
        return False
    return True  # 来源后缀可省（版面只写 loomy 来源名，ESPN 省略）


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
        return (f"据报道，{who}有球队动态更新，目前标注为「{label}」，"
                "具体细节以 ESPN 原文与球队官方发布为准。")
    type_cn = next((cn for pat, cn in STAR_TYPE_CN if pat.search(text)),
                   "场外资讯动态")
    return (f"据报道，{who}有{type_cn}，目前标注为「{label}」，"
            "具体细节以 ESPN 原文与官方发布为准。")



# ---------- 事件分类 / 人物层级 / 评分 / 聚类（审计2/3/14） ----------
# 门槛与评分共用同一事件分类表，避免「评分表有、门槛没有」脱节
# （解约/停赛/国家队/全明星投票结果曾被门槛挡在门外）。
SUPERSTAR_CN = {"詹姆斯", "库里", "杜兰特", "字母哥", "约基奇", "东契奇",
                "恩比德", "塔图姆", "布克", "利拉德", "哈登", "莱昂纳德",
                "戴维斯", "欧文", "亚历山大", "爱德华兹", "文班亚马",
                "米切尔", "布伦森", "特雷·杨", "锡安", "莫兰特", "巴特勒",
                "乔治", "唐斯", "申京", "弗拉格", "杨瀚森"}
HOT_TEAMS_CN = {"湖人", "勇士", "火箭", "凯尔特人", "尼克斯", "独行侠",
                "快船", "太阳", "开拓者", "雷霆", "掘金", "马刺"}
_CHINA_KW = re.compile(r"中国品牌|中国行|中国市场|国产|李宁|安踏|361|匹克|"
                       r"china|chinese brand", re.IGNORECASE)

# (事件类型, 基础分, 中文正则, 英文正则)；基础分即该维封顶，取最高一类
# 不叠加（里程碑双计、签约中国品牌压过赛季报销的根源，审计3）
_DISPLAY_SOURCES = ("新浪体育", "腾讯体育", "腾讯企鹅号", "虎扑",
                    "直播吧", "NBA官方", "ESPN")


def display_source(source, section=""):
    """版面来源署名（2026-12-29 老梦拍板诚实化，覆盖此前 loomy
    套装规则）：实际贡献什么写什么，ESPN 写回；腾讯频道自媒体
    署「腾讯企鹅号」不洗白成腾讯体育官方；NBA中国官方->NBA官方；
    ESPN 变体（ESPN NBA/ESPN比赛数据）归一 ESPN；03 另许
    Shams／队记。"""
    parts = re.split(r"[、,，/]", source or "")
    out = []
    for part in parts:
        part = part.strip()
        if part in ("NBA中国官方", "NBA官方微博"):
            part = "NBA官方"
        elif part.startswith("ESPN"):
            part = "ESPN"
        elif part == "WNBA赛果":
            part = "ESPN"
        if part in _DISPLAY_SOURCES and part not in out:
            out.append(part)
        elif section == "sec3" and part in ("Shams", "队记", "Shams／队记"):
            if "Shams／队记" not in out:
                out.append("Shams／队记")
    return "、".join(out)


def scrub_display_sources(text):
    """版面终检：来源诚实化后只剥内部渠道字样（RSS/微博渠道名），
    ESPN/腾讯企鹅号等实际来源保留；全美直播频道名仍归一。"""
    t = text or ""
    t = re.sub(r"（来源：[^）]*(?:腾讯微博|RSS|语鲸)[^）]*）", "", t)
    t = re.sub(r"据NBA中国官方报道", "据NBA官方报道", t)
    t = re.sub(r"(?:ABC|ESPN|TNT|NBC|Peacock|Prime Video)[／/]?"
               r"(?:ABC|ESPN|TNT|NBC)?\s*全美直播", "全美直播", t)
    t = t.replace("新浪微博", "新浪体育")
    return t


EVENT_RULES = [
    # 球员解约/裁员才是大事；教练下课、GM离任、品牌解约在
    # classify_event 前置规则里分开权重（2026-12-23 三条全被误判
    # 「解约」95分占位：不解雇教练/耐克解约/GM下课）
    ("解约", 95, r"解约|终止合同|买断合同|被裁员|被球队裁|遭球队裁|被正式裁掉|裁掉",
     r"waived|released by|part ways with the"),
    ("扩军官方", 90, r"扩军|第3[12]支球队|董事会.{0,8}(通过|批准)|联盟官方宣布|官方宣布.{0,12}(扩军|落户|投票通过)",
     r"expansion (approved|franchise|team)|board of governors.{0,20}expansion"),
    ("明日缺阵", 92, r"明日缺阵|明天缺阵|将缺席明天|缺席明日|明日.{0,6}不打|明天.{0,6}不打|缺席.{0,8}圣诞大战|无缘圣诞大战|将缺席|确定缺席",
     r"ruled out for (tomorrow|tuesday|wednesday|thursday|friday|saturday|sunday|monday)"),
    ("续约大合同", 88, r"提前续约|续约.{0,16}\d+(\.\d+)?亿美元|\d+(\.\d+)?亿美元.{0,10}续约|顶薪续约|超级顶薪",
     r"contract extension.{0,30}\$\d|\$\d+(\.\d+)?\s*(million|billion).{0,20}extension|supermax extension"),
    ("联盟重罚", 90, r"联盟重罚|遭.{0,4}重罚|没收.{0,10}首轮签|规避工资帽|总经理停职|管理层停职|合同被判无效",
     r"forfeit.{0,20}first-round|salary cap circumvention|league.{0,12}penalt"),
    ("暂离买断", 85, r"暂时离队|暂离|商讨分道扬镳|双方.{0,8}分道扬镳|买断离队|离队.{0,10}潜在下家",
     r"stepping away from the team|parting ways|buyout talks"),
    ("品牌合作", 62, r"终止合作|结束合作|终止代言|代言解约|退出.{0,8}投资|继续履行.{0,6}合约",
     r"ends? (endorsement|sponsorship)|terminates? (deal|partnership)"),
    ("官方榜单", 58, r"MVP榜|实力榜|新秀榜|周最佳|月最佳|最佳球员公布|官方榜单|榜单公布",
     r"mvp ladder|power rankings|rookie ladder|players of the week"),
    ("管理层变动", 52, r"GM.{0,6}(下课|离任|下台)|总经理.{0,6}(下课|离任)|总裁.{0,6}(下课|离任|续约)|管理层变动|解除.{0,12}(总经理|总裁|主帅).{0,4}职务",
     r"general manager (fired|steps down)|front office shake"),
    ("教练去留", 55, r"主帅.{0,8}(下课|被解雇|离任)|教练.{0,8}(下课|被解雇)|解雇.{0,8}(主帅|教练)|换帅",
     r"head coach (fired|dismissed)|fires? (head )?coach"),
    ("重伤", 92, r"赛季报销|十字韧带|跟腱断裂|韧带撕裂|韧带断裂|半月板撕裂",
     r"season[- ]ending|torn acl|acl tear|ruptured achilles|out for the season"),
    ("里程碑", 88, r"第\d{3,5}记三分|\d{4,5}分里程碑|里程碑|历史第\d|队史第\d|超越.{0,8}(队史|历史)|突破\d{4,5}分|总得分.{0,8}\d{4,5}|生涯\d{4,5}分|20000分|2万分",
     r"milestone|all-time|passes .{0,20}for|surpasses"),
    ("交易升温", 78, r"交易升温|最为积极|积极追求|报价.{0,10}首轮|两个首轮|交易市场.{0,6}(升温|活跃)",
     r"trade talks|aggressively pursuing|offer.{0,20}first-round"),
    ("合同", 62, r"合同空缺|正式合同|交易市场|报价|收购|扩军|市值|顶薪|续约谈判",
     r"contract extension|max contract|expansion|acquisition"),
    ("代言中国", 72, r"签约.{0,12}(中国品牌|国产|安踏|李宁|361|匹克)|(安踏|李宁|361|匹克).{0,12}(签约|合作协议|达成)|中国品牌.{0,8}签约|中国行|代言.{0,6}(签约|官宣)",
     r"china tour|chinese brand|signature shoe|endorsement deal"),
    ("伤情", 55, r"伤缺|扭伤|骨挫伤|手术|报销|一周后.{0,6}评估|重新评估|伤停|伤病报告|出战成疑|确定缺阵|缺阵",
     r"injury update|out with|surgery|sprain|fracture|questionable"),
    ("停赛处罚", 78, r"停赛|禁赛|处罚|罚款|调查|驱逐",
     r"suspend\w*|suspension|fined|punishment|investigat\w*"),
    ("国家队", 52, r"国家队|入选.{0,6}(名单|国家队)|奥运名单|世界杯名单",
     r"national team|olympic roster|team usa"),
    ("全明星结果", 56, r"全明星.{0,10}(投票结果|票王|首发名单|名单公布|入选)|票王|首发名单公布",
     r"all-star voting results|all-star starters|voting results"),
    ("管理层", 48, r"聘任|主帅|教练|管理层|总经理|老板|内部气氛|气氛紧张|不愿解雇|球馆|球衣退役",
     r"head coach|general manager|front office|ownership|arena"),
    ("签约", 45, r"签约|续约|加盟|转会|买断|裁掉|正式签约|官宣签约",
     r"signs|signed|re-sign|waived|buyout|agrees to"),
    ("退役名人堂", 50, r"退役|名人堂",
     r"retire\w*|hall of fame|\bhof\b"),
    ("全明星", 38, r"全明星|MVP|奖项|入选|最佳阵容",
     r"all-star|mvp|award"),
    ("代言", 40, r"代言|品牌合作|球鞋|商业合作",
     r"endorse\w*|sneaker|brand deal|partnership"),
    ("表态", 12, r"道歉|回应|直言|坦言|表态|谈|表示",
     r"apolog\w*|responds|comments on"),
]
_EVENT_COMPILED = [(kind, base, re.compile(cn), re.compile(en, re.I))
                   for kind, base, cn, en in EVENT_RULES]


_TRADE_VERB_RE_EARLY = re.compile(r"送往|送至|换来|换回|交易得到|交易至")


def classify_event(text):
    """文本 -> (事件类型, 基础分)；无命中 (None, 0)。门槛与评分共用。"""
    t = text or ""
    # 赛场花絮不是事件（库里救球踩界被裁判无视，曾误触「被裁」按
    # 解约95分排第一，2026-12-24）
    if re.search(r"裁掉谁|首发.{0,10}替补.{0,10}裁|最后一防.{0,12}裁", t):
        return None, 0  # 假设投票帖不是解约事件
    if re.search(r"救球|踩出界|踩界|被裁判|裁判无视|误判|漏判", t) \
            and not re.search(r"解约|裁员|交易|签约|停赛|处罚", t):
        return None, 0
    if re.search(r"这里就是家|心仍在|想留队|希望终老|不想离开", t):
        return "表态", 12  # 日常表态填充（库里这里就是家）
    # 预告类禁入03（2026-12-29「篮球强档：火箭再客战湖人」占位，
    # 预告归06；真缺席消息「将缺席对阵太阳」不含强档/前瞻字样）
    if re.search(r"篮球强档|强档[:：]|赛前前瞻|焦点战预告|明日赛程|"
                 r"今日赛程预告|比赛预告", t):
        return None, 0
    # 谈纪录/评纪录不是达成里程碑（帕森斯谈詹姆斯纪录曾按88分）
    if re.search(r"纪录无人能破|谈.{0,10}纪录|纪录.{0,8}(谈|评价)|"
                 r"评价.{0,10}纪录", t) and not re.search(
            r"达成|打破|追平|超越|突破\d|生涯第\d|总得分达", t):
        return "表态", 12
    # 赛后数据复盘不是里程碑（掘金首发五人篮板vs戈贝尔一人20板）
    if re.search(r"首发五人|全队.{0,8}(篮板|得分)|加起来抢|一人\d+板|"
                 r"首发.{0,10}合砍", t):
        return "表态", 12
    # 长伤停保位：缺席3周+是大事（库明加右肩扭伤缺3-4周）
    _long = re.search(r"(?:缺席|缺阵|伤停|休战|扭伤|拉伤).{0,14}"
                      r"(\d+)\s*(?:[-~至]\s*(\d+))?\s*周", t)
    if _long and max(int(_long.group(1)),
                     int(_long.group(2) or 0)) >= 3:
        return "伤情", 90
    if re.search(r"(?:缺席|缺阵|伤停|休战).{0,10}\d+\s*个月", t):
        return "伤情", 90
    # 周最佳/月最佳官方公布保位（普通榜单仍58；提名/稳不稳等
    # 投机帖不算公布，2026-12-29「月最佳稳不稳？塔图姆」误保位）
    if re.search(r"周最佳|月最佳", t) and re.search(
            r"出炉|公布|当选|最佳球员|周最佳球员|月最佳球员", t) \
            and not re.search(r"提名|稳不稳|候选|预测|谁能|花落", t):
        return "官方榜单", 80
    # 否定式去留（不解雇/帅位稳固）是低价值表态，不得按解约大事计
    if re.search(r"不打算解雇|不解雇|不会解雇|暂不下课|不会下课|帅位稳固|"
                 r"留任|不打算交易|不交易.{0,6}也不", t):
        return "教练去留", 34
    # 品牌/代言解约与球员解约分开（耐克解约杜兰特是品牌合作 62，
    # 不是球员解约 95；余波进展退出投资同类）
    if re.search(r"(耐克|阿迪达斯|品牌|代言|球鞋|FBL|合约).{0,18}"
                 r"(解约|终止合作|结束合作|退出|谈判)"
                 r"|(解约|终止合作).{0,18}(耐克|品牌|代言|FBL)", t):
        return "品牌合作", 62
    # 待官宣/传闻的交易不是里程碑（2026-12-30「勇士与奇才达成重磅
    # 交易，安东尼·戴维斯送往勇士（待官宣）」因标题里的里程碑字样
    # 被误挂「里程碑」，与交易事实矛盾）
    if re.search(r"待官宣|尚未官宣|有待官方确认|等待官方确认|传闻|曝|据悉", t) \
            and re.search(r"交易|送往|换来|换回|送至|交易得到", t):
        return "交易升温", 78
    # 已达成的交易事实（送往X换来Y）归交易，不按「解约」「全明星」计
    if _TRADE_VERB_RE_EARLY.search(t) and re.search(r"交易|送往|换来|换回", t) \
            and not re.search(r"申请交易|请求交易|要求交易", t):
        return "交易", 96
    # 里程碑预警（还没达成）降权，与已达成里程碑分开
    if re.search(r"里程碑预警|距.{0,10}仅差|有望达成|即将达成|还差\d+分.{0,6}里程碑", t):
        return "里程碑预警", 52
    # 纪录类（库里纪录夜/阿卡夫追平乔丹，loomy 03固定一格）
    if re.search(r"历史最脏|史上最差|历史最差|最脏|垫脚", t):
        return "表态", 12  # 负面调侃不是里程碑纪录
    if re.search(r"追平.{0,10}(乔丹|纪录)|纪录夜|历史最|史上最|"
                 r"最快拿到|最年长|历史第[一二三]|[一二三]人", t):
        return "里程碑", 88
    # 伤退（东契奇伤退+圣诞大战悬念）高于普通伤情
    if re.search(r"伤退|不会回归|本场不会回归", t):
        return "伤情", 82
    # 核磁检查是伤情大事保位（2026-12-28 库里右膝核磁+缺席太阳被漏）
    if re.search(r"核磁|MRI|磁共振", t):
        return "伤情", 86
    # 交易申请保位（2026-12-28 里德申请交易被漏）
    if re.search(r"申请交易|请求交易|希望被交易|要求交易|申请离队", t):
        return "交易申请", 86
    # 联盟总裁/投注类联盟大事（loomy 萧华谈投注）
    if re.search(r"萧华|联盟总裁", t) and re.search(
            r"投注|博彩|赌球|扩军|工资帽|劳资", t):
        return "联盟动态", 74
    # 跟腱/十字韧带恢复期讨论不是新重伤（2026-12-25误判重伤112分）
    if re.search(r"(跟腱|十字韧带).{0,12}(恢复期|恢复时间|几个月|个月)", t) \
            and not re.search(r"赛季报销|再次断裂|新伤", t):
        return "表态", 12
    best_kind, best = None, 0
    for kind, base, cn_pat, en_pat in _EVENT_COMPILED:
        if base > best and (cn_pat.search(t) or en_pat.search(t)):
            best_kind, best = kind, base
    return best_kind, best


def _person_tier(cn_name):
    """人物层级分（审计3）：超巨20/球星12/普通0。"""
    if cn_name in SUPERSTAR_CN:
        return 20
    if cn_name in set(PLAYER_CN.values()):
        return 12
    return 0


def _entities_in(text):
    """文本中的核心实体（球星中文名/英文名、球队中文名），按出现序。"""
    t = text or ""
    found = []
    for cn in sorted(set(PLAYER_CN.values()), key=len, reverse=True):
        if len(cn) >= 2 and cn in t and cn not in [x[1] for x in found]:
            found.append((t.index(cn), cn))
    # 昵称别名归一到本名（克莱->汤普森，聚类/相关性共用，审计3/8）
    for cn, aliases in PLAYER_ALIASES.items():
        for alias in aliases:
            if alias in t and cn not in [x[1] for x in found]:
                found.append((t.index(alias), cn))
    for en, cn in PLAYER_CN.items():
        if re.search(rf"\b{re.escape(en)}\b", t) and cn not in [x[1] for x in found]:
            found.append((t.lower().index(en.lower()), cn))
    for cn in set(TEAM_CN.values()):
        if cn in t and cn not in [x[1] for x in found]:
            found.append((t.index(cn), cn))
    return [cn for _i, cn in sorted(found)]


def classify_label(text, kind=""):
    """官宣/传闻主语判定（审计14）。

    官宣须球队/联盟/本人/官方为主语+宣布/官宣/正式；名记确认不算
    官宣（正文保留「Shams确认」）；否认/曝/据悉强制传闻；里程碑/
    重伤等已发生事实不标传闻。"""
    t = text or ""
    if re.search(r"否认|辟谣|曝|据悉|传闻|有意|考虑|可能|或将|有望|"
                 r"待官宣|尚未官宣|有待官方确认|等待官方确认|"
                 r"reportedly|sources?:|rumor|interest in|expected to", t, re.I):
        return "传闻"
    if re.search(r"里程碑预警|距.{0,10}仅差|有望达成|即将达成", t):
        return "传闻"  # 预警是预测，未发生不得标官宣
    if re.search(r"扩军|董事会.{0,8}(通过|批准)|NBA官方宣布|联盟官方宣布", t) \
            and not re.search(r"名记|Shams|Stein|曝|据悉", t):
        return "官宣"  # 联盟官方大事
    # 官方主体已执行动作优先于记者署名：聚类合并后标题可能同时带
    # 「官方终止合同」与转述来源，旧顺序会把官宣事实标成传闻。
    if re.search(r"(?:官方|球队|俱乐部|联盟|NBA官方).{0,14}"
                 r"(?:宣布|官宣|正式|终止|裁掉|签下|签约|解雇|公布)"
                 r"|正式(?:裁掉|终止|签约|加盟|宣布)|官宣(?:签约|加盟|裁掉|解约)",
                 t) and not re.search(r"否认|辟谣|曝|据悉|传闻|可能|或将", t):
        return "官宣"
    event, _base = classify_event(t)
    # 确定事实不标传闻：先发名单/确定缺阵/因伤缺阵/比赛中伤退
    # （2026-12-24/29；伤退是已发生事实，不是未来传闻）
    if re.search(r"先发名单|先发：|确定缺阵|因.{0,10}缺阵|缺阵！|"
                 r"伤退|不会回归|本场不会回归|赛季报销|"
                 r"不打$|将缺席(?!明天|明日)", t) \
            and not re.search(r"出战成疑|成疑|可能|曝|据悉|传闻", t):
        return "官宣"
    if event in ("里程碑", "重伤", "全明星结果", "扩军官方",
                 "官方榜单") and not re.search(
            r"名记|Shams|Stein|Woj|Amick", t):
        return "官宣"  # 已发生事实，不标传闻
    if re.search(r"名记|Shams|Stein|Woj|Amick|记者.{0,4}(确认|报道)", t):
        return "传闻"  # 名记确认≠官宣
    subjects = "|".join(map(re.escape, sorted(set(TEAM_CN.values()),
                                              key=len, reverse=True)))
    if re.search(rf"(?:{subjects}|NBA|联盟|官方|球队).{{0,10}}"
                 r"(?:宣布|官宣|正式|确认|公布|终止|签下|签约|裁掉|解雇)", t):  # 官方终止/签约不标传闻
        return "官宣"
    if re.search(r"官方宣布|正式签约|正式加盟|正式宣布|官宣", t):
        return "官宣"
    if re.search(r"\b(announce[sd]?|officially)\b", t, re.I) and \
            re.search(r"\b(team|lakers|warriors|rockets|celtics|knicks|"
                      r"nba|league)\b", t, re.I):
        return "官宣"
    return "传闻"


def fix_editorial_typos(text):
    """版面固定误拼拦截：品牌关系写「解约代言」，不写「代言解约」。"""
    return (text or "").replace("代言解约", "解约代言")


def fix_verb_stack(text):
    """拦截「空砍轰下/空砍砍下」等动词叠加病句（2026-12-28）。"""
    return re.sub(r"空砍(?:砍下|轰下|拿下|交出|贡献|揽下|打出|送上)",
                  "空砍", text or "")


def reconcile_sec3_label(item, label=""):
    """03 标签与条目内容语义对账。

    聚类/补位后 label_full 可能来自另一角度的旧条目；最终以标题、
    描述、摘要与来源重新判定。强传闻措辞压过官宣，官方已执行动作
    与已发生伤退/里程碑不得继续挂（传闻）。
    """
    if isinstance(item, dict):
        text = " ".join(str(item.get(k) or "") for k in
                        ("headline", "description", "summary_cn",
                         "template_text"))
        source = item.get("source") or ""
    else:
        text, source = str(item or ""), ""
    # 多源正文印证合成的重大事件头条：官宣/传闻已由正文官方字样判定
    # （2027-01-01 浓眉官宣被「换来」等词误判回传闻）
    if isinstance(item, dict) and item.get("_major") and item.get("label") in (
            "官宣", "传闻"):
        return item["label"]
    if re.search(r"否认|辟谣|曝|据悉|传闻|有意|考虑|可能|或将|有望|"
                 r"待官宣|尚未官宣|有待官方确认|等待官方确认|"
                 r"若.{0,12}(?:解约|交易)|预计.{0,12}(?:追求|解约|交易)",
                 text):
        return "传闻"
    if isinstance(item, dict) and item.get("event") in (
            "排名格局", "官方榜单", "扩军官方", "联盟重罚"):
        return "官宣"
    if source == "NBA官方" and re.search(
            r"官宣|官方|公布|出炉|当选|榜单|周最佳|月最佳", text):
        return "官宣"
    return classify_label(text) or ("传闻" if "传闻" in (label or "")
                                    else "官宣")


_RETIRED_COMMENTATORS = (
    "帕森斯", "奥尼尔", "巴克利", "皮尔斯", "加内特", "韦德",
    "安东尼", "罗斯", "隆多", "考辛斯", "伊戈达拉", "霍华德",
    "帕金斯", "阿里纳斯", "杰弗森", "雷迪克")
_STATEMENT_RE = re.compile(
    r"(?:谈|聊|表示|认为|评价|回应|称|直言|坦言|预测|看好|不认为|"
    r"觉得|观点|言论|采访|节目中|播客)")
_INCREMENT_RE = re.compile(
    r"官宣|官方|正式|交易|签约|续约|裁掉|解约|终止合同|买断|加盟|"
    r"伤退|扭伤|核磁|缺阵|缺席|报销|手术|停赛|禁赛|处罚|罚款|"
    r"里程碑|突破\d|追平|周最佳|月最佳|榜单|扩军|重罚|申请交易|"
    r"下放|召回|入选|当选|公布|出炉")


def _sec3_is_statement(item):
    """言论类：表态/评价/话题帖本身不是增量事件。"""
    if isinstance(item, dict):
        text = f"{item.get('headline', '')} {item.get('description', '')}"
        event, kind = item.get("event"), item.get("kind")
    else:
        text, event, kind = str(item or ""), None, None
    if event == "表态" or kind == "话题":
        return True
    if re.search(r"对比|谁更强|谁更厉害|历史地位|话题|热议|"
                 r"球迷.{0,8}(?:认为|觉得|热议)", text):
        return True
    # 「X谈/表示/认为」且没有同步发生的具体动作，才算纯言论；
    # 「主帅谈伤情：确定缺阵」有增量，不占言论配额。
    return bool(_STATEMENT_RE.search(text)
                and not re.search(
                    r"确定缺阵|伤退|核磁|正式|官宣|交易达成|签约|裁掉|"
                    r"终止合同|停赛|处罚|周最佳|月最佳", text))


def _sec3_cross_section_reason(item, finals=None, upcoming=None):
    """03 串版判定：赛后数据归01/02、预告归06、退役言论不进03。"""
    if isinstance(item, dict):
        text = f"{item.get('headline', '')} {item.get('description', '')}"
        event = item.get("event")
    else:
        text, event = str(item or ""), None
    if event == "排名格局":
        return ""
    # 退役球员/评论员纯言论：除非本人正式复出、签约、入选名人堂等
    # 真事件，否则不占联盟资讯位。
    if (any(name in text for name in _RETIRED_COMMENTATORS)
            or re.search(r"退役球员|前NBA球员|名宿|评论员", text)) \
            and _STATEMENT_RE.search(text) \
            and not re.search(r"复出|签约|加盟|名人堂|官宣|正式", text):
        return "退役言论串版"
    # 预告串版：未来对阵本身归06；缺阵/伤情/交易等增量可保留。
    if re.search(r"篮球强档|强档[:：]|赛前前瞻|焦点战预告|明日赛程|"
                 r"今日赛程预告|比赛预告|明日.{0,12}(?:对阵|迎战|客战|主战)|"
                 r"明天.{0,12}(?:对阵|迎战|客战|主战)|"
                 r"下一场.{0,12}(?:对阵|迎战|客战|主战)", text) \
            and not re.search(r"缺阵|缺席|伤退|核磁|交易|签约|裁掉|官宣",
                              text):
        return "预告串版"
    # 赛后数据/复盘串版：比分、合砍、首发篮板、全场数据等归01/02；
    # 里程碑达成、伤退、官方处罚是场外增量，不误杀。
    if re.search(r"赛后|战报|全场.{0,10}(?:得到|砍下|数据)|"
                 r"首发五人|全队.{0,8}(?:篮板|得分)|加起来抢|"
                 r"合砍\d+分|准三双|三双.{0,8}(?:帮助|率队)|"
                 r"(?:砍下|得到|贡献|拿下)\d+分.{0,12}(?:篮板|助攻)|"
                 r"\d+\s*[:：]\s*\d+.{0,10}(?:战胜|击败|险胜|大胜|不敌)",
                 text) and not re.search(
                    r"里程碑|突破\d{4,5}分|追平|伤退|核磁|处罚|停赛|"
                    r"官宣|正式", text):
        return "赛后数据串版"
    return ""


def _sec3_increment_ok(item):
    """增量门：03 每条须有新发生的动作/事实，纯话题与旧闻不进。"""
    if isinstance(item, dict):
        text = f"{item.get('headline', '')} {item.get('description', '')}"
        event = item.get("event")
    else:
        text, event = str(item or ""), None
    if event in ("排名格局", "伤情", "明日缺阵", "重伤", "里程碑",
                 "官方榜单", "扩军官方", "联盟重罚", "交易申请",
                 "解约", "续约大合同", "暂离买断", "停赛处罚"):
        return True
    if _sec3_is_statement(item):
        # 言论只有带来可核查的新信息（本人回应解约风波、确认去留等）
        # 才算增量；普通评价/对比直接挡在门外。
        return bool(re.search(
            r"本人回应|回应.{0,10}(?:解约|交易|去留|风波)|"
            r"确认.{0,10}(?:留队|离队|复出|缺阵)|风波|发酵|余波", text))
    return bool(_INCREMENT_RE.search(text))


_NEGATIVE_CN_RE = re.compile(
    r"裁掉|裁员|解约|终止合同|不和|冲突|违约|停赛|禁赛|处罚|"
    r"调查|驱逐|被弃用|边缘化|考虑提前回国|提前回国")


def _negative_cn_event(text):
    """04 负面动态核心组；无负面动态返回空串。"""
    t = text or ""
    if re.search(r"裁掉|裁员|解约|终止合同|违约", t):
        return "裁人解约"
    if re.search(r"不和|冲突|考虑提前回国|提前回国", t):
        return "冲突离队"
    if re.search(r"停赛|禁赛|处罚|调查|驱逐", t):
        return "处罚调查"
    if re.search(r"被弃用|边缘化", t):
        return "弃用边缘化"
    return ""


def _is_official_cn_item(item):
    text = " ".join(str(item.get(k) or "") for k in
                    ("headline", "description", "summary_cn")) \
        if isinstance(item, dict) else str(item or "")
    return bool(re.search(
        r"官宣|官方宣布|球队宣布|俱乐部宣布|正式裁掉|正式解约|"
        r"正式终止|官方.{0,10}(?:裁掉|解约|终止|处罚)", text))


def _score_news_item(item, context_teams=(), anchor=None):
    """跨源统一评分（审计3）：逐维封顶 + 时效衰减 + 中国关注权重
    + 当日/明日比赛关联。返回总分并写回 item。"""
    anchor = anchor or datetime.now(timezone.utc)
    text = f"{item.get('headline', '')} {item.get('description', '')}"
    event, base = classify_event(text)
    item["event"] = event or item.get("event") or "动态"
    score = min(base, 95)  # 事件维封顶，单类计分不叠加
    entities = _entities_in(text)
    item["entities"] = entities
    score += max([_person_tier(e) for e in entities] or [0])  # 人物维≤20
    china = 0
    if _CHINA_KW.search(text):
        china += 8
    if any(e in HOT_TEAMS_CN for e in entities):
        china += 6
    score += min(china, 12)  # 中国关注维封顶12
    if context_teams and any(e in context_teams for e in entities):
        score += 10  # 当日/明日比赛关联
    if re.search(r"Stein|Amick|Shams|Woj|名记|队记", text):
        score += 6
    # loomy 03排序三类：事件进展（风波发酵/本人回应）、纪录、
    # 伤退与明日焦点关联（圣诞大战/明日缺阵）
    if re.search(r"风波|发酵|余波|本人回应|赛后回应|心仍与|希望继续合作", text):
        score += 12
    if re.search(r"缺席|无缘|缺阵", text) and "圣诞大战" in text:
        score += 15  # 明日焦点伤情置顶（东契奇缺席圣诞大战）
    if re.search(r"伤退|不会回归", text) and re.search(
            r"圣诞大战|明日|明天|下一场|赶上", text):
        score += 12
    if re.search(r"纪录|追平|历史最|史上", text):
        score += 8
    # 负向：日常表态/标题党/假设帖
    if event == "表态":
        score -= 18
    if re.search(r"心碎|痛苦倒地|狂笑|嘲讽|震撼|为何|若无|会是多少|假如|"
                 r"旧将|回忆|此前|曾考虑", text):
        score -= 20
    # 标题党降权（2026-12-26 来源优化：直播吧感叹/问号标题占39%）：
    # 感叹问号越多扣越多，悬念式措辞再扣；大事靠事件分仍能入选，
    # 但同事件时干净标题优先作代表条
    _marks = len(re.findall(r"[！!？?]", item.get("headline", "")))
    if _marks:
        score -= min(24, 7 * _marks)
    if re.search(r"怎么回事|居然|竟然|没想到|万万没想到|太离谱|炸了|"
                 r"破防|蚌埠|泪目|封神|杀疯|天塌|官宣了|来了来了",
                 item.get("headline", "")):
        score -= 12
    when = item.get("when")
    if when is not None:
        age_h = max(0.0, (anchor - when).total_seconds() / 3600)
        score -= min(45, int(age_h // 24) * 15)  # 每24h -15，封顶-45
    # 官方源权重持久化（2026-12-26：跨源统一重评分会冲掉入桶时
    # 加的官方分，NBA中国官方+30/语鲸NBAToday+25 实际从未生效）
    score += item.get("source_bonus", 0)
    # 源优先级（2026-12-28）：新浪+18、腾讯官方+2、腾讯企鹅号
    # 自媒体-4（诚实署名且降权）、ESPN新闻-28
    _src = item.get("source") or ""
    if _src == "新浪体育":
        score += 18
    elif _src == "腾讯体育":
        score += 2
    elif _src == "腾讯企鹅号":
        score -= 4
    elif _src == "ESPN":
        score -= 28
    if when is not None:
        _age = (anchor - when).total_seconds() / 3600
        if _age > 24 and re.search(
                r"将缺席|计划|有望|明日|明天|圣诞大战", text):
            score -= 60  # 时态过期条（德罗赞将缺席/特伦特计划重返）
        if _age > 48:
            score -= 40
    # 话题/对比帖降权封顶（2026-12-28 弗拉格话题帖134分排第一，
    # 挤掉库里核磁/浓眉里程碑/里德交易申请）：无具体大事事件的
    # 对比/热议帖分数封顶48，只能补位不能占大事位
    if re.search(r"对比|谁更强|谁更厉害|历史地位|话题|热议|"
                 r"球迷.{0,8}(认为|觉得|热议)|新秀赛季.{0,6}对比",
                 text) and item.get("event") not in (
            "伤情", "重伤", "里程碑", "交易申请", "解约", "扩军官方",
            "联盟重罚", "续约大合同"):
        score = min(score, 48)
    item["score"] = score
    return score


_CORE_EVENT_GROUPS = {
    "伤情": "伤情", "明日缺阵": "伤情", "重伤": "伤情",
    "解约": "去留", "签约": "去留", "暂离买断": "去留",
    "合同": "去留", "交易申请": "交易", "交易升温": "交易",
    "里程碑": "里程碑", "里程碑预警": "里程碑",
    "品牌合作": "品牌", "代言中国": "品牌", "代言": "品牌",
}


def _core_event_group(event, text=""):
    """事件归一化组（不看分类标签细节）：伤退/核磁/缺阵同组，
    解约/签约/终止合同同组，里程碑/预警同组。"""
    t = text or ""
    if re.search(r"伤退|扭伤|核磁|MRI|缺阵|缺席|伤缺|报销|手术", t):
        return "伤情"
    if re.search(r"解约|终止合同|被裁|裁掉|签约|加盟|买断|重返|签回", t):
        return "去留"
    if re.search(r"申请交易|请求交易|交易升温|报价", t):
        return "交易"
    if re.search(r"里程碑|突破\d{4,5}分|20000分|2万分|纪录", t):
        return "里程碑"
    return _CORE_EVENT_GROUPS.get(event or "", event or "动态")


def _item_persons(item):
    """条目涉及的球员（归一到常用译名，含短名别名），不含球队。"""
    if isinstance(item, str):
        text = item
        entities = _entities_in(text)
    else:
        text = f"{item.get('headline', '')} {item.get('description', '')} " \
               f"{item.get('summary_cn', '')} {item.get('template_text', '')}"
        entities = item.get("entities") or _entities_in(text)
    players = set(PLAYER_CN.values())
    persons = [e for e in entities if e in players]
    # 短名直扫（特伦特/克林根等标题只写姓时 entities 可能漏）
    for cn, aliases in PLAYER_ALIASES.items():
        if cn in players and cn not in persons and any(
                a in text for a in aliases):
            persons.append(cn)
    return persons


def dedupe_sec3_entries(entries):
    """03 硬去重：同人最多1条（人名归一化，不看分类标签）。
    2026-12-28 克林根伤退/特伦特解约各占两格，分类不同聚类没合并。
    返回 (保留列表, 剔除数)。"""
    kept, seen_persons, removed = [], set(), 0
    for entry in entries or []:
        persons = set(_item_persons(entry))
        if persons & seen_persons:
            removed += 1
            continue
        kept.append(entry)
        seen_persons |= persons
    return kept, removed


def dedupe_sec3_texts(items, fallback_items=(), target=6):
    """LLM 组装后文本硬去重 + 模板补位：同人只留第一条，
    剔除后从 fallback 里挑不重复的人补到 target。"""
    kept, seen_persons = [], set()
    for item in items or []:
        persons = set(_item_persons(item))
        if persons & seen_persons:
            continue
        kept.append(item)
        seen_persons |= persons
    for item in fallback_items or []:
        if len(kept) >= target:
            break
        if item in kept:
            continue
        persons = set(_item_persons(item))
        if persons & seen_persons:
            continue
        kept.append(item)
        seen_persons |= persons
    return kept[:target]


def _cluster_key(item):
    """事件聚类键（审计3）：核心实体 + 事件类型 + 关键数字。"""
    text = f"{item.get('headline', '')} {item.get('description', '')}"
    entities = item.get("entities") or _entities_in(text)
    entity = entities[0] if entities else ""
    event = item.get("event") or classify_event(text)[0] or "动态"
    nums = tuple(sorted(set(re.findall(r"\d{3,5}", text))))
    return (entity, event, nums)


def cluster_news_items(items):
    """跨源同事件聚类合并（审计3）：保留最高分条为代表，来源并列、
    描述互补拼接、多源印证加分（每多一源+6，封顶12）。"""
    clusters = {}
    order = []
    for item in items or []:
        key = _cluster_key(item)
        # 无实体/无事件的条目不聚类，避免误并
        if not key[0]:
            key = ("__solo__", id(item), ())
        if key not in clusters:
            clusters[key] = dict(item)
            clusters[key]["sources"] = [item.get("source", "")]
            order.append(key)
            continue
        cur = clusters[key]
        src = item.get("source", "")
        if src and src not in cur["sources"]:
            cur["sources"].append(src)
        if item.get("score", 0) > cur.get("score", 0):
            keep_sources = cur["sources"]
            desc = cur.get("description", "")
            cur.update(item)
            cur["sources"] = keep_sources
            if desc and desc not in (cur.get("description") or ""):
                cur["description"] = ((cur.get("description") or "")
                                      + " " + desc).strip()
        elif item.get("description") and \
                item["description"] not in (cur.get("description") or ""):
            cur["description"] = ((cur.get("description") or "") + " "
                                  + item["description"]).strip()
    # 同事件+实体重叠再合并（耐克解约杜兰特：詹姆斯/杜兰特/库兹马
    # 三个角度标题核心实体不同，但都含杜兰特，应聚为一条）
    merged_order = []
    for key in order:
        item = clusters[key]
        target = None
        for mk in merged_order:
            cur = clusters[mk]
            _ig = _core_event_group(
                item.get("event"),
                f"{item.get('headline', '')} {item.get('description', '')}")
            _cg = _core_event_group(
                cur.get("event"),
                f"{cur.get('headline', '')} {cur.get('description', '')}")
            if (_ig == _cg and _ig in ("伤情", "去留", "交易", "里程碑",
                                       "品牌")
                    and set(_item_persons(cur))
                    & set(_item_persons(item))):
                target = cur
                break
        if target is None:
            merged_order.append(key)
            continue
        for src in item.get("sources", []):
            if src and src not in target["sources"]:
                target["sources"].append(src)
        if item.get("score", 0) > target.get("score", 0):
            keep = target["sources"]
            target.update(item)
            target["sources"] = keep
    order = merged_order
    out = []
    for key in order:
        item = clusters[key]
        n_src = len([x for x in item.get("sources", []) if x])
        if n_src > 1:
            item["score"] = item.get("score", 0) + min(12, 6 * (n_src - 1))
            item["source"] = "、".join(item["sources"])
        out.append(item)
    out.sort(key=lambda x: -x.get("score", 0))
    return out


def fetch_article_body(link, timeout=8):
    """抓正文首段 300-500 字（审计4）：中文三源正文页实测 200。
    失败返回空串，调用方保留标题。"""
    if not link:
        return ""
    try:
        resp = requests.get(link, headers=_CN_NEWS_UA, timeout=timeout)
        resp.raise_for_status()
        resp.encoding = resp.apparent_encoding or "utf-8"
        paras = re.findall(r"<p[^>]*>(.*?)</p>", resp.text, re.S)
        texts = [_cn_clean(x) for x in paras]
        texts = [t for t in texts if len(t) >= 30
                 and not re.search(r"版权|免责声明|责任编辑|广告", t)]
        body = " ".join(texts)
        return body[:500] if len(body) >= 60 else ""
    except Exception as e:  # noqa: BLE001
        log(f"正文抓取失败（保留标题）{link}: {e}")
        return ""


def enrich_top_items(items, topn=20):
    """评分后 Top 候选抓正文填 description（审计4；2026-12-26
    来源优化：15->20 条、5 线程并行、单条超时 6s，覆盖率提升
    且总耗时不涨）。"""
    todo = [i for i in (items or [])[:topn]
            if not i.get("description") and i.get("link")]
    got = 0
    if todo:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=5) as ex:
            bodies = list(ex.map(
                lambda i: fetch_article_body(i["link"], timeout=6), todo))
        for item, body in zip(todo, bodies):
            if body:
                item["description"] = body
                item["facts"] = extract_facts(item.get("headline", ""), body)
                got += 1
    note_source("正文补抓", f"Top{topn}候选中{got}条已填正文首段")
    if got:
        log(f"正文补抓：{got} 条候选已填正文首段")
    return items

# 新浪标题进 03 联盟资讯的精选规则：只留重要球队/球星场外动态，
# 过滤赛后战报、国内联赛（CBA/WCBA 等非 NBA）、八卦周边。
_SINA_STAR_KW = re.compile(
    r"交易|签约|续约|合同|加盟|转会|买断|裁掉|解雇|下课|聘任|主帅|"
    r"教练|管理层|总经理|老板|收购|市值|扩军|球馆|球衣|退役|名人堂|"
    r"代言|中国行|全明星|处罚|罚款|禁赛|调查|官宣|官方|宣布|"
    r"首轮|选秀|状元|MVP|奖项|入选|伤停|手术|报销|复出|"
    r"里程碑|历史第|超越|道歉|回应|直言|坦言|表态|伤病报告|"
    r"出战成疑|确定出战|缺阵|回归|伤缺|扭伤|骨挫伤|评估|空缺|"
    r"内部|气氛紧张|不愿解雇|交易市场|报价|收购方案|扩军|"
    r"解约|终止合作|结束合作|停赛|国家队|全明星投票结果|票王")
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
    # 地方媒体/CBA 球队伤情通报（2026-12-30「鲁媒：山东发布伤情通报
    # 高诗岩…对阵四川」进了 03）
    r"鲁媒|辽媒|粤媒|京媒|沪媒|浙媒|疆媒|"
    r"(?:山东|四川|辽宁|广东|浙江|新疆|北京|上海|广厦|广州|深圳|青岛|"
    r"天津|江苏|福建|吉林|山西|同曦|北控|宁波|南京)(?:队|发布|官方|主场|客场)|"
    # 标题党/调侃帖（「俄克拉荷马的悲惨世界！教练比球员还多」）
    r"悲惨世界|太惨了|教练比球员还多|薪资专家|知名梗|调侃")
_SINA_RECAP = re.compile(
    r"砍下|狂砍|得到\d+分|拿下\d+分|贡献\d+分|\d+分\d+板|"
    r"战胜|击败|险胜|大胜|逆转|绝杀|不敌|负于|连败|连胜|连克|"
    r"轻取|力克|半场战报|战报-|三双|两双|准绝杀|压哨|救球|踩出界|被裁判无视")


def _cn_star_score(title):
    """03 中文条重要性分：与门槛共用事件分类（审计2/3），逐维封顶。
    旧叠加制让签约中国品牌(108)压过赛季报销(92)、里程碑双计。"""
    item = {"headline": title, "description": "", "when": None}
    return _score_news_item(item)


def _cn_subhead(title, who):
    """03 小标题：人物+事件，不截断成「克莱距300」式半截话。"""
    # 待官宣/传闻的交易不得挂「里程碑」（2026-12-30 交易传闻误上版）
    if re.search(r"待官宣|尚未官宣|有待官方确认|等待官方确认|传闻|曝|据悉",
                 title) and re.search(r"交易|送往|换来|换回|送至", title):
        return f"{who or '联盟'}交易动态"
    # 交易事实（送往/换来/换回）优先于解约（2026-12-31 浓眉4换1 被标
    # 「联盟解约」）
    if re.search(r"送往|送至|换来|换回|交易得到|交易至", title):
        return f"{who or '联盟'}交易动态"
    for pat, fmt in (
            (r"全明星.{0,4}首轮.{0,6}投票|首轮.{0,4}球迷投票", "全明星首轮票选"),
            (r"全明星.{0,6}投票", "全明星票选"),
            (r"里程碑", "{who}里程碑"),
            (r"伤缺|扭伤|骨挫伤|缺阵|评估", "{who}伤情"),
            (r"合同空缺|正式合同", "合同空缺"),
            (r"内部|气氛紧张|不愿解雇|解雇|下课", "{who}内部动态"),
            (r"收购", "收购动态"),
            (r"交易市场|报价", "{who}交易动态"),
            (r"耐克|阿迪|代言|终止合作|品牌", "{who}解约代言"),
            (r"解约|终止合同|裁掉", "{who}解约"),
            (r"赛季报销|十字韧带", "{who}赛季报销"),
            (r"第\d+记三分|3000", "{who}里程碑"),
            (r"缺席.{0,8}圣诞大战|无缘圣诞大战", "{who}无缘圣诞大战"),
            (r"提前续约|亿美元.{0,6}续约|续约.{0,10}亿美元", "{who}续约"),
            (r"重罚|没收.{0,8}首轮|规避工资帽", "{who}遭联盟重罚"),
            (r"暂时离队|暂离|商讨分道", "{who}暂离"),
            (r"MVP榜", "MVP榜更新"),
            (r"实力榜", "球队实力榜"),
            (r"新秀榜", "新秀榜更新"),
            (r"周最佳|月最佳", "周最佳公布"),
            (r"名人堂", "名人堂动态"),
            (r"扩军", "扩军官宣"),
            (r"解除.{0,12}职务", "{who}管理层变动"),
            (r"安踏|李宁|361|匹克", "{who}签约中国品牌"),
            (r"签约|续约|加盟", "{who}签约动态")):
        if re.search(pat, title):
            return fmt.format(who=who or "联盟")
    if who:
        return f"{who}动态"
    seg = re.split(r"[：:！!]", title)
    head = (seg[1] if len(seg) > 1 and len(seg[0]) <= 8 else seg[0]).strip()
    return head[:12] or "联盟动态"


def _cn_star_items(source, titles, cutoff, anchor=None):
    """中文标题里精选的球队/球星动态（03 联盟资讯中文源）。

    与 ESPN 源同一精选标准：命中重要关键词、非战报/非国内联赛/非八卦
    才入选，宁缺毋滥；官宣/传闻按标题措辞标注。中文源优先入桶，
    ESPN 只补位（2026-12-21 用户反馈英文太多后强化）。
    """
    anchor = anchor or datetime.now(timezone.utc)
    star, team = [], []
    for _t in titles:
        title, when, link = _t[:3]
        # 腾讯频道逐条署名：官方腾讯体育 / 自媒体腾讯企鹅号
        item_source = _t[3] if len(_t) > 3 else source
        if when < cutoff or when > anchor + timedelta(hours=12):
            continue
        # 投票只杀互动帖，全明星投票结果/票王保留（审计2）
        _vote_poll = re.search(r"你认为|你觉得|会签哪个|哪个品牌|"
                               r"选哪个|哪家品牌|互动话题|为谁投票|投给谁", title) or (
            "投票" in title and not re.search(
                r"投票结果|票王|首发名单|名单公布", title))
        # 采访/赛后过滤豁免伤情更新类（审计2）
        _interview = re.search(r"采访|完整版|赛后|登机照|晒照", title) and \
            not re.search(r"伤|缺阵|复出|评估|手术|报销", title)
        event, _base = classify_event(title)
        if (_SINA_NON_NBA.search(title) or _SINA_RECAP.search(title)
                or RECAP_CN_PATTERNS.search(title)
                or _CN_NEWS_BAD.search(title)
                or _vote_poll or _interview
                or english_heavy(title)
                or is_generic_roundup_headline(title)
                or event is None):  # 门槛与评分共用事件分类（审计2）
            continue
        if any(cn in title for cn, _league in CHINESE_TRACKED_CN):
            continue  # 中国球员资讯归 04 板块，不在 03 重复
        label = classify_label(title)  # 主语判定（审计14）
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
                "headline": title, "description": "", "link": link,
                "event": event,
                "keyword_hit": True, "subhead": _cn_subhead(title, who),
                "source": item_source, "score": 0,
                "summary_cn": f"据{item_source}报道：{title}。"}
        _score_news_item(item, anchor=anchor)
        (team if kind == "球队" else star).append(item)
    # 每源返回扩到 30（审计3）：cap 在跨源聚类之后，不在每源截断
    star.sort(key=lambda x: (-x["score"], -x["when"].timestamp()))
    team.sort(key=lambda x: (-x["score"], -x["when"].timestamp()))
    return star[:30], team[:30]


def _title_key(title):
    """标题归一键（新浪降级去重：与直播吧/虎扑同题只留主源）。"""
    return re.sub(r"[\s，。！？!?：:；;、·\-—（）()【】\[\]]", "",
                  title or "")


def _sina_star_items(cutoff, anchor=None, known_keys=None):
    """新浪体育中文动态（03）；失败静默返回空桶并记录源状态。"""
    try:
        titles = _fetch_sina_titles()
    except Exception as e:  # noqa: BLE001
        note_source("新浪体育(联盟资讯)", f"抓取失败: {e}")
        log(f"新浪体育标题抓取失败，本期跳过该源: {e}")
        return [], []
    # 新浪优先（2026-12-28）：全量入池，known_keys 只统计独有数
    uniq = ([t for t in titles if _title_key(t[0]) not in known_keys]
            if known_keys is not None else titles)
    star, team = _cn_star_items("新浪体育", titles, cutoff, anchor)
    note_source("新浪体育(联盟资讯)",
                f"标题{len(titles)}条，独有{len(uniq)}条，"
                f"候选球星{len(star)}/球队{len(team)}条（优先源）")
    log(f"新浪体育联盟资讯候选：球星 {len(star)} 条、球队 {len(team)} 条"
        f"{[i['headline'][:24] for i in (star + team)[:3]]}")
    return star, team


def _zhibo8_hupu_star_items(cutoff, anchor=None):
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
        s_items, t_items = _cn_star_items(source, titles, cutoff, anchor)
        _fresh = ""
        if titles:
            _newest = max(t[1] for t in titles)
            _age = (anchor - _newest).total_seconds() / 3600
            _fresh = f"，最新标题约{_age:.0f}小时前"
            if source == "虎扑" and _age > 12:
                _fresh += "（时效偏旧，靠直播吧补新）"
        note_source(f"{source}(联盟资讯)",
                    f"标题{len(titles)}条{_fresh}，候选球星{len(s_items)}/球队{len(t_items)}条")
        log(f"{source}联盟资讯候选：球星 {len(s_items)} 条、球队 {len(t_items)} 条")
        star += s_items
        team += t_items
    return star, team


def fetch_star_news(hours=48, limit=10, finals=None, upcoming=None,
                    report_date=None):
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
    anchor = _anchor_dt(report_date)
    cutoff = anchor - timedelta(hours=hours)
    # 当日/明日比赛关联加分的球队上下文（审计3）
    context_teams = {g[s]["cn"] for g in (finals or []) + (upcoming or [])
                     for s in ("away", "home")}
    star, team, topic = [], [], []
    # 中文源（新浪/直播吧/虎扑）先行入桶，ESPN 只补位；ESPN 接口
    # 失败时中文源仍可独立支撑 03 板块。2026-12-20 新浪条目未入选：
    # 旧排序按时间倒序，ESPN 精确时间戳压过新浪的当日零点时间，
    # 中文条沉底；现改为中文源优先排序（见下方 sort）。
    # 新浪优先（2026-12-28，推翻12-26降级）：全量入池+提权，
    # 同事件聚类优先新浪版，直播吧/虎扑补位
    sina_star, sina_team = _sina_star_items(cutoff, anchor, None)
    cn_star, cn_team = _zhibo8_hupu_star_items(cutoff, anchor)
    star += sina_star + cn_star
    team += sina_team + cn_team
    # 腾讯体育（2026-12-23 新增源）
    try:
        _tx_titles = _fetch_tencent_titles()
        tx_star, tx_team = _cn_star_items("腾讯体育", _tx_titles,
                                          cutoff, anchor)
        note_source("腾讯体育(联盟资讯)",
                    f"标题{len(_tx_titles)}条，候选球星{len(tx_star)}/"
                    f"球队{len(tx_team)}条")
        star += tx_star
        team += tx_team
    except Exception as e:  # noqa: BLE001
        note_source("腾讯体育(联盟资讯)", f"抓取失败: {e}")
        log(f"腾讯体育联盟资讯抓取失败，本期跳过: {e}")
    if RSSHUB_ENABLED:
        team += fetch_nba_china_official(cutoff)
    else:
        note_source("NBA中国官方", "RSSHub渠道已停用，未抓取")
    # 语鲸 NBAToday 官方公众号（2026-12-26 接入：官方榜单/官宣
    # 独有内容补池，版面来源显示 NBA官方）
    team += fetch_lingowhale_nbatoday(cutoff, anchor)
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
        if ("fantasy" in categories
                or (NON_NEWS_PATTERNS.search(headline)
                    and not is_milestone_headline(headline))
                or is_generic_roundup_headline(headline)):
            continue
        if TRADE_KEYWORDS.search(headline):
            continue  # 交易类已在 fetch_trades 处理，避免重复
        try:
            when = datetime.strptime(article.get("published", ""),
                                     "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if when < cutoff or when > anchor + timedelta(hours=12):
            continue
        text = f"{headline} {description}"
        label = classify_label(text)
        if TOPIC_KEYWORDS.search(headline):
            kind, bucket = "话题", topic
        elif TEAM_KEYWORDS.search(text) and not STAR_KEYWORDS.search(text):
            kind, bucket = "球队", team
        elif STAR_KEYWORDS.search(text):
            kind, bucket = "球星", star
        else:
            continue  # 非重要动态不入选，宁缺毋滥
        item = {
            "when": when, "label": label, "kind": kind,
            "headline": headline, "description": description,
            "keyword_hit": True,
            "link": ((article.get("links") or {}).get("web") or {}).get("href", ""),
            "subhead": news_subhead(headline, description, kind),
            "source": "ESPN", "score": 0,
            "summary_cn": star_summary_cn(headline, description, label, kind),
        }
        _score_news_item(item, context_teams, anchor)
        bucket.append(item)
    # 跨源统一重评分（带比赛上下文）-> 事件聚类合并 -> 再 cap（审计3）；
    # 旧逻辑每源先截断、同事件重复占位（克莱里程碑 3 条）。
    for bucket_items in (star, team, topic):
        for it in bucket_items:
            _score_news_item(it, context_teams, anchor)
    star = cluster_news_items(star)
    team = cluster_news_items(team)
    topic = cluster_news_items(topic)
    # 评分后 Top 候选抓正文首段（审计4）
    enrich_top_items(sorted(star + team, key=lambda x: -x.get("score", 0)),
                     topn=20)
    note_source("ESPN(联盟资讯)",
                f"候选球星{sum(1 for i in star if i['source']=='ESPN')}/"
                f"球队{sum(1 for i in team if i['source']=='ESPN')}/"
                f"话题{len(topic)}条")
    try:
        trade_story = trade_storyline_items(report_date)
    except Exception as e:  # noqa: BLE001
        log(f"交易故事线失败：{e}")
        trade_story = []
    return {"star": star[:max(limit, 15)], "team": team[:15],
            "topic": topic[:6], "trade_story": trade_story}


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
                    "我吃一坨", "吃一坨", "吃屎", "一坨", "草泥马",
                    "他妈的", "去死", "傻X", "傻x", "脑残", "废物点心",
                    "吸du", "吸毒", "毒品", "大麻", "嗑药", "溜冰",
                    "叶子", "冰毒", "海洛因", "可卡因",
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


# 相关性昵称别名（审计8）：引语里多用昵称，不认别名会漏相关引语
PLAYER_ALIASES = {
    "戴维斯": ("浓眉",), "杨瀚森": ("小杨", "瀚森"),
    "杜兰特": ("KD", "死神"), "字母哥": ("扬尼斯",),
    "詹姆斯": ("老詹", "勒布朗"), "库里": ("萌神",),
    "东契奇": ("卢卡",), "约基奇": ("约老师",),
    "恩比德": ("大帝",), "哈登": ("登哥", "大胡子"),
    "莱昂纳德": ("小卡", "卡哇伊"), "文班亚马": ("文班",),
    "亚历山大": ("SGA",), "爱德华兹": ("华子",),
    "汤普森": ("克莱",), "格林": ("追梦",),
    "威斯布鲁克": ("威少",), "利拉德": ("表哥",),
    "欧文": ("德鲁大叔",), "布克": ("书包杜",),
    "小加里·特伦特": ("特伦特",), "戴尔·埃利斯": ("埃利斯",),
}


def _name_variants(cn):
    return (cn,) + PLAYER_ALIASES.get(cn, ())


def _relevance_keywords(finals, scorers, upcoming=None):
    kws = {"杨瀚森", "小杨", "NBA"}
    for g in finals or []:
        for side in ("away", "home"):
            if (g.get(side) or {}).get("cn"):
                kws.add(g[side]["cn"])
    for s in scorers or []:
        if s.get("name"):
            kws.update(_name_variants(s["name"]))
    # 休战日热评选明日焦点/阵容话题（loomy 圣诞大战在即吐槽阵容）
    for g in upcoming or []:
        for side in ("away", "home"):
            if (g.get(side) or {}).get("cn"):
                kws.add(g[side]["cn"])
    if upcoming and not finals:
        kws.update({"圣诞大战", "阵容", "薪资空间", "首轮", "补强",
                    "管理层", "当打之年"})
    return kws


# 虎扑热评列表（2026-12-30 诊断）：旧版只抓 bbs.hupu.com/vote（湿乎乎的
# 话题，全是讨论帖、没有[赛后]帖），12-29 又加了「只收[赛后]/对阵帖」
# 过滤，两者叠加导致 12-30 一条帖子都进不了候选、05 撤版。不是被拦：
# 列表页本地/海外均 200。修复：主列表改 bbs.hupu.com/all-nba（NBA
# 热帖榜，含赛后流言板/战报帖与亮数），vote 作补充；相关性按当日比赛
# 球队/球星命中，不再要求标题带 vs/赛后 字样。
_HUPU_LIST_URLS = ("https://bbs.hupu.com/all-nba", "https://bbs.hupu.com/vote")


def _parse_hupu_list(html_text):
    """解析两种列表结构，返回 [(tid, 标题, 回复数)]。"""
    out, seen = [], set()
    for item in re.findall(r'<li class="bbs-sl-web-post-body">(.*?)</li>',
                           html_text, re.S):
        href = re.search(r'href="/(\d+)\.html"', item)
        title_m = re.search(r'class="p-title"[^>]*>(.*?)</a>', item, re.S)
        datum_m = re.search(r'post-datum">\s*(\d+)\s*/', item)
        if href and title_m and href.group(1) not in seen:
            seen.add(href.group(1))
            out.append((href.group(1), _quote_clean(title_m.group(1)),
                        int(datum_m.group(1)) if datum_m else 0))
    for m in re.finditer(
            r'<a href="/(\d{6,})\.html"[^>]*><span class="t-title">(.*?)</span>'
            r'</a>(?:<span class="t-lights">\d+亮</span>)?'
            r'(?:<span class="t-replies">(\d+)回复</span>)?', html_text, re.S):
        if m.group(1) in seen:
            continue
        seen.add(m.group(1))
        out.append((m.group(1), _quote_clean(m.group(2)),
                    int(m.group(3) or 0)))
    return out


def _hupu_thread_list():
    raw = []
    for url in _HUPU_LIST_URLS:
        try:
            resp = requests.get(url, headers=_HUPU_UA, timeout=20)
            resp.raise_for_status()
            got = _parse_hupu_list(resp.text)
            log(f"虎扑列表 {url} 解析 {len(got)} 帖")
            ids = {r[0] for r in raw}
            raw += [g for g in got if g[0] not in ids]
        except Exception as e:  # noqa: BLE001
            log(f"虎扑列表 {url} 抓取失败: {e}")
    return raw


def _rank_hupu_threads(raw, finals, scorers, kws):
    """按当日比赛相关性排序帖子。返回 [(score, tid, title, replies)]。"""
    _ft = {g[s_]["cn"] for g in finals or [] for s_ in ("away", "home")
           if (g.get(s_) or {}).get("cn")}
    _close = set()
    for _g in finals or []:
        if abs(int(_g["away"].get("score") or 0)
               - int(_g["home"].get("score") or 0)) <= 5:
            _close.update({_g["away"]["cn"], _g["home"]["cn"]})
    threads = []
    for tid, title, replies in raw:
        title = re.sub(r"^\[流言板\]", "", title)
        if re.search(r"选秀|生涯回顾|历史最佳|历史地位|退役后|\d{4}年|"
                     r"谁更强|孰强孰弱|唇语|广告|赌博", title):
            continue
        hits = sum(1 for k in kws if k != "NBA" and k in title)
        if not hits:
            continue
        score = hits * 100 + min(replies, 500) / 10
        for _sc in (scorers or [])[:5]:
            if _sc.get("name") and any(
                    v in title for v in _name_variants(_sc["name"])):
                score += 60
        score += 50 * sum(1 for t_ in _close if t_ in title)
        if re.search(r"赛后|全场|得到\d+分|砍下|\d+投\d+中|战报|险胜|"
                     r"逆转|绝杀|大胜|不敌", title):
            score += 80
        if not finals and re.search(r"圣诞大战|阵容|薪资空间|补强|首轮",
                                    title):
            score += 40
        if finals and not any(t_ in title for t_ in _ft) and score < 200:
            # 只点到球星名、未点到当日对阵球队的帖，降权但不丢
            score -= 40
        threads.append((score, tid, title, replies))
    return threads


def fetch_hupu_quotes(finals, scorers, hours=48, max_threads=4, upcoming=None):
    """虎扑湿乎乎的话题：与当日比赛相关的热帖里抓高亮回复作引语。"""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    kws = _relevance_keywords(finals, scorers, upcoming)
    raw = _hupu_thread_list()
    if not raw:
        note_source("虎扑热评", "两个列表页均抓取失败（海外网络/虎扑拦截），05无引语")
        return []
    threads = _rank_hupu_threads(raw, finals, scorers, kws)
    note_source("虎扑热评", f"列表{len(raw)}帖，与当日比赛相关{len(threads)}帖")
    threads.sort(reverse=True)
    quotes = []
    for _score, tid, title, *_rest in threads[:max_threads]:
        _replies = _rest[0] if _rest else 0
        _thread_n = 0  # 每帖最多 2 条（审计8），防单帖占满候选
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
                           "lights": int(lights), "thread": title,
                           "replies": _replies})
            _thread_n += 1
            if _thread_n >= 2:
                break
    quotes.sort(key=lambda q: -q["lights"])
    note_source("虎扑热评", f"列表{len(raw)}帖，相关{len(threads)}帖，"
                f"抓{min(len(threads), max_threads)}帖得高亮引语{len(quotes)}条")
    log(f"虎扑引语候选：{len(quotes)} 条"
        f"{[(q['author'], q['lights']) for q in quotes[:3]] if quotes else ''}")
    return quotes[:10]  # 候选返回 10 条再过滤递补（审计8）


def fetch_weibo_quotes(finals, scorers, hours=48, upcoming=None):
    """微博 NBA 大V评论：经 RSSHub 公共实例 /weibo/user/:uid 抓取。

    微博直抓被访客系统拦截（实测），不绕登录；公共实例多路轮换，
    全部失败静默返回 []。RSSHUB_BASES 可覆盖为自建实例（最稳）。
    """
    import xml.etree.ElementTree as ET
    from email.utils import parsedate_to_datetime

    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    kws = _relevance_keywords(finals, scorers, upcoming)
    quotes = []
    for name, uid in WEIBO_DAV:
        root = None
        try:
            root = ET.fromstring(_rsshub_weibo(uid))
        except Exception as e:  # noqa: BLE001
            log(f"RSSHub 抓取 {name} 失败: {e}")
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
            # 清洗后二次查转发标记，防转发内容误署名（审计8）
            if re.search(r"转发|//@|@[\u4e00-\u9fffA-Za-z0-9_]{2,}", text):
                continue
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
    return quotes[:10]


def fetch_real_quotes(topic_rss, star_news, finals=None, scorers=None,
                      hours=48, upcoming=None):
    """近 hours 小时真实引语候选：虎扑高亮回复 + 微博大V + RSS + ESPN。

    中文真实评论优先（虎扑/微博），抓不到维持编辑一句话，绝不编造。
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    hupu_q, weibo_q = [], []
    try:
        hupu_q = fetch_hupu_quotes(
            finals, scorers, hours=hours, upcoming=upcoming,
            max_threads=4 if RSSHUB_ENABLED else 8)  # RSSHub停用虎扑扩抓
    except Exception as e:  # noqa: BLE001
        log(f"虎扑引语抓取异常，跳过: {e}")
    if RSSHUB_ENABLED:
        try:
            weibo_q = fetch_weibo_quotes(finals, scorers, hours=hours, upcoming=upcoming)
        except Exception as e:  # noqa: BLE001
            log(f"微博引语抓取异常，跳过: {e}")
    else:
        note_source("微博大V引语", "RSSHub渠道已停用，热评只靠虎扑高亮回复")
    if not weibo_q and len(hupu_q) < 3:
        # 微博三路降级时虎扑补位（多抓热帖），引语不留空
        try:
            extra = fetch_hupu_quotes(finals, scorers, hours=hours,
                                      max_threads=8, upcoming=upcoming)
            seen_q = {(q["author"], q["quote"][:40]) for q in hupu_q}
            hupu_q += [q for q in extra
                       if (q["author"], q["quote"][:40]) not in seen_q]
            note_source("引语降级补位",
                        f"微博无候选，虎扑扩抓至{len(hupu_q)}条")
        except Exception as e:  # noqa: BLE001
            log(f"虎扑引语补位抓取异常，跳过: {e}")
    # 微博大V与虎扑高亮混合入选，避免单一来源占满候选池；
    # 候选池放大，背景过滤后递补（审计8）
    quotes = weibo_q[:3] + hupu_q[:3] + weibo_q[3:] + hupu_q[3:]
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
    # 挑事/引战型引语弃用（2026-12-23 第二条「私串子」挑事）
    quotes = [q for q in quotes
              if not re.search(r"挑事|私串|引战|饭圈|黑子|喷子", q["quote"])
              and not english_residue_tokens(q["quote"])]
    # 休战日热评只留明日焦点/阵容话题（loomy 圣诞大战在即吐槽阵容），
    # 无关趣闻帖弃用，宁缺毋滥走编辑一句话
    if not finals and upcoming:
        _up_kws = {g[s_]["cn"] for g in upcoming for s_ in ("away", "home")}
        _up_kws.update({"圣诞大战", "阵容", "薪资空间", "补强", "首轮"})
        quotes = [q for q in quotes
                  if any(k in q["quote"] + q.get("thread", "")
                         for k in _up_kws)]
    # 焦点绑定硬校验：引语本体须含当日球队/球员（只靠帖子标题
    # 沾边不算，历史话题帖引语曾这样混入，2026-12-29）
    if finals:
        _day_kws = {g[s_]["cn"] for g in finals for s_ in ("away", "home")}
        for _r in player_lines(finals).values():
            _day_kws.update(_name_variants(_r["name"]))
        quotes = [q for q in quotes
                  if any(k and k in q["quote"] for k in _day_kws)
                  and _quote_ok(q["quote"], min_len=8, max_len=110)]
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
    rel_kws = _relevance_keywords(finals, scorers, upcoming) - {"NBA"}
    # 当日焦点加权：得分榜前3球星及其球队权重翻倍（引语绑定最大
    # 看点，如波杰姆斯基vs弗拉格），亮数作次级信号
    _focus_kws = set()
    for sc in (scorers or [])[:3]:
        _focus_kws.update(_name_variants(sc["name"]))
        _focus_kws.add(sc["team"])
    # 焦点场次：分差≤5的险胜场 + 得分榜前3所在场，两队都算焦点
    _focus_teams = set()
    for g in finals or []:
        _m = abs(int(g["away"].get("score") or 0)
                 - int(g["home"].get("score") or 0))
        if _m <= 5:
            _focus_teams.update({g["away"]["cn"], g["home"]["cn"]})
    for sc in (scorers or [])[:3]:
        for g in finals or []:
            if sc["team"] in (g["away"]["cn"], g["home"]["cn"]):
                _focus_teams.update({g["away"]["cn"], g["home"]["cn"]})
    _focus_kws |= _focus_teams
    def _qscore(q):
        text = q["quote"] + q.get("thread", "")
        _focus_hits = sum(1 for k in _focus_kws if k and k in text)
        return (-sum(1 for k in rel_kws if k in text) * 20
                - _focus_hits * 40
                # 与当日焦点场次/球星全无关的话题帖重罚，不占热评位
                + (0 if _focus_hits or not finals else 120)
                - min(q.get("lights") or 0, 100) / 5
                + len(q["quote"]) / 5
                + max(0, len(q["quote"]) - 42))
    deduped.sort(key=_qscore)
    log(f"真实引语候选：{len(deduped)} 条"
        f"{[q['author'] for q in deduped] if deduped else '（无合格引语，05 板块撤版重编号）'}")
    return deduped[:8]



def _author_cn(name):
    """虎扑英文 ID（12-30「AcronCrab」触发整页英文残留）显示为「一位虎扑网友」。"""
    return "一位虎扑网友" if re.search(r"[A-Za-z]{3,}", name or "") else (name or "")


_PLAYER_NAME_SEGS = None


def quote_named_players(text):
    """引语里点名的球员（全名/外号/译名分段，如「狄龙」），不含球队名。"""
    global _PLAYER_NAME_SEGS
    if _PLAYER_NAME_SEGS is None:
        teams = set(TEAM_CN.values())
        segs = set()
        for cn in set(PLAYER_CN.values()):
            segs.add(cn)
            for p in cn.split("·"):
                if len(p) >= 2 and not any(p in t for t in teams):
                    segs.add(p)
        for cn, aliases in PLAYER_ALIASES.items():
            segs.update(a for a in aliases if len(a) >= 2
                        and re.search(r"[\u4e00-\u9fa5]", a))
        _PLAYER_NAME_SEGS = segs
    return sorted({s for s in _PLAYER_NAME_SEGS if s in (text or "")})


def _quote_players_in_game(quote_text, g):
    """引语点名球员全部不在该场 box score -> False（不能只按队名绑这场）。"""
    named = quote_named_players(quote_text)
    if not named:
        return True
    rows = player_lines([g]).values()
    for r in rows:
        vs = [r["name"]] + list(_name_variants(r["name"]))
        vs += [p for v in list(vs) for p in v.split("·") if len(p) >= 2]
        if any(n in v or v in n for n in named for v in vs if len(v) >= 2):
            return True
    return False


def quote_game_context(text, finals, scorers=None, thread=""):
    """M. 引语的比赛背景：先用 sec5_background；对不上再按全部 box score
    球员名（含短名）/单队名匹配到具体一场。找不到返回空串。"""
    if not finals:
        return ""
    try:
        ctx = sec5_background(text, finals, scorers or [], thread)
    except Exception:  # noqa: BLE001
        ctx = ""
    if ctx:
        return ctx
    by_line = {game_line(g): g for g in finals}
    for src in (text or "", thread or ""):
        hits = []
        for r in player_lines(finals).values():
            if any(len(v) >= 2 and v in src for v in _name_variants(r["name"])):
                hits.append(r)
        games = {r.get("game") for r in hits if r.get("game") in by_line}
        if len(games) == 1:
            r = hits[0]
            return f"这句说的是{r['name']}，出自{r['game']}一战"
        teams = {g[sd]["cn"] for g in finals for sd in ("away", "home")
                 if g[sd]["cn"] in src}
        tg = [g for g in finals if g["away"]["cn"] in teams
              or g["home"]["cn"] in teams]
        if len(tg) == 1 and _quote_players_in_game(text, tg[0]):
            return f"这句出自{game_line(tg[0])}一战"
    return ""


def sec5_has_second_quote(para, quotes, used_author):
    """05 段落里是否已有第二条引语：看原作者名、引语原文，或两处
    「真实抓取的公开引述」标注（匿名化署名对不上原作者名时也能认出）。"""
    para = para or ""
    if para.count("真实抓取的公开引述") >= 2:
        return True
    return any(q.get("author") != used_author and (
        (q.get("author") and q["author"] in para)
        or (q.get("quote") and q["quote"].strip() in para))
        for q in quotes or [])


def second_quote_sentence(quotes, used_author, current_len=0,
                          used_thread="", finals=None, scorers=None):
    """05 第二条真实引语（loomy 同专区双层热评：主评+高亮跟帖）：
    优先与主评同一热帖的另一条高亮，次选不同作者中文真实引语，
    署名+来源+亮/回复齐全；找不到返回空串，绝不编造。"""
    pool = sorted(quotes or [],
                  key=lambda q: 0 if (used_thread
                                      and q.get("thread") == used_thread)
                  else 1)
    for q in pool:
        if q.get("lang") != "zh" or q.get("author") == used_author:
            continue
        text = (q.get("quote") or "").strip()
        if not (8 <= len(text) <= 60) or not q.get("author") \
                or not q.get("source") or not _quote_ok(text, 8, 60):
            continue
        lights = (f"，{q['lights']}亮"
                  + (f"{q['replies']}回复" if q.get("replies") else "")
                  if q.get("lights") else "")
        _same = used_thread and q.get("thread") == used_thread
        # M. 第二条也要交代是哪场：定不了比赛的引语跳过（同帖跟帖沿用主评背景）
        _ctx = ""
        if finals and not _same:
            _ctx = quote_game_context(text, finals, scorers,
                                      q.get("thread", ""))
            if not _ctx:
                continue
        _ctx_s = f"{_ctx}。" if _ctx else ""
        sent = ((f"同帖高亮跟帖里，{_author_cn(q['author'])}写道：“{text}”"
                 f"（来源：{q['source']}{lights}，真实抓取的公开引述）。")
                if _same else
                (f"{_author_cn(q['author'])}写道："
                 f"“{text}”（来源：{q['source']}{lights}，真实抓取的公开引述）。"
                 f"{_ctx_s}"))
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
    # 指代绑定（2026-12-27「两连MVP」所指与背景布克对不上）：
    # 引语只有称号/代词、无明确球员球队时，帖子标题也须含
    # 同一称号或明确实体，否则弃用不硬绑背景
    _epithet = re.search(r"两连MVP|三连MVP|MVP|FMVP|得分王|状元|榜眼|"
                         r"探花|这人|他这|人家", quote_text or "")
    _quote_entities = _entities_in(quote_text or "")
    if _epithet and not _quote_entities:
        _holders = {"两连MVP": {"约基奇", "字母哥", "詹姆斯", "库里",
                                 "纳什", "邓肯", "伯德", "贾巴尔"},
                    "三连MVP": {"伯德", "张伯伦", "拉塞尔"}}
        _need = _holders.get(_epithet.group(0))
        if _need and not (_need & set(_entities_in(thread or ""))):
            return ""  # 称号持有者与帖子实体对不上，不硬绑
        if _epithet.group(0) not in (thread or "") and \
                not _entities_in(thread or ""):
            return ""
        # 背景只许用帖子标题实体，不许拿得分榜球星硬绑
        for g in finals or []:
            if g["away"]["cn"] in (thread or "") or \
                    g["home"]["cn"] in (thread or ""):
                return f"背景是本比赛日的{game_line(g)}"
        for sc in scorers or []:
            if sc.get("name") and any(
                    v in (thread or "") for v in _name_variants(sc["name"])):
                return (f"背景是{sc['name']}本场{stat_line_cn(sc)}"
                        f"（{sc.get('game', '')}）")
        return ""
    # 引语正文优先于帖子标题：标题涉及别场时不能拿来当背景
    # 2026-12-30 差距清单：背景写明冲哪场哪个人（比分+球员亮点），
    # 引语点到的两队不在同一场（背景魔术黄蜂、引语说黄蜂湖人）直接弃用
    def _lead(g, text, team_cn=None):
        rows = [r for r in player_lines([g]).values()
                if r.get("points") is not None
                and (team_cn is None or r.get("team") == team_cn)]
        hit = [r for r in rows if any(v in text for v in _name_variants(r["name"])
                                      if len(v) >= 2)]
        pick = (max(hit, key=_composite_score) if hit else
                max(rows, key=_composite_score) if rows else None)
        return f"，{pick['name']}拿下{standout_stats(pick)}" if pick else ""
    for text in (quote_text or "", thread or ""):
        teams_in = {g[s]["cn"] for g in finals or [] for s in ("away", "home")
                    if g[s]["cn"] in text}
        if len(teams_in) >= 2 and not any(
                teams_in <= {g["away"]["cn"], g["home"]["cn"]}
                for g in finals or []):
            return ""
        for g in finals or []:
            if g["away"]["cn"] in text and g["home"]["cn"] in text:
                return f"这句出自{game_line(g)}一战之后{_lead(g, text)}"
        for sc in scorers or []:
            if sc.get("name") and any(v in text for v in _name_variants(sc["name"])
                                      if len(v) >= 2):
                g = next((g for g in finals or []
                          if game_line(g) == sc.get("game")), None)
                if g:
                    return (f"这句冲着{sc['name']}来：{game_line(g)}，"
                            f"{sc['name']}拿下{standout_stats(sc)}")
                return f"这句冲着{sc['name']}来：他本场拿下{standout_stats(sc)}"
        for g in finals or []:
            for s in ("away", "home"):
                if g[s]["cn"] in text:
                    # 只凭队名绑场：引语点名的球员须在这场（2027-01-01
                    # 「狄龙的气质太适合骑士了」被绑到快船123:135骑士）
                    if not _quote_players_in_game(quote_text, g):
                        return ""
                    return (f"背景是本比赛日的{game_line(g)}"
                            f"{_lead(g, text, g[s]['cn'])}")
    return ""


def sec3_target(n_games, has_chinese=True):
    """sec3 条数上限唯一定义（审计15）：模板/LLM/补位共用，代码硬截断。"""
    # 硬上限 6：有比赛日与休战日一致（loomy 休战日 01 联盟资讯
    # 6条大事；旧版无比赛日8条靠注水凑篇幅，2026-12-25对比后改）
    return 6


def filler_budget(n_games, yang_has_news):
    """篇幅预算：由 sec3_target 驱动（审计15，旧版 budget 与 target
    两处定义互相脱节）。比赛越少资讯填补越多；中国球员板块省略时
    再多补，整体长图高度与六板块满配时接近。"""
    target = sec3_target(n_games, yang_has_news)
    budget = {"sec3": target, "star": target,
              "topic": 2 if n_games >= 8 else 3 if n_games >= 1 else 4,
              "injuries": 2}
    return budget


# ---------- 叙述生成（模板 / 可选 LLM） ----------

def player_lines(finals):
    """合并每场两队 leaders/rating，得到球员全面数据行。

    每人含 points/rebounds/assists（抓到哪项有哪项，缺项为 None，
    不编造）、team、game、triple_double/near_triple 标记。
    同名不同队（2026-12-30 三个「詹姆斯」：黄蜂6分/76人16+10+11/
    湖人0分）分开建行，不再后者覆盖前者把最老三双冲掉。
    """
    lines = {}

    def _key(name, team, game):
        cur = lines.get(name)
        if cur is None or (cur.get("team") == team and cur.get("game") == game):
            return name
        alt = f"{name}@{team}"
        return alt

    def _new(name, team, game):
        return {"name": name, "team": team, "game": game,
                "points": None, "rebounds": None, "assists": None,
                "blocks": None, "steals": None}

    for g in finals:
        gl = game_line(g)
        for side in (g["away"], g["home"]):
            def row(name):
                k = _key(name, side["cn"], gl)
                return lines.setdefault(k, _new(name, side["cn"], gl))
            for cat in ("points", "rebounds", "assists"):
                for leader in (side.get("stat_leaders") or {}).get(cat) or []:
                    row(leader["name"])[cat] = leader["value"]
            for name, line in (side.get("rating_lines") or {}).items():
                r = row(name)
                for cat, val in line.items():
                    if r.get(cat) is None:
                        r[cat] = val
    # 完整 boxscore 行优先（审计10）：summary 已抓，不再只靠 leaders 残片
    for g in finals:
        gl = game_line(g)
        for bl in g.get("boxscore_lines") or []:
            k = _key(bl["name"], bl.get("team", ""), gl)
            r = lines.setdefault(k, _new(bl["name"], bl.get("team", ""), gl))
            for cat in ("points", "rebounds", "assists", "blocks", "steals",
                        "turnovers"):
                if bl.get(cat) is not None:
                    r[cat] = bl[cat]
            if bl.get("shooting"):
                r["shooting"] = bl["shooting"]
    for g in finals:
        gl = game_line(g)
        for nm, fg in (g.get("shooting") or {}).items():
            for r in lines.values():
                if r["name"] == nm and r.get("game") == gl:
                    r["shooting"] = fg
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
    # 盖帽/抢断：全面数据行里 >=2 即写（loomy 29+8+7+1断2帽），
    # 单项亮眼 >=3 也写
    if (r.get("steals") or 0) >= 2 or ((r.get("steals") or 0) >= 1
                                       and (r.get("blocks") or 0) >= 2):
        bits.append(f"{r['steals']}抢断")
    if (r.get("blocks") or 0) >= 2:
        bits.append(f"{r['blocks']}盖帽")
    return "、".join(bits)


def _composite_score(r):
    """sec2 综合分（审计10）：得分+篮板/助攻/盖帽/抢断加权+三双。"""
    score = (r.get("points") or 0) + 0.7 * (r.get("rebounds") or 0) \
        + 0.9 * (r.get("assists") or 0) + 1.5 * (r.get("blocks") or 0) \
        + 1.2 * (r.get("steals") or 0)
    if r.get("triple_double"):
        score += 8
    elif r.get("near_triple"):
        score += 3
    return score


def is_standout_row(r):
    """02 亮眼数据门槛（数据自算）：命中即必须在 02 出现。"""
    return bool((r.get("points") or 0) >= 30 or (r.get("rebounds") or 0) >= 18
                or (r.get("assists") or 0) >= 14 or (r.get("blocks") or 0) >= 6
                or (r.get("steals") or 0) >= 6 or r.get("triple_double"))


def top_scorers(finals, limit=8):
    lines = player_lines(finals)
    rows = [r for r in lines.values() if r["points"] is not None]
    for r in rows:
        r["composite"] = round(_composite_score(r), 1)
    rows.sort(key=lambda x: (-x["composite"], -x["points"]))
    # 亮眼数据必进（2027-01-01 里夫斯33、穆雷32、沃克32 被综合分前8挤掉）：
    # 30+分/18+板/14+助/6+帽/6+断/三双，上限 limit+3
    must = [r for r in rows if is_standout_row(r)]
    cap = min(max(limit, len(must)), limit + 3)
    picked = must[:cap]
    for r in rows:
        if len(picked) >= limit:
            break
        if r not in picked:
            picked.append(r)
    picked.sort(key=lambda x: (-x["composite"], -x["points"]))
    # 篮板王强制入选（2026-12-29 戈贝尔20板被拼到麦克丹尼尔斯
    # 身上且本人缺席）：综合分挤不进前列也不能丢
    reb_leader = max(rows, key=lambda x: (x.get("rebounds") or 0),
                     default=None)
    if reb_leader and (reb_leader.get("rebounds") or 0) >= 12 \
            and reb_leader not in picked:
        _non_must = [r for r in picked if not is_standout_row(r)]
        if len(picked) >= limit and _non_must:
            picked.remove(_non_must[-1])
        picked = picked + [reb_leader]
    return picked


def layout_profile(n_games):
    """版面弹性化（2026-12-29 老梦拍板）：比赛少球星展开、比赛多
    赛果紧凑，长图高度逐日变，不再定长凑版。

    少场（≤4）：球星榜扩到 12 人、02 覆盖 12 人并加第二段数据
    亮点，01 单场注记带双方领袖数据。
    中场（5–8）：球星榜 10 人，01 常规注记。
    多场（≥9）：球星榜 8 人，01 注记紧凑（只留定性+故事+空砍
    40+），把版面让给赛果本身。
    """
    n = int(n_games or 0)
    if n <= 4:
        return {"scorers_limit": 12, "sec2_heroes": 12,
                "sec1_note_mode": "detailed", "sec2_min_players": 8}
    if n <= 8:
        return {"scorers_limit": 10, "sec2_heroes": 10,
                "sec1_note_mode": "normal", "sec2_min_players": 8}
    return {"scorers_limit": 8, "sec2_heroes": 8,
            "sec1_note_mode": "compact", "sec2_min_players": 7}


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
            boxscore_lines = []
            for team in (data.get("boxscore") or {}).get("players") or []:
                team_abbr = (team.get("team") or {}).get("abbreviation", "")
                team_cn_name = team_cn(team_abbr)
                for block in team.get("statistics") or []:
                    names = block.get("names") or []
                    for ath in block.get("athletes") or []:
                        if ath.get("didNotPlay"):
                            # 轮休名单（注记「勇士轮休库里、追梦」用）
                            _reason = str(ath.get("reason") or "")
                            if re.search(r"rest|load management|轮休",
                                         _reason, re.I):
                                _nm = player_cn((ath.get("athlete") or {})
                                                .get("displayName", ""))
                                for _side in ("away", "home"):
                                    if g[_side]["abbr"] == team_abbr and _nm:
                                        g[_side].setdefault(
                                            "resting", []).append(_nm)
                            continue
                        stats = dict(zip(names, ath.get("stats") or []))
                        fg = str(stats.get("FG") or "")
                        m_fg = re.match(r"(\d+)-(\d+)", fg)
                        m_ft = re.match(r"(\d+)-(\d+)",
                                        str(stats.get("FT") or ""))
                        def _num(key):
                            try:
                                return int(float(stats.get(key) or 0))
                            except (TypeError, ValueError):
                                return None
                        pts = _num("PTS") or 0
                        nm = player_cn((ath.get("athlete") or {}).get("displayName", ""))
                        if m_fg and pts >= 25:
                            shooting[nm] = f"{m_fg.group(2)}投{m_fg.group(1)}中"
                            if m_ft and int(m_ft.group(2)) >= 10:
                                shooting[nm] += (f"、{m_ft.group(2)}罚"
                                                  f"{m_ft.group(1)}中")
                        # 完整球员行供 sec2 综合分（审计10）
                        boxscore_lines.append({
                            "name": nm, "team": team_cn_name,
                            "points": _num("PTS"), "rebounds": _num("REB"),
                            "assists": _num("AST"), "blocks": _num("BLK"),
                            "steals": _num("STL"),
                            "turnovers": _num("TO"),
                            "shooting": ((f"{m_fg.group(2)}投{m_fg.group(1)}中"
                                          + (f"、{m_ft.group(2)}罚{m_ft.group(1)}中"
                                             if m_ft and int(m_ft.group(2)) >= 10
                                             else ""))
                                         if m_fg and pts >= 25 else "")})
                        if not ath.get("starter"):
                            for _side in ("away", "home"):
                                if g[_side]["abbr"] == team_abbr:
                                    g[_side]["bench_points"] = (
                                        g[_side].get("bench_points", 0) + pts)
            g["shooting"] = shooting
            g["boxscore_lines"] = boxscore_lines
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


def game_note(g, standings, mode="normal"):
    """单场一句话看点（模板版，不用 LLM）：胜负定性 + 双方得分王 +
    连胜/连败背景，一句说完。2026-12-21 对比 loomy：旧版每场
    2-3 句、每场重复胜方排名战绩，01 板块臃肿且套话；loomy 每场
    一句、只留最有故事的背景。排名信息在 06 预告里已有，不重复。
    standings 为赛后排名，streak_n 已含本场结果。
    版面弹性（2026-12-29）：mode=compact（多场日）只留定性+过程
    故事+空砍40+；mode=detailed（少场日）带双方领袖数据展开。"""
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
    elif w_n == 1 or l_n == -1:
        # 连胜/连败=1 不断言止血/终结（审计16）：此前走势未知，弱表述省略
        bg = ""
    elif w_n == 2:
        bg = f"{winner['cn']}2连胜"
    else:
        bg = ""
    # 空砍定性：负方领袖 >=35 分标注空砍（loomy「奎克利空砍40分」）
    if loser["leaders"] and loser["leaders"][0]["points"] >= 35:
        leader_bits = [b if not b.startswith(loser["leaders"][0]["name"])
                       else f"{loser['leaders'][0]['name']}空砍"
                            f"{loser['leaders'][0]['points']}分"
                       for b in leader_bits]
    # loomy 极简注记：分差/连胜连败/逆转/终结一句到位，球员数据
    # 放02不堆01（2026-12-24 loomy 对比）；空砍40+才保留一句
    if re.search(r"OT|加时", g.get("detail") or ""):
        head = head.replace("险胜", "加时险胜").replace(
            "拿下", "加时取胜").replace("轻取", "加时取胜")
    bits = [head]
    story = story0
    if story and story not in head:
        bits.append(story)
    _empty = [b for b in leader_bits if "空砍" in b]
    if _empty:
        bits.append(_empty[0])
    if mode == "compact":
        # 多场日赛果紧凑：背景/轮休/极端排名不再逐场堆叠
        return "，".join(bits) + "。"
    if mode == "detailed" and leader_bits and not _empty:
        # 少场日展开：双方领袖数据进注记（02 之外多一层信息）
        bits.append("、".join(leader_bits))
    # 极端排名语境（loomy「国王跌至4胜23负」「稳坐东部第一」）
    # 优先于弱背景（2连胜/止血/连胜终结），长连胜/连败仍优先
    w_st = standings.get(winner["abbr"]) or {}
    l_st = standings.get(loser["abbr"]) or {}
    extreme = ""
    if l_n <= -3 and l_st.get("record"):
        extreme = (f"{loser['cn']}跌至"
                   f"{l_st['record'].replace('-', '胜')}负")
    elif (l_st.get("seed") or 0) >= 14 and l_st.get("record"):
        extreme = (f"{loser['cn']}跌至"
                   f"{l_st['record'].replace('-', '胜')}负")
    elif w_st.get("seed") == 1 and w_st.get("conf"):
        extreme = f"{winner['cn']}稳坐{w_st['conf']}第一"
    # 轮休信息优先于弱背景（loomy「勇士轮休库里、追梦、霍福德」）
    resting = (loser.get("resting") or [])[:3] or (winner.get("resting") or [])[:3]
    resting_team = loser if loser.get("resting") else winner
    if resting:
        bits.append(f"{resting_team['cn']}轮休{'、'.join(resting)}")
    weak_bg = bg.endswith("2连胜")
    if resting:
        pass
    elif story and weak_bg:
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
    # 感叹前缀含单场数据时保留（「21分6篮板！冉珂嘉入选…」数据
    # 曾被剥掉，女篮条只剩入选无数据，2026-12-29）
    _m = re.match(r"^([^，。：！!]{1,16})[！!]\s*", t)
    if _m and not re.search(r"\d+\s*(?:分|篮板|助攻)", _m.group(1)):
        t = t[_m.end():]
    elif _m:
        t = _m.group(1) + "，" + t[_m.end():]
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
    # 感叹碎片分句（「…助队取胜；手感冰凉！…」）剥离，防截断感
    t = re.sub(r"[；;，,][^，。；;]{2,8}[！!]", "，", t)
    t = re.sub(r"，+", "，", t).strip(" ，。；")
    if len(t) > max_len:
        cut = t[:max_len]
        idx = max(cut.rfind("，"), cut.rfind("。"))
        t = cut[:idx] if idx > max_len * 0.5 else cut
        t = t.rstrip(" ，。")
    if t and not t.endswith(("。", "！", "？")):
        t += "。"
    return t



def _sec3_progress_mark(label, body):
    """03 进展状态标注（2026-12-29 老梦拍板维持现状标注进展）：
    传闻条正文未写待官宣/尚未官宣时补「（待官宣）」，让读者知道
    截稿时点之后美东上午官宣可能已推进，次日进展条跟进。"""
    if label == "传闻" and not re.search(
            r"待官宣|尚未官宣|有待官方确认|等待官方确认", body or ""):
        return "（待官宣）"
    return ""


def _structured_sec3(label, item):
    """03 条目统一结构：「小标题：内容（来源：X）」（学 loomy）。
    分类标签只内部排序用不展示；仅传闻在小标题后加（传闻），
    官宣不标注（2026-12-23 老梦：标签太啰嗦）。"""
    body = re.sub(r"^(据\s*[^，。：]{2,12}报道[，：:]|ESPN 报道了)",
                  "", item.get("summary_cn", ""))
    body = fix_editorial_typos(cn_names_in_text(rewrite_cn(body)))
    body = re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]", "", body).strip()
    source = display_source(item.get("source") or "", section="sec3")
    subhead = fix_editorial_typos(
        strip_sec3_label_prefix(item.get("subhead") or "")) or "联盟动态"
    _label = reconcile_sec3_label(item, label)
    mark = "（传闻）" if _label == "传闻" else ""
    progress = _sec3_progress_mark(_label, body)
    if not source:
        return f"{subhead}{mark}：{body.rstrip(chr(12290))}{progress}。"
    return (f"{subhead}{mark}：{body.rstrip(chr(12290))}{progress}。"
            f"（来源：{source}）")


_SEC3_LABEL_RE = re.compile(
    r"^(?:\[?(?:球星|球队|话题|伤病)?·?(?:官宣|传闻)\]?\s*)+")


def strip_sec3_label_prefix(text):
    """剥小标题里重复的标签前缀（LLM 把候选 label 抄进 subhead，
    渲染成「球队·传闻 · 球队·传闻 解约：」，2026-12-23）。"""
    t = (text or "").strip()
    t = re.sub(r"^(?:球星|球队|话题|伤病)·(?:官宣|传闻)\s*[·：:]?\s*", "", t)
    t = re.sub(r"^\[(?:球星|球队|话题|伤病)?·?(?:官宣|传闻)\]\s*", "", t)
    return t.strip(" ·：:")


def _is_generic_filler(item):
    """无实质内容的泛化填充条（「雄鹿出现交易相关动态…等待官方
    确认」）：模板转述句式且原文无具体细节时过滤，不占 03 名额。"""
    summary = item.get("summary_cn", "") or ""
    if re.search(r"出现.{0,8}动态.{0,12}等待官方确认|有球队动态更新|"
                 r"有.{0,10}动态，目前标注为|具体细节以 ESPN 原文|"
                 r"有场外资讯动态|具体细节以.{0,6}原文", summary):
        desc = (item.get("description") or "").strip()
        # 原文描述有具体人物/数字时 LLM 可改写出实质内容，保留
        if len(desc) < 40 or not re.search(r"\d", desc):
            return True
    return False


def ranking_undercurrent_item(standings):
    """排名暗流条（数据自算，loomy 03 固定一格）：同战绩纠缠簇 +
    长连胜/连败格局。无实质格局返回 None，不硬凑。"""
    if not standings or len(standings) < 20:
        return None
    by_record = {}
    for abbr, st in standings.items():
        if st.get("record") and st.get("conf"):
            by_record.setdefault((st["conf"], st["record"]), []).append(
                (st.get("seed") or 99, team_cn(abbr)))
    clusters = [(conf, rec, sorted(teams)) for (conf, rec), teams
                in by_record.items() if len(teams) >= 3]
    clusters.sort(key=lambda x: -len(x[2]))
    hot = sorted(((st.get("streak_n", 0), team_cn(a))
                  for a, st in standings.items()), reverse=True)
    cold = sorted(((st.get("streak_n", 0), team_cn(a))
                   for a, st in standings.items()))
    bits = []
    if clusters:
        conf, rec, teams = clusters[0]
        wins, _, losses = rec.partition("-")
        seeds = [t[0] for t in teams if t[0] != 99]
        seed_txt = (f"，在{conf}第{min(seeds)}至第{max(seeds)}位贴身纠缠"
                    if seeds else "")
        bits.append(f"{'、'.join(t[1] for t in teams[:4])}同为"
                    f"{wins}胜{losses}负{seed_txt}")
    if hot and hot[0][0] >= 6:
        bits.append(f"{hot[0][1]}{hot[0][0]}连胜领跑")
    long_cold = [f"{name}{abs(n)}连败" for n, name in cold if n <= -6][:2]
    if long_cold:
        bits.append("、".join(long_cold))
    if len(bits) < 2:
        return None
    text = "；".join(bits) + "。"
    return {"label": "官宣", "kind": "球队", "headline": "排名暗流：" + text,
            "description": text, "source": "ESPN", "score": 58,
            "event": "排名格局", "subhead": "排名暗流",
            "summary_cn": text, "when": None}


# ---------- 03 通用闸门（2026-12-31 修复批：A/B/C/D/E/J） ----------
# A. CBA/WCBA 球队品牌与常见国内球员：单独出现就拦（旧黑名单只认
# 「北控男篮」「北控队」写法，「解说：北控运气不好 邹雨宸赛季报销」漏过）。
# 不收「宁波」「浙江」等裸地名，避免误伤「宁波籍」「浙江卫视转播NBA」。
_CBA_TEAM_BRANDS = (
    "北控", "广厦", "首钢", "同曦", "稠州", "久事", "本钢", "山东高速",
    "新疆广汇", "宁波町渥", "町渥", "深圳马可波罗", "马可波罗", "九台农商",
    "天津先行者", "先行者", "福建浔兴", "浔兴", "青岛国信", "国信海天",
    "四川金强", "金强", "山西汾酒", "汾酒", "江苏肯帝亚", "肯帝亚",
    "广州龙狮", "龙狮", "辽宁本钢", "上海久事", "浙江方兴渡", "方兴渡",
    "南京头排", "头排苏酒", "广东宏远", "宏远", "吉林九台", "WCBA", "CBA",
)
_CBA_PLAYERS = (
    "王少杰", "沈梓捷", "邹雨宸", "胡明轩", "赵继伟", "郭艾伦", "周琦",
    "胡金秋", "孙铭徽", "吴前", "张镇麟", "付豪", "王哲林",
    "高诗岩", "赵睿", "徐杰", "阿不都沙拉木", "杜润旺", "朱旭航", "程帅澎",
    "余嘉豪", "廖三宁", "方硕", "翟晓川", "易建联", "丁彦雨航",
    "赵岩昊", "王岚嵚", "刘铮", "姜伟泽", "韩德君", "李晓旭", "孙悦",
    "陈林坚", "顾全", "原帅", "刘传兴", "刘懿霆", "王睿泽",
)
_CBA_RE = re.compile("|".join(map(re.escape, _CBA_TEAM_BRANDS + _CBA_PLAYERS)))
# NBA 语境词：命中这些的「CBA球员」通常是登陆NBA/选秀话题，不按国内联赛拦
_CBA_NBA_CONTEXT = re.compile(r"登陆NBA|NBA选秀|夏季联赛|发展联盟|试训NBA")


def sec3_is_cba(text):
    """03 国内联赛判定：CBA/WCBA 品牌或常见国内球员出现即拦。"""
    t = text or ""
    if _SINA_NON_NBA.search(t):
        return True
    return bool(_CBA_RE.search(t)) and not _CBA_NBA_CONTEXT.search(t)


def sec3_nba_hit(text):
    """正向门：03 每条必须命中 NBA 球队/球员中文名（或别名）或「NBA」。"""
    t = text or ""
    if re.search(r"NBA|联盟总裁|萧华", t):
        return True
    if any(cn in t for cn in set(TEAM_CN.values()) if cn):
        return True
    if any(len(cn) >= 2 and cn in t for cn in set(PLAYER_CN.values())):
        return True
    return any(a in t for aliases in PLAYER_ALIASES.values()
               for a in aliases if len(a) >= 2)


# B. 去重前先剥前缀：解说：/据X报道：/X月X日讯/媒体人：/直播吧X月X日讯
_SEC3_PREFIX_RE = re.compile(
    r"^(?:\s*(?:解说|媒体人|记者|名记|主持人|评论员)[:：]\s*"
    r"|\s*据[^，。：:]{1,12}报道[，,：:]?\s*"
    r"|\s*[\u4e00-\u9fa5A-Za-z]{0,6}\d{1,2}月\d{1,2}日讯\s*"
    r"|\s*北京时间\d{1,2}月\d{1,2}日[，,]?\s*)+")


def sec3_norm_text(text):
    """去前缀、去标点，供相似度去重比较。"""
    t = _SEC3_PREFIX_RE.sub("", text or "")
    return re.sub(r"[\s，,。！!？?：:·、「」『』\"'“”‘’（）()\-—…]", "", t)


def sec3_strip_lead_prefix(text):
    """展示用：剥「虎扑12月30日讯」「解说：」这类导语前缀。"""
    return _SEC3_PREFIX_RE.sub("", text or "").strip()


def _sec3_core_text(item):
    return " ".join(str(item.get(k) or "") for k in (
        "headline", "summary_cn", "template_text"))


def sec3_same_event(a, b, threshold=0.6):
    """剥前缀后的同事件判定：互相包含或字符 Jaccard ≥ threshold。"""
    def _heads(it):
        h = it.get("headline", "") if isinstance(it, dict) else str(it)
        h = re.sub(r"^[^：:]{1,14}[：:]", "", h) if isinstance(it, dict) \
            and it.get("subhead") and h.startswith(it.get("subhead")) else h
        return sec3_norm_text(h)
    x, y = _heads(a), _heads(b)
    if not x or not y:
        return False
    if len(x) >= 8 and len(y) >= 8 and (x in y or y in x):
        return True
    jac = len(set(x) & set(y)) / max(len(set(x) | set(y)), 1)
    return jac >= threshold


# C. 交易事实（送往/换来/换回）优先于解约
_TRADE_VERB_RE = re.compile(r"送往|送至|换来|换回|交易得到|达成.{0,6}交易|交易至")


def sec3_trade_fact(text):
    """返回 (送出方, 球员, 得到方) 或 None：送往X换来Y 的交易事实句。"""
    m = _TRADE_FACT_RE.search(text or "")
    if m:
        frm, player, to = (x.strip() for x in m.groups()[:3])
        if frm in set(TEAM_CN.values()) and to in set(TEAM_CN.values()):
            return frm, player, to
    return None


def sec3_reclassify_trade(item):
    """正文/标题写的是交易（送往/换来）就归交易，不得挂「解约」。
    返回新 item（不改原对象）。"""
    text = f"{item.get('headline', '')}。{item.get('description', '')}。" \
           f"{item.get('summary_cn', '')}"
    fact = sec3_trade_fact(text)
    if not fact and not (_TRADE_VERB_RE.search(text) and re.search(
            r"交易", text)):
        return item
    if item.get("_major"):
        return item
    who = ""
    if fact:
        who = _short_player_cn(fact[1]) or fact[2]
    if not who:
        ents = _entities_in(text)
        who = ents[0] if ents else "联盟"
    out = dict(item)
    out["event"] = "交易"
    out["subhead"] = f"{who}交易动态"
    if fact:
        out["_trade_fact"] = fact
        out["score"] = max(item.get("score") or 0, 120)
        # 交易事实句做正文（模板路径直接用，LLM 按 item_id 改写）
        m = _TRADE_FACT_RE.search(text)
        if m:
            sent = m.group(0)
            out["summary_cn"] = sent if sent.endswith("。") else sent + "。"
    return out


# D. 03 战报类旧闻：比分/对阵与报告日前一晚赛果不符就不上版
_SCORE_PAIR_RE = re.compile(r"(\d{2,3})\s*[-:：比]\s*(\d{2,3})")


def _finals_index(finals):
    pairs, scores = set(), set()
    for g in finals or []:
        a, h = g["away"], g["home"]
        pairs.add(frozenset((a["cn"], h["cn"])))
        try:
            scores.add(frozenset((int(a["score"]), int(h["score"]))))
        except (TypeError, ValueError):
            pass
    return pairs, scores


def _date_near(text, report_date, days=1):
    if not report_date:
        return False
    for mo, dd in re.findall(r"(\d{1,2})月(\d{1,2})日", text or ""):
        for delta in range(-days, days + 1):
            d = report_date + timedelta(days=delta)
            if d.month == int(mo) and d.day == int(dd):
                return True
    return False


def sec3_stale_recap(item, finals, report_date=None):
    """战报类旧闻判定：条目带比分（两数≥70）而比分/对阵不在昨夜赛果里，
    或写了两队「主场…大胜/战胜」对阵却不在赛果里，且无±1天日期 → True。"""
    text = f"{item.get('headline', '')} {item.get('summary_cn', '')}" \
        if isinstance(item, dict) else str(item or "")
    pairs, scores = _finals_index(finals)
    teams = [t for t in _CN_TEAM_NAMES if t in text]
    for x, y in _SCORE_PAIR_RE.findall(text):
        x, y = int(x), int(y)
        if x < 70 or y < 70 or x > 200 or y > 200:
            continue
        ok_score = frozenset((x, y)) in scores
        ok_pair = len(teams) < 2 or any(
            frozenset((p, q)) in pairs for p in teams for q in teams if p != q)
        if ok_score and ok_pair:
            return False
        if _date_near(text, report_date) and not finals:
            return False
        return True
    if len(teams) >= 2 and re.search(r"大胜|战胜|击败|险胜|不敌|负于|轻取|力克",
                                     text):
        if not any(frozenset((p, q)) in pairs
                   for p in teams for q in teams if p != q):
            return True
    return False


# E. 导语对阵与主角不符：去掉「A对阵B」导语，只留事实句
_MATCHUP_RE = re.compile(
    r"[^。；]*?([\u4e00-\u9fa50-9]{2,5})(?:队)?(?:对阵|vs|VS|迎战|客战|主场迎战)"
    r"([\u4e00-\u9fa50-9]{2,5})[^。；]*[。；]")


def _player_team_map(finals):
    """box score 里能唯一确定球队的球员 → 球队（同名多队不入表）。"""
    teams = {}
    try:
        lines = player_lines(finals or [])
    except Exception:  # noqa: BLE001
        return {}
    for row in lines.values():
        nm = player_cn(row.get("name", "")) if row.get("name") else ""
        if not nm:
            continue
        teams.setdefault(nm, set()).add(row.get("team"))
    return {k: next(iter(v)) for k, v in teams.items() if len(v) == 1}


def sec3_fix_matchup_lead(text, finals, player_team=None):
    """正文导语里的对阵不含主角所在球队 → 去掉该导语句。
    主角球队无法从数据唯一确定时不动（宁可不改，不猜）。
    返回 (新文本, 是否改动)。"""
    t = text or ""
    m = _MATCHUP_RE.search(t)
    if not m:
        return t, False
    a = next((x for x in _CN_TEAM_NAMES if x in m.group(1)), "")
    b = next((x for x in _CN_TEAM_NAMES if x in m.group(2)), "")
    if not a or not b:
        return t, False
    rest = t[:m.start()] + t[m.end():]
    persons = [e for e in _entities_in(rest) if e in set(PLAYER_CN.values())]
    if not persons:
        return t, False
    pt = (player_team if player_team is not None
          else _player_team_map(finals)).get(persons[0])
    if not pt or pt in (a, b):
        return t, False
    return rest.strip(), True


def sec3_trade_storyline(entries):
    """J. 交易故事线：交易条排 03 头条；与交易同一故事线（交易涉及
    球队/球员，或交易原文里同时提到的人物 + 一人一城/离开/留守类
    盘点）的衍生条紧跟其后，并加一句「背景见上条交易」。"""
    trades = [e for e in entries if e.get("event") == "交易"
              and (e.get("_trade_fact") or e.get("_major"))]
    if not trades:
        return entries
    head = trades[0]
    trade_text = " ".join(str(head.get(k) or "") for k in (
        "headline", "description", "summary_cn"))
    trade_ents = set(head.get("entities") or []) | set(_entities_in(trade_text))
    story, rest = [], []
    for e in entries:
        if e is head:
            continue
        txt = _sec3_core_text(e)
        ents = set(_item_persons(e)) | set(_entities_in(txt))
        if e.get("event") != "交易" and ents & trade_ents and re.search(
                r"一人一城|效力.{0,6}(?:年|场)|留守|离开|告别|只剩|唯一|"
                r"送走|交易后|拆散|搭档", txt):
            e = dict(e)
            tt = e.get("template_text") or ""
            if "背景见上条交易" not in tt:
                e["template_text"] = re.sub(
                    r"。（来源：", "（背景见上条交易）。（来源：", tt, count=1) \
                    if "。（来源：" in tt else tt.rstrip("。") + "（背景见上条交易）。"
            e["_storyline"] = True
            story.append(e)
        else:
            rest.append(e)
    return [head] + story + rest


def sec3_final_gates(entries, data):
    """03 终检（模板/LLM 共用入选清单，候选池与最终清单都过一遍）：
    A 国内联赛拦截 + NBA 正向门、D 战报旧闻、E 导语对阵错配、
    B 剥前缀去重、C 交易重分类、J 交易故事线。返回 (保留, 剔除原因列表)。"""
    finals = data.get("finals") or []
    report_date = data.get("report_date")
    if not report_date and data.get("game_day"):
        try:
            report_date = data["game_day"] + timedelta(days=1)
        except TypeError:
            report_date = None
    ptm = _player_team_map(finals)
    kept, dropped = [], []
    for e in entries:
        if e.get("event") == "排名格局":
            kept.append(e)
            continue
        txt = _sec3_core_text(e) + " " + str(e.get("description") or "")
        shown = _sec3_core_text(e)
        if sec3_is_cba(txt):
            dropped.append(("国内联赛", e.get("headline", "")[:24]))
            continue
        if not sec3_nba_hit(shown):
            dropped.append(("未命中NBA", e.get("headline", "")[:24]))
            continue
        if not e.get("_major") and sec3_stale_recap(
                {"headline": e.get("headline", ""),
                 "summary_cn": e.get("summary_cn", "")}, finals, report_date):
            dropped.append(("战报旧闻", e.get("headline", "")[:24]))
            continue
        e = sec3_reclassify_trade(e) if e.get("event") != "交易" else e
        for key in ("summary_cn", "template_text"):
            if e.get(key):
                new, changed = sec3_fix_matchup_lead(e[key], finals, ptm)
                if changed:
                    e = dict(e, **{key: new})
                    if key == "template_text" and not sec3_nba_hit(new):
                        dropped.append(("导语错配", e.get("headline", "")[:24]))
                        e = None
                        break
        if e is None:
            continue
        # 展示文本剥「X月X日讯」「解说：」导语前缀
        for key in ("summary_cn",):
            if e.get(key):
                e = dict(e, **{key: sec3_strip_lead_prefix(e[key])})
        if e.get("template_text"):
            tt = e["template_text"]
            m = re.match(r"([^：]{1,20}?(?:（传闻）)?：)(.*)", tt, re.S)
            if m:
                e = dict(e, template_text=m.group(1)
                         + sec3_strip_lead_prefix(m.group(2)))
        if any(sec3_same_event(e, k) for k in kept):
            dropped.append(("同事件去重", e.get("headline", "")[:24]))
            continue
        kept.append(e)
    kept = sec3_trade_storyline(kept)
    # 交易最多 3 条
    out, trade_n = [], 0
    for e in kept:
        if e.get("event") in ("交易", "交易升温", "交易申请"):
            if trade_n >= 3:
                dropped.append(("交易超额", e.get("headline", "")[:24]))
                continue
            trade_n += 1
        out.append(e)
    return out, dropped


_PREGAME_RE = re.compile(
    r"将缺席|确定缺席|缺席本场|本场缺阵|缺阵[！!]|首发[:：]|首发名单|"
    r"出战成疑|将迎来复出|将复出|赛前|伤病报告")
_FUTURE_RE = re.compile(r"明日|明天|下一场|下场|下周|\d+\s*周|个月|赛季|年初|长期")


def sec3_pregame_expired(headline, final_teams, final_pairs, all_teams=None):
    """赛前缺阵/首发/伤病报告类条目，比赛已打完就过期（2027-01-01
    「鹈鹕主场迎战湖人 小波特&赫伯特·琼斯将缺席比赛」「凯斯勒缺阵！湖人
    首发…」在湖人116:111鹈鹕赛后仍上版两次）。判定只看当日已完赛对阵：
    标题两队恰为一场已完赛比赛 -> 过期；只提一支已完赛球队且无对阵/
    未来标记 -> 过期；对手不在已完赛名单（未来比赛）-> 保留。"""
    h = headline or ""
    if not _PREGAME_RE.search(h) or _FUTURE_RE.search(h):
        return False
    all_teams = all_teams or set(TEAM_CN.values())
    named = {t for t in all_teams if t in h}
    in_final = named & set(final_teams or ())
    if not in_final:
        return False
    if len(named) >= 2:
        return any(frozenset(p) in (final_pairs or set())
                   for p in __import__("itertools").combinations(named, 2))
    if re.search(r"对阵|迎战|挑战|客战|主战", h):
        return False  # 单队+对阵措辞，对手未写明，按旧规则保留
    return True


def select_sec3_items(data):
    """代码选条（审计12/15）：模板与 LLM 共用同一入选清单。

    返回 [{item_id,label,subhead,headline,description,source,score,
    event,when,summary_cn,template_text}]，条数由 filler_budget/
    sec3_target 硬截断，补位按事件簇去重。LLM 只按 item_id 改写，
    标签与来源由代码拼接。"""
    finals = data.get("finals") or []
    n = len(finals)
    has_chinese = chinese_has_news(data) if data.get("yang") else False
    budget = filler_budget(n, has_chinese)
    target = budget["sec3"]
    star_news = (data.get("star_news") or {}).get("star") or []
    team_news = (data.get("star_news") or {}).get("team") or []
    topic_news = list((data.get("star_news") or {}).get("topic") or [])
    topic_news += data.get("topic_rss") or []
    trades, injuries = data.get("trades"), data.get("injuries")
    star_in_sec2 = []  # 休战日无球星板块，资讯全进01联盟资讯
    pool = []
    if trades:
        for t in trades[:3]:
            if not t.get("score"):
                _score_news_item(t)
            pool.append((max(t.get("score", 0), 40), t["label"], t))
    pool += [(x.get("score", 30), f"球队·{x['label']}", x) for x in team_news
             if not _is_generic_filler(x)]
    pool += [(x.get("score", 30), f"球星·{x['label']}", x)
             for x in star_news if x not in star_in_sec2
             and not _is_generic_filler(x)]
    # 排名暗流（数据自算）：少场日补密度、忙日有格局才进
    _rank_item = ranking_undercurrent_item(data.get("standings") or {})
    if _rank_item and n <= 6:
        pool.append((_rank_item["score"], "球队·官宣", _rank_item))
    pool = [(sc - 18 if re.search(r"主帅[:：]|谈[^，。]{0,12}[:：]",
                                  it.get("headline", ""))
             and not re.search(r"交易|伤|合同|签约", it.get("headline", ""))
             else sc, lb, it) for sc, lb, it in pool]
    # 已开打比赛的「将缺席」旧闻过期过滤（2026-12-28 詹姆斯缺阵
    # 旧闻占位）：标题提当日已完赛球队+将缺席/缺阵、且无明日/
    # 下一场等未来标记的条目剔除；库里缺席太阳（未来对手）保留
    _final_teams = {g[side]["cn"] for g in finals
                    for side in ("away", "home")}
    _final_pairs = {frozenset((g["away"]["cn"], g["home"]["cn"]))
                    for g in finals}
    _all_teams = set(TEAM_CN.values())

    def _expired_absence(item):
        return sec3_pregame_expired(item.get("headline", ""),
                                    _final_teams, _final_pairs, _all_teams)
    pool = [(sc, lb, it) for sc, lb, it in pool
            if not _expired_absence(it)]
    # 03 串版过滤 + 增量门（审计编辑层2）：赛后数据归01/02、
    # 预告归06、退役纯言论不进03；无新动作/事实的话题不占位。
    _before_gate = len(pool)
    pool = [(sc, lb, it) for sc, lb, it in pool
            if not _sec3_cross_section_reason(
                it, finals, data.get("upcoming") or [])
            and _sec3_increment_ok(it)]
    if _before_gate != len(pool):
        note_source("03串版增量门",
                    f"剔除串版/无增量{_before_gate - len(pool)}条")
    # 03 通用闸门（2026-12-31）：国内联赛/非NBA/战报旧闻在候选池就拦，
    # 交易事实重分类（送往/换来不挂「解约」），模板与 LLM 共用此清单
    _gated, _gate_drop = sec3_final_gates(
        [dict(it, score=sc, _pool_label=lb) for sc, lb, it in pool], data)
    pool = [(it.get("score", 30), it.pop("_pool_label"), it) for it in _gated]
    if _gate_drop:
        note_source("03通用闸门", "；".join(f"{r}:{h}" for r, h in _gate_drop[:8]))
    # 跨板块去重预过滤（审计编辑层4）：04 已有同一球员同一核心事件，
    # 或杨瀚森背景人物（克林根/罗威伤退）将并入04时，03 不再重复占格，
    # 候选池可补位。04 背景引用只作合并，不另成一条03。
    _sec4_events = set()
    for _ci in data.get("chinese_players") or []:
        _txt = f"{_ci.get('headline', '')} {_ci.get('summary_cn', '')}"
        _sec4_events.add((_ci.get("player"),
                          _core_event_group(_ci.get("event"), _txt)))
    _yang = data.get("yang") or {}
    if _yang.get("assignment"):
        _sec4_events.add(("杨瀚森", "去留"))
    if _yang.get("has_news") or _yang.get("assignment"):
        _sec4_events.update({("克林根", "伤情"), ("罗威", "伤情")})
    def _in_sec4(item):
        _txt = f"{item.get('headline', '')} {item.get('description', '')}"
        _grp = _core_event_group(item.get("event"), _txt)
        # 中国球员不在 NBA 译名表里，须按04名单姓名直接命中
        return any((person, _grp) in _sec4_events
                   for person in _item_persons(item)) or any(
            player and player in _txt and grp == _grp
            for player, grp in _sec4_events)
    _before_cross = len(pool)
    pool = [(sc, lb, it) for sc, lb, it in pool if not _in_sec4(it)]
    if _before_cross != len(pool):
        note_source("跨板块去重",
                    f"03剔除04已覆盖事件{_before_cross - len(pool)}条")
    # 大事保位：伤情核磁/里程碑/交易申请/重伤/解约在选条排序里
    # 再加一档，确保话题帖封顶后仍排在它们后面
    pool = [(sc + 15 if (it.get("event") in (
        "伤情", "里程碑", "交易申请", "重伤", "解约")
        and re.search(r"核磁|MRI|里程碑|突破\d{4,5}分|20000分|"
                      r"申请交易|赛季报销|伤退",
                      it.get("headline", ""))) else sc, lb, it)
        for sc, lb, it in pool]
    # 周最佳/官方榜单 + Shams长伤停保位（2026-12-29 两者被漏）
    pool = [(sc + 15 if (
        (it.get("event") == "官方榜单"
         and re.search(r"(?:周最佳|月最佳).{0,8}(?:出炉|公布|当选|球员)|"
                       r"(?:出炉|公布).{0,8}(?:周最佳|月最佳)",
                       it.get("headline", "")))
        or (it.get("event") in ("伤情", "明日缺阵")
            and re.search(r"(?:缺席|缺阵|伤停|休战).{0,14}"
                          r"(?:[3-9]|\d{2,})\s*(?:[-~至]\s*\d+\s*)?周|"
                          r"(?:缺席|缺阵|伤停).{0,10}\d+\s*个月",
                          it.get("headline", ""))))
        else sc, lb, it) for sc, lb, it in pool]
    # 解约官宣后旧传闻过期：同人已有官方裁掉/终止合同，假设式
    # 「若达成解约/预计追求」条剔除，官宣版替换传闻版
    _official_waived = set()
    for _sc, _lb, _it in pool:
        _h = _it.get("headline", "")
        if re.search(r"官方.{0,10}(裁掉|终止|解约)|正式裁掉|"
                     r"官宣.{0,10}(裁掉|解约)", _h):
            _official_waived.update(_item_persons(_it))
    pool = [(sc + 12 if re.search(
        r"官方.{0,10}(裁掉|终止|解约)|正式裁掉|官宣.{0,10}(裁掉|解约)",
        it.get("headline", ""))
        else sc - 20 if re.search(
            r"若.{0,12}解约|预计.{0,12}(追求|解约)",
            it.get("headline", "")) else sc, lb, it)
        for sc, lb, it in pool]
    if _official_waived:
        pool = [(sc, lb, it) for sc, lb, it in pool
                if not (set(_item_persons(it)) & _official_waived
                        and re.search(r"若.{0,12}解约|预计.{0,12}(追求|解约)|"
                                      r"达成解约|解约传闻",
                                      it.get("headline", "")))]
    # 03 头条保障（2026-12-30 浓眉4换1 整期漏掉）：多源正文印证的重大
    # 交易合成一条头条，排最前；只抒情不交代事件的条目（「克莱和追梦
    # 先后离开勇士」）由事件本身替换。
    try:
        majors = major_event_items(data)
    except Exception as e:  # noqa: BLE001
        log(f"03头条保障失败：{e}")
        majors = []
    if majors:
        _before_ctx = len(pool)
        pool = [(sc, lb, it) for sc, lb, it in pool
                if not sec3_contextless(it, majors)]
        for _m in majors:
            pool.append((_m["score"], f"球队·{_m['label']}", _m))
        note_source("03头条保障",
                    "、".join(m["subhead"] for m in majors)
                    + (f"；替换抒情条{_before_ctx - len(pool) + len(majors)}条"
                       if _before_ctx - len(pool) + len(majors) else ""))
    pool.sort(key=lambda x: -x[0])
    selected, seen_who, seen_cluster = [], set(), set()
    injury_n = [0]  # 伤情限额≤2（中文池+伤病名单共用，2026-12-24占3条）
    espn_n = [0]  # ESPN新闻弱化：资讯位最多1条
    statement_n = [0]  # 言论类每期≤1且不进前三

    def _try_add(score, label, item):
        # 言论配额 + 官方话题不作头条：言论最多1条、位置至少第4；
        # NBA官方话题/表态帖即使分数高也不能排第一。
        if not item.get("_major") and (
                _sec3_is_statement(item) or label == "话题"):
            if statement_n[0] >= 1 or len(selected) < 3:
                return False
        if not selected and item.get("source") == "NBA官方" and (
                _sec3_is_statement(item) or item.get("kind") == "话题"
                or item.get("event") in ("表态", "话题")):
            return False
        if (item.get("source") == "ESPN"
                and item.get("event") != "排名格局" and espn_n[0] >= 1):
            return False
        _ev = item.get("event") or classify_event(
            item.get("headline", ""))[0]
        if _ev in ("伤情", "明日缺阵") and injury_n[0] >= 2:
            return False
        key = _cluster_key(item)
        if key[0] and key in seen_cluster:
            return False
        _rep = next((r for r in ("Stein", "Amick", "Shams", "Woj")
                     if r in item.get("headline", "")), "")
        _team = next((cn for cn in set(TEAM_CN.values())
                      if cn in item.get("headline", "")), "")
        if _rep and _team and ("rep", _rep, _team) in seen_cluster:
            return False
        # 同人判定看条目全部球员（旧版只看第一个，标题先提杨瀚森
        # 后提克林根时克林根伤退第二条就漏过去了，2026-12-28）
        persons = _item_persons(item)
        who = next((e for e in persons if e in seen_who), "")
        if who and any(e.get("_major") and who in (e.get("entities") or [])
                       for e in selected):
            # 已有重大事件头条的人物：反应帖/英文条/旧传闻不再并入或占位
            return False
        if who:
            # 同一人物多事件合并一条（浓眉20000分+交易升温，loomy
            # 合并写法）：新事件与已选条事件类型不同则并入正文，
            # 不占第二个名额、也不整条丢弃
            for entry in selected:
                _e_entities = entry.get("entities") or _entities_in(
                    entry.get("headline", ""))
                if who in _e_entities and entry.get("event") != item.get("event") \
                        and item.get("event") not in ("表态", "动态", "里程碑预警", "全明星"):
                    extra = sec3_merge_extra(item)
                    if extra and extra[:10] not in entry["template_text"]:
                        entry["template_text"] = re.sub(
                            r"。（来源：[^）]*）$",
                            f"；{extra.rstrip(chr(12290))}。" + (f"（来源：{display_source(entry.get('source') or '', section='sec3')}）" if display_source(entry.get('source') or '', section='sec3') else ""),
                            entry["template_text"])
                        entry["description"] = (
                            (entry.get("description") or "") + " "
                            + (item.get("description") or item.get("headline", ""))).strip()
                        entry["headline"] = (entry.get("headline", "")
                                             + "；" + item.get("headline", ""))
                    return True
            return False
        if key[0]:
            seen_cluster.add(key)
        if _rep and _team:
            seen_cluster.add(("rep", _rep, _team))
        seen_who.update(persons)
        entry = dict(item)
        _label = reconcile_sec3_label(item, label)
        _prefix = label.split("·")[0] if "·" in label else ""
        _label_full = f"{_prefix}·{_label}" if _prefix in ("球星", "球队") else _label
        # 03 写事实：正文有含主体、带数字的陈述句就用它替代标题复述
        _fact = sec3_fact_body(item)
        if _fact:
            item = dict(item, summary_cn=_fact)
            entry["summary_cn"] = _fact
            note_source("03正文事实句", f"{item.get('subhead') or item.get('headline', '')[:12]}")
        _tt = cn_media_names(_structured_sec3(_label_full, item))
        if has_english_residue(_tt):
            # 映射不了中文的英文条目不上版，回滚占位，候选池下一条补位
            seen_who.difference_update(persons)
            if key[0]:
                seen_cluster.discard(key)
            note_source("03英文条目剔除", f"{item.get('headline', '')[:20]}")
            return False
        entry.update({"label": _label, "label_full": _label_full,
                      "score": score, "template_text": _tt})
        selected.append(entry)
        if _sec3_is_statement(item) or label == "话题":
            statement_n[0] += 1
        if item.get("source") == "ESPN" and _ev != "排名格局":
            espn_n[0] += 1
        if _ev in ("伤情", "明日缺阵"):
            injury_n[0] += 1
        return True

    # 两遍选条：先非言论大事，言论类只能在第4位后补入（配额≤1）
    for _statement_pass in (False, True):
        for score, label, item in pool:
            if len(selected) >= target:
                break
            if _sec3_is_statement(item) != _statement_pass:
                continue
            _try_add(score, label, item)
    # 少场日排名暗流保位（loomy 03 固定一格，数据自算不注水）
    if _rank_item and n <= 4 and not any(
            x.get("event") == "排名格局" for x in selected):
        entry = dict(_rank_item)
        entry.update({"label_full": "球队·官宣",
                      "template_text": _structured_sec3("球队·官宣",
                                                         _rank_item)})
        if len(selected) >= target:
            selected[-1] = entry
        else:
            selected.append(entry)
    # 全传闻时换入一条官宣（池里有的话）
    if selected and all("传闻" in x["label_full"] for x in selected):
        _keep_persons = set()
        for _x in selected[:-1]:
            _keep_persons.update(_item_persons(_x))
        for score, label, item in pool:
            if (reconcile_sec3_label(item, label) == "官宣"
                    and not _sec3_is_statement(item)
                    and item not in [x for x in selected]
                    and not (set(_item_persons(item)) & _keep_persons)):
                entry = dict(item)
                _label = reconcile_sec3_label(item, label)
                entry.update({"label": _label, "label_full": _label,
                              "score": score,
                              "template_text": _structured_sec3(_label, item)})
                selected[-1] = entry
                break
    _topic_added = 0
    for x in topic_news[:budget["topic"]]:
        if len(selected) >= target or _topic_added >= 1:
            break
        if _sec3_cross_section_reason(x, finals,
                                      data.get("upcoming") or []) \
                or not _sec3_increment_ok(x):
            continue
        if _try_add(min(x.get("score", 20), 48), "话题", x):
            _topic_added += 1
    # 重大伤病（已评分过滤，最多 budget 条），总量不超 target
    if injuries:
        fresh = [i for i in injuries
                 if not any(i["player"] in x["template_text"]
                            for x in selected)]
        for inj in fresh[:max(0, min(budget["injuries"],
                                     2 - injury_n[0]))]:
            if len(selected) >= target:
                break
            ret = f"，预计{inj['return_date']}复出" if inj["return_date"] else ""
            reason = f"（{inj['reason']}）" if inj["reason"] else ""
            text = (f"{inj['player']}伤情：{inj['team']}"
                    f"{inj['status']}{reason}{ret}。")
            selected.append({
                "label_full": "伤病", "label": "伤病", "kind": "伤病",
                "subhead": f"{inj['player']}伤情",
                "headline": f"{inj['player']}{inj['status']}{reason}{ret}",
                "description": "", "source": "ESPN",
                "score": inj.get("score", 60), "event": "伤情",
                "when": inj.get("when"), "summary_cn": text,
                "template_text": text})
    selected = [x for x in selected
                if not has_english_residue(cn_media_names(x["template_text"]))]
    # 硬去重终检（同人最多1条）+ 候选池补位：排名保位/全传闻换入/
    # 伤病条等绕过 _try_add 的路径也在这里兜住
    selected, _dup_removed = dedupe_sec3_entries(selected)
    if _dup_removed:
        log(f"03 硬去重剔除同人重复 {_dup_removed} 条，候选池补位。")
    if len(selected) < target:
        seen_who = set()
        seen_cluster = set()
        injury_n[0] = sum(1 for x in selected
                          if x.get("event") in ("伤情", "明日缺阵"))
        espn_n[0] = sum(1 for x in selected
                        if x.get("source") == "ESPN"
                        and x.get("event") != "排名格局")
        statement_n[0] = sum(1 for x in selected
                             if _sec3_is_statement(x))
        for _x in selected:
            seen_who.update(_item_persons(_x))
            _k = _cluster_key(_x)
            if _k[0]:
                seen_cluster.add(_k)
        _have_head = {x.get("headline", "") for x in selected}
        for _statement_pass in (False, True):
            for score, label, item in pool:
                if len(selected) >= target:
                    break
                if _sec3_is_statement(item) != _statement_pass:
                    continue
                if item.get("headline", "") in _have_head:
                    continue
                if _try_add(score, label, item):
                    _have_head.add(item.get("headline", ""))
        selected, _ = dedupe_sec3_entries(selected)
    selected, _final_drop = sec3_final_gates(selected, data)
    if _final_drop:
        note_source("03终检剔除", "；".join(f"{r}:{h}" for r, h in _final_drop[:8]))
    for i, entry in enumerate(selected, 1):
        entry["item_id"] = f"s3-{i}"
    return selected[:target]


def season_leader_phrase(game):
    """预告场次球星场均（scoreboard leaders 的 displayValue 小数，
    如文班亚马31.6分）；整数/无数据返回空，不编造。"""
    best = None
    for side in ("away", "home"):
        for ld in ((game.get(side) or {}).get("stat_leaders") or {}).get("points") or []:
            disp = str(ld.get("display") or "")
            if re.fullmatch(r"\d+\.\d+", disp):
                cand = (float(disp), ld.get("name", ""), disp,
                        (game.get(side) or {}).get("cn", ""))
                if best is None or cand[0] > best[0]:
                    best = cand
    if not best or not best[1]:
        return ""
    # 同人篮板场均一并带（抓到才写）
    reb = ""
    for side in ("away", "home"):
        for ld in ((game.get(side) or {}).get("stat_leaders") or {}).get("rebounds") or []:
            if ld.get("name") == best[1] and re.fullmatch(
                    r"\d+\.\d+", str(ld.get("display") or "")):
                reb = f"{ld['display']}篮板"
    return f"{best[1]}本季场均{best[2]}分{reb}"


# ---------- 看点层（2026-12-30 loomy 对比：01/02/03 按故事线写） ----------
# loomy 12-30 期把「詹姆斯最老三双」「乌布雷绝杀」「浓眉4换1」作头条，
# 我们整期漏掉：01/02 只按得分排、不认纪录/绝杀/复出，03 只认标题、
# 交易事实只在正文里。看点层从赛果数据 + 当日中文标题/正文抽故事线，
# 01 标题/单场一句话、02 选人与写法、03 头条保障共用。只抽不编：
# 纪录/绝杀/复出须中文标题或正文明说且与当场球员数据对得上。

_HL_PRIORITY = {"纪录": 100, "绝杀": 95, "40+": 82, "三双": 76, "逆转": 72,
                "复出": 66, "封盖": 62, "连胜": 50, "连败": 50, "大胜": 40}


def collect_story_texts(report_date=None, star_news=None, trades=None):
    """看点素材：当日中文标题（直播吧/虎扑/新浪，缓存已抓不再联网）+
    资讯池正文。返回 [(text, source)]。只取战报日当天/前一日的条目，
    旧绝杀/旧纪录不进当日看点。"""
    out = []
    ref = report_date or datetime.now(BEIJING).date()
    for label, fn in (("直播吧", _fetch_zhibo8_titles),
                      ("虎扑", _fetch_hupu_titles),
                      ("新浪体育", _fetch_sina_titles)):
        try:
            titles = fn() or []
        except Exception:  # noqa: BLE001
            continue
        for row in titles:
            try:
                title, when = row[0], row[1]
            except (TypeError, IndexError):
                continue
            try:
                d = when.astimezone(BEIJING).date() if when else None
            except Exception:  # noqa: BLE001
                d = None
            if d is None or not (ref - timedelta(days=1) <= d <= ref):
                continue
            out.append((title, label))
    for bucket in ("star", "team"):
        for it in (star_news or {}).get(bucket) or []:
            out.append((f"{it.get('headline', '')}。{it.get('description', '')}",
                        it.get("source") or ""))
    for it in trades or []:
        out.append((f"{it.get('headline', '')}。{it.get('description', '')}",
                    it.get("source") or ""))
    return out


def standout_stats(r, max_extra=1):
    """「只体现亮眼数据」（2026-12-30 老梦：球星表现不用拿全部数据列
    流水账）：得分打头，再挑一两项真正亮眼的（三双三项、上双篮板/
    助攻、4+盖帽/抢断、0失误大号助攻），不列 3抢断/2篮板 之类整行。"""
    pts = r.get("points")
    if pts is None:
        return ""
    if r.get("triple_double"):
        bits = [f"{pts}分"]
        for k, u in (("rebounds", "篮板"), ("assists", "助攻")):
            if (r.get(k) or 0) >= 10:
                bits.append(f"{r[k]}{u}")
        for k, u in (("blocks", "盖帽"), ("steals", "抢断")):
            if (r.get(k) or 0) >= 10:
                bits.append(f"{r[k]}{u}")
        return "".join(bits) + "三双"
    extras = []
    cand = []
    if (r.get("blocks") or 0) >= 4:
        cand.append((r["blocks"] * 3, f"{r['blocks']}盖帽"))
    if (r.get("steals") or 0) >= 4:
        cand.append((r["steals"] * 3, f"{r['steals']}抢断"))
    if (r.get("rebounds") or 0) >= 10:
        cand.append((r["rebounds"], f"{r['rebounds']}篮板"))
    if (r.get("assists") or 0) >= 10:
        cand.append((r["assists"] + (3 if r.get("turnovers") == 0 else 0),
                     f"{r['assists']}助攻"
                     + ("0失误" if r.get("turnovers") == 0 else "")))
    cand.sort(key=lambda x: -x[0])
    extras = [c[1] for c in cand[:max_extra]]
    return f"{pts}分" + ("".join(extras) if extras else "")


def _game_of(lines_row_game, finals):
    return next((g for g in finals or [] if game_line(g) == lines_row_game),
                None)


def _hl(kind, game_key, text, head, player="", score=0, team=""):
    return {"kind": kind, "pri": _HL_PRIORITY.get(kind, 30) + score / 100.0,
            "game": game_key, "text": text, "head": head, "player": player,
            "team": team}


_COMMON_SHORT = {"詹姆斯", "约翰逊", "格林", "布朗", "戴维斯", "琼斯", "史密斯",
                 "威廉姆斯", "华盛顿", "米勒", "罗宾逊", "汤普森", "安德森",
                 "杰克逊", "哈里斯", "李", "王", "张"}


def _common_short_name(v):
    return len(v) <= 2 or v in _COMMON_SHORT


def _game_score_re(g):
    try:
        a, h = int(g["away"]["score"]), int(g["home"]["score"])
    except (KeyError, TypeError, ValueError):
        return None
    return re.compile(rf"(?<!\d)(?:{a}\s*[:：\-比]\s*{h}|{h}\s*[:：\-比]\s*{a})(?!\d)")


def story_highlights(data):
    """全部看点：[{kind, pri, game, text, head, player}]，按优先级降序。

    text 是单场一句话/02 用的事实短句，head 是 01/02 标题用的短语。
    纪录/绝杀/复出：中文标题或正文明说 + 球员属当场（姓名或别名命中）
    + 数据对得上（最老三双须数据三双）；40+/三双/封盖/逆转/连胜连败/
    大胜由数据自算。"""
    finals = data.get("finals") or []
    if not finals:
        return []
    standings = data.get("standings") or {}
    lines = player_lines(finals)
    texts = data.get("story_texts") or []
    out = []
    for g in finals:
        key = game_line(g)
        a, h = g["away"], g["home"]
        winner = a if a.get("winner") else h if h.get("winner") else None
        loser = (h if winner is a else a) if winner else None
        if not winner:
            continue
        rows = [r for r in lines.values()
                if r.get("game") == key and r.get("points") is not None]
        for r in rows:
            names = [v for v in _name_variants(r["name"]) if len(v) >= 2]
            teams = (a.get("cn") or "", h.get("cn") or "")
            score_re = _game_score_re(g)
            won = r.get("team") == winner["cn"]
            line = standout_stats(r)

            def _clauses(pat, gap=8, need_ctx=False, allow_common=False,
                         _names=names, _r=r):
                """返回命中的子句：球员名与关键词在同一子句、相距≤gap 字；
                常见短名/need_ctx 时整条须带本场球队或比分上下文。"""
                hits = []
                for txt, _s in texts:
                    ctx = (_r.get("team") and _r["team"] in txt) or any(
                        tm and tm in txt for tm in teams) or (
                        score_re and score_re.search(txt))
                    for cl in re.split(r"[，,。！!？?；;\n]", txt):
                        for v in _names:
                            if v not in cl:
                                continue
                            if (need_ctx or (_common_short_name(v)
                                             and not allow_common)) and not ctx:
                                continue
                            for m in re.finditer(pat, cl):
                                i = cl.find(v)
                                if abs(m.start() - i) <= gap + len(v):
                                    hits.append((cl, txt))
                                    break
                return hits
            # 纪录：「最老/最年长三双」「最年轻」须与该球员同子句（防弗拉格
            # 借詹姆斯的最老三双）；数据须三双
            # 同名球员里只有这一行是三双时，三双类说法可不带球队上下文
            _td_unique = r.get("triple_double") and not any(
                o is not r and o.get("triple_double") and o.get("name") == r["name"]
                for o in lines.values())
            if r.get("triple_double"):
                old_hit = _clauses(r"(?:最老|最年长)[^，。！!？?]{0,4}三双", gap=12,
                                   allow_common=_td_unique)
                young_hit = _clauses(r"最年轻", gap=30)
                # 生涯三双榜（12-30「历史三双榜：詹姆斯127个位居第五」）：
                # 原句明说才写，数字照抄原句
                rank_hit = None
                for cl, _txt in _clauses(r"三双榜|次三双|三双.{0,6}\d+个", gap=20,
                                         allow_common=_td_unique):
                    mm = re.search(r"(\d+)\s*(?:个|次)[^，。]{0,3}?(?:位居|排名|位列)?\s*(?:历史)?第([一二三四五六七八九十\d]+)", cl)
                    if mm:
                        rank_hit = mm
                        break
                if old_hit and not young_hit:
                    out.append(_hl("纪录", key,
                                   f"{r['name']}{line}，成为NBA历史最年长的三双球员",
                                   f"{r['name']}最老三双", r["name"], r["points"], team=r["team"]))
                    continue
                if young_hit:
                    out.append(_hl("纪录", key,
                                   f"{r['name']}{line}，刷新历史最年轻纪录",
                                   f"{r['name']}{r['points']}分三双破纪录",
                                   r["name"], r["points"], team=r["team"]))
                    continue
                if rank_hit:
                    n_td, rk = rank_hit.group(1), rank_hit.group(2)
                    out.append(_hl("纪录", key,
                                   f"{r['name']}{line}，生涯三双达到{n_td}次、历史第{rk}",
                                   f"{r['name']}第{n_td}次三双",
                                   r["name"], r["points"] - 20, team=r["team"]))
                    continue
            # 绝杀：胜方球员与「绝杀」同子句，且该条带本场两队之一/比分
            if won and loser:
                kills = [(cl, txt) for cl, txt in _clauses(r"绝杀", gap=16, need_ctx=True)
                         if not re.search(r"险遭|差点|被.{0,4}绝杀", cl)]
                if kills:
                    kills.sort(key=lambda x: -(("三分" in x[0]) + ("秒" in x[0])
                                               + (loser["cn"] in x[0])))
                    kill_cl, kill = kills[0]
                    _three = "三分" if re.search(r"三分[^，。]{0,3}绝杀|绝杀三分", kill_cl) else ""
                    _zhun = "准" if "准绝杀" in kill_cl else ""
                    _sec = re.search(r"(\d+(?:\.\d+)?)秒[^，。\s]{0,8}绝杀", kill_cl)
                    _when = (f"终场前{_sec.group(1)}秒"
                             if _sec and float(_sec.group(1)) <= 24 else "")
                    _comeback = (g.get("story") or {}).get("max_deficit_winner") or 0
                    _cb = f"{winner['cn']}{_comeback}分大逆转，" if _comeback >= 15 else ""
                    out.append(_hl("绝杀", key,
                                   f"{_cb}{r['name']}{_when}{_three}{_zhun}绝杀{loser['cn']}",
                                   f"{r['name']}{_zhun}绝杀{loser['cn']}", r["name"],
                                   r["points"], team=r["team"]))
                    continue
            # 复出：原文须明说「该球员」复出（名字紧邻复出，同子句）
            back = _clauses(r"迎来复出|复出首战|伤愈复出|复出的|复出", gap=3)
            back = [x for x in back if re.search(
                r"(?:复出的|伤愈复出的)\s*" + "|".join(re.escape(v) for v in names)
                + r"|(?:" + "|".join(re.escape(v) for v in names)
                + r")\s*(?:迎来|伤愈|今日|本场)?复出", x[0])]
            # 只缺一两场的「复出」不算看点（12-30 文班脚踝扭伤缺一场）
            _miss = []
            for txt, _s in texts:
                if any(v in txt for v in names):
                    for mm in re.finditer(r"(?:缺阵|缺席|伤停|休战)(\d+|一|两|二|三)场", txt):
                        g1 = mm.group(1)
                        _miss.append({"一": 1, "两": 2, "二": 2, "三": 3}.get(g1) or int(g1))
            if _miss and max(_miss) < 3:
                back = []
            if back and (r.get("points") or 0) >= 15:
                out.append(_hl("复出", key, f"复出的{r['name']}{line}",
                               f"{r['name']}复出{r['points']}分", r["name"],
                               r["points"], team=r["team"]))
            if (r.get("points") or 0) >= 40:
                out.append(_hl("40+", key, f"{r['name']}{line}",
                               f"{r['name']}{r['points']}分", r["name"],
                               r["points"], team=r["team"]))
            elif r.get("triple_double"):
                out.append(_hl("三双", key, f"{r['name']}{line}",
                               f"{r['name']}三双", r["name"], r["points"], team=r["team"]))
            elif (r.get("blocks") or 0) >= 6:
                out.append(_hl("封盖", key,
                               f"{r['name']}{r['points']}分{r['blocks']}盖帽",
                               f"{r['name']}{r['blocks']}帽", r["name"],
                               r["points"], team=r["team"]))
        st = g.get("story") or {}
        diff = margin(g) or 0
        if (st.get("max_deficit_winner") or 0) >= 15 and not any(
                x["kind"] == "绝杀" and x["game"] == key for x in out):
            out.append(_hl("逆转", key,
                           f"{winner['cn']}一度落后{st['max_deficit_winner']}分完成逆转",
                           f"{winner['cn']}{st['max_deficit_winner']}分大逆转"))
        w_n = (standings.get(winner["abbr"]) or {}).get("streak_n", 0)
        l_n = (standings.get(loser["abbr"]) or {}).get("streak_n", 0)
        if w_n >= 4:
            out.append(_hl("连胜", key, f"{winner['cn']}{w_n}连胜",
                           f"{winner['cn']}{w_n}连胜", score=w_n))
        if l_n <= -4:
            out.append(_hl("连败", key, f"{loser['cn']}吞下{-l_n}连败",
                           f"{loser['cn']}{-l_n}连败", score=-l_n))
        if diff >= 35:
            out.append(_hl("大胜", key, f"{winner['cn']}{diff}分狂胜{loser['cn']}",
                           f"{winner['cn']}{diff}分狂胜", score=diff))
    _rows = {(r["name"], r.get("game")): r for r in lines.values()}
    for x in out:
        if x["player"]:
            x["row"] = _rows.get((x["player"], x["game"]))
    out.sort(key=lambda x: -x["pri"])
    return out


def story_game_note(g, highlights, standings, mode="normal"):
    """单场一句话（看点版）：该场最大球员看点 + 赛果定性 + 连胜连败。
    无球员看点时用胜方领袖亮眼数据，杜绝「主场拿下XX」空话。"""
    key = game_line(g)
    a, h = g["away"], g["home"]
    winner = a if a.get("winner") else h if h.get("winner") else None
    loser = (h if winner is a else a) if winner else None
    diff = margin(g)
    if not winner or diff is None:
        return ""
    mine = [x for x in highlights if x["game"] == key]
    player_hl = [x for x in mine if x["player"]]
    team_hl = [x for x in mine if not x["player"]]
    st = g.get("story") or {}
    deficit = st.get("max_deficit_winner") or 0
    ot = bool(re.search(r"OT|加时", g.get("detail") or ""))
    # 去 AI 味（老梦 2027-01-01 17:51 批准 qu-ai-wei 规则）：比分行已写明
    # 分差，注记不再套「N分大胜/N分击退/N分险胜」；只留比分看不出的故事
    # （大逆转、加时），连胜连败照留
    if any(x["kind"] == "绝杀" for x in player_hl):
        result = ""  # 绝杀句已含逆转与对手
    elif deficit >= 15:
        result = f"{winner['cn']}一度落后{deficit}分逆转{loser['cn']}"
    elif ot:
        result = f"{winner['cn']}加时取胜"
    else:
        result = ""
    bits = []
    if player_hl:
        bits.append(player_hl[0]["text"])
        # 同场第二个球员看点（负方空砍40+等）只在多场日之外补
        if len(player_hl) > 1 and mode != "compact" and \
                player_hl[1]["kind"] in ("40+", "纪录", "三双"):
            bits.append(player_hl[1]["text"])
    else:
        lead = None
        lines = player_lines([g])
        rows = [r for r in lines.values() if r.get("team") == winner["cn"]
                and r.get("points") is not None]
        if rows:
            # I. 代表人物 = 全队最高分（2026-12-31 凯尔特人写塔图姆24、
            # 普理查德27更高）；综合分另选出的两双/三双者作为第二人补上，
            # 不再让非最高分者单独代表全队
            lead = max(rows, key=lambda r: (r.get("points") or 0,
                                            _composite_score(r)))
        if lead:
            bits.append(f"{lead['name']}{standout_stats(lead)}")
            comp = max(rows, key=lambda r: _composite_score(r))
            _dd = sum(1 for c in ("points", "rebounds", "assists")
                      if (comp.get(c) or 0) >= 10)
            if comp is not lead and _dd >= 2 and mode != "compact":
                bits.append(f"{comp['name']}{standout_stats(comp)}")
    if result:
        bits.append(result)
    streak = next((x["text"] for x in team_hl
                   if x["kind"] in ("连败", "连胜")), "")
    if streak and streak not in "，".join(bits):
        bits.append(streak)
    note = "，".join(b for b in bits if b)
    return note + "。" if note else ""


# 前四板块不要主标题（老梦 2027-01-01 16:48：「前四个板块都不需要主标题」；
# 16:32 先定「第一个板块不要加标题」）：有比赛日 01 赛果/02 球星/03 资讯/
# 04 中国球员一律不出板块级主标题。03 逐条「小标题：内容」是条目格式，保留；
# 05/06 与休战日四板块不变。
GAMEDAY_NO_HEADLINE_KEYS = ("sec1_headline", "sec2_headline",
                            "sec3_headline", "sec4_headline")


def sec4_headline_facts_into_body(head, paras):
    """04 去标题前把标题里独有的事实（发展联盟数据/下放/召回/未出场/
    其他球员数据）挪进正文，保证去掉标题不丢信息。"""
    head = (head or "").strip()
    if not head or not paras:
        return paras
    body = "".join(paras)
    missing = []
    for m in re.finditer(r"(\d+)分(\d+)板", head):
        if not (m.group(1) + "分" in body
                and re.search(m.group(2) + r"(?:个)?(?:篮板|板)", body)):
            missing.append(m.group(0))
    for m in re.finditer(r"([\u4e00-\u9fa5·]{2,8}?)(\d+)\+(\d+)", head):
        if m.group(1) not in body or m.group(2) not in body:
            missing.append(m.group(0))
    for kw in ("召回", "下放", "未出场", "复出临近"):
        if kw in head and kw not in body:
            missing.append(kw)
    if not missing:
        return paras
    paras = list(paras)
    idx = next((i for i, x in enumerate(paras) if "杨瀚森" in x), 0)
    m = re.match(r"(【[^】]+】\s*)(.*)", paras[idx], re.DOTALL)
    prefix, text = (m.group(1), m.group(2)) if m else ("", paras[idx])
    paras[idx] = f"{prefix}{head.rstrip('。')}。{text}"
    note_source("04标题事实并入正文", "、".join(missing)[:24])
    return paras


def strip_gameday_headlines(nar, finals, parsed=None):
    """有比赛日清空 01–04 主标题；模型写了记诊断。"""
    if not finals:
        return nar
    for _i, _k in enumerate(GAMEDAY_NO_HEADLINE_KEYS, 1):
        _v = (parsed or {}).get(_k)
        if isinstance(_v, str) and _v.strip():
            note_source(f"0{_i}标题丢弃", _v.strip()[:20])
        nar[_k] = ""
    return nar


def story_sec1_headline(highlights):
    """01 标题按当晚最大看点（loomy「东契奇40分湖人胜，詹姆斯最老三双」）：
    取优先级最高的两个不同场次/不同类型的球员看点。"""
    heads, games, kinds, heads_p = [], set(), set(), []
    for x in highlights:
        if not x["player"] or x["game"] in games:
            continue
        if x["kind"] in kinds and x["kind"] not in ("纪录",):
            continue
        _phrase = x["head"].replace(x["player"], "", 1)
        if any(_phrase == h.replace(p, "", 1) for h, p in heads_p):
            continue
        heads_p.append((x["head"], x["player"]))
        heads.append(x["head"])
        games.add(x["game"])
        kinds.add(x["kind"])
        if len(heads) >= 2:
            break
    return "，".join(heads)


def sec2_story_players(scorers, highlights, n_games):
    """02 选人（看点优先、弹性 4–8 人）：纪录/绝杀/40+/三双/封盖/复出
    球员必进（三双不论得分），其余按综合分补到上限；不足就少写，
    不再有 7 人下限整段回退模板。"""
    cap = 8 if n_games >= 9 else 7 if n_games >= 5 else 6
    # 亮眼门槛球员全部入选（上限放宽到人数，2027-01-01 漏里夫斯33分）
    cap = max(cap, sum(1 for r in scorers or [] if is_standout_row(r)))
    by_key = {(r["name"], r.get("game")): r for r in scorers or []}
    order = []
    for x in highlights:
        k = (x["player"], x["game"])
        if x["player"] and k not in order:
            if k not in by_key and x.get("row"):
                by_key[k] = x["row"]
            if k in by_key:
                order.append(k)
    for r in scorers or []:
        k = (r["name"], r.get("game"))
        if k not in order:
            order.append(k)
    return [by_key[k] for k in order[:cap]]


def _sec2_hl_tag(hl):
    """02 球员看点短语（纪录/绝杀/复出），沿用旧模板口径。"""
    if not hl:
        return ""
    if hl["kind"] == "纪录":
        return "，" + hl["text"].split("，", 1)[-1]
    if hl["kind"] == "绝杀":
        _m = re.search(r"(终场前[\d.]+秒)?(三分)?(准)?绝杀", hl["text"])
        return (f"，{(_m.group(1) or '')}命中{(_m.group(2) or '')}"
                f"{(_m.group(3) or '')}绝杀") if _m else ""
    if hl["kind"] == "复出":
        return "，复出即有好表现"
    return ""


def _sec2_result_clause(team, g, k=0, short=False):
    """02 把比分放进句意（不再每人挂「（A 1:2 B）」括号）：胜方写分差与
    对手，负方写输给谁。数字全来自比分。"""
    if not g:
        return ""
    a, h = g["away"], g["home"]
    me = a if a.get("cn") == team else h if h.get("cn") == team else None
    if me is None:
        return ""
    opp = h if me is a else a
    diff = margin(g)
    if me.get("winner") and diff and short:
        return (f"{diff}分赢了{opp['cn']}", f"赢了{opp['cn']}{diff}分")[k % 2]
    if me.get("winner") and diff:
        forms = (f"{team}{diff}分赢{opp['cn']}",
                 f"{team}赢了{opp['cn']}{diff}分",
                 f"{team}{diff}分拿下{opp['cn']}")
        return forms[k % len(forms)]
    if opp.get("winner"):
        return (f"{team}输给{opp['cn']}", f"{team}不敌{opp['cn']}")[k % 2]
    return ""


def natural_sec2_paragraph(rows, hl_by_player, finals, seen_games=None):
    """02 模板正文（去 AI 味，老梦 2027-01-01 17:51 批准 qu-ai-wei 规则）：
    不再用「另一边/再看/此外」串联、不再每句「X的Y拿下N分（比分）」；
    同队同场合成一句，比分进句意且每场只交代一次，同分的纯得分球员
    合写，句子长短交错。事实口径不变：只写亮眼数据、每人句内带队名。"""
    by_line = {game_line(g): g for g in finals or []}
    all_pts = [r.get("points") or 0 for r in player_lines(finals or []).values()]
    day_max = max(all_pts) if all_pts else None
    top_unique = day_max is not None and all_pts.count(day_max) == 1
    groups = []
    for r in rows:
        key = (r.get("team"), r.get("game"))
        for grp in groups:
            if grp["key"] == key:
                grp["rows"].append(r)
                break
        else:
            groups.append({"key": key, "rows": [r]})

    def _stat(r):
        return standout_stats(r)

    def _tag(r):
        return _sec2_hl_tag(hl_by_player.get((r["name"], r.get("game"))))

    def _won(team, game):
        g = by_line.get(game)
        if not g:
            return None
        me = g["away"] if g["away"].get("cn") == team else g["home"]
        return bool(me.get("winner"))

    def _plain(grp):
        if len(grp["rows"]) != 1:
            return False
        r = grp["rows"][0]
        return (_stat(r) == f"{r.get('points')}分" and not _tag(r)
                and not (top_unique and r.get("points") == day_max)
                and _won(r.get("team"), r.get("game")) is not False)

    seen_games = set(seen_games or ())
    sents, k, m = [], 0, 0
    used = set()
    for gi, grp in enumerate(groups):
        if gi in used:
            continue
        team, game = grp["key"]
        ps = grp["rows"]
        # 同分纯得分球员合写：「掘金默里、老鹰沃克都是32分。」
        if _plain(grp):
            mate = next((j for j in range(gi + 1, len(groups))
                         if j not in used and _plain(groups[j])
                         and groups[j]["rows"][0].get("points")
                         == ps[0].get("points")
                         and groups[j]["key"][1] not in seen_games
                         and game not in seen_games), None)
            if mate is not None:
                r2 = groups[mate]["rows"][0]
                used.add(mate)
                seen_games.update({game, r2.get("game")})
                sents.append(f"{team}{ps[0]['name']}、{r2['team']}"
                             f"{r2['name']}都是{ps[0]['points']}分")
                continue
        won = _won(team, game)
        res = ""
        if game and game not in seen_games:
            res = _sec2_result_clause(team, by_line.get(game), k)
            seen_games.add(game)
        p1 = ps[0]
        if len(ps) >= 2:
            tail = ""
            for j, r in enumerate(ps[1:]):
                _v = ("补了" if j == 0 and (r.get("points") or 0) >= 20
                      else "还有")
                tail += f"，{r['name']}{_v}{_stat(r)}{_tag(r)}"
            if won is False:
                lead = res or f"{team}输了球"
                sents.append(f"{lead}，{p1['name']}{_stat(p1)}{_tag(p1)}{tail}")
            elif res and m % 2 == 0:
                _short = _sec2_result_clause(team, by_line.get(game), m // 2,
                                             short=True)
                sents.append(f"{team}这边{p1['name']}{_stat(p1)}{_tag(p1)}"
                             f"{tail}，{_short}")
            elif res:
                sents.append(f"{res}，{p1['name']}{_stat(p1)}{_tag(p1)}{tail}")
            else:
                sents.append(f"{team}这边{p1['name']}{_stat(p1)}{_tag(p1)}{tail}")
            m += 1
        elif won is False:
            verb = "空砍" if (p1.get("points") or 0) >= 35 else (
                "还是拿下" if not res else "拿下")
            lead = res or f"{team}输了球"
            sents.append(f"{lead}，{p1['name']}{verb}{_stat(p1)}{_tag(p1)}")
        elif top_unique and p1.get("points") == day_max:
            sents.append(f"{p1['name']}砍下当天最高的{_stat(p1)}{_tag(p1)}"
                         + (f"，{res}" if res else f"，{team}拿下比赛"))
        elif res and k % 2:
            sents.append(f"{res}，{p1['name']}拿下{_stat(p1)}{_tag(p1)}")
        elif res:
            sents.append(f"{p1['name']}{_stat(p1)}{_tag(p1)}，{res}")
        else:
            sents.append(f"{team}{p1['name']}{_stat(p1)}{_tag(p1)}")
        k += 1
    return fix_verb_stack("。".join(sents) + "。") if sents else ""


def story_sec2(scorers, highlights, finals):
    """02 模板（看点版）：每人只写亮眼数据 + 看点短语，一段密排。"""
    rows = sec2_story_players(scorers, highlights, len(finals or []))
    if not rows:
        return "", []
    hl_by_player = {}
    for x in highlights:
        k = (x["player"], x["game"])
        if x["player"] and k not in hl_by_player:
            hl_by_player[k] = x
    para = natural_sec2_paragraph(rows, hl_by_player, finals)
    forty = [r for r in rows if (r.get("points") or 0) >= 40]
    triples = [r for r in rows if r.get("triple_double")]
    head_bits = []
    if len(forty) >= 2:
        head_bits.append("、".join(r["name"] for r in forty[:3])
                         + f"同砍{forty[0]['points']}分"
                         if len({r['points'] for r in forty[:3]}) == 1
                         else "、".join(f"{r['name']}{r['points']}分"
                                       for r in forty[:2]))
    elif forty:
        head_bits.append(f"{forty[0]['name']}{forty[0]['points']}分")
    else:
        _top = max((r.get("points") or 0) for r in rows)
        _tied = [r["name"] for r in rows if (r.get("points") or 0) == _top]
        if len(_tied) >= 2:
            head_bits.append(f"{'、'.join(_tied[:3])}同砍{_top}分")
    _t = [r for r in triples if r["name"] not in "".join(head_bits)]
    if _t:
        head_bits.append(f"{'、'.join(r['name'] for r in _t[:2])}三双")
    head = "，".join(head_bits[:2]) or (
        f"{rows[0]['name']}{rows[0]['points']}分领衔")
    return head, [para]


# 03 头条保障：重大交易事实往往只在正文里（12-30 浓眉4换1：中文标题全是
# 反应帖「解说：勇士干了票大的」，ESPN 英文条被英文剔除，事件整条消失）
_TRADE_FACT_RE = re.compile(
    r"([\u4e00-\u9fa5]{2,6}?)(?:队)?将([^，。；]{2,24}?)"
    # 2027-01-01：直播吧正文写「奇才将浓眉交易至勇士，换回…」，旧式只认
    # 「送往」，当日官宣整条漏掉
    r"(?:送(?:往|至|到)|交易(?:至|到|给))"
    r"([\u4e00-\u9fa5]{2,6}?)(?:队)?[，,]\s*(?:换来|换回|得到)([^。；]{4,90})")

# 交易故事线信号（2027-01-01 浓眉官宣：中文标题全是「官方告别追梦」
# 「新援加盟发布会」「在交易中还给了现金补偿」，没有一条标题写交易事实，
# 事实只在正文里）。正向门槛：标题带交易语境 + NBA 球队/球员实体，
# 再抓正文找「A将X交易至B，换回…」事实句，多条印证才成头条。
_TRADE_STORY_RE = re.compile(
    r"交易|新援|加盟|告别|买断|首秀|现金补偿|官宣|迎来")


def trade_storyline_items(report_date=None, hours=36, limit=10):
    """中文源交易故事线候选：返回带正文的 item（仅供 major_event_items
    聚合，不直接进 03 选条池）。失败静默返回 []。"""
    anchor = _anchor_dt(report_date)
    cutoff = anchor - timedelta(hours=hours)
    teams = set(TEAM_CN.values())
    players = set(PLAYER_CN.values())
    cands, seen = [], set()
    for source, fn in (("新浪体育", _fetch_sina_titles),
                       ("直播吧", _fetch_zhibo8_titles),
                       ("虎扑", _fetch_hupu_titles)):
        try:
            titles = fn() or []
        except Exception:  # noqa: BLE001
            continue
        for _t in titles:
            title, when, link = _t[:3]
            if not link or when < cutoff or when > anchor + timedelta(hours=12):
                continue
            if not _TRADE_STORY_RE.search(title) or _SINA_NON_NBA.search(title):
                continue
            ents = _entities_in(title)
            if not any(e in teams or e in players for e in ents):
                continue
            k = _title_key(title)
            if k in seen:
                continue
            seen.add(k)
            cands.append({"headline": title, "when": when, "link": link,
                          "source": source, "description": "",
                          "label": "官宣", "kind": "球队", "event": "交易",
                          "score": 0, "summary_cn": title})
    if not cands:
        return []
    # 完成信号优先（官方/官宣/新援/发布会/在交易中），当日新标题优先，
    # 反应帖、构想帖靠后；只抓前 limit 条正文
    _newest = max(c["when"] for c in cands)

    def _rank(c):
        h = c["headline"]
        sc = 3 * len(re.findall(r"官方|官宣|正式|新援|发布会|在这笔交易中|在交易中", h))
        sc += min(len([e for e in _entities_in(h) if e in teams or e in players]), 3)
        sc += 2 if c["when"] >= _newest - timedelta(hours=12) else 0
        sc -= 4 if re.search(r"构想|如果|若|[？?]|模拟", h) else 0
        return -sc
    cands = sorted(cands, key=_rank)[:limit]
    try:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=5) as ex:
            bodies = list(ex.map(
                lambda i: fetch_article_body(i["link"], timeout=6), cands))
    except Exception as e:  # noqa: BLE001
        log(f"交易故事线正文抓取失败：{e}")
        return []
    out = []
    for item, body in zip(cands, bodies):
        m = _TRADE_FACT_RE.search(body or "")
        if not m:
            continue
        frm, to = m.group(1).strip(), m.group(3).strip()
        if frm in teams and to in teams:
            item["description"] = body
            out.append(item)
    if out:
        note_source("交易故事线", f"{len(out)}条正文写明交易事实："
                    + "、".join(i["headline"][:14] for i in out[:4]))
    return out


def _short_player_cn(full):
    """「十届NBA全明星安东尼·戴维斯」→ 常用译名/外号（浓眉）。"""
    ents = [e for e in _entities_in(full or "") if e in set(PLAYER_CN.values())]
    if not ents:
        return re.sub(r"^.*?([\u4e00-\u9fa5]{2,6}(?:·[\u4e00-\u9fa5]{2,6})?)$",
                      r"\1", full or "")
    cn = ents[0]
    nick = {"戴维斯": "浓眉", "格林": "追梦"}.get(cn)
    return nick or cn


def major_event_items(data):
    """多源印证的重大交易事件 → 合成 03 头条条目（≥2 个中文源正文
    写明同一交易）。官宣与否看正文是否有官方宣布字样；否则按传闻
    标注（代码会补「待官宣」）。返回 [item]。"""
    pool = []
    sn = data.get("star_news") or {}
    for bucket in ("star", "team"):
        pool += sn.get(bucket) or []
    pool += data.get("trades") or []
    pool += sn.get("trade_story") or []
    groups = {}
    for it in pool:
        text = f"{it.get('headline', '')}。{it.get('description', '')}"
        m = _TRADE_FACT_RE.search(text)
        if not m:
            continue
        frm, player, to, assets = (x.strip() for x in m.groups())
        if frm not in set(TEAM_CN.values()) or to not in set(TEAM_CN.values()):
            continue
        k = (frm, to, _short_player_cn(player))
        g = groups.setdefault(k, {"items": [], "sources": set(), "m": m,
                                  "text": text})
        g["items"].append(it)
        for s in re.split(r"[、,，]", it.get("source") or ""):
            if s and not s.startswith("ESPN"):
                g["sources"].add(s)
    out = []
    for (frm, to, short), g in groups.items():
        if len(g["sources"]) < 2 and len(g["items"]) < 3:
            continue
        m = g["m"]
        player = cn_names_in_text(m.group(2)).strip()
        assets = cn_names_in_text(m.group(4)).strip(" ，。")
        n_assets = len([x for x in re.split(r"、|和|以及|及", assets) if x.strip()])
        alltext = " ".join(f"{i.get('headline', '')} {i.get('description', '')}"
                           for i in g["items"])
        official = bool(re.search(
            rf"(?:{frm}|{to})(?:队)?官方(?:宣布|确认|消息)|交易.{{0,6}}正式完成|"
            r"官宣.{0,6}交易|交易.{0,4}官宣|正式官宣",
            alltext))
        shams = "沙姆斯" if re.search(r"Shams|沙姆斯", alltext) else ""
        body = (f"{frm}将{player}送往{to}，换来{assets}")
        if shams and not official:
            body = f"据名记{shams}报道，{body}"
        subhead = (f"{short}{n_assets}换1赴{to}" if 2 <= n_assets <= 6
                   else f"{short}被交易至{to}")
        persons = []
        for txt in (player, assets):
            persons += [e for e in _entities_in(txt)
                        if e in set(PLAYER_CN.values())]
        srcs = sorted(g["sources"], key=lambda s: (s != "新浪体育", s))
        out.append({
            "label": "官宣" if official else "传闻", "kind": "球队",
            "headline": f"{subhead}：{body}", "description": body,
            "summary_cn": body, "subhead": subhead, "event": "交易",
            "source": "、".join(srcs[:2]), "score": 300,
            "entities": persons + [frm, to], "when": None,
            "_major": True, "facts": {"status": "官宣" if official else "传闻"},
        })
    return out


_SEC3_CONTEXTLESS = re.compile(
    r"先后离开|只剩.{1,6}(?:一人|留守)|一个时代|告别|最后一舞|回顾|生涯回顾|"
    r"再见|致敬|感谢.{0,6}付出")


def sec3_contextless(item, majors):
    """不交代事件本身、只写感慨/回顾的条目（「克莱和追梦先后离开勇士
    如今只剩库里一人留守」）：同期有重大事件头条且人物/球队重叠时，
    由事件本身替换，不再单独占位。"""
    if not majors:
        return False
    h = item.get("headline", "")
    if not _SEC3_CONTEXTLESS.search(h):
        return False
    ents = set(_entities_in(h)) | set(_item_persons(item))
    return any(ents & set(m.get("entities") or []) for m in majors) or any(
        a in h for m in majors for a in ("追梦", "浓眉"))


def sec3_merge_extra(item):
    """同人并入条的附加句（2027-01-01 布克条拼进「记者，昨日没有当场驱逐
    布克 这让76人输掉了比赛」）：只用正文事实句，或本身是干净陈述句的
    标题；感叹/问句/「记者：」式言论标题与英文残留一律不并入文字。"""
    fact = sec3_fact_body(item)
    if fact and not has_english_residue(fact):
        return cn_media_names(fact)
    head = (item.get("headline") or "").strip()
    if (not head or is_titlebait(head) or re.search(r"[！!？?]", head)
            or re.match(r"^[^，。：:]{1,10}[：:]", head)
            or re.search(r"昨日|昨天|前一晚|上一场", head)):
        return ""
    extra = rewrite_cn(item.get("summary_cn", "") or head)
    extra = re.sub(r"^据[^，。：]{2,12}报道[，：:]", "", extra)
    extra = cn_media_names(extra)
    return "" if has_english_residue(extra) else extra


def sec3_fact_body(item):
    """03 写事实（2026-12-30）：正文里有含主体且带数字的陈述句就用
    正文句（「文班亚马以125万7681票当选票王」），而不是复述标题。
    取不到返回空串，调用方保留原写法。"""
    body = item.get("description") or ""
    if len(body) < 30 or item.get("_major"):
        return ""
    head = item.get("headline", "")
    ents = [e for e in (_entities_in(head) or []) if e]
    must = ents[:3] or [w for w in re.findall(r"[\u4e00-\u9fa5]{2,4}", head)[:2]]
    if not must:
        return ""
    for sent in re.split(r"(?<=[。！？!?])", body):
        s = _cn_clean(sent).strip(" 　")
        if not (14 <= len(s) <= 110):
            continue
        if re.search(r"[？?！!]|责任编辑|版权|点击|扫码|关注|下载|收听本文|问AI|发布于", s):
            continue
        if not any(k in s for k in must):
            continue
        if not re.search(r"\d", s):
            continue
        # 赛后数据句归 01/02，不进 03
        if re.search(r"\d+投\d+中|出战\d+分钟", s) and not re.search(
                r"历史|纪录|生涯|第\d+次|票", s):
            continue
        return s if s.endswith("。") else s + "。"
    return ""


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
    # 看点层（2026-12-30）：01 标题/单场一句话/02 选人共用
    try:
        highlights = story_highlights(data)
    except Exception as e:  # noqa: BLE001
        log(f"看点识别失败，退回旧写法：{e}")
        highlights = []
    data["_highlights"] = highlights
    # 看点球员（詹姆斯16分最老三双等低分看点）并入 scorers 末尾，
    # LLM 才拿得到其数据、02 得分对账才不会误判榜单外
    _have = {(r["name"], r.get("game")) for r in data.get("scorers") or []}
    for _x in highlights:
        _r = _x.get("row")
        if _x.get("player") and _r and (_r["name"], _r.get("game")) not in _have \
                and _x["kind"] in ("纪录", "绝杀", "三双", "复出", "40+", "封盖"):
            data.setdefault("scorers", []).append(_r)
            _have.add((_r["name"], _r.get("game")))
    close = [g for g in finals if (margin(g) or 99) <= 5]
    blowouts = [g for g in finals if (margin(g) or 0) >= 20]
    # scorers 按综合分排（审计10）；得分王口径仍取最高分者
    top = max(scorers, key=lambda x: x["points"]) if scorers else None
    _pts_sorted = sorted(scorers, key=lambda x: -x["points"])

    stale_note = ""
    if data["stale_days"]:
        stale_note = (f"（北京时间今天的比赛尚未打完，以下为最近一个比赛日"
                      f"美东{data['game_day'].month}月{data['game_day'].day}日的赛果）")
    elif data["pending"]:
        stale_note = f"（另有 {data['pending']} 场尚未结束，未计入本期）"

    # 一句话总结（无杨瀚森消息时不提他，不硬加）
    if n == 0:
        summary_bits = ["全联盟休战，联盟资讯与圣诞大战预告先行"]
    else:
        summary_bits = [f"一夜{n}场"]
        if top:
            summary_bits.append(f"{top['name']} {top['points']}分领跑全场")
        if close:
            summary_bits.append(f"{len(close)}场打到最后5分以内")
    if yang_has_news:
        if (data.get("yang") or {}).get("gleague"):
            _g = data["yang"]["gleague"]["stats"]
            summary_bits.append(f"杨瀚森发展联盟砍{_g.get('PTS', '?')}分"
                                + ("后被召回" if (data.get("yang") or {}).get(
                                    "assignment") == "召回" else ""))
        elif (data.get("yang") or {}).get("assignment") == "下放":
            summary_bits.append("杨瀚森被下放发展联盟")
        elif (data.get("yang") or {}).get("assignment") == "召回":
            summary_bits.append("杨瀚森被召回开拓者")
        elif "未出场" in yang or "未进入" in yang:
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
        sec1_head = "今日无比赛：联盟休战，资讯先行"
        sec1_intro = ("这个比赛日全联盟没有安排比赛，"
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
            _ot = any("OT" in (g.get("detail") or "")
                      or "加时" in (g.get("detail") or "")
                      for g in finals
                      if hot[0][1] in (g["away"]["cn"], g["home"]["cn"]))
            head_bits.append(f"{hot[0][1]}{'加时' if _ot else ''}"
                             f"{hot[0][0]}连胜")
        if len(cold) >= 2 and cold[0][0] == cold[1][0]:
            head_bits.append(
                f"{cold[0][1]}{cold[1][1]}{-cold[0][0]}连败")
        elif cold:
            head_bits.append(f"{cold[0][1]}{-cold[0][0]}连败")
        # 单点抓人标题（loomy「弗拉格29+8+7，独行侠客场擒勇士」）：
        # 少场日或球星全面爆发时不用流水账罗列全部比赛
        _star_head = ""
        if scorers and n <= 6:
            _win_cns = {g["away"]["cn"] if g["away"]["winner"]
                        else g["home"]["cn"] for g in finals}
            _win_scorers = [x for x in scorers if x["team"] in _win_cns]
            _best = max(_win_scorers or scorers,
                        key=lambda x: x.get("composite", 0))
            _line = "+".join(str(_best[k]) for k in
                             ("points", "rebounds", "assists")
                             if _best.get(k) is not None)
            _g = next((g for g in finals
                       if _best["team"] in (g["away"]["cn"], g["home"]["cn"])),
                      None)
            if _g and _best["points"] >= 28 and "+" in _line:
                _won = ((_g["away"]["winner"] and _best["team"] == _g["away"]["cn"])
                        or (_g["home"]["winner"] and _best["team"] == _g["home"]["cn"]))
                _opp = (_g["home"]["cn"] if _best["team"] == _g["away"]["cn"]
                        else _g["away"]["cn"])
                _venue = "客场" if _best["team"] == _g["away"]["cn"] else "主场"
                if _won:
                    _star_head = (f"{_best['name']}{_line}，"
                                  f"{_best['team']}{_venue}擒{_opp}")
                elif _best["points"] >= 40:
                    _star_head = f"{_best['name']}空砍{_best['points']}分，{_best['team']}惜败{_opp}"
        if _star_head and not (hot and hot[0][0] >= 8):
            sec1_head = _star_head
        elif head_bits:
            sec1_head = "，".join(head_bits[:2])
        else:
            sec1_head = f"一夜{n}场"
            if top:
                sec1_head += f"：{top['name']} {top['points']}分最高"
            if close:
                g = min(close, key=lambda x: margin(x) or 99)
                sec1_head += (f"，{g['away']['cn']}与{g['home']['cn']}"
                              f"只差{margin(g)}分")
        # 看点优先（2026-12-30 loomy「东契奇40分湖人胜，詹姆斯最老三双」）：
        # 纪录>绝杀>40+>三双>逆转>复出；无球员看点才用连胜/险胜旧写法
        _story_head = story_sec1_headline(highlights)
        if _story_head:
            _streak_hl = next((x["head"] for x in highlights
                               if x["kind"] in ("连败", "连胜")
                               and x["pri"] >= 58), "")
            sec1_head = _story_head
            if _streak_hl and _story_head.count("，") < 1:
                sec1_head += "，" + _streak_hl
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
        if len(_pts_sorted) >= 2 and _pts_sorted[1]["points"] == top["points"]:
            _tied = [x["name"] for x in _pts_sorted if x["points"] == top["points"]]
            sec2_head = (f"{'、'.join(_tied[:3])}同砍{top['points']}分")
            if len(_pts_sorted) > len(_tied):
                _nxt = _pts_sorted[len(_tied)]
                sec2_head = (f"{_nxt['name']}{_nxt['points']}分，"
                             + sec2_head) if _nxt["points"] >= 35 else sec2_head
        elif top["points"] >= 40 and n >= 5 and top["team"] in {
                g["away"]["cn"] if g["away"]["winner"] else g["home"]["cn"]
                for g in finals}:
            sec2_head = f"{top['name']} {top['points']}分一夜封神"
        elif top["points"] >= 40:
            _win_best = max((x for x in scorers if x["team"] in {
                g["away"]["cn"] if g["away"]["winner"] else g["home"]["cn"]
                for g in finals}), key=lambda x: x.get("composite", 0),
                default=top)
            _wl = "+".join(str(_win_best[k]) for k in
                           ("points", "rebounds", "assists")
                           if _win_best.get(k) is not None)
            sec2_head = (f"{_win_best['name']}{_wl}，"
                         f"{top['name']}空砍{top['points']}分")
        elif False:
            sec2_head = (f"{top['name']}、{scorers[1]['name']}同砍"
                         f"{top['points']}分")
            if len(scorers) >= 3:
                sec2_head += f"，{scorers[2]['name']}{scorers[2]['points']}分紧随"
        elif len(_pts_sorted) >= 2:
            sec2_head = (f"{top['name']} {top['points']}分领跑，"
                         f"{_pts_sorted[1]['name']}{_pts_sorted[1]['points']}分紧随其后")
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
        verbs = ["砍下", "交出", "拿下", "贡献", "轰下", "揽下",
                 "打出", "送上"]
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
            if i == 0 and sc["name"] == top["name"]:
                return (f"当晚最高分属于{sc['team']}的{sc['name']}，"
                        f"{_fg}{verbs[0]}{line}{tag}{ctx}")
            _lead = ""  # 去 AI 味（2027-01-01）：不再用连接词串句
            _verb = ("空砍" if sc["team"] not in winner_cns
                     and sc["points"] >= 35 else verbs[i % len(verbs)])
            return (f"{_lead}{sc['team']}的{sc['name']}"
                    f"{_verb}{line}{tag}{ctx}")
        heroes = scorers[:layout_profile(n)["sec2_heroes"]]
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
        # 模板病句拦截：「空砍」与「轰下/砍下」等动词叠加（2026-12-28）
        para = fix_verb_stack(para)
        # 全面数据亮点：0失误的20+10、空砍定性（数据有才写）
        for sc in heroes:
            if (sc.get("turnovers") == 0 and sc["points"] >= 20
                    and (sc.get("assists") or 0) >= 10
                    and "0失误" not in para):
                para += (f"{sc['team']}的{sc['name']}送出{sc['assists']}次助攻"
                         f"且0失误。")
        # 密度补强：命中数（summary boxscore）与篮板/助攻王，数据有才写
        _lines = player_lines(finals)
        _reb = max((r for r in _lines.values() if r.get("rebounds")),
                   key=lambda r: r["rebounds"], default=None)
        if _reb and _reb["rebounds"] >= 12 and _reb["name"] not in para:
            para += f"篮板方面，{_reb['team']}的{_reb['name']}摘下{_reb['rebounds']}个篮板。"
        _bench = max(((g[s_].get("bench_points") or 0, g[s_]["cn"])
                      for g in finals for s_ in ("away", "home")),
                     default=(0, ""))
        if _bench[0] >= 50:
            para += f"{_bench[1]}替补合砍{_bench[0]}分。"
        if forty:
            para += f"全晚共有{len(forty)}人得分达到40分。"
        paras = [para]
        if n <= 4:
            # 少场日球星展开第二段：助攻/防守亮点，数据有才写，
            # 不拿话题帖凑密度（版面弹性化，2026-12-29）
            _extra = []
            _ast = max((r for r in _lines.values() if r.get("assists")),
                       key=lambda r: r["assists"], default=None)
            if _ast and _ast["assists"] >= 10:
                _extra.append(
                    f"组织端，{_ast['team']}的{_ast['name']}"
                    f"送出{_ast['assists']}次助攻领跑全场")
            _def = max((r for r in _lines.values()
                        if (r.get("blocks") or 0) + (r.get("steals") or 0)),
                       key=lambda r: (r.get("blocks") or 0)
                       + (r.get("steals") or 0), default=None)
            if _def and ((_def.get("blocks") or 0) >= 4
                         or (_def.get("steals") or 0) >= 4):
                _dbits = []
                if _def.get("blocks"):
                    _dbits.append(f"{_def['blocks']}次盖帽")
                if _def.get("steals"):
                    _dbits.append(f"{_def['steals']}次抢断")
                _extra.append(
                    f"防守端，{_def['team']}的{_def['name']}"
                    f"贡献{'、'.join(_dbits)}")
            _dbl = [r for r in _lines.values()
                    if (r.get("points") or 0) >= 10
                    and (r.get("rebounds") or 0) >= 10
                    and r["name"] not in para]
            if _dbl:
                _d = max(_dbl, key=lambda r: r["points"] + r["rebounds"])
                _extra.append(
                    f"{_d['team']}的{_d['name']}拿下{_d['points']}分"
                    f"{_d['rebounds']}篮板两双")
            if _extra:
                paras.append("；".join(_extra) + "。")
    elif n == 0 and star_news:
        star_in_sec2 = star_news[:4]
        sec2_head = "无比赛日，球星场外动态先看"
        paras = [s["summary_cn"] + ("（传闻）" if s["label"] == "传闻" else "")
                 for s in star_in_sec2]
    else:
        sec2_head = "球星数据未更新"
        paras = ["本比赛日球星数据接口未更新，暂时无法排出得分榜。"]

    # 02 看点版（2026-12-30 老梦：球星表现不用拿全部数据列流水账，只体现
    # 亮眼数据即可）：按看点挑 4–8 人，每人一两项亮眼数据
    if scorers and n:
        _h2, _p2 = story_sec2(scorers, highlights, finals)
        if _h2 and _p2:
            sec2_head, paras = _h2, _p2

    # 03 联盟资讯：代码选条（select_sec3_items 与 LLM 共用，审计12）
    trades, injuries = data["trades"], data["injuries"]
    _selected = select_sec3_items(data)
    sec3_items = [x["template_text"] for x in _selected]
    if not sec3_items:
        if trades is None and injuries is None and data.get("star_news") is None:
            sec3_items = ["新闻与伤病接口暂时不可用，本期省略这一板块内容。"]
        else:
            sec3_items = ["近两日无重要的球队与球星动态，联盟暂时风平浪静。"]
    subheads = [x.get("subhead") for x in _selected if x.get("subhead")]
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
        _assign = (data.get("yang") or {}).get("assignment") or (
            "下放" if "下放" in yang else
            "召回" if "召回" in yang else "")
        if (data.get("yang") or {}).get("gleague_headline"):
            sec4_head = data["yang"]["gleague_headline"]
        elif _assign == "下放":
            sec4_head = "杨瀚森被下放发展联盟"
        elif _assign == "召回":
            sec4_head = "杨瀚森被召回开拓者"
        elif yang_has_news and ("未出场" in yang or "未进入" in yang):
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
        _yctx = yang_cn_context(report_date)
        _yang_text = yang
        if (data.get("yang") or {}).get("gleague"):
            # 发展联盟出场数据优先：剔除待命措辞；中文源背景只收下放/
            # 召回事实，赛前预告（「混音今日再战天空力量」）赛后不上版
            _yang_text = strip_yang_standby(_yang_text)
            if not re.search(r"下放|召回|主帅|评价|称赞", _yctx or ""):
                _yctx = ""
        if _assign:
            # 下放/召回日禁待命备战覆盖：剔除待命句，下放信息打头
            _yang_text = re.sub(
                r"[^。；]*(?:随开拓者备战|进入大名单待命|待命备战)[^。；]*[。；]?",
                "", _yang_text)
            if _assign not in _yang_text:
                _at = (data.get("yang") or {}).get("assignment_title") or _yctx
                _remix = (data.get("yang") or {}).get("remix_next") or ""
                _yang_text = (assignment_sentence(_assign, _at)
                              + (_remix + "。" if _remix else "")
                              + _yang_text)
            _yctx = "" if _assign in _yang_text else _yctx
        if not yang_has_news and not _assign:
            # 无比赛日 loomy 结构：今日无比赛 + 上一场/主帅肯定语境
            # + 明日下一场（yang 文本已含下一场对手/时间/待命状态）
            _yang_text = f"开拓者今日无比赛。{yang}"
        if _yctx and _yctx[:10] not in yang:
            _ctx = rewrite_cn(_yctx).rstrip("。")
            if _sentence_count(_yang_text) < 3:
                _yang_text = (_yang_text.rstrip("。")
                              + f"；据中文源报道，{_ctx}。")
            else:
                # 已满3句：背景并入第一句作分句，保住下一场那句，
                # 不被 trim_sec4_paras 裁掉（克林根伤退背景曾这样丢）
                _parts = _yang_text.split("。", 1)
                _yang_text = (_parts[0] + f"；据中文源报道，{_ctx}。"
                              + (_parts[1] if len(_parts) > 1 else ""))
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
                f"【{chinese_group(i['league'], i.get('headline', '') + i['summary_cn'], player=i['player'])}】"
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
                 if q.get("lang") == "zh" and len(q.get("quote", "")) <= 75
                 and sec5_quote_relevant(q.get("quote", ""), finals,
                                         scorers, data.get("upcoming"))]
    # 2026-12-30 差距清单：点名当日球星的引语优先（背景能写清冲哪个人）
    _pl_names = {v for x in scorers for v in _name_variants(x["name"]) if len(v) >= 2}
    zh_quotes.sort(key=lambda q: 0 if any(v in q["quote"] for v in _pl_names) else 1)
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
            # 05 引语格式精简（去 AI 味，2027-01-01 17:51）：来源只写一次，
            # 不再「X在Y留下这句点评，这条评论拿到N亮」
            lights = (f"，{real_quote['lights']}亮"
                      + (f"{real_quote['replies']}回复"
                         if real_quote.get("replies") else "")
                      if real_quote.get("lights") else "")
            sec5_para = (f"{bg}。评论来自{_author_cn(real_quote['author'])}"
                         f"{lights}"
                         f"（来源：{real_quote['source']}，真实抓取的公开引述）。")
        elif real_quote.get("thread"):
            sec5_para = (f"这条评论出自{real_quote['source']}热帖"
                         f"《{real_quote['thread'][:40]}》，"
                         f"{_author_cn(real_quote['author'])}的回复被球迷顶上高亮"
                         f"（来源：{real_quote['source']}，真实抓取的公开引述）。")
        else:
            sec5_para = (f"{_author_cn(real_quote["author"])}在{real_quote['source']}"
                         "谈到本比赛日的比赛时留下这句"
                         f"（来源：{real_quote['source']}，真实抓取的公开引述）。")
        sec5_para += second_quote_sentence(
            [q for q in (data.get("quotes") or [])
             if sec5_quote_relevant(q.get("quote", ""), finals, scorers,
                                    data.get("upcoming"))],
            real_quote["author"], len(sec5_para),
            used_thread=real_quote.get("thread", ""),
            finals=finals, scorers=scorers)
    else:
        # 无合格真实引语撤05重编号（审计编辑层4，宁缺毋滥推广到05）：
        # 不再用编辑一句话凑版，命中不了当日球队/球员的引语不上。
        quote, sec5_para = None, None
    if sec5_para:
        sec5_para = scrub_display_sources(sec5_para)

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
            # 热门队 + 国内转播权重（审计10）
            for s in (g["away"], g["home"]):
                if s["cn"] in HOT_TEAMS_CN:
                    total += 6
            total += 4 * len(display_cn_tv(g))
            return total
        focus = max(upcoming, key=strength)
        when_word, _when_short = relative_day_word(report_date, upcoming)
        _up_date = upcoming_beijing_date(upcoming)
        _gap = ((_up_date - report_date).days
                if _up_date and report_date else 1)
        _is_xmas = bool(_up_date and (_up_date.month, _up_date.day) == (12, 26))
        if _gap >= 2:
            _rest = report_date + timedelta(days=1)
            sec6_head = (f"明日预告 · {_rest.month}月{_rest.day}日休战 · "
                         + ("圣诞大战" if _is_xmas else
                            f"{_up_date.month}月{_up_date.day}日")
                         + f"{len(upcoming)}场：{focus['home']['cn']}"
                           f"主场迎{focus['away']['cn']}")
        else:
            sec6_head = (f"{when_word}{len(upcoming)}场：{focus['home']['cn']}"
                         f"主场迎{focus['away']['cn']}")
            if _is_xmas:
                sec6_head = "圣诞大战" + sec6_head
        # 分析条（学 loomy 结构）：焦点战 / 二番战 / 连胜与连败 /
        # 全美直播，数据现成才写，抓不到不编（CCTV5 不写）。
        # 分析条学 loomy 三条整合：焦点战（含转播）/ 连胜与止颓
        # （对阵配对、双边势头、带开球时间）/ 腾讯或二番战。
        # 旧版焦点/连胜/全美/腾讯四条并列，信息碎且重复。
        sec6_bullets = []
        # loomy 休战日预告主题条：榜首对连败/分区前二/圣诞夜连场，
        # 带战绩与球星场均；主题条优先，通用焦点条补位
        _themed, _themed_games = [], set()
        for g in upcoming:
            _sts = [(standings.get(x["abbr"]) or {}, x) for x in (g["away"], g["home"])]
            _seed1 = next(((st, x) for st, x in _sts if st.get("seed") == 1), None)
            _cold = next(((st, x) for st, x in _sts
                          if (st.get("streak_n") or 0) <= -3), None)
            if _seed1 and _cold and _seed1[1] is not _cold[1]:
                _tm = re.search(r"(\d{2}:\d{2})", beijing_tipoff(g))
                _avg = season_leader_phrase(g)
                _themed.append(
                    f"榜首对连败：{_tm.group(1) if _tm else ''} "
                    f"{_cold[1]['cn']}（{standing_phrase(standings, _cold[1]['abbr'])}）"
                    f"{'主场迎战' if _cold[1] is g['home'] else '客场挑战'}"
                    f"{_seed1[0].get('conf', '')}第一{_seed1[1]['cn']}"
                    f"（{standing_phrase(standings, _seed1[1]['abbr'])}）"
                    + (f"，{_avg}" if _avg else "") + "。")
                _themed_games.add(id(g))
                break
        for g in upcoming:
            if id(g) in _themed_games:
                continue
            _seeds = [((standings.get(x["abbr"]) or {}), x)
                      for x in (g["away"], g["home"])]
            if (_seeds[0][0].get("conf")
                    and _seeds[0][0].get("conf") == _seeds[1][0].get("conf")
                    and {st.get("seed") for st, _x in _seeds} == {1, 2}):
                _tm = re.search(r"(\d{2}:\d{2})", beijing_tipoff(g))
                _avg = season_leader_phrase(g)
                _themed.append(
                    f"{_seeds[0][0]['conf']}前二对话："
                    f"{_tm.group(1) if _tm else ''} "
                    f"{g['away']['cn']}客战{g['home']['cn']}，"
                    f"{g['home']['cn']}目前{standing_phrase(standings, g['home']['abbr'])}，"
                    f"{g['away']['cn']}目前{standing_phrase(standings, g['away']['abbr'])}"
                    + (f"，{_avg}" if _avg else "") + "。")
                _themed_games.add(id(g))
                break
        if _is_xmas:
            _rest_games = [g for g in upcoming if id(g) not in _themed_games]
            if len(_rest_games) >= 2:
                _bits = []
                for g in _rest_games:
                    _tm = re.search(r"(\d{2}:\d{2})", beijing_tipoff(g))
                    _avg = season_leader_phrase(g)
                    _tv = display_cn_tv(g)
                    _bits.append(
                        f"{_tm.group(1) if _tm else ''} {g['home']['cn']}主场对"
                        f"{g['away']['cn']}"
                        + (f"（{'、'.join(_tv)}）" if _tv else "")
                        + (f"，{_avg}" if _avg else ""))
                _themed.append(
                    f"圣诞夜{'三连场' if len(_rest_games) == 3 else '连场'}："
                    + "；".join(_bits) + "。")
        sec6_bullets.extend(_themed)
        focus_bits = []
        for s_ in (focus["away"], focus["home"]):
            phrase = standing_phrase(standings, s_["abbr"])
            if phrase:
                focus_bits.append(f"{s_['cn']}目前{phrase}")
        tv_bits = []
        if focus.get("national_tv"):
            tv_bits.append("全美直播")  # 不带ABC/ESPN频道名
        for _ch in display_cn_tv(focus):
            tv_bits.append(_ch if _ch.endswith("直播") else f"{_ch}直播")
        if focus_bits:
            _stars = {"湖人": "东契奇", "勇士": "库里", "独行侠": "弗拉格",
                      "雷霆": "亚历山大", "活塞": "坎宁安", "掘金": "约基奇",
                      "凯尔特人": "塔图姆", "尼克斯": "布伦森",
                      "雄鹿": "字母哥", "太阳": "布克", "森林狼": "爱德华兹",
                      "马刺": "文班亚马", "火箭": "申京", "快船": "哈登"}
            _sa = _stars.get(focus["away"]["cn"])
            _sh = _stars.get(focus["home"]["cn"])
            # 球星对决经伤病名单过滤（审计10）：缺阵球星不写对决
            _injured = data.get("injured_names") or set()
            if _sa in _injured or _sh in _injured:
                _sa = _sh = None
            _duel = f"，{_sa}与{_sh}的对话是最大看点" if _sa and _sh else ""
            _both_strong = all(
                int((standings.get(x["abbr"]) or {}).get("wins") or 0) >= 15
                for x in (focus["away"], focus["home"]))
            if len(sec6_bullets) < 3 and id(focus) not in _themed_games:
                sec6_bullets.append(
                f"{'强强对话' if _both_strong else '焦点战'}："
                f"{beijing_tipoff(focus)}，"
                f"{focus['away']['cn']}客场挑战{focus['home']['cn']}"
                + (f"（{'、'.join(tv_bits)}）" if tv_bits else "")
                + "，" + "；".join(focus_bits) + _duel + "。")
            # 排名暗线：焦点队与身后球队胜场差 ≤1 时点明
            for _s in (focus["away"], focus["home"]):
                if len(sec6_bullets) >= 3:
                    break
                _st = standings.get(_s["abbr"]) or {}
                if not (_st.get("conf") and _st.get("seed") and _st.get("wins") is not None):
                    continue
                _below = [v for v in standings.values()
                          if v.get("conf") == _st["conf"]
                          and v.get("seed") == _st["seed"] + 1]
                if _below and _below[0].get("wins") is not None:
                    _gap = int(_st["wins"]) - int(_below[0]["wins"])
                    # 0胜场差是废话（2026-12-23），附加赛边界除外
                    if _gap == 1 or (_gap == 0 and _st["seed"] in (10, 11)):
                        sec6_bullets.append(
                            f"排名暗线：{_s['cn']}只领先身后球队{_gap}个胜场，"
                            f"本场结果可能影响{_st['conf']}第{_st['seed']}的位置。")
                        break
        # 东部/西部一二名对话（loomy主题条，战绩现算）
        for g in upcoming:
            _seeds = []
            for _s in (g["away"], g["home"]):
                _st = standings.get(_s["abbr"]) or {}
                _seeds.append((_st.get("conf"), _st.get("seed"),
                               _s["cn"], standing_phrase(standings,
                                                         _s["abbr"])))
            if (_seeds[0][0] and _seeds[0][0] == _seeds[1][0]
                    and {x[1] for x in _seeds} == {1, 2}
                    and g is not focus):
                sec6_bullets.append(
                    f"{_seeds[0][0]}一二名对话：{_seeds[1][2]}客战"
                    f"{_seeds[0][2]}，{_seeds[0][2]}目前{_seeds[0][3]}，"
                    f"{_seeds[1][2]}目前{_seeds[1][3]}。")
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
        # 少场日密度：06 分析条尽量凑满 3 条主题（强强/全美/对阵）
        if rematches and len(sec6_bullets) < 3:
            sec6_bullets.append("二番战：" + "；".join(rematches[:2]) + "。")
        # 腾讯直播（直播吧标注，抓不到不写）；焦点战已含的不重复
        tencent = [g for g in upcoming if g is not focus
                   and display_cn_tv(g)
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
                            f"（{'、'.join(display_cn_tv(g))}）{ctx}")
            sec6_bullets.append("国内直播：" + "；".join(bits) + "。")
        # 全美直播非焦点场次独立成条（loomy 主题化三条）
        national = [g for g in upcoming if g is not focus
                    and g.get("national_tv")]
        if national and len(sec6_bullets) < 3:
            _ng = national[0]
            _tm = re.search(r"(\d{2}:\d{2})", beijing_tipoff(_ng))
            sec6_bullets.append(
                f"全美直播：{_tm.group(1) if _tm else ''} "
                f"{_ng['away']['cn']} vs {_ng['home']['cn']}"
                f"（全美直播"
                + (f"、{'、'.join(display_cn_tv(_ng))}"
                   if display_cn_tv(_ng) else "") + "）。")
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
        if _gap >= 2:
            _rest = report_date + timedelta(days=1)
            sec6_para = (f"{_rest.month}月{_rest.day}日联盟无赛程，"
                         f"{_up_date.month}月{_up_date.day}日凌晨"
                         + ("圣诞大战" if _is_xmas else "比赛")
                         + f"{len(upcoming)}场开打。" + sec6_para)
    else:
        sec6_head = "近期暂无赛程"
        sec6_bullets = []
        sec6_para = "联盟停赛期，未来两周暂无比赛安排，有新赛程公布后再恢复预告。"

    # 01 赛果不加标题（老梦 2027-01-01：「第一个战绩板块不要出现 米切尔42分
    # 这种标题」「第一个板块不要加标题」）：有比赛日 sec1_headline 恒为空，
    # 板块只留签名、逐场比分与各队得分王注记
    if finals:
        sec1_head = ""
        # 前四板块都不要主标题（2027-01-01 16:48）；04 标题事实先并入正文
        if sec4_paras:
            sec4_paras = sec4_headline_facts_into_body(sec4_head, sec4_paras)
        sec2_head = sec3_head = sec4_head = ""
    return {
        "summary": summary,
        "sec1_headline": sec1_head, "sec1_intro": sec1_intro,
        "game_notes": [(story_game_note(
            g, highlights, standings,
            mode=layout_profile(n)["sec1_note_mode"])
            or game_note(g, standings,
                         mode=layout_profile(n)["sec1_note_mode"]))
            for g in finals],
        "sec2_headline": sec2_head, "sec2_paras": paras,
        "sec3_headline": sec3_head, "sec3_items": sec3_items,
        "sec4_headline": sec4_head, "sec4_paras": sec4_paras,
        "sec5_quote": quote, "sec5_para": sec5_para,
        "sec6_headline": sec6_head, "sec6_para": sec6_para,
        "sec6_bullets": sec6_bullets,
        "source": "template",
        "provenance": {k: "template" for k in (
            "summary", "sec1_headline", "sec1_intro", "sec2_headline",
            "sec2_paras", "sec3_headline", "sec3_items", "sec4_headline",
            "sec4_paras", "sec5_quote", "sec5_para", "sec6_headline",
            "sec6_bullets")},
        "sec3_selection": [
            f"{x.get('event', '动态')}:{x.get('score', 0)}:{x.get('source', '')}"
            for x in _selected],
        "validation_removed": 0,
    }


# 通用词标题黑名单：LLM 写出这类标题说明没做编辑化，回退模板数据标题
GENERIC_HEADLINES = {
    "今日赛况", "今日赛果", "球星动态", "球星表现", "交易传闻", "交易市场",
    "伤病情况", "伤病动态", "明日赛程", "明日预告", "联盟资讯", "中国球员",
    "球迷热评", "比赛综述", "赛果汇总", "动态精选", "场外速览", "一人之夜",
    "数据统计", "球员数据", "数据榜", "球星数据", "数据汇总", "个人数据",
}
# sec5 套话黑名单
CLICHE_WORDS = ("精彩纷呈", "表现出色", "精彩绝伦", "不容错过", "拭目以待",
                "令人期待", "值得关注", "火力全开", "状态火热")


def is_generic_headline(text):
    t = re.sub(r"[\s·：:，,。！!？?「」『』\"'“”]", "", text or "")
    if t in GENERIC_HEADLINES:
        return True
    # 「今日/明日/球星/联盟/交易/伤病 + 不超过4字」也算通用词标题
    return bool(re.match(
        r"^(今日|明日|球星|联盟|交易|伤病|数据|球员).{0,4}$", t))



# ---------- 数字白名单对账 / 英文残留扫描（审计13/16） ----------
def extract_numbers(text):
    """抽取文本中的数字（归一化：去千分位、去前导零、小数保留）。"""
    out = set()
    for m in re.finditer(r"\d+(?:,\d{3})*(?:\.\d+)?", str(text or "")):
        v = m.group(0).replace(",", "")
        if "." in v:
            v = v.rstrip("0").rstrip(".")
        out.add(str(int(v)) if v.isdigit() else v)
    return out


def build_number_whitelist(data, fallback=None, selected=None):
    """源数据数字白名单（审计13）：比分/球员数据/排名/连胜/时间/频道
    相关数字/中国球员与 sec3 候选原文数字/模板文本数字。"""
    nums = set()
    def add(obj):
        if obj is None:
            return
        if isinstance(obj, dict):
            for v in obj.values():
                add(v)
        elif isinstance(obj, (list, tuple, set)):
            for v in obj:
                add(v)
        elif isinstance(obj, (int, float)):
            nums.add(str(int(obj)) if float(obj).is_integer() else str(obj))
        elif isinstance(obj, str):
            nums.update(extract_numbers(obj))
    add(data.get("finals"))
    add(data.get("scorers"))
    add(data.get("standings"))
    add(data.get("yang"))
    add(data.get("chinese_players"))
    add(data.get("injuries"))
    for g in data.get("upcoming") or []:
        add(beijing_tipoff(g))
        add(g.get("national_tv"))
        add(g.get("cn_tv"))
        for side in ("away", "home"):
            st = (data.get("standings") or {}).get(g[side]["abbr"]) or {}
            add(st.get("streak_n"))
            add(abs(st.get("streak_n") or 0))
    for q in data.get("quotes") or []:
        add(q.get("lights"))
        add(q.get("quote"))
    add(len(data.get("finals") or []))
    add(len(data.get("upcoming") or []))
    add(data.get("pending"))
    for item in selected or []:
        add(item.get("headline"))
        add(item.get("description"))
        add(item.get("summary_cn"))
    if fallback:
        for k in ("summary", "sec1_headline", "sec1_intro", "sec2_headline",
                  "sec2_paras", "sec4_headline", "sec4_paras",
                  "sec6_headline", "sec6_para", "sec6_bullets"):
            add(fallback.get(k))
    # 通用小数字（板块结构/「5分以内」等编辑口径）与年份
    nums |= {str(i) for i in range(0, 13)}
    return nums


def numbers_ok(text, whitelist):
    """文本数字是否全在白名单内；返回 (ok, 越界数字集)。"""
    bad = extract_numbers(text) - set(whitelist)
    return (not bad), bad


_EN_RESIDUE_ALLOWED = {
    "NBA", "WNBA", "MVP", "NCAA", "ESPN", "WNBL", "NJCAA", "CBA", "G",
    "League", "ABC", "TNT", "NBC", "CCTV5", "CCTV5+", "Prime", "Video",
    "Peacock", "Shams", "Stein", "Woj", "Amick", "FBL", "KD", "AJ",
    "FOS", "WNBA", "TV", "OK", "VS", "vs",
}


def english_residue_tokens(text):
    """文本中残留的英文词（人名等）：允许缩写/记者名/频道名除外。
    旧扫描只看 english_heavy 占比，「AJ Dybantsa23分」混在中文句
    里占比低漏检（2026-12-23），且 game_notes 根本没扫。"""
    out = []
    for tok in re.findall(r"[A-Za-z][A-Za-z'’.-]*", text or ""):
        if tok in _EN_RESIDUE_ALLOWED or len(tok) < 3:
            continue
        if tok.isupper() and len(tok) <= 4:
            continue  # 缩写类
        out.append(tok)
    return out


def scan_english_residue(nar):
    """上版前英文名残留扫描（审计16）：返回告警字段列表。"""
    warnings = []
    for key in ("summary", "sec1_headline", "sec1_intro", "game_notes",
                "sec2_headline", "sec2_paras", "sec3_headline", "sec3_items",
                "sec4_headline", "sec4_paras", "sec5_quote", "sec5_para",
                "sec6_headline", "sec6_bullets"):
        val = nar.get(key)
        texts = val if isinstance(val, list) else [val]
        for t in texts:
            if t and (english_heavy(str(t))
                      or english_residue_tokens(str(t))):
                warnings.append(key)
                break
    return warnings


# ---------- 03/04 英文残留强制处理（2026-12-30 「Siegel：…」上版） ----------
# 旧逻辑只有两道：english_heavy 占比（拉丁字母≥8 才判，「Siegel」6 个
# 字母漏过）+ scan_english_residue 只告警不处理（12-30 重跑注释写了
# sec3_items 告警，页面照样上了英文）。现改为：能映射中文就替换，
# 映射不了整条丢弃并回填，出版前整页再终检一次。
_REPORTER_CN = {
    "Shams Charania": "沙姆斯", "Charania": "沙姆斯", "Shams": "沙姆斯",
    "Marc Stein": "斯坦因", "Stein": "斯坦因", "Sam Amick": "阿米克",
    "Amick": "阿米克", "Woj": "沃神", "Wojnarowski": "沃神",
    "Chris Haynes": "海恩斯", "Haynes": "海恩斯", "Jake Fischer": "费舍尔",
    "Fischer": "费舍尔", "Michael Scotto": "斯科托", "Scotto": "斯科托",
    "Stefan Bondy": "邦迪", "Bondy": "邦迪", "Ian Begley": "贝格利",
    "Begley": "贝格利", "Anthony Slater": "斯莱特", "Slater": "斯莱特",
    # NCAA 分区/赛事名（2026-12-30 冉珂嘉入选 BIG EAST 周最佳阵容）
    "BIG EAST": "大东区", "Big East": "大东区", "BIG TEN": "十大联盟",
    "Big Ten": "十大联盟", "Big 12": "大12联盟", "BIG 12": "大12联盟",
    "SEC": "东南联盟", "ACC": "大西洋海岸联盟", "EYBL": "耐克精英青年联赛",
}


def cn_media_names(text):
    """记者/球员英文名换中文（能映射才换），不做音译瞎猜。"""
    t = cn_names_in_text(text or "")
    for en, cn in sorted(_REPORTER_CN.items(), key=lambda kv: -len(kv[0])):
        t = re.sub(rf"(?<![A-Za-z]){re.escape(en)}(?![A-Za-z])", cn, t)
    return t


def has_english_residue(text):
    """映射后仍有英文人名/英文词（白名单缩写除外）即为残留。"""
    t = str(text or "")
    return bool(english_heavy(t) or english_residue_tokens(t))


def enforce_chinese_sections(nar, fallback=None):
    """03/04 英文残留强制处理（LLM 与模板两条路径共用，出版前调用）：
    条目映射中文后仍有英文的整条丢弃，03 用模板条目回填；04 段落按句
    剔除英文句（杨瀚森数据句是代码中文拼句，不受影响）；标题映射不了
    回退模板标题。返回处理过的 nar（原地修改）。"""
    fallback = fallback or {}
    dropped = []
    items = nar.get("sec3_items")
    if isinstance(items, list):
        kept = []
        for it in items:
            t = cn_media_names(it)
            if has_english_residue(t):
                dropped.append(f"03:{str(it)[:14]}")
                continue
            kept.append(t)
        if len(kept) < len(items):
            _subs = {re.split(r"[：:]", k, maxsplit=1)[0] for k in kept}
            for fb in fallback.get("sec3_items") or []:
                if len(kept) >= len(items):
                    break
                t = cn_media_names(fb)
                sub = re.split(r"[：:]", t, maxsplit=1)[0]
                if t in kept or sub in _subs or has_english_residue(t):
                    continue
                kept.append(t)
                _subs.add(sub)
        nar["sec3_items"] = kept
    paras = nar.get("sec4_paras")
    if isinstance(paras, list):
        new_paras = []
        for para in paras:
            t = cn_media_names(para)
            if has_english_residue(t):
                sents = re.findall(r"[^。！？]+[。！？]?", t)
                good = [x for x in sents if not has_english_residue(x)]
                if len(good) < len(sents):
                    dropped.append(f"04:{str(para)[:14]}")
                t = "".join(good).strip()
            if t:
                new_paras.append(t)
        nar["sec4_paras"] = new_paras
    for key in ("sec3_headline", "sec4_headline"):
        if not nar.get(key):
            continue
        t = cn_media_names(nar[key])
        if has_english_residue(t):
            fb = cn_media_names(fallback.get(key) or "")
            dropped.append(f"{key}")
            t = fb if fb and not has_english_residue(fb) else re.sub(
                r"[A-Za-z][A-Za-z'’.\- ]*", "", t).strip(" ，,：:")
        nar[key] = t
    if dropped:
        note_source("英文残留处理", f"丢弃/改写{len(dropped)}处：" + "，".join(dropped))
        log(f"英文残留强制处理：{dropped}")
    return nar


_PAGE_EN_IGNORE = {"DAILY", "RECAP", "Daily", "Recap"}


def page_english_residue(html_text):
    """整页可见文本英文残留终检（去掉注释/样式/脚本/标签后扫描）。"""
    t = re.sub(r"<!--.*?-->", " ", html_text or "", flags=re.S)
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", t, flags=re.S)
    t = html_lib.unescape(re.sub(r"<[^>]+>", " ", t))
    return sorted({tok for tok in english_residue_tokens(t)
                   if tok not in _PAGE_EN_IGNORE})


def team_attribution_errors(text, scorers, finals):
    """球队归属对账（2026-12-23 GLM 把奎克利写成奇才球员、亚历山大
    写成活塞球员）：「X队球员Y / X队的Y / Y所在的X队 / Y率领X队」
    与数据核对；空砍球员写成率队取胜也算错。返回错误描述列表。"""
    t = text or ""
    errors = []
    team_of = {sc["name"]: sc["team"] for sc in scorers or []}
    winner_cns = {g["away"]["cn"] if g["away"]["winner"] else g["home"]["cn"]
                  for g in finals or []
                  if g["away"].get("winner") or g["home"].get("winner")}
    teams = sorted(set(TEAM_CN.values()), key=len, reverse=True)
    for name, team in team_of.items():
        if name not in t:
            continue
        for other in teams:
            if other == team:
                continue
            if re.search(rf"{re.escape(other)}(?:队)?(?:球员|的|后卫|前锋|中锋|核心)"
                         rf"{re.escape(name)}", t) or re.search(
                    rf"{re.escape(name)}(?:所在的|率领的|带领的|效力的)"
                    rf"{re.escape(other)}", t) or re.search(
                    rf"{re.escape(name)}.{{0,6}}(?:率领|带领){re.escape(other)}", t):
                errors.append(f"{name}误归{other}（实际{team}）")
        if team in winner_cns:
            # 胜方禁用负面成语（2026-12-26 文班/马克西赢球写独木难支）
            if re.search(rf"{re.escape(name)}[^。；]{{0,20}}"
                         r"(独木难支|孤掌难鸣|空砍|无力回天|回天乏术)", t):
                errors.append(f"{name}在胜方{team}却写负面成语")
        if team not in winner_cns and winner_cns:
            # 输球方球员不得写率队取胜/战胜对手
            for m in re.finditer(rf"{re.escape(name)}[^。；]{{0,30}}"
                                 r"(率队取胜|带领球队.{0,8}战胜|率队战胜|"
                                 r"带领.{0,6}取胜)", t):
                errors.append(f"{name}在输球方{team}却写率队取胜")
                break
    return errors


def repair_sec2_stats(text, finals):
    """K. 02 逐人修正（2026-12-31 以赛亚·乔篮板写6实4、马瑟林写10实3，
    整段回退模板）：名字后同分句里写错的分/板/助/断/帽按 box score 改成
    真实数字；同名多人无法确定是谁时不改（留给校验回退）。
    返回 (新文本, 修正清单)。"""
    if not text or not finals:
        return text, []
    rows = [r for r in player_lines(finals).values()
            if r.get("points") is not None]
    lookup = {}
    for r in rows:
        lookup.setdefault(r["name"], []).append(r)
    alias = {}
    for r in rows:
        for v in _name_variants(r["name"]):
            if v and v != r["name"] and len(v) >= 2:
                alias.setdefault(v, []).append(r)
    for v in list(alias):
        if len({id(r) for r in alias[v]}) > 1:
            del alias[v]
    lookup = {**alias, **lookup}
    if not lookup:
        return text, []
    pat = re.compile("|".join(re.escape(n) for n in sorted(
        lookup, key=len, reverse=True)))
    fields = (("points", r"(\d+)(\s*分)(?!钟)"),
              ("rebounds", r"(\d+)(\s*(?:个)?篮板)"),
              ("assists", r"(\d+)(\s*(?:次)?助攻)"),
              ("steals", r"(\d+)(\s*(?:次)?抢断)"),
              ("blocks", r"(\d+)(\s*(?:次)?盖帽)"))
    hits = list(pat.finditer(text))
    out, pos, fixes = [], 0, []
    for i, m in enumerate(hits):
        cands = lookup[m.group(0)]
        end = hits[i + 1].start() if i + 1 < len(hits) else len(text)
        seg_full = text[m.end():end]
        cut = re.search(r"[。；\n]", seg_full)
        seg_len = min(cut.start() if cut else len(seg_full), 70)
        seg = seg_full[:seg_len]
        out.append(text[pos:m.end()])
        if len({id(r) for r in cands}) == 1 and not re.search(
                r"\d+\s*\+\s*\d+\s*\+\s*\d+", seg):
            row = cands[0]
            for field, rx in fields:
                actual = row.get(field)
                mm = re.search(rx, seg)
                if mm and actual is not None and int(mm.group(1)) != int(actual):
                    seg = seg[:mm.start()] + f"{actual}{mm.group(2)}" + seg[mm.end():]
                    fixes.append(f"{row['name']}{field}{mm.group(1)}→{actual}")
        out.append(seg)
        pos = m.end() + seg_len
    out.append(text[pos:])
    return "".join(out), fixes


def sec2_stat_errors(text, finals):
    """sec2 分/板/助三元组对账（2026-12-29 麦克丹尼尔斯25分被
    拼上戈贝尔20板6助，旧校验只查得分放行）。每位球员名后同分句
    内的分/篮板/助攻/抢断/盖帽及 a+b+c 须与 boxscore 同一人一致。"""
    if not text or not finals:
        return []
    rows = [r for r in player_lines(finals).values()
            if r.get("points") is not None]
    # 名字 -> 行（全名优先，短称/变体次之；同短称多人时只认全名）
    name_rows = {}
    for r in rows:
        name_rows.setdefault(r["name"], []).append(r)
    alias_rows = {}
    for r in rows:
        for v in _name_variants(r["name"]):
            if v and v != r["name"] and len(v) >= 2:
                alias_rows.setdefault(v, []).append(r)
    for v in list(alias_rows):
        if len({id(r) for r in alias_rows[v]}) > 1:
            del alias_rows[v]
    lookup = {**alias_rows, **name_rows}
    names = sorted(lookup, key=len, reverse=True)
    if not names:
        return []
    pat = re.compile("|".join(re.escape(n) for n in names))
    hits = list(pat.finditer(text))
    errors = []
    fields = (("points", r"(\d+)\s*分(?!钟)"),
              ("rebounds", r"(\d+)\s*(?:个)?篮板"),
              ("assists", r"(\d+)\s*(?:次)?助攻"),
              ("steals", r"(\d+)\s*(?:次)?抢断"),
              ("blocks", r"(\d+)\s*(?:次)?盖帽"))
    for i, m in enumerate(hits):
        row = lookup[m.group(0)][0]
        end = hits[i + 1].start() if i + 1 < len(hits) else len(text)
        seg = text[m.end():end]
        seg = re.split(r"[。；\n]", seg, maxsplit=1)[0][:70]
        triple = re.search(r"(\d+)\s*\+\s*(\d+)\s*\+\s*(\d+)", seg)
        claims = {}
        if triple:
            claims = {"points": triple.group(1),
                      "rebounds": triple.group(2),
                      "assists": triple.group(3)}
        for field, rx in fields:
            mm = re.search(rx, seg)
            if mm:
                claims[field] = mm.group(1)
        # 同名多人（2026-12-30 三个「詹姆斯」）：任一同名行全部对得上即放行
        cands = lookup[m.group(0)]
        def _bad(r):
            return [(f, c, r.get(f)) for f, c in claims.items()
                    if r.get(f) is not None and int(c) != int(r.get(f))]
        if claims and any(not _bad(r) for r in cands):
            continue
        for field, claimed, actual in _bad(row):
            errors.append(
                f"{row['name']}{field}写{claimed}实{actual}")
    return errors


def sec1_headline_claim_errors(text, finals, standings=None):
    """H. 01 标题说法对账（2026-12-31「太阳双星36分」实为布克36+布里奇斯33；
    「凯尔特人领跑联盟」实为东部第一，马刺联盟第一）：
    ①「X双星N分」：须写明合砍（N=两人合计）或两人各N分，裸写单人分数算错；
    ②「领跑联盟/联盟第一/联盟最佳战绩」须是全联盟胜率第一；
    ③「东部第一/领跑东部」「西部第一/领跑西部」须是该区种子第一。"""
    t = text or ""
    errors = []
    if not t:
        return errors
    lines = list(player_lines(finals or []).values()) if finals else []
    for m in re.finditer(r"([\u4e00-\u9fa5\d]{2,5}?)双(?:星|子星|核|枪)"
                         r"(合砍|合计|共砍|共得|联手砍下|各砍|各得)?(\d+)分", t):
        team = next((x for x in _CN_TEAM_NAMES if x in m.group(1)), "")
        if not team:
            continue
        pts = sorted((r.get("points") or 0 for r in lines
                      if r.get("team") == team), reverse=True)
        if len(pts) < 2:
            continue
        n = int(m.group(3))
        mode = m.group(2) or ""
        if re.match(r"合|共|联手", mode):
            if n != pts[0] + pts[1]:
                errors.append(f"{team}双星合砍写{n}，实际{pts[0]}+{pts[1]}"
                              f"={pts[0] + pts[1]}")
        elif not (pts[0] == pts[1] == n):
            errors.append(f"{team}双星写{n}分含义不清（实际{pts[0]}、{pts[1]}分）")
    if standings:
        rows = []
        for abbr, st in standings.items():
            try:
                w, l = int(st.get("wins") or 0), int(st.get("losses") or 0)
            except (TypeError, ValueError):
                continue
            rows.append((team_cn(abbr), st.get("conf") or "", st.get("seed"),
                         w / max(w + l, 1)))
        best = max((r[3] for r in rows), default=None)

        def _claims(pattern):
            for m in re.finditer(pattern, t):
                pre = t[max(0, m.start() - 12):m.start()]
                post = t[m.end():m.end() + 6]
                team = next((x for x in _CN_TEAM_NAMES if x in pre), "") \
                    or next((x for x in _CN_TEAM_NAMES if x in post), "")
                if team:
                    yield team
        for team in _claims(r"领跑联盟|联盟第一|联盟最佳战绩|全联盟第一|联盟头名"):
            r = next((x for x in rows if x[0] == team), None)
            if r and best is not None and r[3] < best:
                lead = next(x[0] for x in rows if x[3] == best)
                errors.append(f"{team}非联盟第一（{lead}胜率更高）")
        for conf_word, pat in (("东", r"东部第一|领跑东部|东部头名"),
                               ("西", r"西部第一|领跑西部|西部头名")):
            for team in _claims(pat):
                r = next((x for x in rows if x[0] == team), None)
                if r and (conf_word not in r[1] or r[2] != 1):
                    errors.append(f"{team}非{conf_word}部第一")
    return errors


def sec1_headline_stat_errors(text, finals, scorers=None):
    """01 标题球员得分对账（2026-12-30「弗拉格40+三双」实为39分，
    同页 02 正文却写「39分、11篮板、10助攻」）。只对标题中点到
    具体球员姓名且紧跟分数的表述核对 boxscore，避免误伤比分/连胜。"""
    t = text or ""
    if not t or not finals:
        return []
    lookup = {}
    for r in player_lines(finals).values():
        if r.get("points") is None:
            continue
        for nm in [r["name"]] + [v for v in _name_variants(r["name"])
                                 if len(v) >= 2]:
            lookup.setdefault(nm, []).append(r)
    for sc in scorers or []:
        if sc.get("name") and sc.get("points") is not None:
            lookup.setdefault(sc["name"], []).append(sc)
    names = sorted(lookup, key=len, reverse=True)
    if not names:
        return []
    pat = re.compile("|".join(re.escape(n) for n in names))
    errors = []
    for m in pat.finditer(t):
        _cands = lookup[m.group(0)]
        row = _cands[0]
        actual = row.get("points")
        if actual is None:
            continue
        claim = re.match(
            r"\s*[^，,。；;]{0,6}?(\d+)\s*(\+)?\s*(?:分|三双|双)",
            t[m.end():m.end() + 14])
        if not claim:
            continue
        num, plus = int(claim.group(1)), bool(claim.group(2))
        # 同名多人：任一同名行对得上即放行（三个「詹姆斯」）
        if any(c.get("points") is not None and (
                (plus and num <= c["points"]) or (not plus and num == c["points"]))
               for c in _cands):
            continue
        # 「40+三双」表示至少40分；「39分」为精确值
        if plus and num > actual:
            errors.append(f"{row['name']}标题写{num}+，实际{actual}分")
        elif not plus and num != actual:
            errors.append(f"{row['name']}标题写{num}分，实际{actual}分")
    return errors


_TEAM_CN_NAMES = sorted(set(TEAM_CN.values()), key=len, reverse=True)


def _focus_pair_from_bullet(bullet):
    """从 06 首条分析条抽取焦点对阵 (客队, 主队)，用于生成与正文
    一致的板块标题（2026-12-30 标题写活塞/奇才，正文首条却是
    火箭客场挑战勇士）。"""
    t = bullet or ""
    for rx in (
            r"([\u4e00-\u9fff]{2,7}?)(?:客场挑战|客场对阵|主场迎战|"
            r"主场对阵|客战|挑战|迎战|主场迎)([\u4e00-\u9fff]{2,7}?)",
            r"([\u4e00-\u9fff]{2,7}?)\s*vs\.?\s*([\u4e00-\u9fff]{2,7}?)"):
        for m in re.finditer(rx, t, re.I):
            a = next((x for x in _TEAM_CN_NAMES if x in m.group(1)), None)
            b = next((x for x in _TEAM_CN_NAMES if m.group(2).startswith(x)), None)
            if a and b and a != b:
                return a, b
    return None


_TEAM_FRAGMENT_FIXES = (
    (re.compile(r"(?<!开)拓者"), "开拓者"),
    (re.compile(r"(?<![开\u4e00-\u9fa5])拓(?=下一|主场|客场|迎战|挑战|将|与|队|击败|不敌)"),
     "开拓者"),
    (re.compile(r"(?<!凯)尔特人"), "凯尔特人"),
    (re.compile(r"(?<!森)林狼(?!王)"), "森林狼"),
    (re.compile(r"(?<!独)行侠"), "独行侠"),
)


def repair_team_fragments(text):
    """F. 队名残片修复（2026-12-31「被召回 拓下一战」：开拓者被截成
    「拓」）：按词边界补全常见队名残片，并收掉残片前多余空格。"""
    if not text or not isinstance(text, str):
        return text
    t = text
    for pat, full in _TEAM_FRAGMENT_FIXES:
        t = pat.sub(full, t)
    t = re.sub(r"(?<=[\u4e00-\u9fa5])\s+(?=开拓者|凯尔特人|森林狼|独行侠)",
               "，", t)
    return t.replace("开开拓者", "开拓者")


def _headline_similarity(a, b):
    """两条板块标题的归一化字符重合度（去标点与常见前缀）。"""
    def _clean(t):
        t = re.sub(r"[\s，,。！!？?：:·、「」『』\"'“”‘’（）()\-—]", "",
                   t or "")
        return t.replace("杨瀚森未出场", "")
    x, y = _clean(a), _clean(b)
    if not x or not y:
        return 0.0
    if x in y or y in x:
        return 1.0
    return len(set(x) & set(y)) / max(len(set(x) | set(y)), 1)


def sec2_completeness_errors(headline, paras, scorers, finals):
    """02 完整性闸门：人数下限、每人带队名与数据、排序、标题。

    旧校验只查数字真伪，12-29 期退化成无队名、未排序的数据清单
    仍能过。排序接受三种编辑顺序：综合分序、得分序、胜方组+
    输方组（模板序）；首次提及顺序须是其中一种的子序列。
    """
    if not scorers:
        return []
    errors = []
    if is_generic_headline(headline or ""):
        errors.append(f"通用标题「{headline}」")
    text = "。".join(paras or [])
    clauses = [c for c in re.split(r"[。；\n]", text) if c.strip()]

    def _mentioned(row):
        names = [row["name"]] + [v for v in _name_variants(row["name"])
                                if len(v) >= 2]
        hits = [(text.find(n), n) for n in names if n in text]
        return min(hits) if hits else None

    mentioned = []
    for row in scorers:
        hit = _mentioned(row)
        if hit:
            mentioned.append((hit[0], row))
    mentioned.sort(key=lambda x: x[0])
    # 弹性人数（2026-12-30 老梦：只体现亮眼数据）：看点优先 4–8 人，
    # 不足就少写，不再因 7/8 人下限整段回退模板
    min_players = min(len(scorers), 4)
    if len(mentioned) < min_players:
        errors.append(f"人数不足{len(mentioned)}<{min_players}")
    for _pos, row in mentioned:
        names = [row["name"]] + [v for v in _name_variants(row["name"])
                                if len(v) >= 2]
        clause = next((c for c in clauses
                       if any(n in c for n in names)), "")
        if row.get("team") and row["team"] not in clause:
            errors.append(f"{row['name']}未带队名{row['team']}")
        if not re.search(r"\d+\s*分|\d+\s*\+\s*\d+", clause):
            errors.append(f"{row['name']}未带得分数据")
    order_names = [r["name"] for _p, r in mentioned]
    winner_cns = {g["away"]["cn"] if g["away"].get("winner")
                  else g["home"]["cn"] for g in finals or []
                  if g["away"].get("winner") or g["home"].get("winner")}
    allowed = [
        [r["name"] for r in scorers],
        [r["name"] for r in sorted(scorers, key=lambda x: -x["points"])],
        [r["name"] for r in scorers if r.get("team") in winner_cns]
        + [r["name"] for r in scorers if r.get("team") not in winner_cns],
    ]

    def _subseq(seq, full):
        it = iter(full)
        return all(any(x == y for y in it) for x in seq)

    if order_names and not any(_subseq(order_names, a) for a in allowed):
        # 看点序（纪录/绝杀优先）也是合法编辑顺序，只记日志不回退
        log(f"提示：sec2 非得分序（看点优先）{order_names[:6]}")
    return errors


def sec2_fill_missing(paras, scorers, finals):
    """02 模型段落补齐：只在已写到的球员都带队名+得分时，补上漏掉的
    亮眼门槛球员（及凑满 4 人下限的综合分靠前者），句式与模板一致、
    只写亮眼数据。不合格就原样返回，由调用方回退模板。"""
    paras = list(paras or [])
    if not paras or not scorers:
        return paras
    text = "。".join(paras)
    clauses = [c for c in re.split(r"[。；\n]", text) if c.strip()]

    def _names(r):
        return [r["name"]] + [v for v in _name_variants(r["name"]) if len(v) >= 2]

    mentioned = [r for r in scorers if any(n in text for n in _names(r))]
    for r in mentioned:
        cl = next((c for c in clauses if any(n in c for n in _names(r))), "")
        if (r.get("team") and r["team"] not in cl) or not re.search(
                r"\d+\s*分|\d+\s*\+\s*\d+", cl):
            return paras
    missing = [r for r in scorers if r not in mentioned and is_standout_row(r)]
    need = min(len(scorers), 4) - len(mentioned) - len(missing)
    for r in scorers:
        if need <= 0:
            break
        if r not in mentioned and r not in missing:
            missing.append(r)
            need -= 1
    if not missing:
        return paras
    # 去 AI 味（2027-01-01 17:51）：补句不再「；此外，X的Y拿下N分」，
    # 用与模板同一套自然句；模型已交代过比分的场次不再重复
    seen = set()
    for g in finals or []:
        gl = game_line(g)
        if gl in text or (g["away"]["cn"] in text and g["home"]["cn"] in text):
            seen.add(gl)
    extra = natural_sec2_paragraph(missing, {}, finals, seen_games=seen)
    if not extra:
        return paras
    paras[-1] = paras[-1].rstrip("。；，") + "。" + extra
    return paras


def sec5_quote_relevant(quote_text, finals, scorers, upcoming=None):
    """05 相关性闸门：引语本体须命中当日球队/球员；休战日命中
    明日焦点球队或圣诞/阵容话题。命中不了撤05，不拿编辑句凑版。"""
    text = quote_text or ""
    if finals:
        kws = {g[s]["cn"] for g in finals for s in ("away", "home")}
        for row in player_lines(finals).values():
            kws.update(_name_variants(row["name"]))
        kws.update(s["name"] for s in scorers or [])
        return any(k and len(k) >= 2 and k in text for k in kws)
    kws = {g[s]["cn"] for g in upcoming or [] for s in ("away", "home")}
    kws.update({"圣诞大战", "阵容", "薪资空间", "补强", "首轮"})
    return any(k and k in text for k in kws)


def resolve_llm_config():
    """LLM 配置解析（工程审计12）：缺项默认智谱 GLM 免费版，
    Secrets 少填一项也不会误配到付费供应商（如 OpenAI 官方）。"""
    base_url = (os.environ.get("LLM_BASE_URL", "").strip()
                or "https://open.bigmodel.cn/api/paas/v4").rstrip("/")
    model = os.environ.get("LLM_MODEL", "").strip() or "glm-4-flash"
    return base_url, model


# 免费模型链（2026-12-30 老梦：「免费模型看看能不能换掉」）：同一智谱 key，
# 不花钱、不改 Secrets。glm-4.7-flash 最强但免费档高峰常 429/1305，
# 退 glm-4.5-flash（稳、慢），再退 glm-4-flash / glm-4-flash-250414
# （旧 ID 据称将下架，带版本后缀兜底）。Secrets 里的 LLM_MODEL 不再
# 覆盖链首，只作最后兜底；可选 env LLM_MODELS（逗号分隔）整体覆盖。
ZHIPU_FREE_CHAIN = ["glm-4.7-flash", "glm-4.5-flash", "glm-4-flash",
                    "glm-4-flash-250414"]
_THINKING_MODELS = re.compile(r"glm-4\.[5-9]|glm-z1", re.I)
_RATE_LIMIT_CODES = ("1302", "1303", "1305", "1113")


def resolve_llm_models(base_url=None):
    if base_url is None:
        base_url = resolve_llm_config()[0]
    custom = [m.strip() for m in os.environ.get("LLM_MODELS", "").split(",")
              if m.strip()]
    if custom:
        return custom
    legacy = os.environ.get("LLM_MODEL", "").strip()
    if re.search(r"bigmodel\.cn|z\.ai", base_url or ""):
        chain = list(ZHIPU_FREE_CHAIN)
        if legacy and legacy not in chain:
            chain.append(legacy)
        return chain
    # 非智谱接口：不把智谱模型 ID 发给别家，只用配置的模型
    return [legacy or "glm-4-flash"]


def _llm_parse_json(content):
    content = re.sub(r"^```(?:json)?|```$", "", (content or "").strip(),
                     flags=re.MULTILINE)
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        i, j = content.find("{"), content.rfind("}")
        if i < 0 or j <= i:
            raise
        return json.loads(content[i:j + 1])


def _llm_call_chain(base_url, api_key, prompt, models=None):
    """按模型链逐个调用；限流/超时/空正文/JSON 坏立即换下一个。
    返回 (parsed|None, 失败原因汇总, 实际模型)。"""
    models = models or resolve_llm_models(base_url)
    fails = []
    for idx, model in enumerate(models):
        if not budget_ok(90, f"LLM叙述({model})"):
            fails.append(f"{model}:时间预算不足")
            break
        thinking = bool(_THINKING_MODELS.search(model))
        body = {"model": model, "temperature": 0.4,
                "max_tokens": 8192 if thinking else 4096,
                "messages": [{"role": "user", "content": prompt}]}
        if thinking:
            # 关闭深度思考：思考会吃光 max_tokens 导致正文为空
            body["thinking"] = {"type": "disabled"}
        tries = 2 if idx == len(models) - 1 else 1
        for attempt in range(tries):
            try:
                resp = requests.post(
                    f"{base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json=body, timeout=_capped_timeout(150 if thinking else 120))
                _code = getattr(resp, "status_code", 200)
                _txt = str(getattr(resp, "text", "") or "")[:300]
                if _code == 429 or (_code >= 400 and any(
                        c in _txt for c in _RATE_LIMIT_CODES)):
                    raise RuntimeError(f"限流HTTP{_code}:{_txt[:80]}")
                resp.raise_for_status()
                msg = resp.json()["choices"][0]["message"]
                content = msg.get("content") or ""  # 忽略 reasoning_content
                if not content.strip():
                    raise ValueError("正文为空（思考吃光额度）")
                parsed = _llm_parse_json(content)
                if not isinstance(parsed, dict):
                    raise ValueError("返回非JSON对象")
                note_source("LLM模型链", "；".join(fails + [f"{model}:成功"]))
                if fails:
                    log(f"LLM 模型链：{'；'.join(fails)}，最终用 {model}")
                return parsed, "", model
            except Exception as e:  # noqa: BLE001
                err = f"{type(e).__name__}: {e}"[:120]
                log(f"LLM {model} 第{attempt + 1}次失败: {err}")
                if attempt == tries - 1 or "限流" in err:
                    fails.append(f"{model}:{err}")
                    break
    note_source("LLM模型链", "；".join(fails) or "无可用模型")
    return None, "；".join(fails), ""


# 最后一级备用写手（2027-01-01 老梦：「就按你说的办」）：智谱免费模型链
# 全部失败后，若配置了 env VLLM_SR_API_KEY，再调一次 System Duo 免费接口
# （vLLM Semantic Router，OpenAI 兼容，model=vllm-sr/auto，路由到开源模型）。
# 只写不抓；输入只有公开赛果/新闻数据。条款：仅研究评估、请求会被记录。
# 未配置该 key 时行为与之前完全一致。只尝试一次，429/超时等直接回退模板。
VLLM_SR_BASE_URL = "https://app.vllm-sr.ai/v1"
VLLM_SR_MODEL = "vllm-sr/auto"


def _vllm_sr_backup_call(prompt):
    """返回 (parsed|None, 失败原因, 实际模型标识)。不记录 key。"""
    key = os.environ.get("VLLM_SR_API_KEY", "").strip()
    if not key:
        return None, "", ""
    if not budget_ok(60, "LLM备用(System Duo)"):
        note_source("LLM备用System Duo", "时间预算不足跳过")
        return None, "vllm-sr/auto:时间预算不足", ""
    body = {"model": VLLM_SR_MODEL, "temperature": 0.4, "max_tokens": 8192,
            "messages": [{"role": "user", "content": prompt}]}
    try:
        resp = requests.post(
            f"{VLLM_SR_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {key}",
                     "Content-Type": "application/json"},
            json=body, timeout=_capped_timeout(90))
        _code = getattr(resp, "status_code", 200)
        _code = _code if isinstance(_code, int) else 200
        _txt = str(getattr(resp, "text", "") or "")[:300].replace(key, "***")
        if _code == 429:
            raise RuntimeError(f"限流HTTP429:{_txt[:80]}")
        if _code >= 400:
            raise RuntimeError(f"HTTP{_code}:{_txt[:80]}")
        j = resp.json()
        _hdrs = getattr(resp, "headers", None) or {}
        try:
            backend = (_hdrs.get("x-vsr-selected-model") or "").strip()
        except Exception:  # noqa: BLE001
            backend = ""
        backend = backend or str(j.get("model") or "").strip()
        msg = j["choices"][0]["message"]
        content = msg.get("content") or ""  # 忽略 reasoning
        if not content.strip():
            raise ValueError("正文为空")
        parsed = _llm_parse_json(content)
        if not isinstance(parsed, dict):
            raise ValueError("返回非JSON对象")
        tag = VLLM_SR_MODEL + (f"→{backend}" if backend and
                               backend != VLLM_SR_MODEL else "")
        note_source("LLM备用System Duo", f"{tag}:成功")
        log(f"LLM 备用 System Duo 已生成（实际模型 {backend or '未回报'}）")
        return parsed, "", tag
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {e}"[:120].replace(key, "***")
        log(f"LLM 备用 System Duo 失败: {err}")
        note_source("LLM备用System Duo", f"失败:{err}")
        return None, f"vllm-sr/auto:{err}", ""


# 去 AI 味写作规则（老梦 2027-01-01 17:51「把这套规则写进日报」，提炼自
# qu-ai-wei 去 AI 味技能并适配体育日报）。事实规则优先：以上所有数据/
# 校验规则不变，这里只管怎么写。
AI_FLAVOR_PROMPT_RULES = (
    "⑨写法（去AI味，优先级低于以上所有事实规则）：像懂球的编辑写给球迷，"
    "不像机器填表。不用「另一边/再看/此外/与此同时/值得一提的是/紧随其后/"
    "不仅如此/总的来说」这类连接词串句子；不要每句都套同一句式（如「X队的Y"
    "拿下N分（比分）」连排），同队球员合成一句，比分写进句意、每场只交代"
    "一次；句子有长有短；不照搬标题原文，不写感叹句、问句和「媒体人：/"
    "记者：」式标题腔；不编造因果、情绪、场面细节；数字、引语、人名队名"
    "一字不改；不写「这场比赛充分展现了」「总之」之类空洞总结句。"
)

# 去 AI 味确定性检测（模型稿专用）：只删连接词/空洞总结句/感叹号，
# 不动数字、人名和引号里的原话；问句、标题腔、连排同句式只能回退。
_AIF_CONNECTORS = ("与此同时", "值得一提的是", "不仅如此", "除此之外",
                   "紧随其后", "总的来说", "总而言之", "综上所述", "不得不说",
                   "另一边", "再看", "此外", "另外", "可以说")
_AIF_CONN_RE = re.compile(
    r"(^|[。；！？\n])\s*(?:" + "|".join(_AIF_CONNECTORS) + r")[，,]\s*")
_AIF_SUMMARY_RE = re.compile(r"^\s*(?:总的来说|总而言之|综上所述|总之)[，,]")
_AIF_SAME_RE = re.compile(
    r"^\s*[\u4e00-\u9fa5]{2,5}的[\u4e00-\u9fa5·]{2,10}?"
    r"(?:拿下|砍下|贡献|轰下|交出|揽下|打出|送上|空砍|得到)")
_AIF_PAREN_SCORE_RE = re.compile(r"（[^（）]{1,8}\s*\d+:\d+\s*[^（）]{1,8}）\s*$")
_AIF_TITLEBAIT_RE = re.compile(r"(?:媒体人|记者|美媒|名记|知情人士)[：:]")
_AIF_QUOTE_RE = re.compile(r"(“[^”]*”|「[^」]*」|\"[^\"]*\"|《[^》]*》)")


def _aif_split_quotes(text):
    """按引号切段：偶数下标是正文（可处理），奇数下标是引号原话（不动）。"""
    return _AIF_QUOTE_RE.split(text or "")


def ai_flavor_issues(text):
    """AI 味检测：连接词个数、连排同句式最长串、问句/标题腔（引号外）。"""
    parts = _aif_split_quotes(text)
    outside = "".join(parts[0::2])
    conn = len(_AIF_CONN_RE.findall(outside))
    clauses = [c for c in re.split(r"[。；\n]", outside) if c.strip()]
    run = best = 0
    prun = pbest = 0
    for c in clauses:
        run = run + 1 if _AIF_SAME_RE.search(c) else 0
        best = max(best, run)
        prun = prun + 1 if _AIF_PAREN_SCORE_RE.search(c) else 0
        pbest = max(pbest, prun)
    bait = []
    if "？" in outside or "?" in outside:
        bait.append("问句")
    if _AIF_TITLEBAIT_RE.search(outside):
        bait.append("标题腔")
    if "！" in outside or "!" in outside:
        bait.append("感叹号")
    summ = sum(1 for sent in re.split(r"(?<=。)", outside)
               if _AIF_SUMMARY_RE.search(sent))
    return {"connectors": conn, "same_run": max(best, pbest),
            "titlebait": bait, "summary": summ}


def ai_flavor_clean(text, excl="。"):
    """安全清洗：删句首连接词、无数字的空洞总结句、把引号外「！」改句号。
    返回 (新文本, 改动说明列表)。数字/人名/引号原话不动。"""
    if not isinstance(text, str) or not text:
        return text, []
    parts = _aif_split_quotes(text)
    changes = []
    for i in range(0, len(parts), 2):
        seg = parts[i]
        if "！" in seg or "!" in seg:
            seg = re.sub(r"[！!]+(?=\s*$)", "。", seg)
            seg = re.sub(r"[！!]+", excl, seg)
            changes.append("感叹号改平叙")
        sents = re.split(r"(?<=。)", seg)
        kept = []
        for sent in sents:
            if _AIF_SUMMARY_RE.search(sent):
                if re.search(r"\d", sent):
                    kept.append(_AIF_SUMMARY_RE.sub("", sent))
                    changes.append("删总结句首")
                else:
                    changes.append("删空洞总结句")
                    continue
            else:
                kept.append(sent)
        seg = "".join(kept)
        n_conn = len(_AIF_CONN_RE.findall(seg))
        if n_conn:
            seg = _AIF_CONN_RE.sub(lambda m: m.group(1), seg)
            changes.append(f"删连接词{n_conn}处")
        parts[i] = seg
    out = "".join(parts)
    out = re.sub(r"，{2,}", "，", out).replace("，。", "。")
    return out, changes


def ai_flavor_severe(issues, key):
    """清洗后仍严重：问句/标题腔（任何板块），或 02 连排同句式≥4。"""
    if issues["titlebait"] and set(issues["titlebait"]) - {"感叹号"}:
        return True
    return key == "sec2_paras" and issues["same_run"] >= 4


def apply_ai_flavor_gate(out, fallback, reasons=None):
    """模型稿去 AI 味闸门：逐字段清洗并记诊断；严重时按现有机制回退模板
    （模板本身不再套连接词）。03 条目只清洗不回退（03 有自己的选条回退）。
    返回 {字段: 诊断说明}。"""
    report = {}
    reasons = reasons if reasons is not None else {}
    for key in ("summary", "sec1_intro", "sec5_para", "sec6_para",
                "sec2_paras", "sec4_paras", "sec6_bullets", "sec3_items"):
        val = out.get(key)
        if not val or val == fallback.get(key):
            continue
        is_list = isinstance(val, list)
        items = val if is_list else [val]
        new_items, notes = [], []
        for x in items:
            if isinstance(x, str):
                y, ch = ai_flavor_clean(
                    x, excl="，" if key == "sec3_items" else "。")
                notes += ch
                new_items.append(y)
            else:
                new_items.append(x)
        joined = "。".join(x for x in new_items if isinstance(x, str))
        iss = ai_flavor_issues(joined)
        if key != "sec3_items" and ai_flavor_severe(iss, key) \
                and fallback.get(key) and fallback.get(key) != val:
            out[key] = fallback[key]
            why = (f"连排同句式{iss['same_run']}句" if iss["same_run"] >= 4
                   and key == "sec2_paras" else "/".join(iss["titlebait"]))
            reasons[key] = f"去AI味检查回退（{why}）"
            report[key] = f"回退模板（{why}）"
            if key == "sec6_bullets" and out[key]:
                out["sec6_para"] = " ".join(out[key])
            continue
        if notes:
            out[key] = new_items if is_list else new_items[0]
            _uniq = []
            for n_ in notes:
                if n_ not in _uniq:
                    _uniq.append(n_)
            report[key] = "清洗：" + "、".join(_uniq)
        leftover = [b for b in iss["titlebait"] if b != "感叹号"]
        if leftover:
            report[key] = (report.get(key, "") + "；" if report.get(key)
                           else "") + "仍有" + "/".join(leftover)
    for key, msg in report.items():
        note_source("去AI味检查", f"{key}：{msg}")
    return report


def llm_narrative(report_date, data, fallback):
    """可选 LLM 叙述：配置了 LLM_API_KEY 才调用，失败回退模板。

    只把结构化数据喂给模型，要求只用给定数据、不编造、区分官宣/传闻，
    返回 JSON；逐字段校验，缺失字段用模板兜底。
    """
    api_key = os.environ.get("LLM_API_KEY", "").strip()
    if not budget_ok(120, "LLM叙述"):
        out = dict(fallback)
        out["source"] = "template（时间预算不足跳过LLM）"
        return out
    _has_backup = bool(os.environ.get("VLLM_SR_API_KEY", "").strip())
    if not api_key and not _has_backup:
        log("未配置 LLM_API_KEY，使用模板叙述。")
        note_source("LLM叙述", "未配置LLM_API_KEY，走模板")
        out = dict(fallback); out["source"] = "template（未配置LLM_API_KEY）"
        return out
    base_url, _legacy_model = resolve_llm_config()
    _selected = select_sec3_items(data)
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
            "winner": (g["away"]["cn"] if g["away"]["winner"]
                       else g["home"]["cn"] if g["home"]["winner"] else ""),
            "away_team_rebounds": g["away"].get("team_rebounds"),
            "home_team_rebounds": g["home"].get("team_rebounds"),
            "away_resting": g["away"].get("resting") or [],
            "home_resting": g["home"].get("resting") or [],
            "story": g.get("story") or {},
        } for g in data["finals"]],
        # 全面数据行：points/rebounds/assists 缺项为 null，不得编造；
        # triple_double/near_triple 已由代码识别
        # 每名球员明确标注所属球队/胜负/对手（防球队归属写反）+
        # 完整数据行（命中/篮板/助攻/抢断/盖帽/失误，null 不写）
        "top_scorers": [{
            **sc,
            "won": sc["team"] in {g["away"]["cn"] if g["away"]["winner"]
                                  else g["home"]["cn"]
                                  for g in data["finals"]},
            "stat_line_cn": stat_line_cn(sc),
        } for sc in data["scorers"]],
        # 看点（代码识别：纪录/绝杀/复出/40+/三双/封盖/连胜连败），
        # 01 标题、单场注记与 02 选人优先用
        "story_highlights": [{"kind": x["kind"], "text": x["text"],
                              "player": x.get("player", ""),
                              "team": x.get("team", ""), "game": x["game"]}
                             for x in (data.get("_highlights") or [])[:14]],
        "yang_hansen": data["yang"]["text"],
        "yang_has_news": data["yang"]["has_news"],
        # 发展联盟结构化数据（2026-12-30）：sec4 必须写出，标题体现
        "yang_gleague": ({k: v for k, v in data["yang"]["gleague"].items()
                          if k != "tip_bj"}
                         if (data.get("yang") or {}).get("gleague") else None),
        "yang_sec4_headline_hint": (data.get("yang") or {}).get(
            "gleague_headline", ""),
        "blazers_played_this_game_day": any(
            BLAZERS_ABBR in (g["home"]["abbr"], g["away"]["abbr"])
            for g in data["finals"]),
        "upcoming_relative_word": relative_day_word(
            report_date, data["upcoming"])[0],
        "upcoming_beijing_date": str(
            upcoming_beijing_date(data["upcoming"]) or ""),
        "yang_context_cn": yang_cn_context(report_date) if chinese_has_news(data) else "",
        "chinese_players": [{"player": i["player"], "league": i["league"],
                             "source": i["source"],
                             # 标题党标题不给模型，防原样上版（2026-12-30）
                             "headline": ("" if is_titlebait(i["headline"])
                                          else i["headline"]),
                             "description": i["description"],
                             "facts": i.get("facts") or {},
                             "summary_cn": i["summary_cn"]}
                            for i in (data.get("chinese_players") or [])],
        "chinese_has_news": chinese_has_news(data),
        "games_count": len(data["finals"]),
        # 代码选条+ID锚定（审计12）：sec3 只给入选候选，LLM 按 id 改写，
        # 标签/来源由代码拼接，不在输入集的 id 直接丢弃
        "sec3_candidates": [{
            "item_id": x["item_id"], "label": x["label_full"],
            "event": x.get("event", ""), "score": x.get("score", 0),
            "when": (x["when"].astimezone(BEIJING).strftime("%m-%d %H:%M")
                     if x.get("when") else ""),
            "headline": x.get("headline", ""),
            "description": (x.get("description") or "")[:500],
            "source": x.get("source", ""),
            "facts_cn": x.get("summary_cn", ""),
            # 正文抽取事实（状态/数字/时间/主体/首句），写作以此为准
            "body_facts": x.get("facts") or {},
        } for x in _selected],
        # 真实引语候选（抓到的才有，空数组=没有，不要编造大V引语）
        "real_quotes": [{"quote": q["quote"], "author": q["author"],
                         "source": q["source"], "lang": q["lang"],
                         "when": (q["when"].astimezone(BEIJING).strftime("%m-%d %H:%M")
                                  if q.get("when") else ""),
                         "thread": q.get("thread", ""),
                         "lights": q.get("lights")}
                        for q in (data.get("quotes") or [])],
        "upcoming": [{"away": g["away"]["cn"], "home": g["home"]["cn"],
                      "tipoff": beijing_tipoff(g),
                      "away_standing": standing_phrase(data["standings"], g["away"]["abbr"]),
                      "home_standing": standing_phrase(data["standings"], g["home"]["abbr"]),
                      "national_tv": bool(g.get("national_tv")),
                      "cn_tv": g.get("cn_tv") or [],
                      "away_streak_n": (data["standings"].get(g["away"]["abbr"]) or {}).get("streak_n", 0),
                      "home_streak_n": (data["standings"].get(g["home"]["abbr"]) or {}).get("streak_n", 0),
                      "season_leader": season_leader_phrase(g)}
                     
                     for g in data["upcoming"]],
    }
    # prompt 不再写条数规则（代码选条+硬截断，审计12），不要求
    # game_notes（模板版，注定丢弃的不让模型生成）
    prompt = (
        "你是 NBA 中文战报编辑。只能使用下面 JSON 里的数据，禁止编造比分、"
        "数据、伤病、交易细节；胜负以 finals.winner 与比分高低为准，不得把"
        "胜队写成负队、客队写成主场；球员归属与数据以 finals/top_scorers "
        "为准，不得张冠李戴：top_scorers 每人 team 是其所属球队、"
        "won 为本场胜负，写「X队球员Y」前先核对 team，输球方高分"
            "sec1 注记极简：分差/连胜连败/逆转/终结一句，不堆球员"
            "数据（数据放 sec2）。sec2 一段高密度：命中罚球、伤退、"
            "替补合砍、篮板王都可带。sec3 优先事件进展（昨日大事"
            "今日新进展带本人回应）、纪录类、伤退与明日焦点关联。"
            "sec6 跳过休赛日时标题写清休战日期与下一比赛日。"
            "写空砍/独木难支、严禁写率队取胜。有比赛日 01 赛果/02 球星/03 资讯/04 中国球员都不要板块主标题"
        "（老梦：前四个板块都不需要主标题），sec1_headline/sec2_headline/"
        "sec3_headline/sec4_headline 一律返回空字符串\"\"，事实全部写进正文；"
        "03 逐条 subhead 照常写。sec2 只写亮眼数据（老梦：球星表现不用拿全部数据"
        "列流水账，只体现亮眼数据即可）：每人得分+一两项真正亮眼的（三双、"
        "上双篮板/助攻、4+盖帽/抢断、三分全中、0失误大号助攻），严禁列 "
        "3抢断/2篮板/1助攻 之类整行；story_highlights 里的球员（纪录/绝杀/"
        "复出/三双）必须写进 sec2 并点明看点，三双不论得分必写。"
        "球员球队一律中文常用译名（Tyrese Maxey 写"
        "马克西、Giannis Antetokounmpo 写字母哥），不保留英文原名。"
        "①chinese_has_news 为 false 时 sec4_headline/sec4_paras 返回空、"
        "summary 不提中国球员；为 true 时写杨瀚森（blazers_played_this_game_day 为 true 必须写本场对阵比分+出场/未出场，严禁写「今日无比赛」；为 false 按「开拓者今日无比赛+上一场回顾/主帅肯定"
        "（yang_context_cn）+下一场对手时间有望进轮换」结构写，严禁"
        "用上一场旧闻冒充今日消息，可并入 yang_context_cn 的主帅/"
        "队记语境）与 chinese_players；yang_context_cn 非空时必须并入"
        "杨瀚森段（克林根/罗威伤退是机会背景、拓媒发声是上下文，"
        "有比赛日也写），中文 headline 改写成叙述并标来源，"
        "英文翻译改写，不编造标题外细节；sec4 绝不放全联盟伤病名单。"
        "yang_gleague 非空时，杨瀚森段第一句必须写他的发展联盟比赛（球队、比分、"
        "首发/替补、出场分钟、投篮命中、得分篮板盖帽等，数字只用 yang_gleague），"
        "再写召回/当晚NBA是否出场；正文必须体现发展联盟表现（sec4_headline 返回空），"
        "严禁只写「未出场」了事；chinese_players 的 headline "
        "为空表示原标题是标题党，只能依据 summary_cn/facts 写，严禁写问句感叹句。"
        "②games_count 为 0 是全联盟休战日：版面只出四板块（01联盟资讯sec3/02中国球员sec4/03热评sec5/04预告sec6），sec1/sec2不展示，summary写全联盟休战，sec3六条大事、sec5选明日焦点/阵容话题双条、sec6主题条带战绩场均。"
        "③sec3_items 必须按 sec3_candidates 逐条返回对象数组 "
        "[{\"id\": item_id, \"subhead\": 人物+事件短标题, \"body\": "
        "1-2句中文改写}]：只能用给定 id，不要增删条目、不要写标签和来源"
        "（代码拼接）；headline 为中文时换句式改写不抄标题，为英文时翻译"
        "改写；body 数字只能来自该条 headline/description/facts_cn；"
        "名记确认的条目 body 写明「Shams确认」式来源但不要写成官宣。"
        "④休战日板块标题与 sec6_headline 编辑化（人物+事件），严禁「今日赛况/球星动态/交易传闻/"
        "伤病情况/明日赛程」等通用词；sec1 可用 finals.story 与球队篮板"
        "写逆转/碾压故事，只写数据能证明的。"
        "⑤sec2 一整段密排：先胜方球星、再写输球一方的亮眼者（不要套固定转折语），"
        "数字只取 top_scorers（null 不写），triple_double 写三双；"
        "多人同最高分标题写「同砍X分」。人数弹性 4–8 人，看点优先，"
        "宁少勿凑；games_count≥9 时 sec1_intro 从简。"
        "⑥sec4_paras 每段带【分组】前缀（按实际联赛语境：WNBL/WNBA/"
        "NCAA · 校园与青年赛场/CBA · 国内联赛/NBA 赛场），带来源标注；"
        "杨瀚森合计 2-3 句，女篮每段 1-2 句只报核心数据，其他 ≤2 句。"
        "⑦sec5：real_quotes 非空必须原样引用其中一条（sec5_quote 引号体，"
        "引语须为输入引语原文子串，不得改写/换作者），sec5_para 写背景"
        "（对阵比分/事件语境+作者来源+虎扑亮数 lights），有第二条不同"
        "作者时末尾再引一条；为空时 sec5_quote/sec5_para 返回 null，"
        "05 撤版重编号，严禁编辑一句话凑版、严禁编造署名。"
        "⑧sec6_bullets 分析条：焦点战（开球时间、排名、away/home_streak_n "
        "连胜数值、national_tv 为 true 写「全美直播」不带频道名、cn_tv 国内转播，cn_tv 为空严禁"
        "写国内转播）、连胜与止颓（对阵配对双边势头）、腾讯直播或二番战"
        "（upcoming 与 finals 对阵相同才写二番战附上一场比分）。"
        + AI_FLAVOR_PROMPT_RULES +
        "只返回 JSON，不要解释，字段：summary, sec1_headline, sec1_intro, "
        "sec2_headline, sec2_paras（字符串数组）, sec3_headline, "
        "sec3_items（对象数组，见③）, sec4_headline, sec4_paras, "
        "sec5_quote, sec5_para, sec6_headline, sec6_para, "
        "sec6_bullets（字符串数组）。\n"
        + json.dumps(payload_data, ensure_ascii=False)
    )
    if api_key:
        parsed, last_err, model = _llm_call_chain(base_url, api_key, prompt)
    else:
        parsed, last_err, model = None, "未配置LLM_API_KEY", ""
    if parsed is None and _has_backup:
        _bp, _berr, _bmodel = _vllm_sr_backup_call(prompt)
        if _bp is not None:
            log(f"智谱模型链失败（{last_err[:120]}），改用备用 {_bmodel}")
            parsed, model = _bp, _bmodel
        else:
            # 备用失败原因放前面：回退原因截断 200 字时不被智谱长报错挤掉
            last_err = "；".join(x for x in (_berr, f"智谱链：{last_err}") if x)
    if parsed is None:
        reason = f"{last_err}"[:200]
        log(f"LLM 叙述模型链全部失败，回退模板叙述，原因: {reason}")
        note_source("LLM叙述", f"调用失败走模板（{reason}）")
        out = dict(fallback)
        out["source"] = f"template（LLM失败：{reason}）"
        return out
    note_source("LLM叙述", f"已调用{model}")
    out = dict(fallback)
    _reasons = {}  # 逐字段回退原因（可观测性：05/06 为何 template）
    for key in ("summary", "sec1_headline", "sec1_intro", "sec2_headline",
                "sec3_headline", "sec4_headline", "sec5_quote", "sec5_para",
                "sec6_headline", "sec6_para"):
        if isinstance(parsed.get(key), str) and parsed[key].strip():
            out[key] = parsed[key].strip()
    for key in ("sec2_paras", "sec3_items", "sec4_paras"):
        val = parsed.get(key)
        if isinstance(val, list) and val and all(isinstance(x, str) and x.strip() for x in val):
            out[key] = [x.strip() for x in val]
    # 前四板块不要主标题：模型写了也丢弃（记诊断），下游校验不再围绕标题
    if data.get("finals"):
        strip_gameday_headlines(out, data["finals"], parsed)
    # game_notes 始终用模板版：2026-12-19 实测 LLM 多次把胜负/主客写反，
    # 单场点评是纯数据叙述，模板版准确且不输文采，不冒这个险。
    # sec4 校验：有杨瀚森消息时正文必须提到他，否则（LLM 塞了伤病名单等）回退模板
    if chinese_has_news(data):
        sec4_text = "".join(out.get("sec4_paras") or [])
        tracked = ["杨瀚森"] + [i["player"] for i in (data.get("chinese_players") or [])]
        if "杨瀚森" not in sec4_text:
            # 硬保位（2026-12-26 杨瀚森整段缺失）：板块出现就必须
            # 有他（待命+下一场或本场数据），缺失整段回退模板
            log("警告：LLM 的 sec4 缺杨瀚森（硬保位），回退模板 sec4。")
            out["sec4_headline"] = fallback["sec4_headline"]
            out["sec4_paras"] = fallback["sec4_paras"]
            _reasons["sec4_headline"] = _reasons["sec4_paras"] = "sec4缺杨瀚森硬保位校验回退"
        _assign = (data.get("yang") or {}).get("assignment")
        if _assign:
            _s4all = (out.get("sec4_headline") or "") + "".join(
                out.get("sec4_paras") or [])
            if _assign not in _s4all or re.search(
                    r"随开拓者备战|进入大名单待命|待命备战", _s4all):
                log(f"警告：LLM sec4 未写{_assign}或被待命备战覆盖，"
                    "回退模板 sec4。")
                out["sec4_headline"] = fallback["sec4_headline"]
                out["sec4_paras"] = fallback["sec4_paras"]
                _reasons["sec4_headline"] = _reasons["sec4_paras"] = (
                    f"sec4缺{_assign}硬规则校验回退")
    if (data.get("yang") or {}).get("gleague") and out.get("sec4_paras"):
        _cleaned = [strip_yang_standby(p) if "杨瀚森" in p else p
                    for p in out["sec4_paras"]]
        if _cleaned != out["sec4_paras"]:
            note_source("04待命措辞剔除", "发展联盟出场数据优先")
            out["sec4_paras"] = _cleaned
    # 发展联盟硬保位（2026-12-30 重构）：杨瀚森有 G League 出场数据时，
    # sec4 正文必须写出得分（12-30 漏写 22 分首秀），标题也要体现
    _gl = (data.get("yang") or {}).get("gleague")
    if chinese_has_news(data) and _gl:
        _pts = f"{_gl['stats'].get('PTS', '')}分"
        _s4body = "".join(out.get("sec4_paras") or [])
        _s4head = out.get("sec4_headline") or ""
        if _pts not in _s4body or not re.search(r"发展联盟|G联赛|混音", _s4body):
            log("警告：LLM sec4 漏写杨瀚森发展联盟数据，回退模板 sec4。")
            out["sec4_headline"] = fallback["sec4_headline"]
            out["sec4_paras"] = fallback["sec4_paras"]
            _reasons["sec4_headline"] = _reasons["sec4_paras"] = (
                "sec4缺发展联盟数据硬保位回退")
        elif _pts not in _s4head and "发展联盟" not in _s4head:
            out["sec4_headline"] = fallback["sec4_headline"]
            _reasons["sec4_headline"] = "sec4标题未体现发展联盟表现回退"
    # sec4 伤病名单校验：正文出现 2 名以上其他球员（塞了全联盟伤病
    # 名单的典型特征）则回退模板 sec4；杨瀚森本人伤情不受影响。
    if chinese_has_news(data) and out.get("sec4_paras"):
        sec4_text = "".join(out["sec4_paras"])
        tracked = {"杨瀚森"} | {cn for cn, _, _ in CHINESE_PLAYERS}
        _bg_ok = {"克林根", "罗威", "卡尔森"}  # 杨瀚森轮换背景人物
        others = [cn for cn in set(PLAYER_CN.values())
                  if cn not in tracked and cn not in _bg_ok
                  and len(cn) >= 2 and cn in sec4_text]
        if len(others) >= 2:
            log(f"警告：LLM sec4 疑似塞入伤病名单（提到{others[:5]}），回退模板 sec4。")
            out["sec4_headline"] = fallback["sec4_headline"]
            out["sec4_paras"] = fallback["sec4_paras"]
            _reasons["sec4_headline"] = _reasons["sec4_paras"] = f"sec4疑似伤病名单校验回退（{others[:3]}）"
    # 病句拦截：「空砍」不与「砍下/轰下」等动词叠加（2026-12-28）
    for _k in ("sec1_intro", "sec2_headline", "sec2_paras", "summary"):
        _v = out.get(_k)
        if isinstance(_v, list):
            out[_k] = [fix_verb_stack(x) for x in _v]
        elif _v:
            out[_k] = fix_verb_stack(_v)
    # sec2 校验：提到的得分数字须能在 top_scorers 里找到对应球员，
    # 出现数据里没有的「XX分」且球员名不在榜单时整段回退模板
    if out.get("sec2_paras"):
        out["sec2_paras"] = [cn_names_in_text(x)
                             for x in out["sec2_paras"]]
    if out.get("sec2_headline"):
        out["sec2_headline"] = cn_names_in_text(out["sec2_headline"])
    if data["scorers"]:
        scorer_names = {sc["name"] for sc in data["scorers"]}
        sec2_text = "".join(out.get("sec2_paras") or [])
        claimed = set(re.findall(
            r"([\u4e00-\u9fffA-Za-z·]{2,14}?)(?:砍下|得到|贡献|拿下|轰下|交出|揽下)(\d+)分",
            sec2_text))
        def _name_match(claimed_name, scorer_name):
            cn = cn_names_in_text(claimed_name)
            return (scorer_name in cn or cn.endswith(scorer_name)
                    or any(v in cn for v in _name_variants(scorer_name))
                    or scorer_name.split("·")[-1] in cn)
        bad = [(n, pts) for n, pts in claimed
               if not any(str(sc["points"]) == pts
                          and _name_match(n, sc["name"])
                          for sc in data["scorers"])
               # 分数在榜且人名是榜上球员短称变体时不误杀；
               # 只有人、分数都对不上才算编造
               and not (pts in {str(sc["points"])
                                for sc in data["scorers"]}
                        and any(_name_match(n, sc["name"])
                                for sc in data["scorers"]))]
        if bad:
            log(f"警告：LLM sec2 出现榜单外球员得分 {bad}，回退模板 sec2。")
            out["sec2_headline"] = fallback["sec2_headline"]
            out["sec2_paras"] = fallback["sec2_paras"]
            _reasons["sec2_headline"] = _reasons["sec2_paras"] = f"sec2得分对账校验回退（{bad[:2]}）"
    # sec2 三元组对账：分/板/助须同属一人（拼数据整段回退）
    _s2all = (out.get("sec2_headline") or "") + "。".join(
        out.get("sec2_paras") or [])
    _stat_errs = sec2_stat_errors(_s2all, data.get("finals") or [])
    if _stat_errs:
        # K. 先逐人按 box score 修正数字，修不掉才整段回退
        _fixes = []
        _h2, _f = repair_sec2_stats(out.get("sec2_headline") or "",
                                    data.get("finals") or [])
        _fixes += _f
        _p2 = []
        for _para in out.get("sec2_paras") or []:
            _np, _f = repair_sec2_stats(_para, data.get("finals") or [])
            _fixes += _f
            _p2.append(_np)
        _s2fix = _h2 + "。".join(_p2)
        if _fixes and not sec2_stat_errors(_s2fix, data.get("finals") or []):
            log(f"LLM sec2 逐人修正数字 {_fixes}（不整段回退）。")
            note_source("02逐人修正", "；".join(_fixes[:6]))
            out["sec2_headline"], out["sec2_paras"] = _h2, _p2
            _stat_errs = []
    if _stat_errs:
        log(f"警告：LLM sec2 数据拼接 {_stat_errs}，回退模板 sec2。")
        out["sec2_headline"] = fallback["sec2_headline"]
        out["sec2_paras"] = fallback["sec2_paras"]
        _reasons["sec2_headline"] = _reasons["sec2_paras"] = (
            f"sec2三元组对账校验回退（{'；'.join(_stat_errs[:2])}）")
    # 标题编辑化校验：通用词标题回退模板数据标题（逐板块）
    for key in ("sec1_headline", "sec2_headline", "sec3_headline",
                "sec4_headline", "sec6_headline"):
        if out.get(key) and (is_generic_headline(out[key])
                             or english_heavy(out[key])):
            log(f"警告：LLM {key} 是通用词/英文标题「{out[key]}」，回退模板标题。")
            _reasons[key] = f"标题通用词/英文校验回退（原标题「{out[key]}」）"
            out[key] = fallback.get(key)
    # sec1 标题流水账校验：罗列 >=3 支球队/多场结果，或 >=4 名球员配
    # >=3 处得分（2026-12-30 五人得分串烧）的标题回退模板
    # 单点标题（2026-12-23「NBA常规赛：奇才逆转猛龙，活塞击败
    # 雷霆，独行侠大胜勇士」）
    if data.get("finals"):
        # 01 赛果无标题（2027-01-01 老梦拍板）：模型写了也丢弃
        if out.get("sec1_headline"):
            note_source("01标题丢弃", str(out["sec1_headline"])[:20])
        out["sec1_headline"] = ""
        _reasons.pop("sec1_headline", None)
    if out.get("sec1_headline") and out["sec1_headline"] != fallback.get("sec1_headline"):
        _h1 = out["sec1_headline"]
        _teams_in_head = [cn for cn in set(TEAM_CN.values()) if cn in _h1]
        _players_in_head = {sc["name"] for sc in (data["scorers"] or [])
                            if sc.get("name") and sc["name"] in _h1}
        _score_phrases = len(re.findall(r"\d+\+?\s*(?:分|三双)", _h1))
        if (len(_teams_in_head) >= 4 or _h1.startswith("NBA常规赛")
                or (len(_players_in_head) >= 4 and _score_phrases >= 3)):
            log(f"警告：LLM sec1_headline 流水账罗列{_teams_in_head}"
                f"/{len(_players_in_head)}人，回退模板标题。")
            out["sec1_headline"] = fallback.get("sec1_headline")
            _reasons["sec1_headline"] = "标题流水账罗列多场，校验回退"
    # sec1 标题得分对账：与 boxscore/02 正文冲突（2026-12-30
    # 「弗拉格40+三双」实际 39 分）即回退模板标题
    if out.get("sec1_headline") and out["sec1_headline"] != fallback.get("sec1_headline"):
        _e1 = sec1_headline_stat_errors(out["sec1_headline"],
                                        data.get("finals") or [],
                                        data.get("scorers") or [])
        _e1 += sec1_headline_claim_errors(out["sec1_headline"],
                                          data.get("finals") or [],
                                          data.get("standings") or {})
        if _e1:
            log(f"警告：LLM sec1_headline 得分对账失败 {_e1}，回退模板标题。")
            out["sec1_headline"] = fallback.get("sec1_headline")
            _reasons["sec1_headline"] = (
                f"标题得分对账校验回退（{'；'.join(_e1[:2])}）")
    # H. 摘要/导语同样校验「双星X分」与「领跑联盟/东部第一」说法
    for _key in ("summary", "sec1_intro"):
        _v = out.get(_key)
        if isinstance(_v, str) and _v and _v != fallback.get(_key):
            _eh = sec1_headline_claim_errors(_v, data.get("finals") or [],
                                             data.get("standings") or {})
            if _eh:
                log(f"警告：LLM {_key} 说法对账失败 {_eh}，回退模板。")
                out[_key] = fallback.get(_key)
                _reasons[_key] = f"排名/双星说法对账回退（{'；'.join(_eh[:2])}）"
    # 球队归属对账：sec2/标题/总结写反球队整字段回退模板
    for _key in ("sec2_paras", "sec2_headline", "sec1_headline",
                 "sec1_intro", "summary"):
        _val = out.get(_key)
        _text = " ".join(_val) if isinstance(_val, list) else (_val or "")
        if _text and _val != fallback.get(_key):
            _errs = team_attribution_errors(_text, data["scorers"],
                                            data["finals"])
            if _errs:
                log(f"警告：LLM {_key} 球队归属错误 {_errs}，回退模板。")
                out[_key] = fallback.get(_key)
                _reasons[_key] = f"球队归属校验回退（{'；'.join(_errs[:2])}）"
                if _key == "sec2_paras":
                    out["sec2_headline"] = fallback.get("sec2_headline")
                    _reasons["sec2_headline"] = _reasons[_key]
    # sec2 三双校验：数据里没有三双却写了三双（准三双除外）则回退
    if data["scorers"]:
        sec2_text = "".join(out.get("sec2_paras") or [])
        has_triple = any(s.get("triple_double") for s in data["scorers"])
        if not has_triple and re.search(r"(?<!准)三双", sec2_text):
            log("警告：LLM sec2 写了数据里没有的三双，回退模板 sec2。")
            out["sec2_headline"] = fallback["sec2_headline"]
            out["sec2_paras"] = fallback["sec2_paras"]
            _reasons["sec2_headline"] = _reasons["sec2_paras"] = "sec2虚构三双校验回退"
    # sec2 完整性闸门：人数/队名/排序/通用标题，任一不过回退模板
    if data["scorers"] and out.get("sec2_paras") != fallback.get("sec2_paras"):
        _comp_errs = sec2_completeness_errors(
            out.get("sec2_headline"), out.get("sec2_paras") or [],
            data["scorers"], data["finals"])
        if _comp_errs:
            # 模型只写了部分球员、写到的都合格：按数据补齐漏掉的亮眼球员，
            # 不整段丢回模板（2027-01-01 模型写3人即回退，漏里夫斯33分）
            _merged = sec2_fill_missing(out.get("sec2_paras") or [],
                                        data["scorers"], data["finals"])
            if _merged != (out.get("sec2_paras") or []):
                _errs2 = sec2_completeness_errors(
                    out.get("sec2_headline"), _merged, data["scorers"],
                    data["finals"])
                if not _errs2:
                    out["sec2_paras"] = _merged
                    note_source("02数据补齐", "；".join(_comp_errs[:2]))
                    _comp_errs = []
        if _comp_errs:
            log(f"警告：LLM sec2 完整性闸门不过 {_comp_errs}，回退模板。")
            out["sec2_headline"] = fallback["sec2_headline"]
            out["sec2_paras"] = fallback["sec2_paras"]
            _reasons["sec2_headline"] = _reasons["sec2_paras"] = (
                f"sec2完整性校验回退（{'；'.join(_comp_errs[:2])}）")
    # sec5 校验：①有真实引语时必须用上且署名对得上，否则回退模板
    # （模板已用中文真引语）；②无真引语时命中套话、不带具体球队/人物、
    # 或出现编造署名（——某人）则回退模板编辑一句话。
    sec5_text = f"{out.get('sec5_quote') or ''}{out.get('sec5_para') or ''}"
    if any(w in sec5_text for w in _QUOTE_BAD_WORDS):
        log("警告：LLM sec5 含脏话/毒品俚语，回退模板 sec5。")
        out["sec5_quote"] = fallback["sec5_quote"]
        out["sec5_para"] = fallback["sec5_para"]
        _reasons["sec5_quote"] = _reasons["sec5_para"] = "sec5坏词校验回退"
        sec5_text = f"{out.get('sec5_quote') or ''}{out.get('sec5_para') or ''}"
    real_quotes = [q for q in (data.get("quotes") or [])
                   if sec5_quote_relevant(q.get("quote", ""),
                                          data["finals"], data["scorers"],
                                          data.get("upcoming"))]
    if not fallback.get("sec5_quote"):
        # 模板已撤05：LLM 不得用无关引语/编辑句复活该板块
        out["sec5_quote"], out["sec5_para"] = None, None
        _reasons["sec5_quote"] = _reasons["sec5_para"] = "无合格引语撤05"
        real_quotes = []
    if real_quotes:
        # 引语须为输入引语子串（审计13）：引号内文本归一化后须能在
        # 某条输入引语中找到，改写/编造引语回退模板
        def _norm_q(t):
            return re.sub(r"[\s，。！？、；：,.!?;:'\"“”‘’]", "", t or "")
        _quoted = re.findall(r"“([^”]{4,})”", out.get("sec5_quote") or "")
        _quote_ok = bool(_quoted) and any(
            _norm_q(_quoted[0]) in _norm_q(q["quote"]) for q in real_quotes)
        # K. 引语是真实原文子串、只是漏了署名：按原文找回作者补上署名，
        # 不整段回退（2026-12-31 署名命中=False、背景段长=165）
        if _quote_ok and not any(q["author"] in sec5_text for q in real_quotes):
            _src_q = next((q for q in real_quotes
                           if _norm_q(_quoted[0]) in _norm_q(q["quote"])), None)
            if _src_q and _src_q.get("author"):
                _lt = (f"，{_src_q['lights']}亮" if _src_q.get("lights") else "")
                out["sec5_quote"] = (
                    f"“{_quoted[0]}”——{_author_cn(_src_q['author'])}"
                    f"（{_src_q.get('source') or '虎扑'}{_lt}）")
                sec5_text = f"{out.get('sec5_quote') or ''}{out.get('sec5_para') or ''}"
                note_source("05署名补齐", _author_cn(_src_q["author"]))
        if (not _quote_ok
                or not any(q["author"] in sec5_text for q in real_quotes)
                or len(out.get("sec5_para") or "") < 30):
            log("警告：LLM sec5 未使用真实引语/署名对不上/无背景段，回退模板 sec5。")
            out["sec5_quote"] = fallback["sec5_quote"]
            out["sec5_para"] = fallback["sec5_para"]
            _reasons["sec5_quote"] = _reasons["sec5_para"] = (
                f"sec5校验回退（引语原文子串="
                f"{any(q['quote'] in sec5_text for q in real_quotes)}，"
                f"署名命中="
                f"{any(q['author'] in sec5_text for q in real_quotes)}，"
                f"背景段长={len(out.get('sec5_para') or '')}）")
        # 双引语补齐：LLM 只用一条时代码补第二条真实引语
        _sec5_now = f"{out.get('sec5_quote') or ''}{out.get('sec5_para') or ''}"
        _used = next((q["author"] for q in real_quotes
                      if q["author"] in _sec5_now), "")
        _para_now = out.get("sec5_para") or ""
        # 已有第二条就不再补（2027-01-01 模板段已含第二条，署名显示为
        # 「一位虎扑网友」与原作者名对不上，被再补一遍导致整段重复）
        _has_second = sec5_has_second_quote(_para_now, real_quotes, _used)
        if _used and not _has_second:
            out["sec5_para"] = (out.get("sec5_para") or "") + \
                second_quote_sentence(real_quotes, _used,
                                      len(out.get("sec5_para") or ""),
                                      finals=data.get("finals") or [],
                                      scorers=data.get("scorers") or [])
    elif fallback.get("sec5_quote"):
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
            _reasons["sec5_quote"] = _reasons["sec5_para"] = (
                f"套话{cliche}/无具体人物/编造署名校验回退")
    if not parsed.get("sec5_quote") or not parsed.get("sec5_para"):
        _reasons.setdefault("sec5_quote", "LLM未提供sec5_quote")
        _reasons.setdefault("sec5_para", "LLM未提供sec5_para")
    # sec6 分析条：接受 LLM 的 sec6_bullets（2-4 条、每条够具体），
    # 否则用模板分析条；sec6_para 与 bullets 保持一致
    bullets = parsed.get("sec6_bullets")
    # K. 多于 4 条且前 4 条合格就截到 4 条，不整段回退（2026-12-31 9 条）
    if isinstance(bullets, list) and len(bullets) > 4:
        _valid = [x for x in bullets if isinstance(x, str) and len(x.strip()) >= 8]
        if len(_valid) >= 2:
            note_source("06条数截断", f"{len(bullets)}→{min(4, len(_valid))}")
            bullets = _valid[:4]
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
        if not bullets:
            _reasons["sec6_bullets"] = "LLM未提供sec6_bullets"
        elif not isinstance(bullets, list):
            _reasons["sec6_bullets"] = "sec6_bullets非数组校验回退"
        else:
            _short = [len(x.strip()) for x in bullets
                      if isinstance(x, str) and len(x.strip()) < 8]
            _cctv_bad = (any("CCTV" in x for x in bullets
                             if isinstance(x, str))
                         and not any("CCTV5" in (g.get("cn_tv") or [])
                                     for g in data["upcoming"]))
            _reasons["sec6_bullets"] = (
                f"sec6_bullets校验回退（{len(bullets)}条，"
                f"过短条长={_short}，CCTV无源={_cctv_bad}）")
    # sec6 相对日期称呼校正（后天不得叫明天）+ 来源字样剥离
    _rel, _rel_tag = relative_day_word(report_date, data["upcoming"])
    for _k in ("sec6_headline", "sec6_para"):
        if out.get(_k):
            if _rel != "明天":
                out[_k] = out[_k].replace("明天", _rel).replace("明日", _rel_tag)
            out[_k] = scrub_display_sources(out[_k])
    if out.get("sec6_bullets"):
        out["sec6_bullets"] = [scrub_display_sources(b)
                               for b in out["sec6_bullets"]]
        out["sec6_para"] = " ".join(out["sec6_bullets"])
    # sec6 标题与正文首条对齐（2026-12-30 标题写活塞/奇才，正文首条
    # 却是火箭客场挑战勇士）：从最终 sec6_bullets 首条动态生成焦点战标题
    if out.get("sec6_bullets"):
        _pair = _focus_pair_from_bullet(out["sec6_bullets"][0])
        if _pair:
            _new6 = f"{_rel_tag}焦点战：{_pair[0]}VS{_pair[1]}"
            if out.get("sec6_headline") != _new6:
                log(f"警告：LLM sec6_headline 与首条焦点战不一致，改为「{_new6}」。")
                out["sec6_headline"] = _new6
                _reasons["sec6_headline"] = "sec6标题按首条焦点战动态生成"
    # sec4 分组归位/来源标注/英文原因中文化（normalize 内处理
    # COACH'S DECISION 等），之后再做英文校验
    if chinese_has_news(data) and out.get("sec4_paras"):
        out["sec4_paras"] = normalize_sec4_paras(out["sec4_paras"], data)
        # 补标后仍有段落缺来源（提到资讯外球员/泛泛段落）则回退模板
        _sec4_text = " ".join(out["sec4_paras"])
        _por_played = any(BLAZERS_ABBR in (g["home"]["abbr"],
                                           g["away"]["abbr"])
                          for g in data["finals"])
        _contradict = (
            (_por_played and re.search(
                r"开拓者[^。]{0,12}(今日|本日|本比赛日)?无比赛", _sec4_text))
            or (not _por_played and re.search(
                r"本场[^。]{0,20}未出场（教练决定）", _sec4_text)))
        if _contradict:
            log("警告：LLM sec4 与01赛果矛盾（开拓者有无比赛），回退模板。")
            out["sec4_headline"] = fallback["sec4_headline"]
            out["sec4_paras"] = normalize_sec4_paras(
                fallback["sec4_paras"] or [], data)
            _reasons["sec4_headline"] = _reasons["sec4_paras"] = (
                "sec4与01一致性校验回退：有比赛却写无比赛"
                if _por_played else
                "sec4与01一致性校验回退：无比赛却写本场未出场")
        elif any(not re.search(r"来源[:：]|据[^，。]{1,12}报道", para)
                 and "杨瀚森" not in para
                 for para in out["sec4_paras"]):
            log("警告：LLM sec4 补标后仍缺来源标注，回退模板 sec4。")
            out["sec4_headline"] = fallback["sec4_headline"]
            out["sec4_paras"] = normalize_sec4_paras(
                fallback["sec4_paras"] or [], data)
            _reasons["sec4_headline"] = _reasons["sec4_paras"] = (
                "sec4非杨瀚森段缺来源标注校验回退")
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
        _reasons["sec4_headline"] = _reasons["sec4_paras"] = "sec4英文残留校验回退"
    if not chinese_has_news(data):
        # 无消息整块省略，不信任模型自觉，强制清空
        out["sec4_headline"], out["sec4_paras"] = None, None
    _validation_removed = 0
    # ID 锚定组装（审计12）：LLM 返回 [{id,subhead,body}]，标签与
    # 来源代码拼接；id 不在输入集丢弃，缺失条用模板补位
    _raw_sec3 = parsed.get("sec3_items")
    if isinstance(_raw_sec3, list) and _raw_sec3 and \
            all(isinstance(x, dict) for x in _raw_sec3):
        _by_id = {x["item_id"]: x for x in _selected}
        _assembled, _used_ids = [], set()
        for entry in _raw_sec3:
            cand = _by_id.get(str(entry.get("id", "")))
            if cand is None or cand["item_id"] in _used_ids:
                _validation_removed += 1
                log(f"警告：LLM sec3 id 不在输入集/重复，丢弃 {entry.get('id')}")
                continue
            subhead = fix_editorial_typos(strip_sec3_label_prefix(
                str(entry.get("subhead") or cand.get("subhead") or "")))
            body = fix_editorial_typos(
                str(entry.get("body") or "").strip())
            # 标题正文对账：小标题人物须与候选条一致，否则用候选小标题
            _sub_entities = _entities_in(subhead)
            _cand_entities = set(_item_persons(cand))
            if _sub_entities and _cand_entities and not (
                    set(_sub_entities) & _cand_entities):
                subhead = fix_editorial_typos(
                    cand.get("subhead") or subhead)
            _cand_nums = (extract_numbers(cand.get("headline"))
                          | extract_numbers(cand.get("description"))
                          | extract_numbers(cand.get("summary_cn"))
                          | {str(i) for i in range(13)})
            _ok, _bad = numbers_ok(body + subhead, _cand_nums)
            if (not body or english_heavy(subhead) or english_heavy(body)
                    or not re.search(r"[\u4e00-\u9fff]", subhead)
                    or RECAP_CN_PATTERNS.search(body) and cand["label_full"] != "伤病"
                    or not _ok):
                _validation_removed += 1
                log(f"警告：LLM sec3 {cand['item_id']} 校验不合格"
                    f"（越界数字{_bad}），用模板条补位。")
                _assembled.append(cand["template_text"])
            else:
                _lab = reconcile_sec3_label(cand, cand["label_full"])
                _mark = "（传闻）" if _lab == "传闻" else ""
                _progress = _sec3_progress_mark(_lab, body)
                _src = display_source(cand.get("source") or "",
                                      section="sec3")
                _suffix = f"（来源：{_src}）" if _src else ""
                _assembled.append(
                    f"{subhead}{_mark}："
                    f"{body.rstrip(chr(12290))}{_progress}。{_suffix}")
            _used_ids.add(cand["item_id"])
        for cand in _selected:
            if cand["item_id"] not in _used_ids:
                _assembled.append(cand["template_text"])
        out["sec3_items"] = _assembled
    if isinstance(out.get("sec3_items"), list):
        # 战报过滤 + 条目校验：sec3 只留场外动态，每条须中文小标题+
        # 来源标注+非汇总帖（2026-12-20 英文标题/汇总帖/缺来源三漏）
        before = len(out["sec3_items"])
        out["sec3_items"] = [
            item for item in out["sec3_items"]
            if ("伤情：" in item[:20] or not RECAP_CN_PATTERNS.search(item))
            and sec3_item_ok(item)]
        _validation_removed += before - len(out["sec3_items"])
        if len(out["sec3_items"]) < before:
            log(f"警告：LLM sec3 剔除 {before - len(out['sec3_items'])} 条"
                "战报式/英文标题/缺来源/汇总帖条目。")
        # 交易传闻误挂里程碑标签纠正（2026-12-30「里程碑（传闻）：
        # 勇士与奇才达成重磅交易…（待官宣）」，标签与事件矛盾）
        _fixed3 = []
        for _it in out["sec3_items"]:
            _head_part = re.split(r"[：:]", _it, maxsplit=1)[0]
            if ("里程碑" in _head_part and ("传闻" in _head_part or re.search(
                    r"待官宣|尚未官宣", _it))
                    and re.search(r"交易|送往|换来|换回|送至", _it)):
                _it = _it.replace("里程碑", "交易动态", 1)
                log("警告：LLM sec3 交易传闻误挂里程碑，改标交易动态。")
            _fixed3.append(_it)
        out["sec3_items"] = _fixed3
        # 剔除后或条数太少时，用模板中文条目补位（中文源优先已在
        # 模板排序里体现），宁可少放也不把英文原文塞进日报
        fallback_items = [i for i in (fallback.get("sec3_items") or [])
                          if not english_heavy(i)]
        # 条数上限代码硬截断（审计15），补位按事件簇去重
        target = min(len(fallback_items),
                     filler_budget(len(data["finals"]),
                                   chinese_has_news(data))["sec3"])
        if len(out["sec3_items"]) < target:
            have = {re.sub(r"^(?:\[[^\]]+\]\s*)?([^：:]+)[：:].*", r"\1", i)
                    for i in out["sec3_items"]}
            _have_clusters = {_cluster_key({"headline": i}) for i in out["sec3_items"]}
            for item in fallback_items:
                if len(out["sec3_items"]) >= target:
                    break
                sub = re.sub(r"^(?:\[[^\]]+\]\s*)?([^：:]+)[：:].*", r"\1", item)
                _ck = _cluster_key({"headline": item})
                # 同事件不同小标题（12-31「鹈鹕主场迎战湖人…」与补位
                # 「鹈鹕动态：…」）按正文同事件去重
                _body = item.split("：", 1)[-1]
                _dup_ev = any(sec3_same_event(_body, x.split("：", 1)[-1], 0.55)
                              for x in out["sec3_items"])
                if (sub not in have and not _dup_ev
                        and not (_ck[0] and _ck in _have_clusters)):
                    out["sec3_items"].append(item)
                    have.add(sub)
                    _have_clusters.add(_ck)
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
            if "伤情：" in item[:20]:
                inj_n += 1
                if inj_n > 2:
                    continue
            kept.append(item)
        if inj_n > 2:
            log(f"警告：LLM sec3 伤病条 {inj_n} 条超上限，已砍到 2 条。")
        # LLM 输出再验同人重复（分类不同也算重复），删重后模板补位
        _target3 = filler_budget(len(data["finals"]),
                                 chinese_has_news(data))["sec3"]
        _before_dedup = len(kept)
        kept = dedupe_sec3_texts(kept, fallback_items, _target3)
        if len(kept) < _before_dedup:
            log(f"LLM sec3 同人重复剔除 {_before_dedup - len(kept)} 条"
                "（含补位后净变化）。")
        out["sec3_items"] = kept[:_target3]
    # 03 终检对账：跨板块同事件、言论配额/位置、官方话题头条、
    # 代言解约误拼、标题实体须出现在正文条目中
    if isinstance(out.get("sec3_items"), list) and out["sec3_items"]:
        out["sec3_items"] = [fix_editorial_typos(x)
                             for x in out["sec3_items"]]
        _sec4_text = " ".join(out.get("sec4_paras") or [])
        _kept3, _stmt_n = [], 0
        for _item in out["sec3_items"]:
            _persons = _item_persons({"headline": _item})
            _grp = _core_event_group(None, _item)
            if _sec4_text and any(
                    person in _sec4_text
                    and _grp == _core_event_group(None, _sec4_text)
                    and _grp in ("伤情", "去留") for person in _persons):
                _validation_removed += 1
                continue
            if _sec3_is_statement(_item):
                if _stmt_n >= 1 or len(_kept3) < 3:
                    _validation_removed += 1
                    continue
                _stmt_n += 1
            _kept3.append(_item)
        # 官方话题/言论不得头条：移到言论允许位置或剔除
        if _kept3 and ("NBA官方" in _kept3[0]
                       and (_sec3_is_statement(_kept3[0])
                            or "话题" in _kept3[0])):
            _head = _kept3.pop(0)
            if len(_kept3) >= 3 and _stmt_n <= 1:
                _kept3.insert(3, _head)
            else:
                _validation_removed += 1
        out["sec3_items"] = _kept3 or fallback.get("sec3_items")
        if out.get("sec3_headline"):
            out["sec3_headline"] = fix_editorial_typos(out["sec3_headline"])
            _head_entities = _entities_in(out["sec3_headline"])
            _items_text = " ".join(out["sec3_items"] or [])
            if _head_entities and not any(
                    e in _items_text for e in _head_entities):
                log("警告：LLM sec3_headline 实体不在正文条目中，"
                    "回退模板标题。")
                out["sec3_headline"] = fallback.get("sec3_headline")
                _reasons["sec3_headline"] = "sec3标题正文对账回退"
    # 数字白名单对账（审计13）：越界字段回退模板对应字段
    _whitelist = build_number_whitelist(data, fallback, _selected)
    for _key in ("summary", "sec1_headline", "sec1_intro", "sec2_headline",
                 "sec3_headline", "sec4_headline", "sec6_headline"):
        if out.get(_key) and out[_key] != fallback.get(_key):
            _ok, _bad = numbers_ok(out[_key], _whitelist)
            if not _ok:
                log(f"警告：LLM {_key} 数字越界 {_bad}，回退模板。")
                out[_key] = fallback.get(_key)
                _reasons[_key] = f"数字白名单校验回退（越界{_bad}）"
                _validation_removed += 1
    for _key in ("sec2_paras", "sec4_paras", "sec6_bullets"):
        if out.get(_key) and out[_key] != fallback.get(_key):
            _ok, _bad = numbers_ok(" ".join(out[_key]), _whitelist)
            if not _ok:
                log(f"警告：LLM {_key} 数字越界 {_bad}，回退模板。")
                out[_key] = fallback.get(_key)
                _reasons[_key] = f"数字白名单校验回退（越界{_bad}）"
                if _key == "sec6_bullets" and out[_key]:
                    out["sec6_para"] = " ".join(out[_key])
                _validation_removed += 1
    if out.get("sec6_para") and out["sec6_para"] != fallback.get("sec6_para"):
        _ok, _bad = numbers_ok(out["sec6_para"], _whitelist)
        if not _ok:
            out["sec6_para"] = fallback.get("sec6_para")
            _validation_removed += 1
    # 终检兜底：通用词/英文标题（所有校验完成后仍通用则回退模板）
    for _key in ("sec1_headline", "sec2_headline", "sec3_headline",
                 "sec4_headline", "sec6_headline"):
        if out.get(_key) and (is_generic_headline(out[_key])
                              or english_heavy(out[_key])):
            _alt = fallback.get(_key)
            if (_alt and _alt != out[_key]
                    and not is_generic_headline(_alt)
                    and not english_heavy(_alt)):
                log(f"警告：终检 {_key} 是通用词/英文标题「{out[_key]}」，"
                    "回退模板标题。")
                out[_key] = _alt
                _reasons[_key] = "标题通用词/英文终检回退"
    # sec4 标题不得抢 06 的赛程/焦点战内容（2026-12-30 04 标题写
    # 「杨瀚森未出场，明日焦点战：活塞VS鹈鹕，奇才VS猛龙」）
    if out.get("sec4_headline") and re.search(
            r"焦点战|明日赛程|明日预告|VS|vs\.", out["sec4_headline"]):
        _alt = fallback.get("sec4_headline")
        if _alt and _alt != out["sec4_headline"]:
            log(f"警告：LLM sec4_headline 混入06赛程/焦点战内容，回退模板标题。")
            out["sec4_headline"] = _alt
            _reasons["sec4_headline"] = "sec4标题混入06焦点战内容校验回退"
    # 跨板块标题撞车去重（2026-12-30 04 与 05 标题几乎完全重复）
    _head_keys = ("sec1_headline", "sec2_headline", "sec3_headline",
                  "sec4_headline", "sec6_headline")
    for _key in _head_keys:
        _v = out.get(_key)
        if not _v or _v == fallback.get(_key):
            continue
        for _other in _head_keys:
            if _other == _key or not out.get(_other):
                continue
            if _headline_similarity(_v, out[_other]) >= 0.72:
                log(f"警告：LLM {_key} 与 {_other} 标题撞车，回退模板标题。")
                out[_key] = fallback.get(_key)
                _reasons[_key] = f"跨板块标题撞车校验回退（与{_other}重复）"
                break
    # F. 队名残片修复（全部标题/段落）+ 04 标题数据构造优先：杨瀚森有
    # 发展联盟数据时标题用代码按数据拼（模型标题曾截成「拓下一战」）
    for _key in ("summary", "sec1_headline", "sec1_intro", "sec2_headline",
                 "sec3_headline", "sec4_headline", "sec5_para",
                 "sec6_headline", "sec6_para"):
        if isinstance(out.get(_key), str):
            out[_key] = repair_team_fragments(out[_key])
    for _key in ("sec2_paras", "sec4_paras", "sec6_bullets", "sec3_items"):
        if isinstance(out.get(_key), list):
            out[_key] = [repair_team_fragments(x) if isinstance(x, str) else x
                         for x in out[_key]]
    _yd = data.get("yang") or {}
    if _yd.get("gleague_headline") and fallback.get("sec4_headline") \
            and out.get("sec4_headline") != fallback["sec4_headline"] \
            and chinese_has_news(data):
        out["sec4_headline"] = fallback["sec4_headline"]
        _reasons["sec4_headline"] = "sec4标题按发展联盟数据构造优先"
    # G. 召回当天 NBA 比赛出场/未出场必须写：模型漏写就把数据句补进
    # 杨瀚森段落（不整段回退）
    _rg = _yd.get("recall_game")
    if _rg and out.get("sec4_paras") and chinese_has_news(data):
        _body = "".join(out["sec4_paras"])
        _need = "未出场" if "未出场" in _rg else "未进入" if "未进入" in _rg else "出场"
        if _need not in _body or not re.search(r"召回当天|当天|当晚", _body):
            _paras = list(out["sec4_paras"])
            _idx = next((i for i, x in enumerate(_paras) if "杨瀚森" in x), 0)
            _paras[_idx] = _paras[_idx].rstrip("。") + "。" + _rg + "。"
            out["sec4_paras"] = _paras
            _reasons["sec4_paras"] = "sec4补写召回当天出场情况"
            note_source("04召回当天补写", _rg)
    # 去 AI 味检查（2027-01-01 17:51 老梦批准）：所有事实校验之后、出口前
    out["ai_flavor"] = apply_ai_flavor_gate(out, fallback, _reasons)
    if data.get("finals"):
        for _k in GAMEDAY_NO_HEADLINE_KEYS:
            out[_k] = ""
            _reasons[_k] = "前四板块不要主标题（老梦2027-01-01）"
    # 逐字段来源记录（审计15）
    out["provenance"] = {}
    for _key in ("summary", "sec1_headline", "sec1_intro", "sec2_headline",
                 "sec2_paras", "sec3_headline", "sec3_items",
                 "sec4_headline", "sec4_paras", "sec5_quote", "sec5_para",
                 "sec6_headline", "sec6_bullets"):
        if out.get(_key) == fallback.get(_key):
            _r = _reasons.get(_key) or (
                f"LLM未提供{_key}" if not parsed.get(_key)
                else "LLM输出与模板一字不差（未触发校验回退）")
            out["provenance"][_key] = f"template（{_r}）"
        else:
            out["provenance"][_key] = "llm"
    out["sec3_selection"] = [
        f"{x.get('event', '动态')}:{x.get('score', 0)}:{x.get('source', '')}"
        for x in _selected]
    out["validation_removed"] = _validation_removed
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


def _actual_source_names(data, nar):
    """本期实际贡献来源（页脚诚实化）：ESPN 数据骨架 + 上版条目
    署名里出现的中文源/官方源，没贡献的不写。"""
    names = []
    if not data.get("espn_fallback") and (
            data.get("finals") or data.get("upcoming")
            or data.get("standings") or data.get("scorers")):
        names.append("ESPN")
    text = " ".join(x if isinstance(x, str) else str(x)
                    for x in (nar.get("sec3_items") or []))
    text += " " + " ".join(nar.get("sec4_paras") or [])
    # L. 卡片来源行里真实写出的源也计入（01 比分互校源、05 引语源）
    text += " " + " ".join(sec1_check_sources(data.get("finals") or []))
    text += " " + str(nar.get("sec5_para") or "") + str(nar.get("sec5_quote") or "")
    for name in ("新浪体育", "直播吧", "虎扑", "NBA官方",
                 "腾讯体育", "腾讯企鹅号"):
        in_items = name in text or any(
            display_source(i.get("source") or "") == name
            for i in (data.get("chinese_players") or []))
        if name == "虎扑" and any(
                "虎扑" in (q.get("source") or "")
                for q in (data.get("quotes") or [])):
            in_items = True
        if in_items and name not in names:
            names.append(name)
    return names


def _cutoff_label(report_date):
    """03 截稿时点标注：当日生成写实际北京时间，补跑旧日期写
    计划截稿 14:30，不冒充实时。"""
    now = datetime.now(BEIJING)
    if now.date() == report_date:
        return f"截至北京时间{now:%H:%M}截稿，传闻条目待官宣"
    return "截至北京时间14:30截稿，传闻条目待官宣"


def build_html(report_date, data, nar):
    """组装长图 HTML。板块动态编号：中国球员板块无消息时整块省略，
    后续板块编号自动顺延，不出现空板块；颜色按板块类型保持红/蓝交替感。"""
    enforce_chinese_sections(nar)  # 幂等：main 已带模板兜底处理过一次
    date_dot = f"{report_date.year}.{report_date.month:02d}.{report_date.day:02d}"
    weekday = WEEKDAY_CN[report_date.weekday()]
    finals = data["finals"]
    eyebrow_games = f"全联盟{len(finals)}场" if finals else "全联盟休战"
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

    # 休战日学loomy四板块重编：01资讯/02中国球员/03热评/04预告，
    # 不留赛果/球星空板块凑数
    if finals:
        # 今日赛果（红签）：标题 + 逐场比分牌 + 来源行；无比赛日放资讯导语
        # 01 赛果无标题（2027-01-01 老梦拍板）：不渲染 c-title
        body = ""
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
        src1 = (f"虎扑 · 直播吧 · 新浪体育（{len(finals)}场赛果由中文源"
                "构造，ESPN接口本期不可用）" if data.get("espn_fallback")
                else (f"ESPN · {' · '.join(sec1_check_sources(finals))}"
                      f"（{len(finals)}场客主与比分交叉核对）"
                      if sec1_check_sources(finals)
                      else f"ESPN（{len(finals)}场赛果，中文源本期未参与比分互校）"))
        if data["stale_days"]:
            gd = data["game_day"]
            src1 = (f"北京时间今天的比赛尚未打完，以下为最近一个比赛日"
                    f"（美东{gd.month}月{gd.day}日）赛果 · " + src1)
        elif data["pending"]:
            src1 = f"另有 {data['pending']} 场尚未结束，未计入本期 · " + src1
        if data.get("ranking_movement"):
            body += (f'<div class="c-body">'
                     f'{esc(data["ranking_movement"])}</div>')
        body += ('<div class="c-divider" style="margin-top:14px"></div>'
                 f'<div class="c-src">{esc(src1)}</div>')
        parts.append(card(next_num(), tag1, body))

        # 球星表现/动态（蓝签）：标题 + 叙述段落
        body = (f'<div class="c-title">{esc(nar["sec2_headline"])}</div>'
                if nar.get("sec2_headline") else "")
        for para in nar["sec2_paras"]:
            body += f'<div class="c-body">{esc(para)}</div>'
        body += ('<div class="c-divider"></div>'
                 '<div class="c-src">ESPN球员数据 · 虎扑 · 直播吧赛后报道</div>')
        # 标签与内容相符：40+ 独秀才「一人之夜」，群星夜用「今日群星」
        _top_pts = max((x.get("points") or 0)
                       for x in (data.get("scorers") or [{}]))
        _n40 = sum(1 for x in (data.get("scorers") or [])
                   if (x.get("points") or 0) >= 40)
        _top_row = max((data.get("scorers") or [{}]),
                       key=lambda x: x.get("points") or 0)
        _winner_cns = {g["away"]["cn"] if g["away"]["winner"] else g["home"]["cn"]
                       for g in finals}
        # 一人之夜仅限多场日胜方独秀；少场日/空砍40用今日群星
        # （loomy 3场日奎克利空砍40 仍标今日群星）
        sec2_tag = ("球星表现 · 一人之夜"
                    if _top_pts >= 40 and _n40 == 1 and len(finals) >= 5
                    and _top_row.get("team") in _winner_cns
                    else "球星表现 · 今日群星") if finals else "球星动态 · 场外速览"
        parts.append(card(next_num(), sec2_tag, body, blue=True))

    # 联盟资讯（红签）：标题 + 红点列表，官宣/传闻/伤病/球星/话题加粗前缀
    body = ((f'<div class="c-title">{esc(nar["sec3_headline"])}</div>'
             if nar.get("sec3_headline") else "") + '<ul class="c-list">')
    for item in nar["sec3_items"]:
        # 只展示「小标题：内容」，分类标签不渲染（老梦要求去啰嗦）；
        # 旧 [标签] 前缀若残留也剥掉
        rest = re.sub(r"^\[(?:官宣|传闻|伤病|球星·官宣|球星·传闻|话题|"
                      r"球队·官宣|球队·传闻)\]\s*", "", item)
        sub = re.match(r"([^：:]{2,24})[：:]\s*(.*)", rest, re.DOTALL)
        if sub:
            body += (f"<li><b>{esc(sub.group(1))}：</b>"
                     f"{esc(sub.group(2))}</li>")
        else:
            body += f"<li>{esc(rest)}</li>"
    _sec3_text = " ".join(nar["sec3_items"])
    _src3_parts = []
    for _nm in ("NBA官方", "新浪体育", "虎扑", "直播吧",
                "腾讯体育", "腾讯企鹅号", "ESPN"):
        if _nm in _sec3_text:
            _src3_parts.append(_nm + ("NBA资讯" if _nm == "直播吧" else ""))
    if not _src3_parts:
        _src3_parts = ["ESPN"] if data.get("standings") else ["直播吧NBA资讯"]
    if re.search(r"Shams|Stein|队记", _sec3_text):
        _src3_parts.append("Shams／队记报道")
    body += ('</ul><div class="c-divider"></div>'
             f'<div class="c-src">{" · ".join(_src3_parts)}'
             f'（{_cutoff_label(report_date)}）</div>')
    parts.append(card(next_num(), "联盟资讯 · 场外速览", body))

    # 中国球员（蓝签）：无消息整块省略（不硬加），有消息才出现
    if nar.get("sec4_paras"):
        body = (f'<div class="c-title">{esc(nar["sec4_headline"])}</div>'
                if nar.get("sec4_headline") else "")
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
        _src4_parts = []
        if (data.get("yang") or {}).get("has_news"):
            _src4_parts.append("ESPN比赛数据")
        for _i in (data.get("chinese_players") or []):
            _d = display_source(_i.get("source") or "")
            if _d and _d not in _src4_parts:
                _src4_parts.append(_d)
        _src4 = " · ".join(_src4_parts) or "中文源留洋动态"
        body += ('<div class="c-divider"></div>'
                 f'<div class="c-src">{esc(_src4)}</div>')
        parts.append(card(next_num(), "中国球员 · 追踪", body, blue=True))

    # 球迷热评（红签）：引语/点评句做标题，背景段做正文（loomy 式）
    _q = next((q for q in (data.get("quotes") or [])
               if q.get("author") and q["author"] in (nar.get("sec5_para") or "")),
              None)
    if _q and "虎扑" in (_q.get("source") or ""):
        _zone = re.search(r"([\u4e00-\u9fff]{2,6}专区)", _q.get("thread", ""))
        sec5_src = f"虎扑{_zone.group(1) if _zone else ''}热评"
    elif _q:
        sec5_src = display_source(_q.get("source") or "") or "公开报道"
    else:
        sec5_src = "公开报道"
    if nar.get("sec5_quote") and nar.get("sec5_para"):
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
        _rel, _rel_tag = relative_day_word(report_date, upcoming)
        _is_xmas_tag = (sched_date.month, sched_date.day) == (12, 26)
        tag6 = (f"明日预告 · {sched_date.month}月{sched_date.day}日 · "
                f"圣诞大战{len(upcoming)}场" if _is_xmas_tag and not finals
                else f"{_rel_tag}预告 · {sched_date.month}月{sched_date.day}日"
                f"{WEEKDAY_SHORT[sched_date.weekday()]} · {len(upcoming)}场")
        body += (
            '<div class="sched">'
            f'<div class="sched-cap">'
            + (f'{_rel_tag}（{sched_date.month}月{sched_date.day}日，北京时间）'
               f'NBA共{len(upcoming)}场，全部为圣诞大战；格式「客队 vs 主队」'
               if _is_xmas_tag and not finals else
               f'{_rel_tag}（{sched_date.month}月{sched_date.day}日，'
               '北京时间）NBA 全部赛程，格式「客队 vs 主队」')
            + '</div>'
            '<div class="sched-grid">'
        )
        for g in upcoming:
            tm = re.search(r"(\d{2}:\d{2})", beijing_tipoff(g))
            _short = {"腾讯视频": "腾讯", "CCTV5": "CCTV5",
                      "劲爆体育": "劲爆", "互动直播": "互动"}
            _disp = display_cn_tv(g)
            tv_tag = (" ·" + "/".join(_short.get(c, c)
                     for c in _disp)) if _disp else ""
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
             '<div class="c-src">ESPN赛程 · 直播吧转播标注'
             + (f'（圣诞大战{len(upcoming)}场）'
                if upcoming and (sched_date.month, sched_date.day) == (12, 26)
                and not finals else
                f'（{len(upcoming)}场赛程与开赛时间）')
             + '</div>')
    parts.append(card(next_num(), tag6, body, blue=True, style="margin:15px 34px 0;"))

    # 页脚来源诚实化（2026-12-29 老梦拍板，覆盖 loomy 套装）：
    # 按本期实际贡献署名，ESPN 数据骨架写明，腾讯企鹅号不洗白
    _names = _actual_source_names(data, nar)
    _names_txt = "、".join(_names) if _names else "公开报道"
    _footer_src = (
        f"<p>信息来源：{_names_txt}；ESPN提供球员数据、排名"
        f"与赛程，今日（{report_date.month}月{report_date.day}日）"
        "NBA无赛程经ESPN赛程确认，资讯与中国球员动态按条署名，"
        "传闻条目待官宣。</p>" if not finals else
        f"<p>信息来源：{_names_txt}；ESPN提供赛果、球员数据、排名"
        "与赛程，"
        + (f"比分经{'、'.join(sec1_check_sources(finals))}交叉核对，"
           if sec1_check_sources(finals) else "比分以ESPN为准，")
        + "资讯与中国球员动态按条署名，传闻条目待官宣。</p>")
    parts.append(
        '<div class="footer">' + _footer_src +
        "<p>本简报内容均整理自公开报道，仅供休闲参考，不构成任何投资或决策建议；"
        "如有疏漏或出入，以官方发布为准。</p>"
        f"<p>出品日期：{report_date.year}年{report_date.month}月{report_date.day}日"
        f"（北京时间）· {'常规赛版' if report_date.month in (10,11,12,1,2,3,4) else '季后赛版' if report_date.month in (5,6) else '休赛期版'}"
        " · NBA每日战报</p>"
        "</div></div></body></html>"
    )
    # 每源抓取/入选状态摘要随归档保存（HTML 注释，不显示在长图里）
    # 逐字段来源 + sec3 入选清单 + 校验剔除数 + 英文残留告警随归档
    # 注释保存（审计15/16），不显示在长图里
    _prov = nar.get("provenance") or {}
    _prov_text = ",".join(f"{k}={v}" for k, v in _prov.items())
    _sel_text = "；".join(nar.get("sec3_selection") or [])
    _eng = scan_english_residue(nar)
    _page_en = page_english_residue("\n".join(parts))
    if _page_en:
        _eng = _eng + [f"页面:{'/'.join(_page_en[:6])}"]
    if _eng:
        log(f"警告：上版前英文残留扫描命中字段 {_eng}")
    status_text = "；".join(f"{k}={v}" for k, v in SOURCE_STATUS.items())
    parts.append(
        f"<!-- 数据源状态: {esc(status_text)}；"
        f"叙述来源={esc(nar.get('source', ''))}；"
        f"逐字段来源: {esc(_prov_text)}；"
        f"sec3入选(事件:分数:来源): {esc(_sel_text)}；"
        f"校验剔除={nar.get('validation_removed', 0)}；"
        f"英文残留告警={esc(','.join(_eng) or '无')}；"
        f"未映射译名={esc(','.join(sorted(_UNMAPPED_NAMES)) or '无')}；"
        f"{_standings_snapshot_comment(data.get('standings') or {})}；"
        f"{_espn_pool_comment()} -->")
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

    if data["finals"]:  # 休战日四板块重编，不留空赛果/球星板块
        head("今日赛果")
        lines += [x for x in (nar["sec1_intro"],) if x]
        for g, note in zip(data["finals"], nar["game_notes"]):
            lines.append(f"- {game_line(g)}。{note}")
        if data.get("ranking_movement"):
            lines.append(data["ranking_movement"])
        head("球星表现 · 今日群星")
        lines += [x for x in (nar.get("sec2_headline"),) if x]
        lines += nar["sec2_paras"]
        for i, s in enumerate(data["scorers"], 1):
            lines.append(f"{i}. {s['name']}（{s['team']}）{stat_line_cn(s)}｜{s['game']}")
    head("联盟资讯 · 场外速览")
    lines += [x for x in (nar.get("sec3_headline"),) if x]
    lines += [f"- {item}" for item in nar["sec3_items"]]
    if nar.get("sec4_paras"):  # 无中国球员消息时整块省略
        head("中国球员 · 追踪")
        lines += [x for x in (nar.get("sec4_headline"),) if x]
        current_group = None
        for para in nar["sec4_paras"]:
            m = re.match(r"【([^】]+)】\s*(.*)", para, re.DOTALL)
            group, text = (m.group(1), m.group(2)) if m else ("NBA 赛场", para)
            if group != current_group:
                lines.append(f"【{group}】")
                current_group = group
            lines.append(text)
    if nar.get("sec5_quote") and nar.get("sec5_para"):
        head("球迷热评 · 一句话")
        lines += [nar["sec5_quote"], nar["sec5_para"]]
    head("明日预告")
    lines.append(nar["sec6_headline"])
    if data["upcoming"]:
        for g in data["upcoming"]:
            tv = "，全美直播" if g.get("national_tv") else ""
            if display_cn_tv(g):
                tv += "，国内直播" + "/".join(display_cn_tv(g))
            lines.append(f"- {g['away']['cn']} @ {g['home']['cn']}（{beijing_tipoff(g)}{tv}）")
    lines += [f"- {b}" for b in (nar.get("sec6_bullets") or [nar["sec6_para"]])]
    _names = _actual_source_names(data, nar)
    lines += ["", f"完整版（含长图）：{link}",
              f"信息来源：{'、'.join(_names) if _names else '公开报道'}"
              f"（{_cutoff_label(report_date)}）。"]
    return "\n".join(lines)


def collect_data(report_date):
    if _BUDGET["deadline"] is None:
        start_time_budget()
    result = fetch_results(report_date)
    finals, upcoming = result["finals"], result["upcoming"]
    # 比分交叉验证须在球星榜/杨瀚森/叙述之前，修正后的比分全程一致
    if budget_ok(240, "比分交叉验证"):
        cross_check_scores(finals, report_date, result["stale_days"])
    if budget_ok(300, "单场故事数据"):
        fetch_game_stories(finals)
    if budget_ok(240, "转播标注"):
        annotate_cn_broadcasts(upcoming)
    scorers = top_scorers(
        finals, limit=layout_profile(len(finals))["scorers_limit"])
    yang = fetch_yang_hansen(finals, upcoming, report_date)
    if not yang.get("assignment"):
        _at, _ak = yang_assignment_context(report_date)
        if _ak and _ak not in yang.get("text", ""):
            _remix = (fetch_remix_next_game(report_date)
                      if _ak == "下放" else "")
            yang["text"] = (yang["text"].rstrip("。") + "。"
                            + assignment_sentence(_ak, _at)
                            + (_remix + "。" if _remix else ""))
            yang.update({"has_news": True, "assignment": _ak,
                         "assignment_title": _at, "remix_next": _remix})
    chinese_players = (fetch_chinese_players(
        result["game_day"], yang_has_news=yang["has_news"],
        report_date=report_date,
        limit=5 if len(finals) <= 4 else 4)  # 少场日04补密度
        if budget_ok(240, "海外中国球员") else [])
    _injuries_pool = (fetch_injuries(report_date=report_date)
                      if budget_ok(240, "伤病") else None)
    injuries = major_injuries(_injuries_pool, report_date=report_date)
    injured_names = {i["player"] for i in (_injuries_pool or [])
                     if i.get("status") == "缺阵"}
    trades = (fetch_trades(report_date=report_date)
              if budget_ok(240, "交易") else None)
    star_news = (fetch_star_news(finals=finals, upcoming=upcoming,
                                 report_date=report_date)
                 if budget_ok(240, "联盟资讯")
                 else {"star": [], "team": [], "topic": []})
    topic_rss = fetch_topic_rss() if budget_ok(240, "话题RSS") else []
    quotes = (fetch_real_quotes(topic_rss, star_news, finals, scorers,
                                upcoming=upcoming)
              if budget_ok(240, "热评引语") else [])
    standings = fetch_standings() if budget_ok(240, "排名") else {}
    ranking_movement = ranking_movement_line(
        finals, standings, _load_prev_standings(report_date))
    if ranking_movement:
        note_source("排名异动", ranking_movement)
    data = {
        **result, "scorers": scorers, "yang": yang,
        "ranking_movement": ranking_movement,
        "injuries": injuries, "trades": trades, "standings": standings,
        "star_news": star_news, "topic_rss": topic_rss, "quotes": quotes,
        "chinese_players": chinese_players,
        "injured_names": injured_names,
    }
    # 看点素材（2026-12-30）：当日中文标题+资讯正文，供 01/02 故事线
    try:
        data["story_texts"] = collect_story_texts(
            report_date, star_news, trades)
    except Exception as e:  # noqa: BLE001
        log(f"看点素材收集失败：{e}")
        data["story_texts"] = []
    log(f"数据采集完成：赛果 {len(finals)} 场（美东{result['game_day']}，"
        f"回退 {result['stale_days']} 天，未结束 {result['pending']} 场），"
        f"球星榜 {len(scorers)} 人，伤病 {len(injuries) if injuries else 0} 条，"
        f"交易 {len(trades) if trades else 0} 条，"
        f"球星资讯 {len(star_news['star']) if star_news else 0} 条，"
        f"球队动态 {len(star_news.get('team') or []) if star_news else 0} 条，"
        f"话题 {len(star_news['topic']) if star_news else 0}+RSS{len(topic_rss)} 条，"
        f"杨瀚森有消息={yang['has_news']}，海外中国球员资讯 {len(chinese_players)} 条，"
        f"预告 {len(upcoming)} 场（美东{result['upcoming_day']}）")
    note_source("RSSHub渠道", "已停用（2026-12-28老梦指令），微博大V/腾讯微博/NBA中国官方微博未抓取"
                if not RSSHUB_ENABLED else _rsshub_health_note())
    note_source("源贡献汇总", _source_contribution_summary(data))
    if SOURCE_STATUS:
        log("数据源状态摘要：" + "；".join(
            f"{k}={v}" for k, v in SOURCE_STATUS.items()))
    return data


def _source_contribution_summary(data):
    """每源实际贡献（候选入桶数）进归档注释，长期零贡献可识别
    并自动降权（新浪已降级互校、腾讯宣传过滤后观察）。"""
    from collections import Counter
    cnt = Counter()
    sn = data.get("star_news") or {}
    for bucket in ("star", "team", "topic"):
        for i in sn.get(bucket) or []:
            for src in i.get("sources") or [i.get("source", "")]:
                if src:
                    cnt[src] += 1
    for i in data.get("chinese_players") or []:
        if i.get("source"):
            cnt[i["source"]] += 1
    for q in data.get("quotes") or []:
        if q.get("source"):
            cnt[q["source"]] += 1
    if not cnt:
        return "无候选"
    return "，".join(f"{k}{v}条" for k, v in cnt.most_common())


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


PUSH_IMAGE_MAX_BYTES = 800 * 1024


def make_push_image(png_path, push_path):
    """推送压缩图：720px 宽 + 128 色量化 PNG，目标 <800KB。

    全图 PNG 1920px 宽、3MB+，微信 PushPlus 页里加载不出来（2026-12-19
    实测）；960px JPEG 在 12 场比赛日也有 1.1MB。720px 量化 PNG 约
    680KB 且文字可读，点开再看全图。文件名 nba-YYYY-MM-DD-push.png
    匹配 workflow 的 git add nba/nba-*.png，无需改 workflow。
    版面弹性化后高度逐日变（2026-12-29）：超 800KB 自适应降档
    （颜色 128→96→64→48，仍超再降宽 720→640→576），逐档实测
    文件大小，取首个达标档；全不达标取最小档并日志报警。
    """
    from PIL import Image

    im = Image.open(png_path).convert("RGB")
    tiers = [(720, 128), (720, 96), (720, 64), (720, 48),
             (640, 64), (640, 48), (576, 48), (576, 32),
             (480, 32), (480, 24), (400, 24), (400, 16),
             (360, 16)]
    best = None  # (size, width, height, tier)
    for w, colors in tiers:
        small = im.resize((w, im.height * w // im.width),
                          Image.LANCZOS)
        small.quantize(colors=colors, method=Image.MEDIANCUT).save(
            push_path, optimize=True)
        size = push_path.stat().st_size
        if best is None or size < best[0]:
            best = (size, small.width, small.height, (w, colors))
        if size <= PUSH_IMAGE_MAX_BYTES:
            log(f"推送压缩图已生成：{push_path}"
                f"（{small.width}x{small.height}，{colors}色，"
                f"{size/1024:.0f} KB）")
            return push_path
    # 全档超标：重写最小档，报警但不假成功（推送仍发，点开看全图）
    w, colors = best[3]
    small = im.resize((w, im.height * w // im.width), Image.LANCZOS)
    small.quantize(colors=colors, method=Image.MEDIANCUT).save(
        push_path, optimize=True)
    size = push_path.stat().st_size
    log(f"警告：推送压缩图自适应降档后仍 {size/1024:.0f} KB"
        f"（>{PUSH_IMAGE_MAX_BYTES // 1024}KB，{w}px/{colors}色），"
        "微信加载可能偏慢")
    return push_path


# ---------- 发送 ----------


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


def _png_cache_bust(report_date, push_png_path=None):
    """生成确定性的 CDN 缓存参数：优先取推送图内容 SHA-256 前 8 位。

    同日补跑/强制重发覆盖同名 PNG 后，只要图片内容变化 URL 就变化，
    避免 jsdelivr 继续返回旧图；内容不变则 URL 不变，链接保持稳定。
    本地图片不可读时回退到日期参数。
    """
    if push_png_path:
        try:
            p = Path(push_png_path)
            if p.is_file():
                return hashlib.sha256(p.read_bytes()).hexdigest()[:8]
        except OSError:
            pass
    return f"{report_date:%Y%m%d}"


def send_pushplus(report_date, summary, png_link, push_link, push_png_path=None):
    token = os.environ.get("PUSHPLUS_TOKEN", "").strip()
    if not token:
        raise RuntimeError("PushPlus 未发送：缺少 Secret PUSHPLUS_TOKEN")
    title = f"NBA日报 {report_date:%Y-%m-%d}"
    # html 模板：微信推送里直接显示长图。图片文件名带日期、每天不重名，
    # 再带基于图片内容哈希的确定性参数 ?v=xxxxxxxx 防 CDN 旧缓存
    # （同日补跑/强制重发覆盖时随内容变化，不用随机数）。
    img_src = f"{push_link}?v={_png_cache_bust(report_date, push_png_path)}"
    _wait_cdn_image(img_src)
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


# ---------- 图片存档清理 / 推送幂等（工程审计8/12） ----------

_ARCHIVE_IMG_RE = re.compile(
    r"^nba-(\d{4}-\d{2}-\d{2})(?:-push)?\.png$")


def prune_old_images(out_dir, report_date, keep_days=30, dry_run=False):
    """删除超过 keep_days 天的归档图片（全图+推送图），HTML 永久保留
    （ESPN 状态池在 HTML 注释里，不受影响）。只删严格匹配
    nba-YYYY-MM-DD[-push].png 的文件；恰好 keep_days 天不删；
    非日期命名图片（如 test 图）不动。返回（将删/已删）路径列表。"""
    from datetime import date as _date
    out_dir = Path(out_dir)
    cutoff = report_date - timedelta(days=keep_days)
    victims = []
    if not out_dir.is_dir():
        return victims
    for f in sorted(out_dir.iterdir()):
        m = _ARCHIVE_IMG_RE.match(f.name)
        if not m or not f.is_file():
            continue
        try:
            d = _date.fromisoformat(m.group(1))
        except ValueError:
            continue
        if d < cutoff:
            victims.append(f)
    for f in victims:
        log(f"图片存档超 {keep_days} 天{'（dry-run）' if dry_run else ''}删除：{f.name}")
        if not dry_run:
            f.unlink()
    if victims:
        note_source("图片清理", f"删除{len(victims)}张超{keep_days}天图片"
                    f"（{victims[0].name}…{victims[-1].name}）")
    return victims


def sent_marker_path(out_dir, report_date):
    return Path(out_dir) / f".nba-{report_date:%Y-%m-%d}.sent.json"


def already_sent(out_dir, report_date):
    """同日已成功推送标记（幂等）：手动重跑/超时重试不双推。
    NBA_FORCE_SEND=1 强制重发。标记随归档提交回仓库跨 runner 生效
    （workflow 需在发送后提交标记，见备好的 workflow 全文）。"""
    if os.environ.get("NBA_FORCE_SEND", "").strip() == "1":
        return False
    return sent_marker_path(out_dir, report_date).exists()


def mark_sent(out_dir, report_date):
    p = sent_marker_path(out_dir, report_date)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(
        {"report_date": str(report_date), "channel": "pushplus",
         "sent_at_beijing": datetime.now(BEIJING).isoformat()},
        ensure_ascii=False), encoding="utf-8")
    return p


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
        start_time_budget()
        data = collect_data(report_date)
        _fb_nar = template_narrative(report_date, data)
        nar = llm_narrative(report_date, data, _fb_nar)
        enforce_chinese_sections(nar, _fb_nar)
        log(f"叙述来源：{nar['source']}")
        out_dir.mkdir(parents=True, exist_ok=True)
        html_path.write_text(build_html(report_date, data, nar), encoding="utf-8")
        log(f"HTML 已生成：{html_path}")
        render_png(html_path, png_path)
        make_push_image(png_path, push_path)
        # 图片存档期限 30 天（2026-12-29 用户定）：超期图片自动删，
        # HTML 保留；删除随归档提交一并入仓（workflow git add -A）。
        prune_old_images(out_dir, report_date, keep_days=30)
        text = build_text(report_date, data, nar, png_link)
        text_path.write_text(
            json.dumps({"summary": nar["summary"], "text": text}, ensure_ascii=False),
            encoding="utf-8",
        )
        log(f"大图链接：{png_link}（HTML 归档：{link}，jsdelivr 打开为源码，勿推送）")
        if args.generate_only:
            log("仅生成模式，跳过发送。")
            return 0

    # 发送阶段：仅 PushPlus 渠道，失败最终非零退出
    if not html_path.exists() or not png_path.exists():
        log(f"错误：归档文件不存在（{html_path} / {png_path}），无法发送")
        return 1
    if text_path.exists():
        cached = json.loads(text_path.read_text(encoding="utf-8"))
        summary, text = cached["summary"], cached["text"]
    else:
        summary = f"NBA 每日战报 {report_date:%Y-%m-%d} 已生成。"
        text = f"{summary}\n\n完整战报大图：{png_link}"

    if already_sent(out_dir, report_date):
        log(f"{report_date} 已有成功推送标记，幂等跳过不双推"
            "（强制重发设 NBA_FORCE_SEND=1）。")
        return 0
    try:
        send_pushplus(report_date, summary, png_link, push_link, push_path)
    except Exception as e:  # noqa: BLE001
        log(f"错误：PushPlus失败：{e}")
        log("发送阶段存在失败，workflow 应标红")
        return 1
    mark_sent(out_dir, report_date)
    log("PushPlus 发送成功，已写同日幂等标记。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
