# WeChat 群每日总结 → Telegram 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** macOS 上每天 22:00 自动总结 2-3 个微信大群当日消息(@我消息原文 + LLM 结构化总结)推送到 Telegram bot;周日额外推送周报。

**Architecture:** 直接拷贝 ylytdeng/wechat-decrypt 主线代码到 `upstream/` 复用其 SQLCipher 解密能力;我们写一个轻量 `summary/` 模块负责 SQL 提取 → 类型规范化 → @ 检测 → Claude API 总结(带 prompt caching) → Telegram 推送;launchd 调度。零实时轮询,LLM 调用次数严格 = 群数 × 1/天。

**Tech Stack:** Python 3.10+, anthropic SDK, requests, python-dotenv, pytest, SQLite (上游解密), launchd (macOS),Telegram Bot HTTP API。

**Spec:** [docs/superpowers/specs/2026-05-10-wechat-group-daily-summary-design.md](../specs/2026-05-10-wechat-group-daily-summary-design.md)

---

## File Structure

```
~/Desktop/code_projects/微信消息/
├── .env.example                          [Task 1] 提交
├── .gitignore                            [Task 1] 提交
├── README.md                             [Task 13] 用户文档
├── requirements.txt                      [Task 1] 提交
├── pytest.ini                            [Task 1] 提交
├── upstream/                             [Task 2] 由 setup.sh clone 进来 (.gitignore 排除其内的 .git)
├── decrypted/                            [Task 1 创建空目录,.gitignore 排除内容]
├── all_keys.json                         [.gitignore 排除]
├── config.json                           [.gitignore 排除]
├── .env                                  [.gitignore 排除]
├── summary/
│   ├── __init__.py                       [Task 1]
│   ├── extract.py                        [Tasks 4-7]
│   ├── prompts.py                        [Task 8]
│   ├── llm.py                            [Task 9]
│   ├── tg.py                             [Task 10]
│   ├── daily_summary.py                  [Task 11]
│   └── groups.json                       [Task 11 提交模板,.env.example 注释说明]
├── tests/
│   ├── __init__.py                       [Task 1]
│   ├── conftest.py                       [Task 4 sqlite 夹具]
│   ├── test_extract_speaker.py           [Task 5]
│   ├── test_extract_types.py             [Task 6]
│   ├── test_extract_at_me.py             [Task 7]
│   ├── test_extract_fetch.py             [Task 7]
│   ├── test_prompts.py                   [Task 8]
│   ├── test_llm.py                       [Task 9]
│   └── test_tg.py                        [Task 10]
├── scripts/
│   ├── setup.sh                          [Task 2]
│   └── install_launchd.sh                [Task 12]
├── launchd/
│   ├── com.example.wechat-summary.plist          [Task 12]
│   └── com.example.wechat-summary-weekly.plist   [Task 12]
├── state/                                [Task 11 创建空,.gitignore 排除内容]
├── logs/                                 [Task 12 创建空,.gitignore 排除内容]
└── docs/
    └── superpowers/
        ├── specs/2026-05-10-...-design.md  [已存在]
        └── plans/2026-05-10-...-plan.md    [本文档]
```

---

## Task 1: 项目骨架

**Files:**
- Create: `.gitignore`
- Create: `.env.example`
- Create: `requirements.txt`
- Create: `pytest.ini`
- Create: `summary/__init__.py`
- Create: `tests/__init__.py`
- Create: `decrypted/.keep`, `state/.keep`, `logs/.keep`(空目录占位)

- [ ] **Step 1: 初始化 git 仓库**

```bash
cd "<项目根目录>"
git init -b main
```

- [ ] **Step 2: 写 `.gitignore`**

```gitignore
# 敏感数据
.env
all_keys.json
config.json

# 解密产物 / 运行时
decrypted/*
!decrypted/.keep
state/*
!state/.keep
logs/*
!logs/.keep

# 上游 git 不进我们仓库 (代码本体进, 但 .git 排除)
upstream/.git/

# Python
__pycache__/
*.pyc
.pytest_cache/
.venv/
venv/

# macOS
.DS_Store

# IDE
.vscode/
.idea/
```

- [ ] **Step 3: 写 `.env.example`**

```bash
# Anthropic
ANTHROPIC_API_KEY=sk-ant-your-key-here
# 可选:覆盖默认模型
# ANTHROPIC_MODEL=claude-sonnet-4-6

# Telegram
TG_BOT_TOKEN=
TG_CHAT_ID=

# 你的微信昵称 (用于 @ 检测,不要带 @)
MY_WECHAT_NICK=

# 上游配置文件路径,默认 ./config.json
# CONFIG_JSON=./config.json
```

- [ ] **Step 4: 写 `requirements.txt`**

```text
anthropic>=0.40.0
requests>=2.31.0
python-dotenv>=1.0.0
pycryptodome>=3.19.0
pytest>=7.4.0
```

(`pycryptodome` 是上游 `decrypt_db.py` 需要的;我们重复列一份避免误删)

- [ ] **Step 5: 写 `pytest.ini`**

```ini
[pytest]
testpaths = tests
python_files = test_*.py
python_functions = test_*
addopts = -v --tb=short
```

- [ ] **Step 6: 创建空目录占位**

```bash
mkdir -p summary tests decrypted state logs upstream scripts launchd
touch summary/__init__.py tests/__init__.py
touch decrypted/.keep state/.keep logs/.keep
```

- [ ] **Step 7: 提交**

```bash
git add .gitignore .env.example requirements.txt pytest.ini summary/__init__.py tests/__init__.py decrypted/.keep state/.keep logs/.keep
git commit -m "chore: bootstrap project skeleton"
```

---

## Task 2: setup.sh — 一键拉取上游 + 编译

**Files:**
- Create: `scripts/setup.sh`

- [ ] **Step 1: 写 `scripts/setup.sh`**

```bash
#!/usr/bin/env bash
# scripts/setup.sh
# 一键: clone ylytdeng 上游 → 编译 find_all_keys_macos → pip install
# 幂等: 已存在的部分会跳过

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "==> 1/4 拉取上游 ylytdeng/wechat-decrypt"
if [ -d upstream ] && [ -f upstream/UPSTREAM_VERSION ]; then
    echo "    upstream/ 已存在 (基准: $(cat upstream/UPSTREAM_VERSION)), 跳过"
else
    rm -rf /tmp/_ylyt_wd upstream
    git clone --depth 1 https://github.com/ylytdeng/wechat-decrypt.git /tmp/_ylyt_wd
    SHA=$(cd /tmp/_ylyt_wd && git rev-parse HEAD)
    DATE=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    mkdir -p upstream
    # 拷贝代码,排除 .git
    rsync -a --exclude='.git' /tmp/_ylyt_wd/ upstream/
    rm -rf /tmp/_ylyt_wd
    echo "$SHA @ $DATE" > upstream/UPSTREAM_VERSION
    echo "    upstream/ 已写入, 基准 commit $SHA"
fi

echo "==> 2/4 检查微信 codesign (macOS)"
if [[ "$(uname)" == "Darwin" ]]; then
    if [ ! -e /Applications/WeChat.app ]; then
        echo "    /Applications/WeChat.app 未找到,跳过 (是否未安装微信?)"
    else
        # 检查是否已 ad-hoc 签名:codesign -dv 输出含 "Signature=adhoc"
        if codesign -dv /Applications/WeChat.app 2>&1 | grep -q "Signature=adhoc"; then
            echo "    微信已 ad-hoc 重签,跳过"
        else
            echo "    微信尚未 ad-hoc 重签。请手动执行(需要 sudo,首次设置只用一次):"
            echo ""
            echo "    sudo codesign --force --deep --sign - /Applications/WeChat.app"
            echo ""
            echo "    完成后重启微信再继续"
        fi
    fi
fi

echo "==> 3/4 编译 find_all_keys_macos"
if [[ "$(uname)" == "Darwin" ]]; then
    if [ -x upstream/find_all_keys_macos ] && [ upstream/find_all_keys_macos -nt upstream/find_all_keys_macos.c ]; then
        echo "    已编译且新于源码, 跳过"
    else
        cc -O2 -o upstream/find_all_keys_macos upstream/find_all_keys_macos.c -framework Foundation
        echo "    编译完成"
    fi
fi

echo "==> 4/4 安装 Python 依赖"
if [ ! -d .venv ]; then
    python3 -m venv .venv
    echo "    创建 venv: .venv"
fi
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -r requirements.txt
echo "    依赖已安装到 .venv"

echo ""
echo "==> setup 完成。下一步:"
echo "  1. 拷贝 .env.example 为 .env 并填好"
echo "  2. (若未做) sudo codesign 重签微信 + 重启微信"
echo "  3. sudo upstream/find_all_keys_macos    # 提 key 到 all_keys.json"
echo "  4. .venv/bin/python upstream/decrypt_db.py    # 首次解密所有 db"
echo "  5. .venv/bin/python summary/daily_summary.py --print-groups   # 选群"
echo "  6. 编辑 summary/groups.json"
echo "  7. .venv/bin/python summary/daily_summary.py --once --dry-run # 验证"
echo "  8. ./scripts/install_launchd.sh   # 挂调度"
```

- [ ] **Step 2: 加可执行权限**

```bash
chmod +x scripts/setup.sh
```

- [ ] **Step 3: 跑 setup 验证(只跑前 3 步,不需要 sudo)**

```bash
./scripts/setup.sh
```

预期:
- 看到 `upstream/` 被填充了 ylytdeng 代码
- 看到 `upstream/UPSTREAM_VERSION` 文件
- 若 macOS,看到编译 `find_all_keys_macos` 成功 (或提示 codesign 未做)
- 看到 `.venv/` 创建并装了依赖

- [ ] **Step 4: 提交**

```bash
git add scripts/setup.sh upstream/UPSTREAM_VERSION upstream/
git commit -m "feat: setup script clones upstream and compiles macos scanner"
```

注意:`.gitignore` 已排除 `upstream/.git/`,但 `upstream/` 下的代码本体会进 git,这是有意的(便于改动)。

---

## Task 3: pytest 夹具 — 假 SQLite db

**Files:**
- Create: `tests/conftest.py`

- [ ] **Step 1: 写 `tests/conftest.py`**

