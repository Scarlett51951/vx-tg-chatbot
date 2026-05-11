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
    real_sender_id: int
    message_content: str
    wcdb_ct: int = 0


@pytest.fixture
def fake_message_db(tmp_path: Path):
    """工厂 fixture:创建一个 message db,含 Msg_<hash> 表 + Name2Id 表。

    每次调用生成独立的文件名 (避免多次调用合并到同一 db 文件)。
    可选 name2id 入参:dict[rowid] = wxid,用于该 message db 的本地 id → wxid 映射。
    """
    counter = {"n": 0}

    def _make(
        group_username: str,
        messages: list[FakeMessage],
        name2id: dict[int, str] | None = None,
    ) -> Path:
        counter["n"] += 1
        db_path = tmp_path / f"_msg_fixture_{counter['n']}.db"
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
            # 真实 message db schema 含 Name2Id 表
            conn.execute("CREATE TABLE Name2Id (user_name TEXT PRIMARY KEY, is_session INTEGER)")
            if name2id:
                for rowid, wxid in sorted(name2id.items()):
                    conn.execute("INSERT INTO Name2Id (rowid, user_name, is_session) VALUES (?, ?, 0)", (rowid, wxid))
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
    """工厂 fixture:创建一个含 Name2Id + contact 的 db。"""
    def _make(name2id: dict[int, str], contacts: dict[str, tuple[str, str]]) -> Path:
        db_path = tmp_path / "contact.db"
        conn = sqlite3.connect(db_path)
        try:
            # contact.db 也有自己的 name2id (但我们的代码不再使用它做 id→wxid 反查;
            # 仍创建是为了对齐真实 schema,以防未来引用)
            conn.execute("""
                CREATE TABLE name2id (
                    username TEXT PRIMARY KEY
                )
            """)
            for rowid, username in sorted(name2id.items()):
                conn.execute("INSERT INTO name2id (rowid, username) VALUES (?, ?)", (rowid, username))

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
