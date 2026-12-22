import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, call

import pytest
from aiocqhttp import Event
from aiocqhttp.exceptions import ActionFailed

import astrbot.api  # noqa: F401  # Initialize API before platform adapters.
from astrbot.api.event import MessageChain
from astrbot.core import file_token_service
from astrbot.core.message.components import At, File
from astrbot.core.platform.sources.aiocqhttp import (
    aiocqhttp_platform_adapter as adapter_mod,
)
from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
    AiocqhttpMessageEvent,
)
from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_platform_adapter import (
    AiocqhttpAdapter,
)


@pytest.mark.asyncio
@pytest.mark.parametrize("message_type", ["group", "private"])
@pytest.mark.parametrize("leading_text", [False, True])
async def test_each_file_segment_resolves_its_own_id(message_type, leading_text):
    segments = [
        {"type": "file", "data": {"file_id": "first", "file": "first.pdf"}},
        {"type": "file", "data": {"file_id": "second", "file": "second.xlsx"}},
    ]
    if leading_text:
        segments.insert(0, {"type": "text", "data": {"text": "Read these"}})
    event = Event.from_payload(
        {
            "post_type": "message",
            "message_type": message_type,
            "self_id": 123,
            "user_id": 456,
            "group_id": 789,
            "sender": {"user_id": 456, "nickname": "Tester"},
            "message_id": 1,
            "message": segments,
        }
    )
    adapter = AiocqhttpAdapter.__new__(AiocqhttpAdapter)
    adapter.bot = SimpleNamespace(
        call_action=AsyncMock(
            side_effect=[
                {"url": "https://example.com/first", "file_name": "first.pdf"},
                {"url": "https://example.com/second", "file_name": "second.xlsx"},
            ]
        )
    )
    result = await adapter._convert_handle_message_event(event)
    extra = {"group_id": 789} if message_type == "group" else {}
    adapter.bot.call_action.assert_has_awaits(
        [
            call(
                action=f"get_{message_type}_file_url",
                file_id=file_id,
                self_id=123,
                **extra,
            )
            for file_id in ["first", "second"]
        ]
    )
    files = [part for part in result.message if isinstance(part, File)]
    assert [(part.name, part.url) for part in files] == [
        ("first.pdf", "https://example.com/first"),
        ("second.xlsx", "https://example.com/second"),
    ]