```python
"""共享 pytest 夹具:伪造一个微信 4.0 解密后的 SQLite 数据库。

schema 来源:reverse-engineered from upstream/mcp_server.py 的 SELECT 语句。
关键表 (我们用到的):
- Msg_<md5(group_username)>:实际消息,字段 local_id, create_time, local_type,
  real_sender_id (int), message_content (TEXT), WCDB_CT_message_content (INT, WCDB 内部类型标记)
- Name2Id:int → wxid 映射,字段 rowid, user_name
- contact:wxid → 显示名映射,字段 username, nick_name, remark
"""
from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pytest


def msg_table_name(group_username: str) -> str:
    """返回某群对应的 Msg 表名"""
    return f"Msg_{hashlib.md5(group_username.encode()).hexdigest()}"


@dataclass
class FakeMessage:
    """单条假消息,用于 fixture 注入"""
    create_time: int
    local_type: int
    real_sender_id: int        # Name2Id rowid
    message_content: str
    wcdb_ct: int = 0           # WCDB 内部类型,通常 0 即可


@pytest.fixture
def fake_message_db(tmp_path: Path):
    """工厂 fixture:返回一个函数,接受群名和消息列表,创建对应的 message db。

    用法:
        def test_xxx(fake_message_db):
            db_path = fake_message_db("12345@chatroom", [
                FakeMessage(1700000000, 1, 100, "wxid_alice:\\nhello"),
            ])
            ...
    """
    def _make(group_username: str, messages: list[FakeMessage]) -> Path:
        db_path = tmp_path / "message_0.db"
        conn = sqlite3.connect(db_path)
        try:
            table = msg_table_name(group_username)
            conn.execute(f"""
                CREATE TABLE [{table}] (
                    local_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    create_time INTEGER,
                    local_type INTEGER,
                    real_sender_id INTEGER,
                    message_content TEXT,
                    WCDB_CT_message_content INTEGER
                )
            """)
            for m in messages:
                conn.execute(
                    f"INSERT INTO [{table}] (create_time, local_type, real_sender_id, message_content, WCDB_CT_message_content) VALUES (?, ?, ?, ?, ?)",
                    (m.create_time, m.local_type, m.real_sender_id, m.message_content, m.wcdb_ct),
                )
            conn.commit()
        finally:
            conn.close()
        return db_path

    return _make


@pytest.fixture
def fake_contact_db(tmp_path: Path):
    """工厂 fixture:创建一个含 Name2Id + contact 的 db。

    contact 入参格式: dict[username] = (nick_name, remark)
    name2id 入参格式: dict[rowid] = username
    """
    def _make(name2id: dict[int, str], contacts: dict[str, tuple[str, str]]) -> Path:
        db_path = tmp_path / "contact.db"
        conn = sqlite3.connect(db_path)
        try:
            conn.execute("""
                CREATE TABLE Name2Id (
                    rowid INTEGER PRIMARY KEY,
                    user_name TEXT
                )
            """)
            for rowid, username in name2id.items():
                conn.execute("INSERT INTO Name2Id (rowid, user_name) VALUES (?, ?)", (rowid, username))

            conn.execute("""
                CREATE TABLE contact (
                    username TEXT PRIMARY KEY,
                    nick_name TEXT,
                    remark TEXT
                )
            """)
            for username, (nick, remark) in contacts.items():
                conn.execute("INSERT INTO contact (username, nick_name, remark) VALUES (?, ?, ?)", (username, nick, remark))
            conn.commit()
        finally:
            conn.close()
        return db_path

    return _make
```

- [ ] **Step 2: 验证 fixture 可加载**

```bash
.venv/bin/pytest tests/conftest.py --collect-only
```

预期:`no tests ran` (conftest 不含 test,但不报错)。

- [ ] **Step 3: 提交**

```bash
git add tests/conftest.py
git commit -m "test: add sqlite fixture factories for message and contact dbs"
```

---

## Task 4: extract.py — db 打开 + 群枚举

**Files:**
- Create: `summary/extract.py`
- Create: `tests/test_extract_db.py`

- [ ] **Step 1: 写失败测试 `tests/test_extract_db.py`**

```python
"""extract.py 数据库层测试"""
from __future__ import annotations

from pathlib import Path

from tests.conftest import FakeMessage, msg_table_name


def test_list_message_dbs_finds_all(tmp_path, fake_message_db):
    # given: decrypted/ 下有 message_0.db 和 message_1.db
    decrypted = tmp_path / "decrypted"
    decrypted.mkdir()
    db1 = fake_message_db("g1@chatroom", [FakeMessage(1700000000, 1, 1, "x:\nhi")])
    db2 = fake_message_db("g2@chatroom", [FakeMessage(1700000001, 1, 1, "x:\nhi")])
    # 把 fixture 默认写到的 message_0.db 拷一份成 message_1.db
    (decrypted / "message_0.db").write_bytes(db1.read_bytes())
    (decrypted / "message_1.db").write_bytes(db2.read_bytes())

    from summary.extract import list_message_dbs
    paths = list_message_dbs(decrypted)
    assert len(paths) == 2
    assert all(p.name.startswith("message_") for p in paths)


def test_enumerate_groups_returns_chatroom_only(tmp_path, fake_message_db, fake_contact_db):
    # given: 一个含群 + 一个不含 @chatroom 的私聊
    decrypted = tmp_path / "decrypted"
    decrypted.mkdir()

    grp_db = fake_message_db("12345@chatroom", [
        FakeMessage(1700000000, 1, 1, "wxid_a:\nhi"),
        FakeMessage(1700000060, 1, 2, "wxid_b:\nhello"),
    ])
    # 私聊也建一个 (不应被枚举出来)
    pm_db = fake_message_db("wxid_friend", [
        FakeMessage(1700000000, 1, 0, "private msg"),
    ])
    (decrypted / "message_0.db").write_bytes(grp_db.read_bytes())
    (decrypted / "message_1.db").write_bytes(pm_db.read_bytes())

    contact = fake_contact_db(
        name2id={1: "wxid_a", 2: "wxid_b"},
        contacts={"12345@chatroom": ("Stocks Group", ""), "wxid_a": ("Alice", "")},
    )

    from summary.extract import enumerate_groups
    groups = enumerate_groups(decrypted, contact)
    assert len(groups) == 1
    g = groups[0]
    assert g["wxid"] == "12345@chatroom"
    assert g["label"] == "Stocks Group"
    assert g["msg_count"] == 2
    assert g["last_active"] == 1700000060
```

- [ ] **Step 2: 跑测试,确认失败**

```bash
.venv/bin/pytest tests/test_extract_db.py -v
```

预期:`ImportError` 或 `ModuleNotFoundError: summary.extract`。

- [ ] **Step 3: 写最小实现 `summary/extract.py`(本任务部分)**

```python
"""WeChat 消息提取层。

职责:
- 打开 ylytdeng/decrypt_db.py 解密后的 SQLite 文件
- 枚举所有群对话 (含 @chatroom 的 wxid)
- 按群 + 时间窗拉消息
- 解析发言人 (real_sender_id → wxid → display name)
- 类型规范化 (text / image / link / quote / 合并转发 等)
- @ 检测
"""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path


def list_message_dbs(decrypted_dir: Path) -> list[Path]:
    """返回所有 message_*.db 文件。"""
    return sorted(decrypted_dir.glob("message_*.db"))


def _msg_table_name(group_username: str) -> str:
    return f"Msg_{hashlib.md5(group_username.encode()).hexdigest()}"


def enumerate_groups(decrypted_dir: Path, contact_db: Path) -> list[dict]:
    """扫所有 message db, 列出含有消息的群对话 + 显示名 + 最近活跃 + 总消息数。

    Returns: list of {"wxid": str, "label": str, "msg_count": int, "last_active": int}
    """
    # 拉 contact 显示名映射:username → (nick, remark)
    name_map: dict[str, tuple[str, str]] = {}
    with sqlite3.connect(f"file:{contact_db}?mode=ro", uri=True) as cc:
        for username, nick, remark in cc.execute(
            "SELECT username, nick_name, remark FROM contact"
        ).fetchall():
            name_map[username] = (nick or "", remark or "")

    groups: list[dict] = []
    for db_path in list_message_dbs(decrypted_dir):
        with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'Msg_%'"
            ).fetchall()
            for (table,) in tables:
                # 反查 wxid: 我们没法从 hash 反查,所以只能通过 contact 里所有 chatroom 的 username
                # 逐个 hash 比对
                for username in name_map:
                    if "@chatroom" not in username:
                        continue
                    if _msg_table_name(username) != table:
                        continue
                    row = conn.execute(
                        f"SELECT COUNT(*), MAX(create_time) FROM [{table}]"
                    ).fetchone()
                    count, last_ts = row[0], row[1] or 0
                    if count == 0:
                        continue
                    nick, remark = name_map[username]
                    label = remark or nick or username
                    groups.append({
                        "wxid": username,
                        "label": label,
                        "msg_count": count,
                        "last_active": last_ts,
                    })
                    break
    # 按 last_active 倒序,活跃群在前
    groups.sort(key=lambda g: g["last_active"], reverse=True)
    return groups
```

- [ ] **Step 4: 跑测试,确认通过**

```bash
.venv/bin/pytest tests/test_extract_db.py -v
```

预期:2 passed。

- [ ] **Step 5: 提交**

```bash
git add summary/extract.py tests/test_extract_db.py
git commit -m "feat(extract): db enumeration and group listing"
```

---

## Task 5: extract.py — 发言人解析

**Files:**
- Modify: `summary/extract.py` (追加函数)
- Create: `tests/test_extract_speaker.py`

参考上游 `upstream/mcp_server.py` 的 `_parse_message_content` (line 452-475) 与 `_resolve_sender_label` (line 530-545)。我们做的是它们的简化 + 适配版。

- [ ] **Step 1: 写测试 `tests/test_extract_speaker.py`**

```python
from __future__ import annotations

from tests.conftest import FakeMessage


def test_parse_message_content_group_with_colon_newline():
    """群消息 message_content 形如 'wxid_alice:\\nhello'"""
    from summary.extract import parse_group_content
    sender, text = parse_group_content("wxid_alice:\nhello world", is_group=True)
    assert sender == "wxid_alice"
    assert text == "hello world"


def test_parse_message_content_group_xml_no_newline():
    """有些消息 'wxid_alice:<msg>...</msg>' 无 \\n,仍要拆出 sender"""
    from summary.extract import parse_group_content
    sender, text = parse_group_content("wxid_alice:<msg>foo</msg>", is_group=True)
    assert sender == "wxid_alice"
    assert text == "<msg>foo</msg>"


def test_parse_message_content_private_chat_no_split():
    """私聊不拆,直接整段为 text"""
    from summary.extract import parse_group_content
    sender, text = parse_group_content("just hello", is_group=False)
    assert sender == ""
    assert text == "just hello"


def test_parse_message_content_no_sender_marker():
    """群里有些消息可能没有 sender 前缀(系统消息或异常)"""
    from summary.extract import parse_group_content
    sender, text = parse_group_content("hi without sender prefix", is_group=True)
    assert sender == ""
    assert text == "hi without sender prefix"


def test_resolve_sender_label_uses_remark_first(tmp_path, fake_contact_db):
    contact = fake_contact_db(
        name2id={42: "wxid_alice"},
        contacts={"wxid_alice": ("Alice (nick)", "Alice (remark)")},
    )
    from summary.extract import build_sender_resolver
    resolver = build_sender_resolver(contact)
    assert resolver(real_sender_id=42, sender_from_content="") == "Alice (remark)"


def test_resolve_sender_label_falls_back_to_nick(tmp_path, fake_contact_db):
    contact = fake_contact_db(
        name2id={42: "wxid_alice"},
        contacts={"wxid_alice": ("Alice", "")},
    )
    from summary.extract import build_sender_resolver
    resolver = build_sender_resolver(contact)
    assert resolver(real_sender_id=42, sender_from_content="") == "Alice"


def test_resolve_sender_label_falls_back_to_wxid(tmp_path, fake_contact_db):
    contact = fake_contact_db(
        name2id={42: "wxid_unknown_to_contact"},
        contacts={},
    )
    from summary.extract import build_sender_resolver
    resolver = build_sender_resolver(contact)
    assert resolver(real_sender_id=42, sender_from_content="") == "wxid_unknown_to_contact"


def test_resolve_sender_label_uses_content_sender_when_id_missing(tmp_path, fake_contact_db):
    """real_sender_id=0 时,回退到从 message_content 解出的 wxid"""
    contact = fake_contact_db(
        name2id={1: "wxid_a"},
        contacts={"wxid_b": ("Bob", "")},
    )
    from summary.extract import build_sender_resolver
    resolver = build_sender_resolver(contact)
    assert resolver(real_sender_id=0, sender_from_content="wxid_b") == "Bob"
```

