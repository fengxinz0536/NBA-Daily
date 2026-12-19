# NBA 每日战报（GitHub Actions 自动运行）

每天北京时间 **14:30**，GitHub 自动生成 NBA 战报：抓 ESPN 公开接口的赛果、
东西部排名和赛程预告，生成 HTML 并用 Playwright 渲染整页长图 PNG，
归档到本仓库 `nba/` 目录，然后 PushPlus 推送（html 模板，微信里
直接显示压缩长图，点图打开全尺寸大图；邮件为可选渠道，配置了才发，
不配置自动跳过）。

历史战报查看（稳定链接，jsdelivr CDN）：

```
https://cdn.jsdelivr.net/gh/fengxinz0536/NBA-Daily@main/nba/nba-YYYY-MM-DD.png       全尺寸长图
https://cdn.jsdelivr.net/gh/fengxinz0536/NBA-Daily@main/nba/nba-YYYY-MM-DD-push.png  推送压缩图（720px，<800KB）
https://cdn.jsdelivr.net/gh/fengxinz0536/NBA-Daily@main/nba/nba-YYYY-MM-DD.html      HTML 归档（jsdelivr 对 html 返回 text/plain，浏览器打开是源码，勿直接点）
```

想在浏览器里正常打开 HTML 版：开启 GitHub Pages（仓库 Settings → Pages
→ Build and deployment 选 Deploy from a branch → Branch 选 main / (root)
→ Save），之后用
`https://fengxinz0536.github.io/NBA-Daily/nba/nba-YYYY-MM-DD.html` 打开。
推送不依赖 Pages，不开也不影响微信看图。

## 第一次使用：填 Secrets（必填的只有 1 个）

仓库页面 → **Settings → Secrets and variables → Actions → New repository secret**，
添加下面这个必填项（名称必须完全一致）：

| Secret 名称 | 填什么 | 示例 |
|---|---|---|
| `PUSHPLUS_TOKEN` | PushPlus 令牌（pushplus.plus 登录后在「个人中心」复制） | `a1b2c3...` |

PushPlus 是必备推送：没填或推送失败，workflow 会报错标红，绝不假成功。
推送用 html 模板，正文是一句话总结 + 压缩长图（720px、<800KB，全图
3MB+ 在微信里加载不出来，2026-12-19 实测）+「打开完整战报大图」按钮
（打开全尺寸 PNG，微信内可放大；不链 HTML，jsdelivr 打开是源码）。
图片走 jsdelivr，发送前脚本会探活 CDN 是否同步；html 模板发送失败会
自动回退文本模板重发一次（只有总结和大图链接），两次都失败才标红。

### 可选：发邮件（不填就不发，不影响 PushPlus）

想同时收到邮件（正文完整战报 + 链接，附件 HTML+PNG）时，再填下面 5 个；
一个都不填则跳过邮件、日志注明「未配置邮件，已跳过」，不算失败。
填了就必须填全，配置不完整或发送失败会报错标红。

| Secret 名称 | 填什么 | 示例 |
|---|---|---|
| `SMTP_HOST` | 发件邮箱的 SMTP 服务器 | QQ 邮箱填 `smtp.qq.com`；Gmail 填 `smtp.gmail.com` |
| `SMTP_PORT` | SMTP 端口 | `465` |
| `SMTP_USER` | 发件邮箱地址 | `你的QQ号@qq.com` |
| `SMTP_PASS` | 邮箱**授权码**（不是登录密码） | QQ 邮箱：设置→账号→开启 SMTP 后生成的授权码；Gmail：应用专用密码 |
| `MAIL_TO` | 收件人邮箱 | `mqcn@qq.com` |

注意：`SMTP_PASS` 千万不要填邮箱登录密码，要填授权码/应用专用密码。
Secrets 只存在 GitHub 的加密存储里，代码和仓库里都没有真实凭据。

### 可选：用 LLM 生成叙述文字（不填也能跑）

默认战报文字由数据驱动的模板生成（结合分差、得分王、排名、连胜组织成
叙述段落）。如果想让文字更像体育报纸的编辑稿，可以再填 3 个可选 Secret，
脚本会调用 OpenAI 兼容接口生成叙述（只喂抓到的结构化数据，要求不编造、
区分官宣/传闻；调用失败自动回退模板并在日志注明，不影响发送）：

| Secret 名称 | 填什么 | 示例 |
|---|---|---|
| `LLM_API_KEY` | 模型服务的 API Key | `sk-...` |
| `LLM_BASE_URL` | OpenAI 兼容接口地址（不填默认 `https://api.openai.com/v1`） | `https://api.deepseek.com/v1` |
| `LLM_MODEL` | 模型名（不填默认 `gpt-4o-mini`） | `deepseek-chat` |

只填 `LLM_API_KEY` 用官方 OpenAI；用国产模型就把 `LLM_BASE_URL` 和
`LLM_MODEL` 一起填上对应服务的地址和模型名。

球员姓名一律用中文常用译名（如马克西、恩比德、贾马尔·穆雷）：LLM
提示词已明确要求，模板模式靠脚本内置的球员中文名映射表（160+ 人），
映射不到的保留英文原名。

## 内容规则（板块增减与篇幅）

