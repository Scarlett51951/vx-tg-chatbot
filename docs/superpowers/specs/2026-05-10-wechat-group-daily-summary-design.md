# 微信群每日总结 → Telegram 设计文档

**日期**: 2026-05-10
**作者**: Claude (与项目维护者协作)
**状态**: Design — 待 user 审阅

## 1. 目标

每日 22:00 自动总结 2-3 个 500 人微信大群(美股群、AI 群)当天的消息,推送到 Telegram bot 私聊。每周日额外推送一份本周周报。

## 2. 非目标 (YAGNI)

- **不**做实时消息监听 / webhook(避免 eaziym/wechat-decrypt `bridge_server.py` 的"每条消息触发 LLM"反模式)
- **不**做主动回消息到微信(不需 `ax_sender.py` / Accessibility 权限)
- **不**做远程 HTTP 接入(本地 launchd 跑就够,不需 `bridge_server.py` 的 REST + SSE)
- **不**做 Web UI(不需 `monitor_web.py`)
- **不**做手动触发 / MCP 接入(用户场景是无人值守每日推送)
- **不**做实时增量解密(每天跑一次批量解密足够)

## 3. 上游依赖

直接拷贝 `ylytdeng/wechat-decrypt`(主线,3160 ★,2026-05-05 仍在更新)代码到 `upstream/` 目录,**不用 git submodule**(便于改动)。

```bash
git clone --depth 1 https://github.com/ylytdeng/wechat-decrypt.git /tmp/wd
cp -R /tmp/wd/. upstream/
rm -rf upstream/.git
echo "<commit-sha> @ 2026-05-10" > upstream/UPSTREAM_VERSION
```

`upstream/UPSTREAM_VERSION` 记录基准 commit SHA + clone 日期,便于日后 `git fetch upstream main && git diff <base>..main -- .` 看上游有哪些新改动可吸收。

复用上游:
- `upstream/find_all_keys_macos.c` — 一次性提取微信进程内存里的 raw key
- `upstream/decrypt_db.py` — 用 key 解密所有 SQLCipher db 到 `decrypted/`
- `upstream/key_scan_common.py`, `upstream/config.py`, `upstream/key_utils.py` — 工具

不复用:`monitor_web.py`、`mcp_server.py`、`monitor.py`(实时监听场景,我们用不到)。

## 4. 目录布局

```
~/Desktop/code_projects/微信消息/
├── upstream/                # ylytdeng/wechat-decrypt 主线代码 (清掉 .git)
│   └── UPSTREAM_VERSION     # 基准 commit + clone 日期
├── decrypted/               # upstream/decrypt_db.py 输出的明文 SQLite
├── all_keys.json            # 一次性 sudo 提取
├── config.json              # 上游期望的配置 (db_dir 等)
├── .env                     # ANTHROPIC_API_KEY / TG_BOT_TOKEN / TG_CHAT_ID / MY_WECHAT_NICK
├── .env.example             # 提交到 git, 模板
├── summary/
│   ├── __init__.py
│   ├── daily_summary.py     # 主入口 (~250 行)
│   ├── extract.py           # SQL 拉群消息 + 字段规范化 + @ 检测
│   ├── llm.py               # Claude API 封装 + prompt caching
│   ├── prompts.py           # daily / weekly × stocks / ai / generic 的 system prompt
│   ├── tg.py                # Telegram sendMessage + MarkdownV2 escape + 长文分段
│   └── groups.json          # 要总结的群: [{wxid, label, flavor}]
├── state/
│   └── runs.jsonl           # 每次跑的元数据 (起止时间/消息数/token/成本/状态)
├── logs/                    # launchd stdout/stderr
├── docs/superpowers/specs/  # 本文档
├── scripts/
│   ├── setup.sh             # 一键: clone 上游 + codesign + 编译 find_all_keys_macos
│   └── install_launchd.sh   # 拷 plist 到 ~/Library/LaunchAgents/ 并 load
├── launchd/
│   ├── com.example.wechat-summary.plist          # 每天 22:00 daily
│   └── com.example.wechat-summary-weekly.plist   # 周日 22:05 weekly
└── README.md
```

## 5. 数据流