- [ ] **Step 2: 跑测试,确认失败**

```bash
.venv/bin/pytest tests/test_extract_speaker.py -v
```

预期:7 ImportError(`parse_group_content` / `build_sender_resolver` 未定义)。

- [ ] **Step 3: 实现 — 在 `summary/extract.py` 末尾追加**

```python
import re
from typing import Callable


def parse_group_content(content: str, is_group: bool) -> tuple[str, str]:
    """从 message_content 拆出 (sender_wxid, text)。

    群消息格式: '<wxid>:\\n<text>' (常见) 或 '<wxid>:<xml...>' (无换行)
    私聊或无 sender 前缀: ('', original_content)

    Adapted from upstream/mcp_server.py:_parse_message_content
    """
    if not is_group or not content:
        return "", content or ""
    if ":\n" in content:
        sender, text = content.split(":\n", 1)
        # sender 应该是 wxid 形如 wxid_xxx 或纯数字 chatroom owner id;太长肯定不是 sender
        if len(sender) <= 64 and "\n" not in sender:
            return sender, text
        return "", content
    # fallback: 'sender:<xml>' 无换行
    m = re.match(r"^(wxid_[A-Za-z0-9_\-]{4,40}|[A-Za-z0-9_\-]{4,40}):", content)
    if m:
        sender = m.group(1)
        return sender, content[len(sender) + 1 :]
    return "", content


def build_sender_resolver(contact_db: Path) -> Callable[..., str]:
    """读 contact.db,返回一个 (real_sender_id, sender_from_content) → display 的解析器。

    优先级: 备注名 > 微信昵称 > wxid

    Adapted from upstream/mcp_server.py:_resolve_sender_label
    """
    name_map: dict[str, tuple[str, str]] = {}  # username → (nick, remark)
    id_to_username: dict[int, str] = {}

    with sqlite3.connect(f"file:{contact_db}?mode=ro", uri=True) as cc:
        for username, nick, remark in cc.execute(
            "SELECT username, nick_name, remark FROM contact"
        ).fetchall():
            name_map[username] = (nick or "", remark or "")
        for rowid, user_name in cc.execute(
            "SELECT rowid, user_name FROM Name2Id"
        ).fetchall():
            if user_name:
                id_to_username[rowid] = user_name

    def _display_for(username: str) -> str:
        if not username:
            return ""
        nick, remark = name_map.get(username, ("", ""))
        return remark or nick or username

    def resolve(real_sender_id: int, sender_from_content: str) -> str:
        # 优先用 real_sender_id 反查 username,再走显示名优先级
        username = id_to_username.get(real_sender_id, "")
        if not username:
            username = sender_from_content
        return _display_for(username) or sender_from_content or f"id_{real_sender_id}"

    return resolve
```

- [ ] **Step 4: 跑测试,确认通过**

```bash
.venv/bin/pytest tests/test_extract_speaker.py -v
```

预期:7 passed。

- [ ] **Step 5: 提交**

```bash
git add summary/extract.py tests/test_extract_speaker.py
git commit -m "feat(extract): parse group sender from message_content + resolve display name"
```

---

## Task 6: extract.py — 类型规范化

**Files:**
- Modify: `summary/extract.py` (追加 `normalize_message`)
- Create: `tests/test_extract_types.py`

- [ ] **Step 1: 写测试 `tests/test_extract_types.py`**

```python
from __future__ import annotations


def test_text_message_passes_through():
    from summary.extract import normalize_message_text
    out = normalize_message_text(local_type=1, text="hello world")
    assert out == "hello world"


def test_image_message_placeholder():
    from summary.extract import normalize_message_text
    assert normalize_message_text(1, text="<placeholder>", _force_type=3) == "[图片]"


def test_voice_message_placeholder():
    from summary.extract import normalize_message_text
    assert normalize_message_text(1, text="ignored", _force_type=34) == "[语音]"


def test_video_message_placeholder():
    from summary.extract import normalize_message_text
    assert normalize_message_text(1, text="ignored", _force_type=43) == "[视频]"


def test_emoticon_dropped_returns_none():
    """type=47 表情:返回 None,调用方应丢弃"""
    from summary.extract import normalize_message_text
    assert normalize_message_text(1, text="ignored", _force_type=47) is None


def test_system_dropped_returns_none():
    """type=10000 系统消息:返回 None"""
    from summary.extract import normalize_message_text
    assert normalize_message_text(1, text="alice 加入了群聊", _force_type=10000) is None


def test_appmsg_link_extracts_title():
    xml = """<?xml version="1.0"?>
<msg><appmsg><type>5</type><title>这是一个链接标题</title><url>http://example.com</url></appmsg></msg>"""
    from summary.extract import normalize_message_text
    out = normalize_message_text(local_type=49, text=xml)
    assert out == "[链接: 这是一个链接标题]"


def test_appmsg_file_extracts_name():
    xml = """<msg><appmsg><type>6</type><title>report.pdf</title></appmsg></msg>"""
    from summary.extract import normalize_message_text
    out = normalize_message_text(49, xml)
    assert out == "[文件: report.pdf]"


def test_appmsg_quote_reply_format():
    xml = """<msg><appmsg><type>57</type><title>对啊我也这么觉得</title>
<refermsg><displayname>Alice</displayname><content>这周 NVDA 怎么看?</content></refermsg></appmsg></msg>"""
    from summary.extract import normalize_message_text
    out = normalize_message_text(49, xml)
    assert out == "回复『这周 NVDA 怎么看?』: 对啊我也这么觉得"


def test_appmsg_quote_reply_truncates_long_quote():
    long_q = "x" * 200
    xml = f"""<msg><appmsg><type>57</type><title>reply</title>
<refermsg><displayname>A</displayname><content>{long_q}</content></refermsg></appmsg></msg>"""
    from summary.extract import normalize_message_text
    out = normalize_message_text(49, xml)
    # quoted_excerpt 截 50 字
    assert out.startswith("回复『" + "x" * 50 + "』:")


def test_appmsg_merged_forward():
    xml = """<msg><appmsg><type>19</type><title>聊天记录</title>
<recorditem><![CDATA[<recordinfo><datalist count="42"></datalist></recordinfo>]]></recorditem>
</appmsg></msg>"""
    from summary.extract import normalize_message_text
    out = normalize_message_text(49, xml)
    assert "合并转发" in out and "42" in out


def test_appmsg_video_channel():
    xml = """<msg><appmsg><type>51</type><title>视频号内容</title></appmsg></msg>"""
    from summary.extract import normalize_message_text
    out = normalize_message_text(49, xml)
    assert out == "[视频号]"


def test_appmsg_unknown_type_placeholder():
    xml = """<msg><appmsg><type>999</type><title>奇奇怪怪</title></appmsg></msg>"""
    from summary.extract import normalize_message_text
    out = normalize_message_text(49, xml)
    assert out == "[appmsg type=999]"


def test_appmsg_malformed_xml_fallback():
    from summary.extract import normalize_message_text
    out = normalize_message_text(49, "<not valid xml")
    assert out == "[消息解析失败 type=49]"


def test_unknown_type_placeholder():
    from summary.extract import normalize_message_text
    out = normalize_message_text(99999, "x")
    assert out == "[消息类型 99999]"
```

注意:`_force_type` 是测试便利参数,实现里就让 `local_type` 决定行为即可。我们可以让函数签名是 `normalize_message_text(local_type, text)`,测试里调用时直接传 type:

修改测试中所有 `normalize_message_text(1, text="ignored", _force_type=X)` 为 `normalize_message_text(X, text="ignored")`。

(在 Step 1 的代码里已统一用了正确的签名 `normalize_message_text(local_type, text)`,把 `_force_type=X` 全部去掉,使用 `local_type=X`。重写测试如下:)

实际写测试时按以下签名,**不要 `_force_type` 参数**。重新整理几条:
```python
def test_image_message_placeholder():
    from summary.extract import normalize_message_text
    assert normalize_message_text(local_type=3, text="ignored") == "[图片]"

def test_voice_message_placeholder():
    from summary.extract import normalize_message_text
    assert normalize_message_text(local_type=34, text="ignored") == "[语音]"

def test_video_message_placeholder():
    from summary.extract import normalize_message_text
    assert normalize_message_text(local_type=43, text="ignored") == "[视频]"

def test_emoticon_dropped_returns_none():
    from summary.extract import normalize_message_text
    assert normalize_message_text(local_type=47, text="ignored") is None

def test_system_dropped_returns_none():
    from summary.extract import normalize_message_text
    assert normalize_message_text(local_type=10000, text="alice 加入了群聊") is None
```

(把上面几条替换进 `tests/test_extract_types.py`,其它测试已经用了正确签名,保留。)

- [ ] **Step 2: 跑测试,确认失败**

```bash
.venv/bin/pytest tests/test_extract_types.py -v
```

预期:全部 ImportError。

- [ ] **Step 3: 实现 — 追加到 `summary/extract.py`**

