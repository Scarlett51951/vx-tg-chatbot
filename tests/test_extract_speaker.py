from __future__ import annotations


def test_parse_message_content_group_with_colon_newline():
    from summary.extract import parse_group_content
    sender, text = parse_group_content("wxid_alice:\nhello world", is_group=True)
    assert sender == "wxid_alice"
    assert text == "hello world"


def test_parse_message_content_group_xml_no_newline():
    from summary.extract import parse_group_content
    sender, text = parse_group_content("wxid_alice:<msg>foo</msg>", is_group=True)
    assert sender == "wxid_alice"
    assert text == "<msg>foo</msg>"


def test_parse_message_content_private_chat_no_split():
    from summary.extract import parse_group_content
    sender, text = parse_group_content("just hello", is_group=False)
    assert sender == ""
    assert text == "just hello"


def test_parse_message_content_no_sender_marker():
    from summary.extract import parse_group_content
    sender, text = parse_group_content("hi without sender prefix", is_group=True)
    assert sender == ""
    assert text == "hi without sender prefix"


def test_resolve_uses_remark_first(fake_contact_db):
    contact = fake_contact_db(
        name2id={},
        contacts={"wxid_alice": ("Alice (nick)", "Alice (remark)")},
    )
    from summary.extract import build_sender_resolver
    resolver = build_sender_resolver(contact)
    assert resolver("wxid_alice", "") == "Alice (remark)"


def test_resolve_falls_back_to_nick_when_no_remark(fake_contact_db):
    contact = fake_contact_db(
        name2id={},
        contacts={"wxid_alice": ("Alice", "")},
    )
    from summary.extract import build_sender_resolver
    resolver = build_sender_resolver(contact)
    assert resolver("wxid_alice", "") == "Alice"


def test_resolve_falls_back_to_wxid_when_unknown_contact(fake_contact_db):
    contact = fake_contact_db(name2id={}, contacts={})
    from summary.extract import build_sender_resolver
    resolver = build_sender_resolver(contact)
    assert resolver("wxid_unknown", "") == "wxid_unknown"


def test_resolve_uses_content_sender_when_no_wxid(fake_contact_db):
    """fetch_group_messages 没拿到 wxid 时,回退到从 message_content 解出的 wxid"""
    contact = fake_contact_db(
        name2id={},
        contacts={"wxid_b": ("Bob", "")},
    )
    from summary.extract import build_sender_resolver
    resolver = build_sender_resolver(contact)
    assert resolver("", "wxid_b") == "Bob"


def test_resolve_returns_unknown_marker_when_nothing_works(fake_contact_db):
    contact = fake_contact_db(name2id={}, contacts={})
    from summary.extract import build_sender_resolver
    resolver = build_sender_resolver(contact)
    assert resolver("", "") == "(未知发言人)"
