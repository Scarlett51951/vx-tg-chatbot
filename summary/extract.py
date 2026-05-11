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
import re
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable, Optional


def list_message_dbs(decrypted_dir: Path) -> list[Path]:
    """返回所有 message_*.db 文件。

    支持两种 layout:
    - 扁平: decrypted/message_0.db (老版本 / 测试 fixture)
    - 嵌套: decrypted/message/message_0.db (实际 macOS 解密产物)
    """
    paths = list(decrypted_dir.glob("message_*.db"))
    paths += list(decrypted_dir.glob("message/message_*.db"))
    return sorted(set(paths))


def _msg_table_name(group_username: str) -> str:
    return f"Msg_{hashlib.md5(group_username.encode()).hexdigest()}"


def enumerate_groups(decrypted_dir: Path, contact_db: Path) -> list[dict]:
    """扫所有 message db, 列出含有消息的群对话 + 显示名 + 最近活跃 + 总消息数。

    Returns: list of {"wxid": str, "label": str, "msg_count": int, "last_active": int}
    """
    name_map: dict[str, tuple[str, str]] = {}
    with sqlite3.connect(f"file:{contact_db}?mode=ro", uri=True) as cc:
        for username, nick, remark in cc.execute(
            "SELECT username, nick_name, remark FROM contact"
        ).fetchall():
            name_map[username] = (nick or "", remark or "")

    # 预计算 md5 → wxid 反查 (只针对群,O(N))
    table_to_wxid: dict[str, str] = {}
    for username in name_map:
        if "@chatroom" in username:
            table_to_wxid[_msg_table_name(username)] = username

    groups: list[dict] = []
    for db_path in list_message_dbs(decrypted_dir):
        with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'Msg_%'"
            ).fetchall()
            for (table,) in tables:
                username = table_to_wxid.get(table)
                if not username:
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
    groups.sort(key=lambda g: g["last_active"], reverse=True)
    return groups


def parse_group_content(content, is_group: bool) -> tuple[str, str]:
    """从 message_content 拆出 (sender_wxid, text)。

    群消息格式: '<wxid>:\\n<text>' (常见) 或 '<wxid>:<xml...>' (无换行)
    私聊或无 sender 前缀: ('', original_content)

    SQLite 在 row 含非 UTF-8 字节时会返回 bytes,先 decode。

    Adapted from upstream/mcp_server.py:_parse_message_content
    """
    if isinstance(content, (bytes, bytearray)):
        try:
            content = content.decode("utf-8")
        except UnicodeDecodeError:
            content = content.decode("utf-8", errors="replace")
    if not is_group or not content:
        return "", content or ""
    if ":\n" in content:
        sender, text = content.split(":\n", 1)
        if len(sender) <= 64 and "\n" not in sender:
            return sender, text
        return "", content
    m = re.match(r"^(wxid_[A-Za-z0-9_\-]{4,40}|[A-Za-z0-9_\-]{4,40}):", content)
    if m:
        sender = m.group(1)
        return sender, content[len(sender) + 1:]
    return "", content


def build_sender_resolver(contact_db: Path) -> Callable[[str, str], str]:
    """读 contact.db,返回一个 (wxid, sender_from_content) → display 的解析器。

    优先级: 备注 > 昵称 > wxid

    注意:这里**只**做 wxid → 显示名 映射。从 real_sender_id 到 wxid 的映射
    必须用各 message db 自己的 Name2Id 表,**不能**用 contact.db 的(它们是
    两个独立的索引表,rowid 含义不同)。
    """
    name_map: dict[str, tuple[str, str]] = {}

    with sqlite3.connect(f"file:{contact_db}?mode=ro", uri=True) as cc:
        for username, nick, remark in cc.execute(
            "SELECT username, nick_name, remark FROM contact"
        ).fetchall():
            name_map[username] = (nick or "", remark or "")

    def _display_for(username: str) -> str:
        if not username:
            return ""
        nick, remark = name_map.get(username, ("", ""))
        return remark or nick or username

    def resolve(wxid: str, sender_from_content: str) -> str:
        if not wxid:
            wxid = sender_from_content
        return _display_for(wxid) or sender_from_content or "(未知发言人)"

    return resolve