- **中国球员板块不硬加**：当天开拓者没比赛、杨瀚森伤情无新变化时，
  「中国球员 · 追踪」整块省略（不写「今日无消息」凑数），后续板块
  编号自动顺延；开拓者有比赛（出场/未出场）或复出临近（预计复出日
  在今明两天）时才出现。下一场赛程在明日预告里顺带交代。
- **中国球员栏目覆盖海外球员**：不只有杨瀚森，WNBA 中国女篮球员
  （李月汝、韩旭等）与在美高/美国职业联赛（G League、NCAA 等）的
  中国球员有真实资讯也一并放进「中国球员 · 追踪」。数据源为 ESPN
  WNBA 赛果/boxscore 与 WNBA/NCAA/NBA 新闻关键词筛选；任一中国球员
  有当日资讯栏目即出现，全无消息整块省略，不编造。
- **联盟资讯精选**：不以「交易传闻」为纲、不设交易标题，只选取比较
  重要的球队动态（教练/管理层、球馆、球衣、扩军等，标 `[球队·官宣]`/
  `[球队·传闻]`）与球星动态（代言、中国行、处罚、里程碑等，标
  `[球星·官宣]`/`[球星·传闻]`）；交易只是其中一部分（最多 3 条）。
  宁缺毋滥：非重要动态不凑数，条数封顶不变，官宣/传闻标注保留。
- **伤病从简**：不罗列全联盟伤病名单。「联盟资讯」里最多保留 1-2 条
  真正重大的球星伤病（明星球员长期缺阵/赛季报销级，代码层过滤）；
  「中国球员」板块只写杨瀚森本人，他的伤情/复出信息保留在该板块。
  伤病腾出的篇幅由球星资讯/话题填补，总篇幅不变。
- **比赛少/无比赛时资讯填补**：当日 ≤7 场时按场次多少在「联盟资讯」
  补入球星场外资讯（代言变动、中国行/海外活动、处罚、扩军等，标
  `[球星·官宣]`/`[球星·传闻]`）与球迷话题（标 `[话题]`）；无比赛日
  （季后赛间隙/休赛期）照常出刊，球星动态升为独立板块。比赛 ≥8 场
  维持原六板块、不加填补。填补条数与板块省略互相抵消，整体篇幅
  （长图高度）保持不变。
- **大V言论来源**：国内大V在微博/X 的言论需登录且反爬，GitHub
  Actions 环境无法稳定抓取，不硬上、不编造引语。话题条来自 ESPN
  话题类报道的编辑转述（标明来源）。如有公开 RSS 订阅（如自建
  RSSHub 的大V/媒体源），可填可选 Secret `NEWS_RSS_URLS`
  （逗号分隔多个地址），脚本会抓取标题作为话题条并标注来源名；
  不填则不用。数据来源均为公开报道，宁缺毋滥。

## 手动触发 / 补跑

仓库页面 → **Actions → NBA 每日战报 → Run workflow**：

- 直接点 Run workflow：按北京时间今天生成并发送一期（填完 Secrets 后先这样验证一次）。
- 补跑某天：在 `date` 输入框填 `YYYY-MM-DD` 再运行，会生成那一天日期的战报文件。
  赛果按战报日期锁定：取北京时间该日凌晨至上午已结束的比赛
  （美东前一晚）；若该日比赛尚未打完（提前手动运行），脚本会回退到
  最近完赛日并在战报里明确写明，不会冒充当天赛果。

## 改发送时间

编辑 `.github/workflows/nba-daily.yml` 里的 cron。GitHub cron 用 **UTC 时间**，
北京时间 = UTC + 8 小时：

| 北京时间 | UTC | cron 表达式 |
|---|---|---|
| 14:30 | 06:30 | `30 6 * * *`（当前） |
| 07:30 | 前一天 23:30 | `30 23 * * *` |
| 09:00 | 01:00 | `0 1 * * *` |
| 11:00 | 03:00 | `0 3 * * *` |
| 12:00 | 04:00 | `0 4 * * *` |

提示：NBA 比赛美东晚间开打，北京时间上午 8 点后陆续开赛、11 点左右基本打完。
14:30 发时当天比赛大多已结束，战报赛果是北京时间当天凌晨到上午打完的比赛，
次日赛程是北京时间次日凌晨的比赛。
另外 GitHub 定时任务在高峰期可能延迟几分钟到几十分钟，属正常现象。

## 失败了怎么看

Actions 页面点进失败的那次运行，看红色步骤的日志：

- 「生成战报」失败：多半是 ESPN 接口暂时不可用（脚本会自动重试 3 次）。
  停赛期没有比赛不会失败，会生成资讯版战报。手动重新 Run workflow 即可。
- 「发送邮件和 PushPlus」失败：日志会写明是 PUSHPLUS_TOKEN 缺失、PushPlus
  返回异常，还是已配置的邮件 SMTP 登录失败（邮件没配置时会跳过，不会因此失败）。
  归档文件此时已经提交进仓库，不会丢；修好 Secrets 后手动补跑即可。
  脚本绝不假成功：PushPlus 失败或已配置的邮件失败，整个 workflow 标红。

## 本地运行（可选）

```bash
pip install -r requirements.txt
python -m playwright install chromium
python scripts/nba_daily.py --generate-only   # 只生成 nba/ 下的 HTML+PNG
```