```python
import xml.etree.ElementTree as ET


def normalize_message_text(local_type: int, text: str) -> str | None:
    """把一条消息规范化为 LLM 友好的纯文本(或返回 None 表示丢弃)。

    Returns:
        str: 规范化后的文本
        None: 应该丢弃此消息(表情/系统消息)
    """
    if local_type == 1:
        return text
    if local_type == 3:
        return "[图片]"
    if local_type == 34:
        return "[语音]"
    if local_type == 43:
        return "[视频]"
    if local_type == 47:
        return None  # 表情:丢弃
    if local_type == 10000:
        return None  # 系统消息:丢弃
    if local_type == 49:
        return _normalize_appmsg(text)
    return f"[消息类型 {local_type}]"


def _normalize_appmsg(xml_text: str) -> str:
    """type=49 内嵌 XML 的二次分发。"""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return "[消息解析失败 type=49]"

    appmsg = root.find(".//appmsg")
    if appmsg is None:
        return "[消息解析失败 type=49]"

    t_node = appmsg.find("type")
    if t_node is None or not t_node.text:
        return "[appmsg type=?]"
    try:
        appmsg_type = int(t_node.text.strip())
    except ValueError:
        return "[appmsg type=?]"

    title = (appmsg.findtext("title") or "").strip()

    if appmsg_type == 5:
        return f"[链接: {title or '无标题'}]"
    if appmsg_type == 6:
        return f"[文件: {title or '未知文件'}]"
    if appmsg_type == 19:
        # 合并转发: 从 recorditem 内嵌 XML 拿 datalist count
        ri = appmsg.findtext("recorditem") or ""
        try:
            ri_root = ET.fromstring(ri)
            count = ri_root.find(".//datalist")
            n = count.attrib.get("count", "?") if count is not None else "?"
        except ET.ParseError:
            n = "?"
        return f"[合并转发: {n} 条]"
    if appmsg_type == 51:
        return "[视频号]"
    if appmsg_type == 57:
        # 引用回复
        refer = appmsg.find("refermsg")
        quoted = (refer.findtext("content") or "")[:50] if refer is not None else ""
        return f"回复『{quoted}』: {title}"
    return f"[appmsg type={appmsg_type}]"
```

- [ ] **Step 4: 跑测试**

```bash
.venv/bin/pytest tests/test_extract_types.py -v
```

预期:全部 passed (~14 测试)。

- [ ] **Step 5: 提交**

```bash
git add summary/extract.py tests/test_extract_types.py
git commit -m "feat(extract): normalize message types (text/image/link/quote/forward)"
```

---

## Task 7: extract.py — @ 检测 + fetch_messages 总编排

**Files:**
- Modify: `summary/extract.py` (追加 `detect_at_me`, `fetch_group_messages`)
- Create: `tests/test_extract_at_me.py`
- Create: `tests/test_extract_fetch.py`

- [ ] **Step 1: @ 检测测试 `tests/test_extract_at_me.py`**

```python
from __future__ import annotations


def test_at_me_basic_with_four_per_em_space():
    """微信 @ 后实际插入的分隔符是 U+2005 (four-per-em space)"""
    from summary.extract import detect_at_me
    text = "@小麦  你看这个"
    assert detect_at_me(text, "小麦") is True


def test_at_me_normal_space_also_works():
    from summary.extract import detect_at_me
    assert detect_at_me("@小麦 你看这个", "小麦") is True


def test_at_me_newline_works():
    from summary.extract import detect_at_me
    assert detect_at_me("@小麦\n聊聊", "小麦") is True


def test_at_me_prefix_collision_not_match():
    """nick 是别人 nick 前缀时,不带分隔符不算"""
    from summary.extract import detect_at_me
    # 别人叫'小麦子',不应触发自己'小麦'
    assert detect_at_me("@小麦子 你好", "小麦") is False


def test_at_me_prefix_collision_with_separator_does_match():
    """但如果是 @小麦<sep>小麦子<sep>... 第一个 @ 仍命中"""
    from summary.extract import detect_at_me
    assert detect_at_me("@小麦 @小麦子 hi", "小麦") is True


def test_at_me_no_at():
    from summary.extract import detect_at_me
    assert detect_at_me("just talking about 小麦", "小麦") is False


def test_at_me_empty_nick_returns_false():
    from summary.extract import detect_at_me
    assert detect_at_me("@something", "") is False
```

- [ ] **Step 2: 跑失败测试**

```bash
.venv/bin/pytest tests/test_extract_at_me.py -v
```

- [ ] **Step 3: 实现 `detect_at_me`(追加到 extract.py)**

```python
def detect_at_me(text: str, my_nick: str) -> bool:
    """正则检测一条消息是否 @了我。

    微信 @ 后会插入 U+2005 (four-per-em space);也兜底匹配普通空格 / 换行。
    """
    if not my_nick or not text:
        return False
    # 必须有结尾分隔符,避免 '@小麦' 命中 '@小麦子'
    pattern = r"@" + re.escape(my_nick) + r"[\s ]"
    return re.search(pattern, text) is not None
```

- [ ] **Step 4: 跑测试**

```bash
.venv/bin/pytest tests/test_extract_at_me.py -v
```

预期:7 passed。

- [ ] **Step 5: fetch_group_messages 集成测试 `tests/test_extract_fetch.py`**

```python
from __future__ import annotations

from pathlib import Path

from tests.conftest import FakeMessage


def test_fetch_returns_at_me_separately(tmp_path, fake_message_db, fake_contact_db):
    """集成:从 fixture db 拉一个群,验证 @我 消息单独分组,普通消息正常归一化。"""
    decrypted = tmp_path / "decrypted"
    decrypted.mkdir()

    grp = "12345@chatroom"
    msg_db = fake_message_db(grp, [
        # at me - 文本
        FakeMessage(create_time=1700000010, local_type=1, real_sender_id=1,
                    message_content="wxid_alice:\n@小麦 你看 NVDA"),
        # 普通文本
        FakeMessage(create_time=1700000020, local_type=1, real_sender_id=2,
                    message_content="wxid_bob:\n这周 TSLA 怎么看"),
        # 表情:应丢弃
        FakeMessage(create_time=1700000025, local_type=47, real_sender_id=2,
                    message_content="wxid_bob:\n[一个表情]"),
        # 时间窗外:应忽略
        FakeMessage(create_time=1690000000, local_type=1, real_sender_id=1,
                    message_content="wxid_alice:\n太早的消息"),
    ])
    (decrypted / "message_0.db").write_bytes(msg_db.read_bytes())

    contact = fake_contact_db(
        name2id={1: "wxid_alice", 2: "wxid_bob"},
        contacts={
            grp: ("Stocks Group", ""),
            "wxid_alice": ("Alice", ""),
            "wxid_bob": ("Bob", "B 哥"),  # remark 优先
        },
    )

    from summary.extract import fetch_group_messages
    result = fetch_group_messages(
        decrypted_dir=decrypted,
        contact_db=contact,
        group_wxid=grp,
        start_ts=1700000000,
        end_ts=1700000100,
        my_nick="小麦",
    )

    assert len(result["at_me"]) == 1
    am = result["at_me"][0]
    assert am["sender"] == "Alice"
    assert "@小麦" in am["text"]
    assert am["create_time"] == 1700000010

    assert len(result["normal"]) == 1
    n = result["normal"][0]
    assert n["sender"] == "B 哥"
    assert n["text"] == "这周 TSLA 怎么看"

    assert result["total_count"] == 2  # at_me + normal,表情和窗外不计


def test_fetch_no_messages_returns_empty(tmp_path, fake_message_db, fake_contact_db):
    decrypted = tmp_path / "decrypted"
    decrypted.mkdir()
    grp = "99999@chatroom"
    msg_db = fake_message_db(grp, [])
    (decrypted / "message_0.db").write_bytes(msg_db.read_bytes())
    contact = fake_contact_db(name2id={}, contacts={grp: ("Empty", "")})

    from summary.extract import fetch_group_messages
    result = fetch_group_messages(decrypted, contact, grp, 0, 9999999999, "小麦")
    assert result["total_count"] == 0
    assert result["at_me"] == []
    assert result["normal"] == []
```

- [ ] **Step 6: 跑失败测试**

```bash
.venv/bin/pytest tests/test_extract_fetch.py -v
```

- [ ] **Step 7: 实现 `fetch_group_messages`(追加到 extract.py)**

```python
def fetch_group_messages(
    decrypted_dir: Path,
    contact_db: Path,
    group_wxid: str,
    start_ts: int,
    end_ts: int,
    my_nick: str,
) -> dict:
    """从 message_*.db 拉指定群在 [start_ts, end_ts] 内的消息,分类归一化。

    Returns:
        {
            "at_me": [{create_time, sender, text}, ...],   # @我 消息,原文保留
            "normal": [{create_time, sender, text}, ...],  # 其他归一化后消息
            "total_count": int,                             # at_me + normal
        }
    """
    table = _msg_table_name(group_wxid)
    resolver = build_sender_resolver(contact_db)

    at_me: list[dict] = []
    normal: list[dict] = []

    for db_path in list_message_dbs(decrypted_dir):
        with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
            # 检查表存在
            row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (table,),
            ).fetchone()
            if not row:
                continue
            cursor = conn.execute(
                f"""
                SELECT create_time, local_type, real_sender_id, message_content
                FROM [{table}]
                WHERE create_time >= ? AND create_time <= ?
                ORDER BY create_time ASC
                """,
                (start_ts, end_ts),
            )
            for create_time, local_type, real_sender_id, content in cursor:
                content = content or ""
                sender_wxid_in_content, payload = parse_group_content(content, is_group=True)
                normalized = normalize_message_text(local_type, payload)
                if normalized is None:
                    continue  # 表情 / 系统消息丢弃
                sender_label = resolver(real_sender_id or 0, sender_wxid_in_content)
                msg = {
                    "create_time": create_time,
                    "sender": sender_label,
                    "text": normalized,
                }
                if local_type == 1 and detect_at_me(payload, my_nick):
                    at_me.append(msg)
                else:
                    normal.append(msg)
    return {
        "at_me": at_me,
        "normal": normal,
        "total_count": len(at_me) + len(normal),
    }
```

- [ ] **Step 8: 跑测试**

```bash
.venv/bin/pytest tests/test_extract_fetch.py tests/test_extract_at_me.py -v
```

预期:9 passed。

- [ ] **Step 9: 提交**

```bash
git add summary/extract.py tests/test_extract_at_me.py tests/test_extract_fetch.py
git commit -m "feat(extract): @-detection and fetch_group_messages orchestrator"
```

---

## Task 8: prompts.py — Prompt 模板

**Files:**
- Create: `summary/prompts.py`
- Create: `tests/test_prompts.py`

- [ ] **Step 1: 写测试 `tests/test_prompts.py`**

```python
def test_get_prompt_returns_str():
    from summary.prompts import get_prompt
    p = get_prompt(mode="daily", flavor="stocks")
    assert isinstance(p, str)
    assert len(p) > 200
    assert "📌" in p or "核心话题" in p


def test_all_combinations_resolve():
    from summary.prompts import get_prompt
    for mode in ("daily", "weekly"):
        for flavor in ("stocks", "ai", "generic"):
            p = get_prompt(mode=mode, flavor=flavor)
            assert isinstance(p, str)
            assert len(p) > 100


def test_unknown_falls_back_to_generic():
    from summary.prompts import get_prompt
    p_unknown = get_prompt(mode="daily", flavor="unknown_flavor")
    p_generic = get_prompt(mode="daily", flavor="generic")
    assert p_unknown == p_generic


def test_stocks_prompt_mentions_tickers():
    from summary.prompts import get_prompt
    p = get_prompt(mode="daily", flavor="stocks")
    assert "ticker" in p.lower() or "标的" in p


def test_ai_prompt_mentions_models_or_papers():
    from summary.prompts import get_prompt
    p = get_prompt(mode="daily", flavor="ai")
    assert "模型" in p or "论文" in p


def test_weekly_prompt_mentions_week_or_zhou():
    from summary.prompts import get_prompt
    p = get_prompt(mode="weekly", flavor="generic")
    assert "本周" in p or "weekly" in p.lower() or "周" in p
```

