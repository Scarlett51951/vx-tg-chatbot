from __future__ import annotations

from unittest.mock import MagicMock, patch


def _fake_response(text: str = "## fake summary"):
    """构造 openai.chat.completions.create 返回的伪对象"""
    resp = MagicMock()
    resp.choices = [MagicMock(message=MagicMock(content=text))]
    resp.usage = MagicMock(
        prompt_tokens=100,
        completion_tokens=50,
        prompt_tokens_details=MagicMock(cached_tokens=80),
    )
    resp.model = "gpt-4o-mini"
    return resp


@patch("summary.llm._get_client")
def test_summarize_returns_text_and_usage(mock_get_client):
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _fake_response()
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
    assert usage["cache_read_input_tokens"] == 80


@patch("summary.llm._get_client")
def test_summarize_passes_system_then_user(mock_get_client):
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = _fake_response()
    mock_get_client.return_value = mock_client

    from summary.llm import summarize
    summarize("AI 群", "[09:00] Bob: 看 GPT-5", mode="daily", flavor="ai")

    call_kwargs = mock_client.chat.completions.create.call_args.kwargs
    msgs = call_kwargs["messages"]
    assert msgs[0]["role"] == "system"
    assert "微信群" in msgs[0]["content"]  # prompt mentions WeChat groups
    assert msgs[1]["role"] == "user"
    assert "AI 群" in msgs[1]["content"]
    assert "[09:00] Bob: 看 GPT-5" in msgs[1]["content"]


@patch("summary.llm.time.sleep", return_value=None)
@patch("summary.llm._get_client")
def test_summarize_retries_on_transient_error(mock_get_client, mock_sleep):
    """临时错误重试 2 次,第 3 次成功"""
    import openai
    mock_client = MagicMock()
    err = openai.APIConnectionError(request=MagicMock())
    mock_client.chat.completions.create.side_effect = [err, err, _fake_response("ok")]
    mock_get_client.return_value = mock_client

    from summary.llm import summarize
    md, _ = summarize("g", "x", mode="daily", flavor="generic")
    assert md == "ok"
    assert mock_client.chat.completions.create.call_count == 3


@patch("summary.llm.time.sleep", return_value=None)
@patch("summary.llm._get_client")
def test_summarize_gives_up_after_retries(mock_get_client, mock_sleep):
    import openai
    mock_client = MagicMock()
    err = openai.APIConnectionError(request=MagicMock())
    mock_client.chat.completions.create.side_effect = [err, err, err]
    mock_get_client.return_value = mock_client

    from summary.llm import summarize, LLMError
    import pytest
    with pytest.raises(LLMError):
        summarize("g", "x", mode="daily", flavor="generic")
