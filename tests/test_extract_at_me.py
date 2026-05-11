from __future__ import annotations


def test_at_me_basic_with_four_per_em_space():
    """微信 @ 后实际插入的分隔符是 U+2005 (four-per-em space)"""
    from summary.extract import detect_at_me
    text = "@小麦 你看这个"
    assert detect_at_me(text, "小麦") is True


def test_at_me_normal_space_also_works():
    from summary.extract import detect_at_me
    assert detect_at_me("@小麦 你看这个", "小麦") is True


def test_at_me_newline_works():
    from summary.extract import detect_at_me
    assert detect_at_me("@小麦\n聊聊", "小麦") is True


def test_at_me_prefix_collision_not_match():
    """nick 是别人 nick 前缀时,不带分隔符不算 (no separator immediately after)"""
    from summary.extract import detect_at_me
    # 别人叫'小麦子',连体出现不应触发自己'小麦'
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
