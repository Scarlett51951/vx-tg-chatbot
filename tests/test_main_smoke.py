"""粗粒度烟雾测试: 用 fixture db + mock 的 LLM/TG, 跑一次 daily_summary.main()。"""
from __future__ import annotations

import datetime as dt
import json
from unittest.mock import patch, MagicMock

from tests.conftest import FakeMessage


def test_main_dry_run_end_to_end(tmp_path, fake_message_db, fake_contact_db, monkeypatch, capsys):
    grp = "111@chatroom"
    msg_db = fake_message_db(grp, [
        FakeMessage(create_time=int(dt.datetime.now().timestamp()) - 60,
                    local_type=1, real_sender_id=1, message_content="wxid_a:\nNVDA 看涨"),
    ], name2id={1: "wxid_a"})
    contact = fake_contact_db(
        name2id={1: "wxid_a"},
        contacts={grp: ("StockGroup", ""), "wxid_a": ("Alice", "")},
    )

    decrypted = tmp_path / "decrypted"
    decrypted.mkdir()
    (decrypted / "message_0.db").write_bytes(msg_db.read_bytes())
    (decrypted / "contact.db").write_bytes(contact.read_bytes())

    groups_json = tmp_path / "groups.json"
    groups_json.write_text(json.dumps([{"wxid": grp, "label": "StockGroup", "flavor": "stocks"}]))

    monkeypatch.setenv("MY_WECHAT_NICK", "小麦")
    monkeypatch.setenv("OPENAI_API_KEY", "fake")

    from summary import daily_summary as ds
    monkeypatch.setattr(ds, "DECRYPTED", decrypted)
    monkeypatch.setattr(ds, "STATE_FILE", tmp_path / "runs.jsonl")
    monkeypatch.setattr(ds, "GROUPS_JSON", groups_json)
    monkeypatch.setattr(ds, "CONTACT_DB", decrypted / "contact.db")
    monkeypatch.setattr(ds, "_decrypt_dbs", lambda: None)

    fake_resp = MagicMock()
    fake_resp.choices = [MagicMock(message=MagicMock(content="## 📌 核心话题\n- NVDA 看涨"))]
    fake_resp.usage = MagicMock(prompt_tokens=10, completion_tokens=5,
                                 prompt_tokens_details=MagicMock(cached_tokens=0))
    fake_resp.model = "x"
    with patch("summary.llm._get_client") as mock_client:
        mock_client.return_value.chat.completions.create.return_value = fake_resp
        rc = ds.main(["--once", "--dry-run", "--skip-decrypt"])

    assert rc == 0
    captured = capsys.readouterr()
    assert "DRY-RUN" in captured.out
    assert "StockGroup" in captured.out
    assert "NVDA 看涨" in captured.out
