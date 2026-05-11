from __future__ import annotations

from pathlib import Path

from tests.conftest import FakeMessage


def test_fetch_returns_at_me_separately(tmp_path, fake_message_db, fake_contact_db):
    """集成:从 fixture db 拉一个群,验证 @我 消息单独分组,普通消息正常归一化。"""
    decrypted = tmp_path / "decrypted"
    decrypted.mkdir()

    grp = "12345@chatroom"
    msg_db = fake_message_db(grp, [
        # at me - 文本 (U+2005 between @小麦 and 你看)
        FakeMessage(create_time=1700000010, local_type=1, real_sender_id=1,
                    message_content="wxid_alice:\n@小麦 你看 NVDA"),
        # 普通文本
        FakeMessage(create_time=1700000020, local_type=1, real_sender_id=2,
                    message_content="wxid_bob:\n这周 TSLA 怎么看"),
        # 表情:应丢弃
        FakeMessage(create_time=1700000025, local_type=47, real_sender_id=2,
                    message_content="wxid_bob:\n[一个表情]"),
        # 时间窗外:应忽略
        FakeMessage(create_time=1690000000, local_type=1, real_sender_id=1,
                    message_content="wxid_alice:\n太早的消息"),
    ], name2id={1: "wxid_alice", 2: "wxid_bob"})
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
