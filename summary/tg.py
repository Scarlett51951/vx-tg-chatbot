"""Telegram Bot 推送层。使用 HTML parse_mode (TG 原生支持 <b>/<blockquote>/<code>)。

LLM 输出受限 markdown,我们转成 TG HTML:
  ##/###  → <b>...</b> (TG HTML 没有 heading 标签,用粗体顶替)
  **bold** → <b>bold</b>
  连续多行 `> ` → 单个 <blockquote>...</blockquote>
  - bullet  → • bullet (用 unicode 圆点,TG HTML 无 list 标签)
"""
from __future__ import annotations

import re
import time
from html import escape as html_escape

import requests

RETRY_DELAYS_S = (1, 2)
TG_HARD_LIMIT = 4096  # Telegram sendMessage 单条上限


class TGError(Exception):
    pass


def md_to_tg_html(md: str) -> str:
    """把 LLM 输出的受限 Markdown 转成 Telegram HTML。

    支持:
    - `## title` / `### title` / `# title`     → <b>title</b>
    - `**bold**`                              → <b>bold</b>
    - 连续行 `> text`                          → 单个 <blockquote>...</blockquote>
    - `- item` 或 `* item`                    → `• item`(纯字符)
    """
    lines = md.split("\n")
    out: list[str] = []
    quote_buf: list[str] = []

    def flush_quote():
        if quote_buf:
            content = "\n".join(quote_buf)
            out.append(f"<blockquote>{content}</blockquote>")
            quote_buf.clear()

    for raw in lines:
        line = raw.rstrip()
        # 引用行
        m_q = re.match(r"^>\s?(.*)$", line)
        if m_q:
            quote_buf.append(html_escape(m_q.group(1)))
            continue
        # 非引用 → flush 之前累积的引用
        flush_quote()

        if not line.strip():
            out.append("")
            continue

        # heading
        m_h = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m_h:
            text = html_escape(m_h.group(2))
            text = _inline_format(text)
            out.append(f"<b>{text}</b>")
            continue

        # bullet (- 或 *)
        m_b = re.match(r"^(\s*)[-*]\s+(.*)$", line)
        if m_b:
            indent = m_b.group(1)
            text = html_escape(m_b.group(2))
            text = _inline_format(text)
            out.append(f"{indent}• {text}")
            continue

        # 普通段落
        out.append(_inline_format(html_escape(line)))

    flush_quote()
    return "\n".join(out)


def _inline_format(escaped_text: str) -> str:
    """对**已经 html-escape 过的**文本做 inline markdown:**bold** → <b>bold</b>。"""
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped_text)


def split_for_tg(text: str, max_len: int = TG_HARD_LIMIT) -> list[str]:
    """超过 max_len 按段落切;无段落硬切。优先保持 <blockquote> 块完整。"""
    if len(text) <= max_len:
        return [text]
    # 优先按双换行切段
    blocks = re.split(r"\n\n+", text)
    chunks: list[str] = []
    cur = ""
    for b in blocks:
        nxt = (cur + "\n\n" + b) if cur else b
        if len(nxt) <= max_len:
            cur = nxt
        else:
            if cur:
                chunks.append(cur)
            if len(b) <= max_len:
                cur = b
            else:
                # 单段还是超长 → 硬切
                for i in range(0, len(b), max_len):
                    chunks.append(b[i : i + max_len])
                cur = ""
    if cur:
        chunks.append(cur)
    return chunks


def send_message(token: str, chat_id: str, text: str) -> None:
    """单次 sendMessage,带 5xx/网络错误重试 (max 3 次)。"""
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": str(chat_id),
        "text": text,
        "parse_mode": "HTML",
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
                raise TGError(f"TG {resp.status_code}: {resp.text[:200]}")
        except requests.RequestException as e:
            last_err = f"TG network error: {e}"

        if attempt < len(RETRY_DELAYS_S):
            time.sleep(RETRY_DELAYS_S[attempt])

    raise TGError(f"TG 推送失败,重试用尽: {last_err}")


def send_long_message(token: str, chat_id: str, html_text: str, max_len: int = TG_HARD_LIMIT) -> int:
    """长消息自动按段落切段发送, 在分段前面加 [i/N] 前缀。返回发送段数。"""
    chunks = split_for_tg(html_text, max_len=max_len)
    n = len(chunks)
    for i, chunk in enumerate(chunks, 1):
        prefix = f"<i>[{i}/{n}]</i>\n" if n > 1 else ""
        send_message(token, chat_id, prefix + chunk)
    return n