@pytest.mark.asyncio
async def test_go_cqhttp_group_file_segment_uses_path_and_busid():
    event = Event.from_payload(
        {
            "post_type": "message",
            "message_type": "group",
            "self_id": 123,
            "user_id": 456,
            "group_id": 789,
            "sender": {"user_id": 456, "nickname": "Tester"},
            "message_id": 1,
            "message": [
                {
                    "type": "file",
                    "data": {
                        "path": "/file-uuid",
                        "name": "resume.pdf",
                        "size": "191860",
                        "busid": "102",
                    },
                }
            ],
        }
    )
    adapter = AiocqhttpAdapter.__new__(AiocqhttpAdapter)
    adapter.bot = SimpleNamespace(
        call_action=AsyncMock(return_value={"url": "https://example.com/resume.pdf"})
    )

    result = await adapter._convert_handle_message_event(event)

    adapter.bot.call_action.assert_awaited_once_with(
        action="get_group_file_url",
        file_id="/file-uuid",
        group_id=789,
        self_id=123,
        busid=102,
    )
    files = [part for part in result.message if isinstance(part, File)]
    assert [(part.name, part.url) for part in files] == [
        ("resume.pdf", "https://example.com/resume.pdf")
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("notice_type", ["group_upload", "offline_file"])
async def test_go_cqhttp_file_notices_become_attachments(notice_type):
    url = "https://example.com/résumé.pdf"
    payload = {
        "post_type": "notice",
        "notice_type": notice_type,
        "self_id": 123,
        "user_id": 456,
    }
    if notice_type == "group_upload":
        payload["group_id"] = 789
        payload["file"] = {"id": "/uuid", "name": "résumé.pdf", "busid": 102}
    else:
        payload["file"] = {"name": "résumé.pdf", "url": url}
    event = Event.from_payload(payload)
    adapter = AiocqhttpAdapter.__new__(AiocqhttpAdapter)
    adapter.bot = SimpleNamespace(call_action=AsyncMock(return_value={"url": url}))

    result = await adapter.convert_message(event)

    assert result.raw_message is event
    assert len(result.message) == 1
    attachment = result.message[0]
    assert isinstance(attachment, File)
    assert attachment.name == "résumé.pdf"
    assert await attachment.get_file(allow_return_url=True) == url
    if notice_type == "group_upload":
        adapter.bot.call_action.assert_awaited_once_with(
            action="get_group_file_url",
            file_id="/uuid",
            busid=102,
            group_id=789,
            self_id=123,
        )
    else:
        adapter.bot.call_action.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("notice_first", [True, False])
async def test_go_cqhttp_group_file_reported_as_notice_and_message_is_only_attached_once(
    notice_first,
):
    adapter = AiocqhttpAdapter(
        {"id": "test", "ws_reverse_host": "127.0.0.1", "ws_reverse_port": 6199},
        {},
        asyncio.Queue(),
    )
    url = "https://example.com/report.txt"
    adapter.bot = SimpleNamespace(call_action=AsyncMock(return_value={"url": url}))
    shared = {"group_id": 789, "self_id": 123, "user_id": 456}
    notice = Event.from_payload(
        shared
        | {
            "post_type": "notice",
            "notice_type": "group_upload",
            "time": 101,
            "file": {"id": "/uuid", "busid": 102, "name": "report.txt", "url": url},
        }
    )
    message = Event.from_payload(
        shared
        | {
            "post_type": "message",
            "message_type": "group",
            "time": 100,
            "message_id": 1,
            "sender": {"user_id": 456},
            "message": [
                {
                    "type": "file",
                    "data": {"path": "/uuid", "busid": "0102", "name": "report.txt"},
                }
            ],
        }
    )
    events = (notice, message) if notice_first else (message, notice)

    first, second = [await adapter.convert_message(event) for event in events]

    assert [(part.name, part.url) for part in first.message] == [("report.txt", url)]
    assert second.message == []
    assert second.raw_message is events[1]
    quoted = await adapter._convert_handle_message_event(message, get_reply=False)
    assert [(part.name, part.url) for part in quoted.message] == [("report.txt", url)]


@pytest.mark.asyncio
@pytest.mark.parametrize("is_group", [True, False])
async def test_go_cqhttp_upload_stages_urls_on_the_protocol_host(is_group):
    url = "https://example.com/r%C3%A9sum%C3%A9.pdf?download=1"
    bot = SimpleNamespace(
        call_action=AsyncMock(
            side_effect=[
                {"app_name": "go-cqhttp-hmos (NapCat-Compat)"},
                {"file": "/work/cache/file"},
                {},
            ]
        )
    )
    event = Event.from_payload(
        {"post_type": "notice", "notice_type": "test", "self_id": 123}
    )

    await AiocqhttpMessageEvent.send_message(
        bot,
        MessageChain([File(name="" if is_group else "résumé.pdf", url=url)]),
        event=event,
        is_group=is_group,
        session_id="789",
    )

    assert bot.call_action.await_args_list == [
        call("get_version_info", self_id=123),
        call("download_file", url=url, thread_count=1, self_id=123),
        call(
            "upload_group_file" if is_group else "upload_private_file",
            **{"group_id" if is_group else "user_id": 789},
            file="/work/cache/file",
            name="résumé.pdf",
            self_id=123,
        ),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "version_reply",
    [{"app_name": "NapCat"}, ActionFailed({"status": "failed", "retcode": 404})],
    ids=["napcat", "version-action-unavailable"],
)
async def test_other_onebot_implementation_keeps_existing_file_segment_send(
    version_reply,
):
    url = "https://example.com/notes.pdf"
    bot = SimpleNamespace(
        call_action=AsyncMock(side_effect=[version_reply]),
        send_private_msg=AsyncMock(),
    )

    await AiocqhttpMessageEvent.send_message(
        bot, MessageChain([File(name="notes.pdf", url=url)]), session_id="789"
    )

    bot.call_action.assert_awaited_once_with("get_version_info")
    bot.send_private_msg.assert_awaited_once_with(
        user_id=789,
        message=[{"type": "file", "data": {"name": "notes.pdf", "file": url}}],
    )


@pytest.mark.asyncio
async def test_go_cqhttp_does_not_upload_when_download_returns_no_path():
    url = "https://example.com/report.txt"
    call_action = AsyncMock(side_effect=[{"app_name": "go-cqhttp"}, {}])

    with pytest.raises(RuntimeError, match="did not return a cached file path"):
        await AiocqhttpMessageEvent.send_message(
            SimpleNamespace(call_action=call_action),
            MessageChain([File(name="report.txt", url=url)]),
            session_id="789",
        )

    assert call_action.await_args_list == [
        call("get_version_info"),
        call("download_file", url=url, thread_count=1),
    ]


@pytest.mark.asyncio
async def test_go_cqhttp_upload_serves_a_local_file_from_the_adapter_callback(tmp_path):
    path = tmp_path / "report.txt"
    path.write_bytes(b"local file")

    async def protocol_action(action, **params):
        if action == "get_version_info":
            return {"app_name": "go-cqhttp"}
        if action == "download_file":
            prefix = "http://astrbot.internal:6185/api/file/"
            assert params["url"].startswith(prefix)
            token = params["url"].removeprefix(prefix)
            assert await file_token_service.handle_file(token) == str(path)
            return {"file": "/work/cache/report"}
        assert action == "upload_private_file"
        assert params == {
            "user_id": 789,
            "file": "/work/cache/report",
            "name": path.name,
        }

    await AiocqhttpMessageEvent.send_message(
        SimpleNamespace(call_action=protocol_action),
        MessageChain([File(name=path.name, file=str(path))]),
        session_id="789",
        file_callback_api_base="http://astrbot.internal:6185/",
    )


def test_wsr_reconnect_old_disconnect_does_not_evict_new_api_client(monkeypatch):
    import asyncio

    bot = AiocqhttpAdapter(
        {"id": "t", "ws_reverse_host": "127.0.0.1", "ws_reverse_port": 6199},
        {},
        asyncio.Queue(),
    ).bot
    old_ws, new_ws = object(), object()
    bot._wsr_api_clients["123"] = new_ws
    for ws, expected in ((old_ws, new_ws), (new_ws, None)):
        monkeypatch.setattr(
            adapter_mod,
            "websocket",
            SimpleNamespace(
                _get_current_object=lambda w=ws: w, headers={"X-Self-ID": "123"}
            ),
        )
        bot._remove_wsr_api_client()
        assert bot._wsr_api_clients.get("123") is expected


@pytest.mark.asyncio
async def test_at_segment_preserved_when_group_member_lookup_fails():
    event = Event.from_payload(
        {
            "post_type": "message",
            "message_type": "group",
            "self_id": 123,
            "user_id": 456,
            "group_id": 789,
            "sender": {"user_id": 456, "nickname": "Tester"},
            "message_id": 2,
            "message": [
                {"type": "at", "data": "bad"},
                {"type": "at", "data": {"qq": "abc"}},
                {"type": "at", "data": {"qq": "123"}},
                {"type": "at", "data": {"qq": "999999"}},
                {"type": "at", "data": {"qq": "888888"}},
                {"type": "text", "data": {"text": " hello"}},
            ],
        }
    )

    async def fake_call_action(*, action, user_id=None, **kwargs):
        if action == "get_group_member_info" and user_id == 888888:
            return {"card": "", "nickname": "Alice"}
        raise ActionFailed({"status": "failed", "retcode": 1200})

    adapter = AiocqhttpAdapter.__new__(AiocqhttpAdapter)
    adapter.bot = SimpleNamespace(call_action=AsyncMock(side_effect=fake_call_action))
    result = await adapter._convert_handle_message_event(event)

    assert adapter.bot.call_action.await_count == 4
    assert [(str(p.qq), p.name) for p in result.message if isinstance(p, At)] == [
        ("123", ""),
        ("999999", ""),
        ("888888", "Alice"),
    ]
    assert result.message_str == " @Alice(888888) hello"

    adapter.bot = SimpleNamespace(
        call_action=AsyncMock(side_effect=asyncio.CancelledError)
    )
    with pytest.raises(asyncio.CancelledError):
        await adapter._convert_handle_message_event(event)