- [ ] **Step 2: 跑测试**

```bash
.venv/bin/pytest tests/test_prompts.py -v
```

- [ ] **Step 3: 实现 `summary/prompts.py`**

```python
"""Claude 总结 prompt 模板。

按 (mode, flavor) 二维分发,共 6 份。所有 prompt 都是 system message 内容,
日报/周报的 user message 由 daily_summary.py 拼装。
"""
from __future__ import annotations


_DAILY_GENERIC = """你是一个微信群消息总结助手。我会给你某个微信群当天的全部消息记录,请生成结构化的中文总结。

输出严格遵循以下 Markdown 格式,4 个 section 缺一不可(若该 section 无内容,写"(今日无)"):

## 📌 核心话题
- 用 1-3 行要点列出今日讨论的主要话题。每个话题简短(< 30 字),按热度降序。

## 👥 关键人&观点
- 列出今日发表了实质性观点 / 数据 / 信息的人(用 @显示名 标注),每人 1-2 行概括其观点。
- 不列纯灌水 / 表情 / 短回复的人。
- 如果同一人对不同话题都有发言,合并成一条。

## 💹 提及标的&项目
- 列出今天被讨论的具体可识别对象(股票代码 / AI 模型 / 开源项目 / 论文 / 公司事件 等)。
- 每条形如:**XXX**: 讨论热度(高/中/低) · 主流观点(看涨/看跌/中性/争议) · 关键论据
- 没有则写 "(今日无)"

## ❓ 未解决问题
- 列出今天群里**被提出但没有结论**的问题,每条 1 行。
- 不要把已经回答的问题列进来。

注意:
- 不要把"@我"消息混进总结(那部分会单独原文保留,你不需要重复)
- 提到人时一律用 @显示名 (取消息记录里的 sender)
- 不要编造没出现过的内容
- 不要在输出末尾写"以上是今日总结"之类的废话"""

_DAILY_STOCKS = _DAILY_GENERIC + """

特别针对美股 / 港股 / A股群:
- 「💹 提及标的&项目」section 里:重点提取 ticker(如 NVDA、TSLA、AAPL、09988.HK 等),关键价位讨论(如"NVDA 980 是支撑")。
- 区分"已成交分享"(有人发了实际买卖)和"看法讨论"(只是聊聊)
"""

_DAILY_AI = _DAILY_GENERIC + """

特别针对 AI 群:
- 「💹 提及标的&项目」section 里:重点提取
  · 模型名 (Claude Opus 4.7 / GPT-5 / Gemini 3 / DeepSeek-V4 等)
  · 论文 (arXiv 链接或标题)
  · 开源项目 (GitHub repo)
  · 公司动态 (OpenAI / Anthropic / Google / Meta 等)
- 区分"已实测"(有人跑了 benchmark / 上手用了)和"只是讨论"
"""


_WEEKLY_GENERIC = """你是一个微信群消息周报助手。我会给你某个微信群过去一周的全部消息记录,请生成中文周报。

输出严格遵循以下 Markdown 格式:

## 📈 本周主线
- 用 2-4 行讲清楚这周这个群最重要的几件事 / 几条主线。

## 🔥 高热话题(按热度降序,最多 5 条)
- **话题名**: 1-2 行概述本周这个话题的演变(谁先提的、争议点、最后怎么样)
- ...

## 💹 标的&项目热度
- **XXX**: 提及次数 N · 主导观点 · 关键演变
- 按提及次数降序,最多 8 条。

## 🎯 下周关注
- 群里讨论中提到的、下周值得跟进的事(财报、发布会、模型发布、价位等)
- 没有则写 "(无明确预期)"

注意:
- 周报不需要列每天的细节,要看到一周的脉络变化
- 不要把"@我"消息混进总结
- 不要编造"""

_WEEKLY_STOCKS = _WEEKLY_GENERIC + """

针对美股 / 港股 / A股群:重点关注 ticker / 财报季 / 加息预期 / 大事件影响。
"""

_WEEKLY_AI = _WEEKLY_GENERIC + """

针对 AI 群:重点关注模型发布 / benchmark 进展 / 重要论文 / 开源里程碑 / 行业并购融资。
"""


_REGISTRY = {
    ("daily", "generic"): _DAILY_GENERIC,
    ("daily", "stocks"): _DAILY_STOCKS,
    ("daily", "ai"): _DAILY_AI,
    ("weekly", "generic"): _WEEKLY_GENERIC,
    ("weekly", "stocks"): _WEEKLY_STOCKS,
    ("weekly", "ai"): _WEEKLY_AI,
}


def get_prompt(mode: str, flavor: str) -> str:
    """取 (mode, flavor) 对应的 system prompt;未知 flavor fallback 到 generic。"""
    return _REGISTRY.get((mode, flavor)) or _REGISTRY[(mode, "generic")]
```

- [ ] **Step 4: 跑测试**

```bash
.venv/bin/pytest tests/test_prompts.py -v
```

预期:6 passed。

- [ ] **Step 5: 提交**

```bash
git add summary/prompts.py tests/test_prompts.py
git commit -m "feat: prompt templates for daily/weekly × stocks/ai/generic"
```

---

## Task 9: llm.py — Claude API 调用 + Prompt Caching + 重试

**Files:**
- Create: `summary/llm.py`
- Create: `tests/test_llm.py`

- [ ] **Step 1: 写测试 `tests/test_llm.py`**

```python
from __future__ import annotations

from unittest.mock import MagicMock, patch


def _fake_response(text: str = "## fake summary"):
    """构造 anthropic.Messages.create 返回的伪对象"""
    resp = MagicMock()
    resp.content = [MagicMock(text=text, type="text")]
    resp.usage = MagicMock(
        input_tokens=100,
        output_tokens=50,
        cache_creation_input_tokens=80,
        cache_read_input_tokens=0,
    )
    resp.model = "claude-sonnet-4-6"
    return resp


@patch("summary.llm._get_client")
def test_summarize_passes_cache_control(mock_get_client):
    mock_client = MagicMock()
    mock_client.messages.create.return_value = _fake_response()
    mock_get_client.return_value = mock_client

    from summary.llm import summarize
    md, usage = summarize(
        group_label="美股群",
        messages_block="[10:00] Alice: hi",
        mode="daily",
        flavor="stocks",
    )

    assert md == "## fake summary"
    assert usage["input_tokens"] == 100
    assert usage["output_tokens"] == 50

    call_kwargs = mock_client.messages.create.call_args.kwargs
    assert call_kwargs["model"]
    # system 必须是 list 形式且最后一个 block 带 cache_control
    sys_blocks = call_kwargs["system"]
    assert isinstance(sys_blocks, list)
    assert sys_blocks[-1]["cache_control"] == {"type": "ephemeral"}


@patch("summary.llm._get_client")
def test_summarize_user_message_includes_label_and_content(mock_get_client):
    mock_client = MagicMock()
    mock_client.messages.create.return_value = _fake_response()
    mock_get_client.return_value = mock_client

    from summary.llm import summarize
    summarize("AI 群", "[09:00] Bob: 看 GPT-5", mode="daily", flavor="ai")

    user_msg = mock_client.messages.create.call_args.kwargs["messages"][0]
    assert user_msg["role"] == "user"
    text = user_msg["content"] if isinstance(user_msg["content"], str) else user_msg["content"][0]["text"]
    assert "AI 群" in text
    assert "[09:00] Bob: 看 GPT-5" in text


@patch("summary.llm.time.sleep", return_value=None)
@patch("summary.llm._get_client")
def test_summarize_retries_on_transient_error(mock_get_client, mock_sleep):
    """临时错误重试 2 次,第 3 次成功"""
    import anthropic
    mock_client = MagicMock()
    err = anthropic.APIConnectionError(request=MagicMock())
    mock_client.messages.create.side_effect = [err, err, _fake_response("ok")]
    mock_get_client.return_value = mock_client

    from summary.llm import summarize
    md, _ = summarize("g", "x", mode="daily", flavor="generic")
    assert md == "ok"
    assert mock_client.messages.create.call_count == 3


@patch("summary.llm.time.sleep", return_value=None)
@patch("summary.llm._get_client")
def test_summarize_gives_up_after_retries(mock_get_client, mock_sleep):
    import anthropic
    mock_client = MagicMock()
    err = anthropic.APIConnectionError(request=MagicMock())
    mock_client.messages.create.side_effect = [err, err, err]
    mock_get_client.return_value = mock_client

    from summary.llm import summarize, LLMError
    import pytest
    with pytest.raises(LLMError):
        summarize("g", "x", mode="daily", flavor="generic")
```

- [ ] **Step 2: 跑失败测试**

```bash
.venv/bin/pytest tests/test_llm.py -v
```

- [ ] **Step 3: 实现 `summary/llm.py`**

```python
"""Claude API 调用层。包含 prompt caching + 指数退避重试。"""
from __future__ import annotations

import os
import time

import anthropic

from summary.prompts import get_prompt

DEFAULT_MODEL = "claude-sonnet-4-6"
MAX_OUTPUT_TOKENS = 4096
RETRY_DELAYS_S = (4, 16)  # 第一次失败等 4s, 第二次失败等 16s


class LLMError(Exception):
    """LLM 调用最终失败"""


_client_cache: anthropic.Anthropic | None = None


def _get_client() -> anthropic.Anthropic:
    global _client_cache
    if _client_cache is None:
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise LLMError("ANTHROPIC_API_KEY 未设置")
        _client_cache = anthropic.Anthropic(api_key=api_key)
    return _client_cache


def summarize(
    group_label: str,
    messages_block: str,
    mode: str,
    flavor: str,
) -> tuple[str, dict]:
    """调 Claude 生成总结。

    Returns: (markdown_text, usage_dict)
        usage_dict 包含 input_tokens / output_tokens / cache_creation_input_tokens / cache_read_input_tokens
    """
    model = os.environ.get("ANTHROPIC_MODEL") or DEFAULT_MODEL
    system_prompt = get_prompt(mode=mode, flavor=flavor)

    # system 用 list 形式,在最后块标 cache_control,首次 miss 后 5 分钟内命中
    system_blocks = [
        {
            "type": "text",
            "text": system_prompt,
            "cache_control": {"type": "ephemeral"},
        }
    ]

    user_text = (
        f"群名: {group_label}\n\n"
        f"--- 消息记录 ---\n{messages_block}"
    )

    last_err: Exception | None = None
    for attempt in range(len(RETRY_DELAYS_S) + 1):  # 1 次 + 2 次重试
        try:
            client = _get_client()
            resp = client.messages.create(
                model=model,
                max_tokens=MAX_OUTPUT_TOKENS,
                system=system_blocks,
                messages=[{"role": "user", "content": user_text}],
            )
            text_parts = [b.text for b in resp.content if b.type == "text"]
            md = "".join(text_parts).strip()
            usage = {
                "input_tokens": resp.usage.input_tokens,
                "output_tokens": resp.usage.output_tokens,
                "cache_creation_input_tokens": getattr(resp.usage, "cache_creation_input_tokens", 0),
                "cache_read_input_tokens": getattr(resp.usage, "cache_read_input_tokens", 0),
                "model": resp.model,
            }
            return md, usage
        except (
            anthropic.APIConnectionError,
            anthropic.RateLimitError,
            anthropic.APITimeoutError,
            anthropic.InternalServerError,
        ) as e:
            last_err = e
            if attempt < len(RETRY_DELAYS_S):
                time.sleep(RETRY_DELAYS_S[attempt])
            else:
                raise LLMError(f"Claude API 调用失败,重试用尽: {e}") from e
        except anthropic.APIError as e:
            # 非 transient (如 401, 400) 直接抛
            raise LLMError(f"Claude API 永久错误: {e}") from e

    # 不可达
    raise LLMError(f"Claude API 调用失败: {last_err}")
```