def _is_meaningful_text(text: str) -> bool:
    """判断一条规范化文本是否值得高亮(用于 VIP 块过滤)。

    跳过:
    - 占位符 `[图片]` / `[语音]` / `[消息类型 X]` 等
    - WCDB 压缩 / 加密残留的乱码 (替换符 \\ufffd 比例高)
    - 太短的内容 (< 2 字符)
    """
    if not text:
        return False
    if text.startswith("[") and text.endswith("]"):
        return False
    if len(text.strip()) < 2:
        return False
    # UTF-8 解码失败的替换字符 � 比例 > 5% 视为乱码
    replacement_ratio = text.count("�") / max(len(text), 1)
    if replacement_ratio > 0.05:
        return False
    return True


def detect_at_me(text: str, my_nick: str) -> bool:
    """正则检测一条消息是否 @了我。

    微信 @ 后会插入 U+2005 (four-per-em space);也兜底匹配普通空格 / 换行。
    必须有结尾分隔符,避免 '@小麦' 命中 '@小麦子'。
    """
    if not my_nick or not text:
        return False
    pattern = r"@" + re.escape(my_nick) + r"[\s ]"
    return re.search(pattern, text) is not None


def normalize_message_text(local_type: int, text: str) -> Optional[str]:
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
        refer = appmsg.find("refermsg")
        quoted = (refer.findtext("content") or "")[:50] if refer is not None else ""
        return f"回复『{quoted}』: {title}"
    return f"[appmsg type={appmsg_type}]"


def fetch_group_messages(
    decrypted_dir: Path,
    contact_db: Path,
    group_wxid: str,
    start_ts: int,
    end_ts: int,
    my_nick: str,
    vip_nicks: list[str] | None = None,
) -> dict:
    """从 message_*.db 拉指定群在 [start_ts, end_ts] 内的消息,分类归一化。

    Args:
        vip_nicks: 大佬名单 (大小写不敏感子串匹配 resolved sender label);
            匹配中的消息原文保留到 vip_msgs,**同时**也保留在 normal 里(让
            LLM 看到上下文,但 TG 输出会单独高亮一段不送 LLM 改写)。

    Returns:
        {
            "at_me":  [...],  # @我 消息原文 (不送 LLM)
            "vip":    [...],  # VIP 大佬消息原文 (不送 LLM, 单独高亮)
            "normal": [...],  # 送 LLM 的消息 (含 vip 上下文 + 普通消息)
            "total_count": int,
        }
    """
    vip_lcs = [n.lower() for n in (vip_nicks or []) if n.strip()]

    table = _msg_table_name(group_wxid)
    resolver = build_sender_resolver(contact_db)

    at_me: list[dict] = []
    vip: list[dict] = []
    normal: list[dict] = []

    for db_path in list_message_dbs(decrypted_dir):
        with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
            row = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (table,),
            ).fetchone()
            if not row:
                continue

            # 这个 message db 自己的 Name2Id 表:rowid → wxid (本 db 局部映射)
            id_to_wxid: dict[int, str] = {}
            try:
                for rid, wxid in conn.execute("SELECT rowid, user_name FROM Name2Id"):
                    if wxid:
                        id_to_wxid[rid] = wxid
            except sqlite3.OperationalError:
                pass  # 极少数老格式可能没此表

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
                    continue
                wxid = id_to_wxid.get(real_sender_id or 0, "")
                sender_label = resolver(wxid, sender_wxid_in_content)
                msg = {
                    "create_time": create_time,
                    "sender": sender_label,
                    "text": normalized,
                }
                if local_type == 1 and detect_at_me(payload, my_nick):
                    at_me.append(msg)
                else:
                    normal.append(msg)
                # 大佬:发言原文高亮,但只挑可读文本 (跳过占位符、图片、乱码)
                if vip_lcs and any(v in sender_label.lower() or v in (wxid or "").lower() for v in vip_lcs):
                    if _is_meaningful_text(normalized):
                        vip.append(msg)
    return {
        "at_me": at_me,
        "vip": vip,
        "normal": normal,
        "total_count": len(at_me) + len(normal),
    }
