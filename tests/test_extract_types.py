from __future__ import annotations


def test_text_message_passes_through():
    from summary.extract import normalize_message_text
    assert normalize_message_text(local_type=1, text="hello world") == "hello world"


def test_image_message_placeholder():
    from summary.extract import normalize_message_text
    assert normalize_message_text(local_type=3, text="ignored") == "[图片]"


def test_voice_message_placeholder():
    from summary.extract import normalize_message_text
    assert normalize_message_text(local_type=34, text="ignored") == "[语音]"


def test_video_message_placeholder():
    from summary.extract import normalize_message_text
    assert normalize_message_text(local_type=43, text="ignored") == "[视频]"


def test_emoticon_dropped_returns_none():
    from summary.extract import normalize_message_text
    assert normalize_message_text(local_type=47, text="ignored") is None


def test_system_dropped_returns_none():
    from summary.extract import normalize_message_text
    assert normalize_message_text(local_type=10000, text="alice 加入了群聊") is None


def test_appmsg_link_extracts_title():
    xml = """<?xml version="1.0"?>
<msg><appmsg><type>5</type><title>这是一个链接标题</title><url>http://example.com</url></appmsg></msg>"""
    from summary.extract import normalize_message_text
    out = normalize_message_text(local_type=49, text=xml)
    assert out == "[链接: 这是一个链接标题]"


def test_appmsg_file_extracts_name():
    xml = """<msg><appmsg><type>6</type><title>report.pdf</title></appmsg></msg>"""
    from summary.extract import normalize_message_text
    out = normalize_message_text(49, xml)
    assert out == "[文件: report.pdf]"


def test_appmsg_quote_reply_format():
    xml = """<msg><appmsg><type>57</type><title>对啊我也这么觉得</title>
<refermsg><displayname>Alice</displayname><content>这周 NVDA 怎么看?</content></refermsg></appmsg></msg>"""
    from summary.extract import normalize_message_text
    out = normalize_message_text(49, xml)
    assert out == "回复『这周 NVDA 怎么看?』: 对啊我也这么觉得"


def test_appmsg_quote_reply_truncates_long_quote():
    long_q = "x" * 200
    xml = f"""<msg><appmsg><type>57</type><title>reply</title>
<refermsg><displayname>A</displayname><content>{long_q}</content></refermsg></appmsg></msg>"""
    from summary.extract import normalize_message_text
    out = normalize_message_text(49, xml)
    assert out.startswith("回复『" + "x" * 50 + "』:")


def test_appmsg_merged_forward():
    xml = """<msg><appmsg><type>19</type><title>聊天记录</title>
<recorditem><![CDATA[<recordinfo><datalist count="42"></datalist></recordinfo>]]></recorditem>
</appmsg></msg>"""
    from summary.extract import normalize_message_text
    out = normalize_message_text(49, xml)
    assert "合并转发" in out and "42" in out


def test_appmsg_video_channel():
    xml = """<msg><appmsg><type>51</type><title>视频号内容</title></appmsg></msg>"""
    from summary.extract import normalize_message_text
    out = normalize_message_text(49, xml)
    assert out == "[视频号]"


def test_appmsg_unknown_type_placeholder():
    xml = """<msg><appmsg><type>999</type><title>奇奇怪怪</title></appmsg></msg>"""
    from summary.extract import normalize_message_text
    out = normalize_message_text(49, xml)
    assert out == "[appmsg type=999]"


def test_appmsg_malformed_xml_fallback():
    from summary.extract import normalize_message_text
    out = normalize_message_text(49, "<not valid xml")
    assert out == "[消息解析失败 type=49]"


def test_unknown_type_placeholder():
    from summary.extract import normalize_message_text
    out = normalize_message_text(99999, "x")
    assert out == "[消息类型 99999]"
