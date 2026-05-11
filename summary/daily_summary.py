"""WeChat 群每日 / 每周总结主入口。

CLI:
    python summary/daily_summary.py [--mode daily|weekly] [--once] [--dry-run]
                                    [--date YYYY-MM-DD] [--group LABEL]
                                    [--skip-decrypt] [--print-groups]

env (.env):
    ANTHROPIC_API_KEY (必填)
    TG_BOT_TOKEN (必填,除 --dry-run)
    TG_CHAT_ID (必填,除 --dry-run)
    MY_WECHAT_NICK (必填,@ 检测用)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import traceback
from pathlib import Path

# 让脚本被直接 python 调用时也能找到 summary 包(项目根加进 sys.path)
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from dotenv import load_dotenv

from summary import extract, llm, tg

ROOT = Path(__file__).resolve().parent.parent
DECRYPTED = ROOT / "decrypted"
STATE_FILE = ROOT / "state" / "runs.jsonl"
GROUPS_JSON = ROOT / "summary" / "groups.json"
UPSTREAM_DECRYPT = ROOT / "upstream" / "decrypt_db.py"
def _find_contact_db(decrypted: Path) -> Path:
    """contact.db 路径:支持扁平 / 嵌套两种 layout。"""
    flat = decrypted / "contact.db"
    nested = decrypted / "contact" / "contact.db"
    if nested.exists():
        return nested
    return flat


CONTACT_DB = _find_contact_db(DECRYPTED)


def _today_window(now: dt.datetime) -> tuple[int, int]:
    """daily 模式: 今日 00:00 → now"""
    start = dt.datetime(now.year, now.month, now.day, 0, 0, 0, tzinfo=now.tzinfo)
    return int(start.timestamp()), int(now.timestamp())


def _this_week_window(now: dt.datetime) -> tuple[int, int]:
    """weekly 模式: 本周一 00:00 → now (周日触发, 覆盖 6 天 22 小时)"""
    monday = now - dt.timedelta(days=now.weekday())
    start = dt.datetime(monday.year, monday.month, monday.day, 0, 0, 0, tzinfo=now.tzinfo)
    return int(start.timestamp()), int(now.timestamp())


def _date_window(date_str: str) -> tuple[int, int]:
    """--date YYYY-MM-DD: 指定日 00:00 → 22:00"""
    d = dt.datetime.strptime(date_str, "%Y-%m-%d")
    tz = dt.datetime.now().astimezone().tzinfo
    start = d.replace(hour=0, minute=0, second=0, tzinfo=tz)
    end = d.replace(hour=22, minute=0, second=0, tzinfo=tz)
    return int(start.timestamp()), int(end.timestamp())


def _decrypt_dbs() -> None:
    """调上游 decrypt_db.py 增量解密。"""
    if not UPSTREAM_DECRYPT.exists():
        raise FileNotFoundError(f"{UPSTREAM_DECRYPT} 不存在,先跑 ./scripts/setup.sh")
    res = subprocess.run(
        [sys.executable, str(UPSTREAM_DECRYPT)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if res.returncode != 0:
        raise RuntimeError(f"decrypt_db.py 失败 (rc={res.returncode}):\n{res.stderr}")


def _load_groups() -> list[dict]:
    if not GROUPS_JSON.exists():
        raise FileNotFoundError(f"{GROUPS_JSON} 不存在,请先 --print-groups 然后填入")
    return json.loads(GROUPS_JSON.read_text(encoding="utf-8"))


def _format_messages(msgs: list[dict]) -> str:
    """[HH:MM] 张三: 内容"""
    lines = []
    for m in msgs:
        t = dt.datetime.fromtimestamp(m["create_time"]).strftime("%H:%M")
        lines.append(f"[{t}] {m['sender']}: {m['text']}")
    return "\n".join(lines)


def _format_quote_block_html(title: str, msgs: list[dict]) -> str:
    """通用引用块 (@我 / VIP) → HTML <blockquote>"""
    if not msgs:
        return ""
    from html import escape as h
    lines = [f"<b>{title}</b>", "<blockquote>"]
    for m in msgs:
        t = dt.datetime.fromtimestamp(m["create_time"]).strftime("%H:%M")
        lines.append(h(f"[{t}] {m['sender']}: {m['text']}"))
    lines.append("</blockquote>")
    return "\n".join(lines)


def _build_tg_payload(
    group_label: str,
    mode: str,
    date_str: str,
    at_me: list[dict],
    vip: list[dict],
    summary_md: str,
) -> str:
    """组装 TG 推送的最终 HTML。"""
    from html import escape as h
    parts = []
    am = _format_quote_block_html("🔔 @你的消息", at_me)
    if am:
        parts.append(am)
        parts.append("")
    vp = _format_quote_block_html("🌟 大佬发言", vip)
    if vp:
        parts.append(vp)
        parts.append("")
    title = "📊 周报" if mode == "weekly" else "📊 日报"
    parts.append(f"<b>{h(title + ' · ' + group_label + ' · ' + date_str)}</b>")
    parts.append("")
    parts.append(tg.md_to_tg_html(summary_md))
    return "\n".join(parts)


def _record_run(payload: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with STATE_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")


def cmd_print_groups() -> int:
    """列出所有可用群,按活跃度排序。"""
    if not CONTACT_DB.exists():
        print(f"ERR: {CONTACT_DB} 不存在,先跑 setup + sudo find_all_keys_macos + decrypt_db.py", file=sys.stderr)
        return 2
    groups = extract.enumerate_groups(DECRYPTED, CONTACT_DB)
    if not groups:
        print("(没有群消息;可能解密未完成,或微信里没有群聊)")
        return 0
    print(f"{'最近活跃':<20} {'消息数':<8} {'wxid':<40} 标签")
    print("-" * 100)
    for g in groups:
        ts = dt.datetime.fromtimestamp(g["last_active"]).strftime("%Y-%m-%d %H:%M")
        print(f"{ts:<20} {g['msg_count']:<8} {g['wxid']:<40} {g['label']}")
    print()
    print("把要总结的群的 wxid 填到 summary/groups.json 里")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["daily", "weekly"], default="daily")
    parser.add_argument("--once", action="store_true", help="兼容标志(默认就是单次跑)")
    parser.add_argument("--dry-run", action="store_true", help="不发 TG, 只打印")
    parser.add_argument("--date", help="补跑指定日 YYYY-MM-DD (覆盖 --mode 时间窗)")
    parser.add_argument("--group", help="只跑指定 label 的群 (调试)")
    parser.add_argument("--skip-decrypt", action="store_true")
    parser.add_argument("--print-groups", action="store_true")
    args = parser.parse_args(argv)

    load_dotenv(ROOT / ".env")

    if args.print_groups:
        return cmd_print_groups()

    nick = os.environ.get("MY_WECHAT_NICK", "").strip()
    if not nick:
        print("ERR: .env 里 MY_WECHAT_NICK 未设置", file=sys.stderr)
        return 2
    vip_nicks = [n.strip() for n in os.environ.get("VIP_NICKS", "").split(",") if n.strip()]

    tg_token = os.environ.get("TG_BOT_TOKEN", "")
    tg_chat = os.environ.get("TG_CHAT_ID", "")
    if not args.dry_run and (not tg_token or not tg_chat):
        print("ERR: TG_BOT_TOKEN / TG_CHAT_ID 未设置", file=sys.stderr)
        return 2

    now = dt.datetime.now().astimezone()
    if args.date:
        start_ts, end_ts = _date_window(args.date)
        date_label = args.date
    elif args.mode == "weekly":
        start_ts, end_ts = _this_week_window(now)
        date_label = f"{dt.datetime.fromtimestamp(start_ts).strftime('%Y-%m-%d')} → {now.strftime('%Y-%m-%d')}"
    else:
        start_ts, end_ts = _today_window(now)
        date_label = now.strftime("%Y-%m-%d")

    if not args.skip_decrypt:
        try:
            _decrypt_dbs()
        except Exception as e:
            err = f"⚠️ 今日总结失败:解密阶段出错 — {e}\n请运行 sudo upstream/find_all_keys_macos 重新提 key"
            print(err, file=sys.stderr)
            if not args.dry_run:
                try:
                    tg.send_message(tg_token, tg_chat, __import__("html").escape(err))
                except Exception:
                    traceback.print_exc()
            return 1

    if not CONTACT_DB.exists():
        print(f"ERR: {CONTACT_DB} 不存在", file=sys.stderr)
        return 2

    groups = _load_groups()
    if args.group:
        groups = [g for g in groups if g["label"] == args.group]

    run_log: dict = {
        "ts": now.isoformat(),
        "mode": args.mode if not args.date else "date_replay",
        "groups": [g["label"] for g in groups],
        "msg_counts": {},
        "at_me_counts": {},
        "vip_counts": {},
        "tokens": {"in": 0, "out": 0, "cache_hit": 0},
        "duration_s": 0,
        "status": "ok",
    }
    t_start = dt.datetime.now()

    for g in groups:
        try:
            data = extract.fetch_group_messages(
                decrypted_dir=DECRYPTED,
                contact_db=CONTACT_DB,
                group_wxid=g["wxid"],
                start_ts=start_ts,
                end_ts=end_ts,
                my_nick=nick,
                vip_nicks=vip_nicks,
            )
        except Exception as e:
            print(f"[{g['label']}] 提取失败: {e}", file=sys.stderr)
            run_log["status"] = "partial_failure"
            continue

        run_log["msg_counts"][g["label"]] = data["total_count"]
        run_log["at_me_counts"][g["label"]] = len(data["at_me"])
        run_log["vip_counts"][g["label"]] = len(data.get("vip", []))

        if data["total_count"] == 0:
            note = f"今日 {g['label']} 0 条消息(可能没人聊)"
            print(note)
            if not args.dry_run:
                tg.send_message(tg_token, tg_chat, __import__("html").escape(note))
            continue

        if data["normal"]:
            try:
                summary_md, usage = llm.summarize(
                    group_label=g["label"],
                    messages_block=_format_messages(data["normal"]),
                    mode=args.mode,
                    flavor=g.get("flavor", "generic"),
                )
                run_log["tokens"]["in"] += usage["input_tokens"]
                run_log["tokens"]["out"] += usage["output_tokens"]
                run_log["tokens"]["cache_hit"] += usage.get("cache_read_input_tokens", 0)
            except llm.LLMError as e:
                run_log["status"] = "partial_failure"
                summary_md = f"⚠️ LLM 调用失败: {e}\n\n以下为原始消息(截 1500 字):\n```\n{_format_messages(data['normal'])[:1500]}\n```"
        else:
            summary_md = "(普通消息为空,只有 @我 消息见上)"

        payload = _build_tg_payload(g["label"], args.mode, date_label, data["at_me"], data.get("vip", []), summary_md)

        if args.dry_run:
            print("=" * 60)
            print(f"DRY-RUN 推送内容: {g['label']}")
            print("=" * 60)
            print(payload)
        else:
            try:
                tg.send_long_message(tg_token, tg_chat, payload)
            except tg.TGError as e:
                print(f"[{g['label']}] TG 推送失败: {e}", file=sys.stderr)
                run_log["status"] = "partial_failure"

    run_log["duration_s"] = round((dt.datetime.now() - t_start).total_seconds(), 2)
    _record_run(run_log)

    print(f"完成: {run_log}", file=sys.stderr)
    return 0 if run_log["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
