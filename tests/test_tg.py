from __future__ import annotations

from unittest.mock import patch, MagicMock


def test_md_to_html_heading():
    from summary.tg import md_to_tg_html
    out = md_to_tg_html("## 今日要闻")
    assert "<b>今日要闻</b>" in out


def test_md_to_html_bold_inline():
    from summary.tg import md_to_tg_html
    out = md_to_tg_html("讨论 **NVDA** 看涨")
    assert "<b>NVDA</b>" in out


def test_md_to_html_bullet():
    from summary.tg import md_to_tg_html
    out = md_to_tg_html("- 第一条\n- 第二条")
    assert "• 第一条" in out
    assert "• 第二条" in out


def test_md_to_html_blockquote_groups_consecutive():
    from summary.tg import md_to_tg_html
    md = "> [10:00] @张三: 第一句\n> [10:01] @李四: 第二句\n\n后续段落"
    out = md_to_tg_html(md)
    assert out.count("<blockquote>") == 1
    assert out.count("</blockquote>") == 1
    assert "@张三" in out
    assert "@李四" in out
    assert "后续段落" in out


def test_md_to_html_html_escape_special_chars():
    from summary.tg import md_to_tg_html
    out = md_to_tg_html("a < b 且 a > 0")
    assert "&lt;" in out
    assert "&gt;" in out


def test_split_long_message_under_limit_returns_one_chunk():
    from summary.tg import split_for_tg
    chunks = split_for_tg("short text", max_len=4096)
    assert chunks == ["short text"]


def test_split_long_message_splits_on_paragraph():
    from summary.tg import split_for_tg
    text = "para1\n\n" + "x" * 1500 + "\n\n" + "para2\n\n" + "y" * 1500
    chunks = split_for_tg(text, max_len=2000)
    assert len(chunks) >= 2
    assert all(len(c) <= 2000 for c in chunks)


@patch("summary.tg.requests.post")
def test_send_message_uses_html_parse_mode(mock_post):
    mock_post.return_value = MagicMock(status_code=200, json=lambda: {"ok": True})
    from summary.tg import send_message
    send_message(token="t", chat_id="123", text="<b>hi</b>")
    args, kwargs = mock_post.call_args
    assert "api.telegram.org/bott/sendMessage" in args[0]
    assert kwargs["json"]["chat_id"] == "123"
    assert kwargs["json"]["text"] == "<b>hi</b>"
    assert kwargs["json"]["parse_mode"] == "HTML"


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