```
[微信运行中, 内存里有 raw key]
       ↓ 一次性: sudo upstream/find_all_keys_macos
[all_keys.json]                                    ← key 微信不重登就稳定
       ↓
[每天 22:00 launchd → daily_summary.py --mode daily]
       ↓
  ┌─ python upstream/decrypt_db.py 增量解密 → decrypted/*.db
  ├─ extract.py: 按 groups.json wxid + 时间窗 SELECT
  ├─ JOIN contact 反查发言人显示名
  ├─ @ 检测: 正则 @{MY_WECHAT_NICK}[\s ]
  ├─ 拼成 [HH:MM] 张三: 内容 文本块
  ├─ 每群 1 次 Claude API (sonnet 4.6 + prompt caching)
  ├─ tg.py: 拼 MarkdownV2,>3500 字符按 ## 标题切段,编号 1/N
  └─ 写 runs.jsonl,launchd 收 stdout/stderr 到 logs/

[周日 22:05 launchd → daily_summary.py --mode weekly]
  └─ 同上,但时间窗 = 上周一 00:00 → 本周日 22:00,prompt 切到 weekly_*
```

## 6. 关键实现细节

### 6.1 时间窗

| 模式 | 起 | 止 |
|---|---|---|
| daily | 今日 00:00 (本地时间) | 触发时刻 (≈22:00) |
| weekly | 本周一 00:00 (周日触发,故覆盖 6 天 22 小时) | 周日触发时刻 (≈22:05) |

支持 `--date YYYY-MM-DD` 补跑历史日:把"今日"替换为指定日期,止时刻为该日 22:00:00。

### 6.2 消息提取 (`extract.py`)

数据来源:`decrypted/message_*.db` (上游解密后) 中的 `Msg_<hash>` 表。

**SELECT 字段**: `localId, CreateTime, Type, SubType, IsSender, strTalker, strContent, BytesExtra`(一些字段名可能为 `nsContent` / `nsContentXml` 等,运行时按上游版本探测)。

**过滤**: `strTalker IN (?, ?, ?)` AND `CreateTime BETWEEN ? AND ?`,按 `CreateTime ASC` 排序。

**发言人解析**:
- 群消息 `IsSender=1` → 自己,显示 `(我)`
- `IsSender=0` → 从 `BytesExtra`(protobuf,见上游 `monitor_web.py` 的解析逻辑)取 `wxid`,JOIN `contact.db` 的 `contact` 表,优先级:备注名 > 群昵称 > 微信昵称 > wxid

**类型规范化**:

| db Type | 处理 |
|---|---|
| 1 | 直接文本(`strContent`) |
| 3 | `[图片]` |
| 34 | `[语音 Ns]` |
| 43 | `[视频]` |
| 47 | **丢弃**(不进消息流,纯噪声) |
| 49 | 解 `strContent` XML 取 `<appmsg>/<type>` 二次分发(见下表) |
| 10000 | 跳过 (系统消息) |
| 其它 | `[消息类型 <type>]` 占位 |

`type=49` 的 appmsg 二次分发(从 XML `appmsg/type` 字段读取):

