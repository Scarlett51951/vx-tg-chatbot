def test_get_prompt_returns_str():
    from summary.prompts import get_prompt
    p = get_prompt(mode="daily", flavor="stocks")
    assert isinstance(p, str)
    assert len(p) > 200
    # prompt should mention quote / 原文 / 引用 (key behavior change)
    assert any(k in p for k in ("原文", "引用", "对话", "引用块"))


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
