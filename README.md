# WeChat 群每日总结 → Telegram

本地 macOS 上每天 22:00 自动总结 2-3 个微信大群的当日消息(@我消息原文 + LLM 结构化总结)推送到 Telegram bot;周日额外推送本周周报。

## 设计原则

- **零实时轮询**:不监听新消息流,每天定时跑一次。LLM 调用次数 = 群数 × 1/天(对比 eaziym `bridge_server.py` 那种每条消息触发 LLM 的反模式)
- **直接复用上游**:`upstream/` 拷贝自 [ylytdeng/wechat-decrypt](https://github.com/ylytdeng/wechat-decrypt) 主线
- **TDD**:核心解析逻辑全部单测覆盖 (53 tests)

## 首次设置

1. ad-hoc 重签微信(macOS 内存读取必须):
   ```bash
   sudo codesign --force --deep --sign - /Applications/WeChat.app
   ```
   (重启微信)

2. 一键 setup:
   ```bash
   ./scripts/setup.sh
   ```
   (clone 上游 + 编译 find_all_keys_macos + 创建 .venv + pip install)

3. 提 key 并解密:
   ```bash
   sudo upstream/find_all_keys_macos
   .venv/bin/python upstream/decrypt_db.py
   ```

4. 创建 Telegram bot:
   - Telegram 找 `@BotFather` → `/newbot` → 拿 token
   - 给 bot 发一条 `hi`
   - `curl https://api.telegram.org/bot<TOKEN>/getUpdates` 拿 chat_id

5. 拷贝 `.env.example` → `.env`,填 token / chat_id / 你的微信昵称 / Anthropic key

6. 拷贝群配置模板,列出群,挑出要总结的:
   ```bash
   cp summary/groups.example.json summary/groups.json
   .venv/bin/python summary/daily_summary.py --print-groups
   ```
   编辑 `summary/groups.json`,把对应 wxid 写入(把 flavor 设成 `stocks` / `ai` / `generic`)

7. dry-run 验证:
   ```bash
   .venv/bin/python summary/daily_summary.py --once --dry-run
   ```

8. 真发一次试试:
   ```bash
   .venv/bin/python summary/daily_summary.py --once
   ```

9. 挂调度:
   ```bash
   ./scripts/install_launchd.sh
   ```

## 日常运维

- **微信重启 / 重新登录后** key 会失效,脚本会发 TG 警告。届时手动:
  ```bash
  sudo upstream/find_all_keys_macos
  ```
- 查看运行历史:
  ```bash
  cat state/runs.jsonl | jq .
  ```
- 总成本:
  ```bash
  jq -s 'map(.tokens.in) | add * 3 / 1000000' state/runs.jsonl  # 累计 input USD
  ```

## CLI 参数

| 参数 | 说明 |
|---|---|
| `--mode {daily,weekly}` | 默认 daily |
| `--once` | 兼容标志 |
| `--dry-run` | 不发 TG 只打印 |
| `--date YYYY-MM-DD` | 补跑历史日 |
| `--group LABEL` | 单群调试 |
| `--skip-decrypt` | 跳过解密(假设 decrypted/ 已新) |
| `--print-groups` | 列出所有可用群 |

## 关键文件

| 文件 | 说明 |
|---|---|
| [summary/daily_summary.py](summary/daily_summary.py) | 主入口 |
| [summary/extract.py](summary/extract.py) | SQL 提取 + 类型规范化 + @ 检测 |
| [summary/llm.py](summary/llm.py) | Claude API + prompt caching + 重试 |
| [summary/tg.py](summary/tg.py) | Telegram MarkdownV2 推送 |
| [summary/prompts.py](summary/prompts.py) | 6 份 system prompt (daily/weekly × stocks/ai/generic) |
| [summary/groups.example.json](summary/groups.example.json) | 群配置模板(拷贝为 `groups.json` 后填写) |
| [upstream/](upstream/) | ylytdeng/wechat-decrypt 主线代码 (基准 commit 见 `UPSTREAM_VERSION`) |
| [docs/superpowers/specs/](docs/superpowers/specs/) | 设计文档 |
| [docs/superpowers/plans/](docs/superpowers/plans/) | 实现计划 |

## 上游同步

想吸收上游新功能时:
```bash
git clone --depth 1 https://github.com/ylytdeng/wechat-decrypt.git /tmp/u
diff -ru upstream/ /tmp/u/ | less   # 看变化
# 手动选择性合并
```

## 开发

```bash
.venv/bin/pytest -v   # 53 个测试
```

## License

仅供学习研究和总结**自己的**微信数据。请遵守相关法律法规。