| appmsg type | 处理 |
|---|---|
| 5 | `[链接: <title>]` |
| 6 | `[文件: <name>]` |
| 19 | `[合并转发: <count> 条]`(上游 #65 已支持解析) |
| 51 | `[视频号]` |
| 57 | `回复『<quoted_excerpt 截 50 字>』: <reply>` |
| 其它 | `[appmsg type=<n>]` 占位 |

XML 解析用 `xml.etree.ElementTree`,失败时 fallback 到 `[消息解析失败 type=49]` 占位符,不让单条消息搞挂全局。

**@ 检测**:
- 从 `.env` 读 `MY_WECHAT_NICK`(用户填,例如 `小麦`)
- 正则:`r"@" + re.escape(nick) + r"[\s ]"`(U+2005 four-per-em space 是微信 @ 后实际插入的分隔符;`\s` 兜底覆盖普通空格 / 换行)
- 一条消息匹配则打 `at_me=True` 标记
- **被 @ 的消息原文 + 时间 + 发言人** 单独收集,**不送 LLM**,直接进 TG 输出的最前 section
- 边界 case:nick 是另一个人 nick 的前缀(如自己叫 `小麦`,群里有人叫 `小麦子`)→ 必须有结尾的 `[\s ]` 才算匹配,避免误判
- 不依赖 `BytesExtra` 里的 mention list (上游解 protobuf 复杂度高,YAGNI)

### 6.3 LLM 调用 (`llm.py` + `prompts.py`)

- 模型:`claude-sonnet-4-6`(成本/质量平衡),用户后续可在 .env 里换
- SDK:`anthropic` Python 包(`requirements.txt` 加)
- system prompt 按 `{mode}_{flavor}` 二维选择,共 6 份(daily×stocks/ai/generic + weekly×stocks/ai/generic)
- **prompt caching**: 把 system prompt 块尾标 `cache_control: {type: "ephemeral"}`。日报每群 system 约 1.5K tokens,首次 cache miss,5 分钟内后续命中(同一次 run 跑两群也能命中)
- 输入构造:
  ```
  user message:
    群名: 美股群
    日期: 2026-05-10 (周六)
    总消息数: 1834
    --- 消息记录 ---
    [09:23] 张三: NVDA 这波要破 1000 了
    [09:24] 李四 (回复 张三): ...
    ...
  ```

**daily prompt 输出格式**(stocks flavor 示例,4 个固定 section):
```markdown
## 📌 核心话题
- ...

## 👥 关键人&观点
- @张三: ...
- @李四: ...

## 💹 提及标的
- **NVDA**: 讨论热度 高 / 主流观点 看涨, 关键价位 980-1000
- **TSLA**: ...

## ❓ 未解决问题
- ...
```

**weekly prompt 输出格式**:
```markdown
## 📈 本周主线
## 🔥 高热话题 (按热度降序)
## 💹 标的&项目热度
## 🎯 下周关注
```

**成本估算**(单群单日):
- input ≈ 18K tokens (500 人群日均 2000 条消息 × 平均 25 字符,中英混合)
- output ≈ 1K tokens
- sonnet 4.6 定价:input $3/M, output $15/M
- 单次:18K × $3/M + 1K × $15/M = **$0.069/群/天**
- 两群:**$0.138/天 ≈ $4.2/月**
- 加 prompt caching(假设 60% 命中):约 **$0.06/天 ≈ $1.8/月**
- 周报:input 约 100K tokens(7 倍),output 约 2K → **约 $0.33/群**,两群 $0.66/周

### 6.4 Telegram 推送 (`tg.py`)

- 端点:`https://api.telegram.org/bot<TOKEN>/sendMessage`
- `parse_mode=MarkdownV2`,需 escape 这些字符:`_*[]()~\`>#+-=|{}.!`
- 单群一条主消息;若 > 3500 字符,按 `## ` 标题切段,每段 sendMessage 时在第一行加 `[1/3] 群名 - 2026-05-10`
- 失败重试 3 次,指数退避 (1s/2s/4s)
- 文档无关字符:用 `re.sub(r'([_*\[\]()~`>#+\-=|{}.!])', r'\\\1', text)` 一把 escape

**消息组装顺序**:
```markdown
*🔔 @你的消息* (如果有,放最前)
> [09:23] 张三: @小麦  这个你怎么看? NVDA ...
> [10:55] 李四: @小麦  帮看下这篇论文

*📊 美股群 · 2026-05-10*

(LLM 总结的 4 个 section)
```

### 6.5 调度

`launchd/com.example.wechat-summary.plist`:
```xml
<key>StartCalendarInterval</key>
<dict>
    <key>Hour</key><integer>22</integer>
    <key>Minute</key><integer>0</integer>
</dict>
<key>RunAtLoad</key><false/>
<key>KeepAlive</key><false/>
```

`launchd/com.example.wechat-summary-weekly.plist`:
```xml
<key>StartCalendarInterval</key>
<dict>
    <key>Weekday</key><integer>0</integer>  <!-- Sunday -->
    <key>Hour</key><integer>22</integer>
    <key>Minute</key><integer>5</integer>
</dict>
```

stdout / stderr 分别写到 `logs/wechat-summary-stdout.log` / `logs/wechat-summary-stderr.log`,launchd 自带 rotate。

### 6.6 错误处理

| 失败 | 行为 |
|---|---|
| 解密失败(微信没开/key 失效) | TG 发 ⚠️ "今日总结失败:key 失效或微信未运行,请 sudo upstream/find_all_keys_macos 重新提 key" |
| 群无消息(0 条匹配) | TG 发 "今日 X 群 0 条消息(可能没人聊)" |
| LLM API 失败 | 重试 2 次(指数退避 4s/16s),仍失败 → TG 发 ⚠️ + 把已收集的原始消息(裁剪到 1500 字)附上 |
| TG sendMessage 失败 | stderr 进 launchd log,**不递归再发 TG**,等下次跑 |
| extract.py 解析单条消息异常 | 该条记 `[消息解析失败 type=X]` 占位,继续处理其他消息 |

### 6.7 状态记录 (`state/runs.jsonl`)

每次跑追加一行 JSON:
```json
{"ts": "2026-05-10T22:00:14+08:00", "mode": "daily", "groups": ["美股群","ai群"],
 "msg_counts": {"美股群": 1834, "ai群": 567}, "at_me_counts": {"美股群": 2, "ai群": 0},
 "tokens": {"in": 38200, "out": 1923, "cache_hit": 18000},
 "cost_usd": 0.043, "duration_s": 18.3, "status": "ok"}
```

可后续做月度成本汇总:`jq -s '... | .cost_usd | add' state/runs.jsonl`。

### 6.8 调试模式

- `python summary/daily_summary.py --once --dry-run` — 不发 TG,打印到 stdout
- `python summary/daily_summary.py --date 2026-05-09` — 任意补跑历史日
- `python summary/daily_summary.py --group "美股群"` — 单群调试
- `python summary/daily_summary.py --skip-decrypt` — 跳过解密步骤(假设 decrypted/ 已是新)
- `python summary/daily_summary.py --print-groups` — 列出 db 里所有可用群名 + wxid + 最后活跃时间,**不调 LLM**,用于初始化 groups.json

## 7. 配置文件

### 7.1 `.env.example`(提交)
```
ANTHROPIC_API_KEY=sk-ant-...
TG_BOT_TOKEN=
TG_CHAT_ID=
MY_WECHAT_NICK=

# 可选: 模型覆盖,默认 claude-sonnet-4-6
# ANTHROPIC_MODEL=claude-sonnet-4-6
```

### 7.2 `summary/groups.json`(用户填)
```json
[
  {"wxid": "12345678@chatroom", "label": "美股群", "flavor": "stocks"},
  {"wxid": "87654321@chatroom", "label": "AI群",   "flavor": "ai"}
]
```

`flavor` 取值:`stocks` / `ai` / `generic`,决定 LLM prompt 走哪一份。

## 8. 依赖

`requirements.txt`(在上游 `requirements.txt` 基础上叠加):
```
anthropic>=0.40.0
requests>=2.31.0
python-dotenv>=1.0.0
# 上游已有: pycryptodome, ...
```

## 9. 用户首次设置(一次性)

1. **重签微信**(允许进程内存读取):
   `sudo codesign --force --deep --sign - /Applications/WeChat.app`
2. **跑 setup 脚本**:`./scripts/setup.sh` — clone 上游 + 编译 `find_all_keys_macos` + `pip install -r requirements.txt`
3. **首次提 key**:`sudo upstream/find_all_keys_macos` → 生成 `all_keys.json`
4. **首次解密**:`python upstream/decrypt_db.py` → 填充 `decrypted/`
5. **创建 TG bot**:
   - 在 Telegram 找 `@BotFather`,`/newbot` → 起名 → 拿 token
   - 给 bot 发一条 `hi`
   - `curl https://api.telegram.org/bot<TOKEN>/getUpdates` → 拿 chat_id
6. **填 `.env`**:粘贴 token / chat_id / 你的微信昵称 / Anthropic key
7. **挑群**:`python summary/daily_summary.py --print-groups` → 输出群列表 → 选 2-3 个 wxid 写进 `summary/groups.json`
8. **试跑**:`python summary/daily_summary.py --once --dry-run` 看 stdout
9. **再试推**:`python summary/daily_summary.py --once`(真发 TG)
10. **挂调度**:`./scripts/install_launchd.sh`

## 10. 与 eaziym 反模式的对比 (关键!)

| 维度 | eaziym `bridge_server.py` | 本设计 |
|---|---|---|
| LLM 触发 | 每 5 秒轮询新消息,**任意一条**新消息都 POST 到下游 webhook → LLM 必跑 | 每天 22:00 跑 1 次,每群 1 次 LLM 调用 |
| LLM 调用次数/天上限 | **无上限**,500 人群一天可达数千次 | **2-3 次** (= 群数) |
| 过滤逻辑 | 过滤外包给下游 LLM("LLM 自己判断要不要回") | 在 SQL 层过滤 (按群 + 时间窗) |
| @ 检测 | 没有,全部消息都送 LLM | 在 Python 端正则匹配,@ 消息**不送 LLM**,原文直出 |

## 11. 测试策略

- 主要测试场景靠 `--dry-run` 手动验证,不写正式单元测试(YAGNI,脚本规模 < 500 行)
- `extract.py` 的 XML 解析 / type 分发可写少量 pytest case,用 fixture 模拟几条 BytesExtra
- 风险点:上游 db schema 可能随上游更新变化 → `--print-groups` 命令兼任 schema sanity check

## 12. 后续可选扩展(暂不做)

- 把"我自己发的消息"也总结进去(目前 `IsSender=1` 仍纳入,但可加开关)
- 关键词预警:某 ticker 涨跌某阈值时即时推送(需要外部数据源,与本系统解耦)
- 多 chat_id 投递(给老婆也来一份):.env 改成 `TG_CHAT_IDS=a,b`
- `--mode monthly` 月报