- [ ] **Step 4: 跑测试**

```bash
.venv/bin/pytest tests/test_llm.py -v
```

预期:4 passed。

- [ ] **Step 5: 提交**

```bash
git add summary/llm.py tests/test_llm.py
git commit -m "feat(llm): claude api wrapper with prompt caching and retry"
```

---

## Task 10: tg.py — Telegram 推送

**Files:**
- Create: `summary/tg.py`
- Create: `tests/test_tg.py`

- [ ] **Step 1: 写测试 `tests/test_tg.py`**

```python
from __future__ import annotations

from unittest.mock import patch, MagicMock


def test_escape_md_v2_basic():
    from summary.tg import escape_md_v2
    assert escape_md_v2("hello.world") == "hello\\.world"
    assert escape_md_v2("a*b_c") == "a\\*b\\_c"
    assert escape_md_v2("(parens)") == "\\(parens\\)"


def test_escape_md_v2_preserves_chinese():
    from summary.tg import escape_md_v2
    assert escape_md_v2("中文测试.句号!") == "中文测试\\.句号\\!"


def test_split_long_message_under_limit_returns_one_chunk():
    from summary.tg import split_for_tg
    chunks = split_for_tg("short text", max_len=4096)
    assert chunks == ["short text"]


def test_split_long_message_splits_on_h2_headings():
    from summary.tg import split_for_tg
    text = "## A\n" + "x" * 1500 + "\n## B\n" + "y" * 1500 + "\n## C\n" + "z" * 1500
    chunks = split_for_tg(text, max_len=2000)
    assert len(chunks) == 3
    assert chunks[0].startswith("## A")
    assert chunks[1].startswith("## B")
    assert chunks[2].startswith("## C")


def test_split_falls_back_to_hard_chunks_when_no_h2():
    """没有 ## 标题且超长时,按字符硬切"""
    from summary.tg import split_for_tg
    text = "x" * 6000
    chunks = split_for_tg(text, max_len=2000)
    assert len(chunks) == 3
    assert all(len(c) <= 2000 for c in chunks)


@patch("summary.tg.requests.post")
def test_send_message_posts_to_tg(mock_post):
    mock_post.return_value = MagicMock(status_code=200, json=lambda: {"ok": True})
    from summary.tg import send_message
    send_message(token="t", chat_id="123", text="hi")
    args, kwargs = mock_post.call_args
    assert "api.telegram.org/bott/sendMessage" in args[0]
    assert kwargs["json"]["chat_id"] == "123"
    assert kwargs["json"]["text"] == "hi"
    assert kwargs["json"]["parse_mode"] == "MarkdownV2"


@patch("summary.tg.time.sleep", return_value=None)
@patch("summary.tg.requests.post")
def test_send_message_retries_on_5xx(mock_post, mock_sleep):
    mock_post.side_effect = [
        MagicMock(status_code=500, text="oops"),
        MagicMock(status_code=502, text="oops"),
        MagicMock(status_code=200, json=lambda: {"ok": True}),
    ]
    from summary.tg import send_message
    send_message(token="t", chat_id="123", text="hi")
    assert mock_post.call_count == 3


@patch("summary.tg.time.sleep", return_value=None)
@patch("summary.tg.requests.post")
def test_send_message_raises_after_max_retries(mock_post, mock_sleep):
    mock_post.return_value = MagicMock(status_code=500, text="oops")
    from summary.tg import send_message, TGError
    import pytest
    with pytest.raises(TGError):
        send_message(token="t", chat_id="123", text="hi")
    assert mock_post.call_count == 3
```

- [ ] **Step 2: 跑失败测试**

```bash
.venv/bin/pytest tests/test_tg.py -v
```

- [ ] **Step 3: 实现 `summary/tg.py`**

```python
"""Telegram Bot 推送层。"""
from __future__ import annotations

import re
import time

import requests

_MD_V2_SPECIAL = r"_*[]()~`>#+-=|{}.!\\"
_MD_V2_PATTERN = re.compile(r"([" + re.escape(_MD_V2_SPECIAL) + r"])")

RETRY_DELAYS_S = (1, 2)  # 1 次 + 2 次重试 = 共 3 次


class TGError(Exception):
    pass


def escape_md_v2(text: str) -> str:
    """Telegram MarkdownV2 转义:_ * [ ] ( ) ~ ` > # + - = | { } . ! \\"""
    return _MD_V2_PATTERN.sub(r"\\\1", text)


def split_for_tg(text: str, max_len: int = 4000) -> list[str]:
    """超过 max_len 按 ## 标题切;无标题硬切。"""
    if len(text) <= max_len:
        return [text]
    # 优先按 H2 切
    parts = re.split(r"(?=^## )", text, flags=re.MULTILINE)
    parts = [p for p in parts if p.strip()]
    chunks: list[str] = []
    for p in parts:
        if len(p) <= max_len:
            chunks.append(p.rstrip())
        else:
            # 单段还是超长 → 硬切
            for i in range(0, len(p), max_len):
                chunks.append(p[i : i + max_len])
    if len(chunks) == 1 and len(chunks[0]) > max_len:
        # 没切动 → 整段硬切
        text2 = chunks[0]
        chunks = [text2[i : i + max_len] for i in range(0, len(text2), max_len)]
    return chunks


def send_message(token: str, chat_id: str, text: str) -> None:
    """单次 sendMessage,带 5xx/网络错误重试 (max 3 次)。"""
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": str(chat_id),
        "text": text,
        "parse_mode": "MarkdownV2",
        "disable_web_page_preview": True,
    }

    last_err: str = ""
    for attempt in range(len(RETRY_DELAYS_S) + 1):
        try:
            resp = requests.post(url, json=payload, timeout=15)
            if 200 <= resp.status_code < 300:
                data = resp.json()
                if data.get("ok"):
                    return
                last_err = f"TG ok=false: {data}"
            elif 500 <= resp.status_code < 600:
                last_err = f"TG {resp.status_code}: {resp.text[:200]}"
            else:
                # 4xx 直接抛 (如 token 错 / chat_id 错)
                raise TGError(f"TG {resp.status_code}: {resp.text[:200]}")
        except requests.RequestException as e:
            last_err = f"TG network error: {e}"

        if attempt < len(RETRY_DELAYS_S):
            time.sleep(RETRY_DELAYS_S[attempt])

    raise TGError(f"TG 推送失败,重试用尽: {last_err}")


def send_long_message(token: str, chat_id: str, text: str, max_len: int = 4000) -> int:
    """长消息自动按 H2 切段发送, 在分段前面加 "[i/N] " 前缀。返回发送段数。"""
    chunks = split_for_tg(text, max_len=max_len)
    n = len(chunks)
    for i, chunk in enumerate(chunks, 1):
        prefix = f"\\[{i}/{n}\\]\n" if n > 1 else ""
        send_message(token, chat_id, prefix + chunk)
    return n
