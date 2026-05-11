"""LLM 调用层 (OpenAI)。

OpenAI 自动 prompt caching:同一前缀超过 1024 tokens 时自动缓存,5-10 分钟 TTL,
缓存命中部分输入打 5 折,无需在代码里显式标记 cache_control。
"""
from __future__ import annotations

import os
import time
from typing import Optional

import openai
from openai import OpenAI

from summary.prompts import get_prompt

DEFAULT_MODEL = "gpt-4o"
MAX_OUTPUT_TOKENS = 4096
RETRY_DELAYS_S = (4, 16)


class LLMError(Exception):
    """LLM 调用最终失败"""


_client_cache: Optional[OpenAI] = None


def _get_client() -> OpenAI:
    global _client_cache
    if _client_cache is None:
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise LLMError("OPENAI_API_KEY 未设置")
        _client_cache = OpenAI(api_key=api_key)
    return _client_cache


def summarize(
    group_label: str,
    messages_block: str,
    mode: str,
    flavor: str,
) -> tuple[str, dict]:
    """调 OpenAI 生成总结。

    Returns: (markdown_text, usage_dict)
    """
    model = os.environ.get("OPENAI_MODEL") or DEFAULT_MODEL
    system_prompt = get_prompt(mode=mode, flavor=flavor)

    user_text = (
        f"群名: {group_label}\n\n"
        f"--- 消息记录 ---\n{messages_block}"
    )

    last_err: Optional[Exception] = None
    for attempt in range(len(RETRY_DELAYS_S) + 1):
        try:
            client = _get_client()
            resp = client.chat.completions.create(
                model=model,
                max_tokens=MAX_OUTPUT_TOKENS,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_text},
                ],
            )
            md = (resp.choices[0].message.content or "").strip()
            usage_obj = resp.usage
            cached = 0
            details = getattr(usage_obj, "prompt_tokens_details", None)
            if details is not None:
                cached = getattr(details, "cached_tokens", 0) or 0
            usage = {
                "input_tokens": usage_obj.prompt_tokens,
                "output_tokens": usage_obj.completion_tokens,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": cached,
                "model": resp.model,
            }
            return md, usage
        except (
            openai.APIConnectionError,
            openai.RateLimitError,
            openai.APITimeoutError,
            openai.InternalServerError,
        ) as e:
            last_err = e
            if attempt < len(RETRY_DELAYS_S):
                time.sleep(RETRY_DELAYS_S[attempt])
            else:
                raise LLMError(f"OpenAI API 调用失败,重试用尽: {e}") from e
        except openai.APIError as e:
            raise LLMError(f"OpenAI API 永久错误: {e}") from e

    raise LLMError(f"OpenAI API 调用失败: {last_err}")
