"""extract.py 数据库层测试"""
from __future__ import annotations

from pathlib import Path

from tests.conftest import FakeMessage, msg_table_name


def test_list_message_dbs_finds_all(tmp_path, fake_message_db):
    decrypted = tmp_path / "decrypted"
    decrypted.mkdir()
    db1 = fake_message_db("g1@chatroom", [FakeMessage(1700000000, 1, 1, "x:\nhi")])
    db2 = fake_message_db("g2@chatroom", [FakeMessage(1700000001, 1, 1, "x:\nhi")])
    (decrypted / "message_0.db").write_bytes(db1.read_bytes())
    (decrypted / "message_1.db").write_bytes(db2.read_bytes())

    from summary.extract import list_message_dbs
    paths = list_message_dbs(decrypted)
    assert len(paths) == 2
    assert all(p.name.startswith("message_") for p in paths)


def test_enumerate_groups_returns_chatroom_only(tmp_path, fake_message_db, fake_contact_db):
    decrypted = tmp_path / "decrypted"
    decrypted.mkdir()

    grp_db = fake_message_db("12345@chatroom", [
        FakeMessage(1700000000, 1, 1, "wxid_a:\nhi"),
        FakeMessage(1700000060, 1, 2, "wxid_b:\nhello"),
    ])
    pm_db = fake_message_db("wxid_friend", [
        FakeMessage(1700000000, 1, 0, "private msg"),
    ])
    (decrypted / "message_0.db").write_bytes(grp_db.read_bytes())
    (decrypted / "message_1.db").write_bytes(pm_db.read_bytes())

    contact = fake_contact_db(
        name2id={1: "wxid_a", 2: "wxid_b"},
        contacts={"12345@chatroom": ("Stocks Group", ""), "wxid_a": ("Alice", "")},
    )

    from summary.extract import enumerate_groups
    groups = enumerate_groups(decrypted, contact)
    assert len(groups) == 1
    g = groups[0]
    assert g["wxid"] == "12345@chatroom"
    assert g["label"] == "Stocks Group"
    assert g["msg_count"] == 2
    assert g["last_active"] == 1700000060