```

- [ ] **Step 4: 跑测试**

```bash
.venv/bin/pytest tests/test_tg.py -v
```

预期:7 passed。

- [ ] **Step 5: 提交**

```bash
git add summary/tg.py tests/test_tg.py
git commit -m "feat(tg): markdown v2 escape, long message splitting, send with retry"
```

---

## Task 11: daily_summary.py — 主入口 + CLI + state 记录

**Files:**
- Create: `summary/daily_summary.py`
- Create: `summary/groups.json`(模板)

本任务整合所有部件,且涉及外部进程调用(`upstream/decrypt_db.py`)和文件系统副作用,主要靠手工 dry-run 验证 + 一些粒度较粗的端到端测试。

- [ ] **Step 1: 写 `summary/groups.json`(可被覆盖的模板)**

```json
[
  {"wxid": "FILL_ME_AFTER_PRINT_GROUPS@chatroom", "label": "美股群", "flavor": "stocks"},
  {"wxid": "FILL_ME_AFTER_PRINT_GROUPS@chatroom", "label": "AI 群",  "flavor": "ai"}
]
```

- [ ] **Step 2: 写 `summary/daily_summary.py`**

```python
"""WeChat 群每日 / 每周总结主入口。

CLI:
    python summary/daily_summary.py [--mode daily|weekly] [--once] [--dry-run]
                                    [--date YYYY-MM-DD] [--group LABEL]
                                    [--skip-decrypt] [--print-groups]

env (.env):
    ANTHROPIC_API_KEY (必填)
    TG_BOT_TOKEN (必填,除 --dry-run)
    TG_CHAT_ID (必填,除 --dry-run)
    MY_WECHAT_NICK (必填,@ 检测用)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import traceback
from pathlib import Path

from dotenv import load_dotenv

from summary import extract, llm, tg

ROOT = Path(__file__).resolve().parent.parent
DECRYPTED = ROOT / "decrypted"
STATE_FILE = ROOT / "state" / "runs.jsonl"
GROUPS_JSON = ROOT / "summary" / "groups.json"
UPSTREAM_DECRYPT = ROOT / "upstream" / "decrypt_db.py"
CONTACT_DB = DECRYPTED / "contact.db"


def _today_window(now: dt.datetime) -> tuple[int, int]:
    """daily 模式: 今日 00:00 → now"""
    start = dt.datetime(now.year, now.month, now.day, 0, 0, 0, tzinfo=now.tzinfo)
    return int(start.timestamp()), int(now.timestamp())


def _this_week_window(now: dt.datetime) -> tuple[int, int]:
    """weekly 模式: 本周一 00:00 → now (周日触发,覆盖 6 天 22 小时)"""
    monday = now - dt.timedelta(days=now.weekday())
    start = dt.datetime(monday.year, monday.month, monday.day, 0, 0, 0, tzinfo=now.tzinfo)
    return int(start.timestamp()), int(now.timestamp())


def _date_window(date_str: str) -> tuple[int, int]:
    """--date YYYY-MM-DD: 指定日 00:00 → 22:00"""
    d = dt.datetime.strptime(date_str, "%Y-%m-%d")
    tz = dt.datetime.now().astimezone().tzinfo
    start = d.replace(hour=0, minute=0, second=0, tzinfo=tz)
    end = d.replace(hour=22, minute=0, second=0, tzinfo=tz)
    return int(start.timestamp()), int(end.timestamp())


def _decrypt_dbs() -> None:
    """调上游 decrypt_db.py 增量解密。"""
    if not UPSTREAM_DECRYPT.exists():
        raise FileNotFoundError(f"{UPSTREAM_DECRYPT} 不存在,先跑 ./scripts/setup.sh")
    res = subprocess.run(
        [sys.executable, str(UPSTREAM_DECRYPT)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if res.returncode != 0:
        raise RuntimeError(f"decrypt_db.py 失败 (rc={res.returncode}):\n{res.stderr}")


def _load_groups() -> list[dict]:
    if not GROUPS_JSON.exists():
        raise FileNotFoundError(f"{GROUPS_JSON} 不存在,请先 --print-groups 然后填入")
    return json.loads(GROUPS_JSON.read_text(encoding="utf-8"))


def _format_messages(msgs: list[dict]) -> str:
    """[HH:MM] 张三: 内容"""
    lines = []
    for m in msgs:
        t = dt.datetime.fromtimestamp(m["create_time"]).strftime("%H:%M")
        lines.append(f"[{t}] {m['sender']}: {m['text']}")
    return "\n".join(lines)


def _format_at_me_block(at_me: list[dict]) -> str:
    if not at_me:
        return ""
    lines = ["*🔔 @你的消息*"]
    for m in at_me:
        t = dt.datetime.fromtimestamp(m["create_time"]).strftime("%H:%M")
        # 引用块:每行前 >  ; 内容做 MD V2 escape
        line = tg.escape_md_v2(f"[{t}] {m['sender']}: {m['text']}")
        lines.append(f"> {line}")
    return "\n".join(lines)


def _build_tg_payload(group_label: str, mode: str, date_str: str, at_me: list[dict], summary_md: str) -> str:
    """组装 TG 推送的最终 markdown。

    顺序:🔔@你的消息 (如有) → 标题 → LLM 总结
    summary_md 已是 LLM 输出的 markdown,需对其 H2 / 文本做 MD V2 escape。
    """
    parts = []
    am = _format_at_me_block(at_me)
    if am:
        parts.append(am)
        parts.append("")  # 空行
    title = "📊 周报" if mode == "weekly" else "📊 日报"
    parts.append(f"*{tg.escape_md_v2(f'{title} · {group_label} · {date_str}')}*")
    parts.append("")
    parts.append(tg.escape_md_v2(summary_md))
    return "\n".join(parts)


def _record_run(payload: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with STATE_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")


def cmd_print_groups() -> int:
    """列出所有可用群,按活跃度排序。"""
    if not CONTACT_DB.exists():
        print(f"ERR: {CONTACT_DB} 不存在,先跑 setup + sudo find_all_keys_macos + decrypt_db.py", file=sys.stderr)
        return 2
    groups = extract.enumerate_groups(DECRYPTED, CONTACT_DB)
    if not groups:
        print("(没有群消息;可能解密未完成,或微信里没有群聊)")
        return 0
    print(f"{'最近活跃':<20} {'消息数':<8} {'wxid':<40} 标签")
    print("-" * 100)
    for g in groups:
        ts = dt.datetime.fromtimestamp(g["last_active"]).strftime("%Y-%m-%d %H:%M")
        print(f"{ts:<20} {g['msg_count']:<8} {g['wxid']:<40} {g['label']}")
    print()
    print("把要总结的群的 wxid 填到 summary/groups.json 里")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["daily", "weekly"], default="daily")
    parser.add_argument("--once", action="store_true", help="兼容标志(默认就是单次跑)")
    parser.add_argument("--dry-run", action="store_true", help="不发 TG, 只打印")
    parser.add_argument("--date", help="补跑指定日 YYYY-MM-DD (覆盖 --mode 时间窗)")
    parser.add_argument("--group", help="只跑指定 label 的群 (调试)")
    parser.add_argument("--skip-decrypt", action="store_true")
    parser.add_argument("--print-groups", action="store_true")
    args = parser.parse_args(argv)

    load_dotenv(ROOT / ".env")

    if args.print_groups:
        return cmd_print_groups()

    nick = os.environ.get("MY_WECHAT_NICK", "").strip()
    if not nick:
        print("ERR: .env 里 MY_WECHAT_NICK 未设置", file=sys.stderr)
        return 2

    tg_token = os.environ.get("TG_BOT_TOKEN", "")
    tg_chat = os.environ.get("TG_CHAT_ID", "")
    if not args.dry_run and (not tg_token or not tg_chat):
        print("ERR: TG_BOT_TOKEN / TG_CHAT_ID 未设置", file=sys.stderr)
        return 2

    # 时间窗
    now = dt.datetime.now().astimezone()
    if args.date:
        start_ts, end_ts = _date_window(args.date)
        date_label = args.date
    elif args.mode == "weekly":
        start_ts, end_ts = _this_week_window(now)
        date_label = f"{dt.datetime.fromtimestamp(start_ts).strftime('%Y-%m-%d')} → {now.strftime('%Y-%m-%d')}"
    else:
        start_ts, end_ts = _today_window(now)
        date_label = now.strftime("%Y-%m-%d")

    # 解密
    if not args.skip_decrypt:
        try:
            _decrypt_dbs()
        except Exception as e:
            err = f"⚠️ 今日总结失败:解密阶段出错 — {e}\n请运行 sudo upstream/find_all_keys_macos 重新提 key"
            print(err, file=sys.stderr)
            if not args.dry_run:
                try:
                    tg.send_message(tg_token, tg_chat, tg.escape_md_v2(err))
                except Exception:
                    traceback.print_exc()
            return 1

    if not CONTACT_DB.exists():
        print(f"ERR: {CONTACT_DB} 不存在", file=sys.stderr)
        return 2

    groups = _load_groups()
    if args.group:
        groups = [g for g in groups if g["label"] == args.group]

    run_log: dict = {
        "ts": now.isoformat(),
        "mode": args.mode if not args.date else "date_replay",
        "groups": [g["label"] for g in groups],
        "msg_counts": {},
        "at_me_counts": {},
        "tokens": {"in": 0, "out": 0, "cache_hit": 0},
        "duration_s": 0,
        "status": "ok",
    }
    t_start = dt.datetime.now()

    for g in groups:
        try:
            data = extract.fetch_group_messages(
                decrypted_dir=DECRYPTED,
                contact_db=CONTACT_DB,
                group_wxid=g["wxid"],
                start_ts=start_ts,
                end_ts=end_ts,
                my_nick=nick,
            )
        except Exception as e:
            print(f"[{g['label']}] 提取失败: {e}", file=sys.stderr)
            run_log["status"] = "partial_failure"
            continue

        run_log["msg_counts"][g["label"]] = data["total_count"]
        run_log["at_me_counts"][g["label"]] = len(data["at_me"])

        if data["total_count"] == 0:
            note = f"今日 {g['label']} 0 条消息(可能没人聊)"
            print(note)
            if not args.dry_run:
                tg.send_message(tg_token, tg_chat, tg.escape_md_v2(note))
            continue

        if data["normal"]:
            try:
                summary_md, usage = llm.summarize(
                    group_label=g["label"],
                    messages_block=_format_messages(data["normal"]),
                    mode=args.mode,
                    flavor=g.get("flavor", "generic"),
                )
                run_log["tokens"]["in"] += usage["input_tokens"]
                run_log["tokens"]["out"] += usage["output_tokens"]
                run_log["tokens"]["cache_hit"] += usage.get("cache_read_input_tokens", 0)
            except llm.LLMError as e:
                run_log["status"] = "partial_failure"
                summary_md = f"⚠️ LLM 调用失败: {e}\n\n以下为原始消息(截 1500 字):\n```\n{_format_messages(data['normal'])[:1500]}\n```"
        else:
            summary_md = "(普通消息为空,只有 @我 消息见上)"

        payload = _build_tg_payload(g["label"], args.mode, date_label, data["at_me"], summary_md)

        if args.dry_run:
            print("=" * 60)
            print(f"DRY-RUN 推送内容: {g['label']}")
            print("=" * 60)
            print(payload)
        else:
            try:
                tg.send_long_message(tg_token, tg_chat, payload)
            except tg.TGError as e:
                print(f"[{g['label']}] TG 推送失败: {e}", file=sys.stderr)
                run_log["status"] = "partial_failure"

    run_log["duration_s"] = round((dt.datetime.now() - t_start).total_seconds(), 2)
    _record_run(run_log)

    print(f"完成: {run_log}", file=sys.stderr)
    return 0 if run_log["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 3: 写一个端到端的烟雾测试 `tests/test_main_smoke.py`**

```python
"""粗粒度烟雾测试: 用 fixture db + mock 的 LLM/TG, 跑一次 daily_summary.main()。"""
from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch, MagicMock

from tests.conftest import FakeMessage


def test_main_dry_run_end_to_end(tmp_path, fake_message_db, fake_contact_db, monkeypatch, capsys):
    # 重定向项目根 (extract / daily_summary 都用 ROOT 常量,这里需要 monkeypatch)
    grp = "111@chatroom"
    msg_db = fake_message_db(grp, [
        FakeMessage(create_time=int(__import__("datetime").datetime.now().timestamp()) - 60,
                    local_type=1, real_sender_id=1, message_content="wxid_a:\nNVDA 看涨"),
    ])
    contact = fake_contact_db(
        name2id={1: "wxid_a"},
        contacts={grp: ("StockGroup", ""), "wxid_a": ("Alice", "")},
    )

    decrypted = tmp_path / "decrypted"
    decrypted.mkdir()
    (decrypted / "message_0.db").write_bytes(msg_db.read_bytes())
    (decrypted / "contact.db").write_bytes(contact.read_bytes())

    groups_json = tmp_path / "groups.json"
    groups_json.write_text(json.dumps([{"wxid": grp, "label": "StockGroup", "flavor": "stocks"}]))

    monkeypatch.setenv("MY_WECHAT_NICK", "小麦")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake")

    # patch 模块全局常量
    from summary import daily_summary as ds
    monkeypatch.setattr(ds, "DECRYPTED", decrypted)
    monkeypatch.setattr(ds, "STATE_FILE", tmp_path / "runs.jsonl")
    monkeypatch.setattr(ds, "GROUPS_JSON", groups_json)
    monkeypatch.setattr(ds, "CONTACT_DB", decrypted / "contact.db")
    monkeypatch.setattr(ds, "_decrypt_dbs", lambda: None)  # 跳过解密

    # patch LLM
    fake_resp = MagicMock()
    fake_resp.content = [MagicMock(text="## 📌 核心话题\n- NVDA 看涨", type="text")]
    fake_resp.usage = MagicMock(input_tokens=10, output_tokens=5,
                                 cache_creation_input_tokens=0, cache_read_input_tokens=0)
    fake_resp.model = "x"
    with patch("summary.llm._get_client") as mock_client:
        mock_client.return_value.messages.create.return_value = fake_resp
        rc = ds.main(["--once", "--dry-run", "--skip-decrypt"])

    assert rc == 0
    captured = capsys.readouterr()
    assert "DRY-RUN" in captured.out
    assert "StockGroup" in captured.out
    assert "NVDA 看涨" in captured.out
```

- [ ] **Step 4: 跑全部测试**

```bash
.venv/bin/pytest -v
```

预期:全部 passed (~40 测试)。

- [ ] **Step 5: 提交**

```bash
git add summary/daily_summary.py summary/groups.json tests/test_main_smoke.py
git commit -m "feat: daily_summary main entry with CLI flags and state logging"
```

---

## Task 12: launchd plists + 安装脚本

**Files:**
- Create: `launchd/com.example.wechat-summary.plist`
- Create: `launchd/com.example.wechat-summary-weekly.plist`
- Create: `scripts/install_launchd.sh`

注意 plist 里的路径包含中文字符,launchd 处理路径里的非 ASCII 没问题但要 UTF-8。

- [ ] **Step 1: 写 daily plist `launchd/com.example.wechat-summary.plist`**

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.example.wechat-summary</string>

    <key>ProgramArguments</key>
    <array>
        <string>__PROJECT_ROOT__/.venv/bin/python</string>
        <string>__PROJECT_ROOT__/summary/daily_summary.py</string>
        <string>--mode</string>
        <string>daily</string>
    </array>

    <key>WorkingDirectory</key>
    <string>__PROJECT_ROOT__</string>

    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key><integer>22</integer>
        <key>Minute</key><integer>0</integer>
    </dict>

    <key>RunAtLoad</key><false/>
    <key>KeepAlive</key><false/>

    <key>StandardOutPath</key>
    <string>__PROJECT_ROOT__/logs/wechat-summary-stdout.log</string>
    <key>StandardErrorPath</key>
    <string>__PROJECT_ROOT__/logs/wechat-summary-stderr.log</string>

    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin</string>
    </dict>
</dict>
</plist>
```

- [ ] **Step 2: 写 weekly plist `launchd/com.example.wechat-summary-weekly.plist`**

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.example.wechat-summary-weekly</string>

    <key>ProgramArguments</key>
    <array>
        <string>__PROJECT_ROOT__/.venv/bin/python</string>
        <string>__PROJECT_ROOT__/summary/daily_summary.py</string>
        <string>--mode</string>
        <string>weekly</string>
    </array>

    <key>WorkingDirectory</key>
    <string>__PROJECT_ROOT__</string>

    <key>StartCalendarInterval</key>
    <dict>
        <key>Weekday</key><integer>0</integer>
        <key>Hour</key><integer>22</integer>
        <key>Minute</key><integer>5</integer>
    </dict>

    <key>RunAtLoad</key><false/>
    <key>KeepAlive</key><false/>

    <key>StandardOutPath</key>
    <string>__PROJECT_ROOT__/logs/wechat-summary-weekly-stdout.log</string>
    <key>StandardErrorPath</key>
    <string>__PROJECT_ROOT__/logs/wechat-summary-weekly-stderr.log</string>

    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin</string>
    </dict>
</dict>
</plist>
```

注意:`__PROJECT_ROOT__` 是占位符,由 `install_launchd.sh` 在拷贝到 `~/Library/LaunchAgents/` 时替换为绝对路径。

- [ ] **Step 3: 写 `scripts/install_launchd.sh`**

```bash
#!/usr/bin/env bash
# 把 launchd plist 拷到 ~/Library/LaunchAgents/, 替换占位符, load
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LA="$HOME/Library/LaunchAgents"
mkdir -p "$LA"

for label in com.example.wechat-summary com.example.wechat-summary-weekly; do
    src="$ROOT/launchd/$label.plist"
    dst="$LA/$label.plist"

    if [ ! -f "$src" ]; then
        echo "ERR: $src 不存在"
        exit 1
    fi

    # 替换占位符 (用 | 作分隔符,避免 ROOT 路径含 / 出错)
    sed "s|__PROJECT_ROOT__|$ROOT|g" "$src" > "$dst"

    # unload 旧的 (如果 load 过)
    launchctl unload "$dst" 2>/dev/null || true
    launchctl load "$dst"
    echo "已挂载: $dst"
done

echo ""
echo "查看状态:"
echo "  launchctl list | grep wechat-summary"
echo ""
echo "立即触发一次 (验证):"
echo "  launchctl start com.example.wechat-summary"
echo ""
echo "查看日志:"
echo "  tail -f $ROOT/logs/wechat-summary-stdout.log"
echo "  tail -f $ROOT/logs/wechat-summary-stderr.log"
```

- [ ] **Step 4: 加可执行权限**

```bash
chmod +x scripts/install_launchd.sh
```

- [ ] **Step 5: 提交**

```bash
git add launchd/ scripts/install_launchd.sh
git commit -m "feat: launchd plists for daily and weekly summaries"
```

---

## Task 13: README + 端到端验证

**Files:**
- Create: `README.md`

- [ ] **Step 1: 写 `README.md`**

```markdown
# WeChat 群每日总结 → Telegram

本地 macOS 上每天 22:00 自动总结 2-3 个微信大群的当日消息(@我消息原文 + LLM 结构化总结)推送到 Telegram bot;周日额外推送本周周报。

## 设计原则

- **零实时轮询**:不监听新消息流,每天定时跑一次。LLM 调用次数 = 群数 × 1/天(对比 eaziym `bridge_server.py` 那种每条消息触发 LLM 的反模式)
- **直接复用上游**:`upstream/` 拷贝自 [ylytdeng/wechat-decrypt](https://github.com/ylytdeng/wechat-decrypt) 主线
- **TDD**:核心解析逻辑全部单测覆盖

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

6. 列出群,挑出要总结的:
   ```bash
   .venv/bin/python summary/daily_summary.py --print-groups
   ```
   把对应 wxid 写入 `summary/groups.json`(把 flavor 设成 `stocks` / `ai` / `generic`)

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
  jq -s 'map(.tokens.in) | add * 3 / 1000000' state/runs.jsonl  # input USD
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
| `summary/daily_summary.py` | 主入口 |
| `summary/extract.py` | SQL 提取 + 类型规范化 + @ 检测 |
| `summary/llm.py` | Claude API + prompt caching + 重试 |
| `summary/tg.py` | Telegram MarkdownV2 推送 |
| `summary/prompts.py` | 6 份 system prompt (daily/weekly × stocks/ai/generic) |
| `summary/groups.json` | 要总结的群配置 |
| `upstream/` | ylytdeng/wechat-decrypt 主线代码 (基准 commit 见 `UPSTREAM_VERSION`) |

## 上游同步

想吸收上游新功能时:
```bash
git clone --depth 1 https://github.com/ylytdeng/wechat-decrypt.git /tmp/u
diff -ru upstream/ /tmp/u/ | less   # 看变化
# 手动选择性合并
```

## License

仅供学习研究和总结**自己的**微信数据。请遵守相关法律法规。
```

- [ ] **Step 2: 跑完整测试套件最后确认**

```bash
.venv/bin/pytest -v
```

预期:全部 passed。

- [ ] **Step 3: 提交**

```bash
git add README.md
git commit -m "docs: README with setup steps and operational guide"
```

- [ ] **Step 4: 最后一次手动验证(在用户机器上,需要他实际有微信)**

```bash
# 必须先做的人工步骤(用户)
sudo codesign --force --deep --sign - /Applications/WeChat.app
sudo ./upstream/find_all_keys_macos
.venv/bin/python upstream/decrypt_db.py

# 列群并挑选
.venv/bin/python summary/daily_summary.py --print-groups
# 编辑 summary/groups.json 填入 2-3 个 wxid

# dry-run
.venv/bin/python summary/daily_summary.py --once --dry-run

# 期望看到:
# - 各群的 [HH:MM] 张三: 内容 文本块
# - LLM 输出的 4 个 section
# - @我 消息单独高亮

# 真推一次
.venv/bin/python summary/daily_summary.py --once

# 期望看到:
# - TG 收到对应群的总结消息
# - state/runs.jsonl 有一行
```

如果 dry-run 看到的格式或内容有问题(比如 sender 都显示 wxid 而非备注),重点检查:
- `decrypted/contact.db` 里 `contact` 表的 `nick_name` / `remark` 是否非空
- `Name2Id` 表是否正确填充

- [ ] **Step 5: 挂调度**

```bash
./scripts/install_launchd.sh
launchctl list | grep wechat-summary  # 验证已挂载
```

---

## Self-Review

**1. Spec 覆盖:**

- 第 4 节 目录布局 → Task 1, 2, 12 ✓
- 第 5 节 数据流 → Task 11 主入口 ✓
- 第 6.1 时间窗 → Task 11 `_today_window` / `_this_week_window` / `_date_window` ✓
- 第 6.2 消息提取 + @ 检测 → Tasks 4-7 ✓
- 第 6.3 LLM + prompt caching → Tasks 8, 9 ✓
- 第 6.4 TG 推送 → Task 10 ✓
- 第 6.5 调度 → Task 12 ✓
- 第 6.6 错误处理 → Task 11 main() 中 try/except + TG 警告分支 ✓
- 第 6.7 state/runs.jsonl → Task 11 `_record_run` ✓
- 第 6.8 调试 CLI → Task 11 argparse ✓
- 第 7 配置文件 → Task 1 (.env.example), Task 11 (groups.json) ✓
- 第 9 用户首次设置 → Task 13 README ✓
- 第 10 与 eaziym 对比 → 在 README 设计原则段强调 ✓

**2. Placeholder 扫描:**

- 没有 TBD / TODO
- 所有 Step 包含完整代码
- groups.json 模板里有 `FILL_ME_AFTER_PRINT_GROUPS` 但这是用户配置,**不是**代码占位

**3. 类型一致性:**

- `extract.fetch_group_messages` 返回 `{"at_me": [...], "normal": [...], "total_count": int}` — Task 7 定义,Task 11 调用一致 ✓
- `llm.summarize` 返回 `(str, dict)` — Task 9 定义,Task 11 调用一致 ✓
- `tg.send_message(token, chat_id, text)` / `tg.send_long_message(token, chat_id, text, max_len)` — Task 10 定义,Task 11 调用一致 ✓
- `tg.escape_md_v2(text)` — Task 10 定义,Task 11 多处调用一致 ✓

**4. Ambiguity:**

- 群消息 sender 解析有两路:`real_sender_id` 反查 `Name2Id` 优先,fallback 到 `parse_group_content` 解出的 wxid → resolver 中明确处理 ✓
- 时间窗的时区:`datetime.now().astimezone()` 使用本机时区 → 各窗口函数明确传 `tzinfo=now.tzinfo` ✓
