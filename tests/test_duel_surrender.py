import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import nonebot
import pytest

nonebot.init()


def test_surrender_phrase_matches_common_forms() -> None:
    from pallas_plugin_duel.duel_surrender import is_surrender_phrase

    for text in ("投降", "我投降！", "认输", "认输了。", "我认输", "投降了~"):
        assert is_surrender_phrase(text)
    for text in ("", "怎么投降", "我不投降", "投降吧", "投降之后呢", "不认输"):
        assert not is_surrender_phrase(text)


def test_surrender_control_allows_only_human_participant(monkeypatch) -> None:
    from pallas_plugin_duel import duel_surrender

    monkeypatch.setattr(duel_surrender, "is_bot_qq", lambda _qq: False)

    async def scenario() -> None:
        control = duel_surrender.register_duel_surrender_control(1001, "10001", "20002")
        try:
            assert duel_surrender.get_duel_surrender_control(1001) is control
            assert duel_surrender.can_surrender_now(control, "10001")
            assert duel_surrender.can_surrender_now(control, "20002")
            assert not duel_surrender.can_surrender_now(control, "30003")
            assert duel_surrender.request_duel_surrender(1001, "30003") is None
            assert duel_surrender.request_duel_surrender(1001, "20002") == "defender"
            assert duel_surrender.request_duel_surrender(1001, "10001") is None
            assert not duel_surrender.can_surrender_now(control, "10001")
        finally:
            duel_surrender.clear_duel_surrender_control(1001, control)
        assert duel_surrender.get_duel_surrender_control(1001) is None

    asyncio.run(scenario())


def test_dual_bot_sides_cannot_surrender(monkeypatch) -> None:
    from pallas_plugin_duel import duel_surrender

    monkeypatch.setattr(duel_surrender, "is_bot_qq", lambda _qq: False)

    async def scenario() -> None:
        control = duel_surrender.register_duel_surrender_control(
            1002,
            "10001",
            "20002",
            challenger_is_bot=True,
            defender_is_bot=True,
        )
        try:
            assert not duel_surrender.can_surrender_now(control, "10001")
            assert not duel_surrender.can_surrender_now(control, "20002")
            assert duel_surrender.request_duel_surrender(1002, "10001") is None
        finally:
            duel_surrender.clear_duel_surrender_control(1002, control)

    asyncio.run(scenario())


def test_wait_duel_future_and_duel_sleep_interrupt_on_surrender(monkeypatch) -> None:
    from pallas_plugin_duel import duel_surrender

    monkeypatch.setattr(duel_surrender, "is_bot_qq", lambda _qq: False)

    async def scenario() -> None:
        control = duel_surrender.register_duel_surrender_control(2002, "111", "222")
        try:
            delay_task = asyncio.create_task(duel_surrender.duel_sleep(2002, 60))
            await asyncio.sleep(0)
            assert duel_surrender.request_duel_surrender(2002, "111") == "challenger"
            with pytest.raises(duel_surrender.DuelSurrenderError) as delay_err:
                await delay_task
            assert delay_err.value.actor == "challenger"

            qte_future = asyncio.get_running_loop().create_future()
            with pytest.raises(duel_surrender.DuelSurrenderError) as qte_err:
                await duel_surrender.wait_duel_future(2002, qte_future, timeout_sec=60)
            assert qte_err.value.actor == "challenger"
            assert qte_future.cancelled()
        finally:
            duel_surrender.clear_duel_surrender_control(2002, control)

    asyncio.run(scenario())


def test_wait_duel_future_returns_result_or_times_out(monkeypatch) -> None:
    from pallas_plugin_duel import duel_surrender

    monkeypatch.setattr(duel_surrender, "is_bot_qq", lambda _qq: False)

    async def scenario() -> None:
        control = duel_surrender.register_duel_surrender_control(2003, "111", "222")
        try:
            done_future = asyncio.get_running_loop().create_future()
            done_future.set_result(True)
            assert await duel_surrender.wait_duel_future(2003, done_future, timeout_sec=1.0) is True

            timeout_future = asyncio.get_running_loop().create_future()
            with pytest.raises(TimeoutError):
                await duel_surrender.wait_duel_future(2003, timeout_future, timeout_sec=0.01)
            assert timeout_future.cancelled()
        finally:
            duel_surrender.clear_duel_surrender_control(2003, control)

    asyncio.run(scenario())


def test_resolve_winner_loser_respects_surrender() -> None:
    from pallas_plugin_duel.duel_penalty import resolve_winner_loser
    from pallas_plugin_duel.duel_round_engine import DuelStacks

    challenger_surrenders = DuelStacks(challenger_hp=20, defender_hp=1, surrender_by="challenger")
    assert resolve_winner_loser("111", "222", challenger_surrenders) == ("222", "111")

    defender_surrenders = DuelStacks(challenger_hp=1, defender_hp=20, surrender_by="defender")
    assert resolve_winner_loser("111", "222", defender_surrenders) == ("111", "222")


def test_summarize_surrender_uses_labels() -> None:
    from pallas_plugin_duel.duel_labels import DuelLabels, bind_duel_labels, reset_duel_labels
    from pallas_plugin_duel.duel_round_engine import summarize_surrender

    token = bind_duel_labels(DuelLabels("111", "222", "甲", "乙"))
    try:
        text = summarize_surrender("111", "222", "defender").extract_plain_text()
    finally:
        reset_duel_labels(token)
    assert "乙" in text
    assert "举手投降" in text
    assert "甲" in text
    assert "不战而胜" in text


def test_play_duel_rounds_stops_on_surrender_and_marks_result(monkeypatch) -> None:
    from pallas_plugin_duel import duel_round_engine, duel_send, duel_surrender
    from pallas_plugin_duel.duel_labels import DuelLabels

    monkeypatch.setattr(duel_surrender, "is_bot_qq", lambda _qq: False)
    monkeypatch.setattr(
        duel_round_engine,
        "resolve_duel_labels",
        AsyncMock(return_value=DuelLabels("111", "222", "甲", "乙")),
    )
    monkeypatch.setattr(
        duel_round_engine,
        "get_event_pools",
        lambda: {"public": [], "challenger": [object()], "defender": [object()], "exchange": []},
    )
    sent: list[str] = []

    async def fake_send(group_id: int, text, **kwargs) -> bool:
        del group_id, kwargs
        plain = text.extract_plain_text() if hasattr(text, "extract_plain_text") else str(text)
        sent.append(plain)
        if len(sent) == 1:
            assert duel_surrender.request_duel_surrender(3003, "111") == "challenger"
        return True

    monkeypatch.setattr(duel_send, "send_duel_line", fake_send)
    bot = SimpleNamespace(self_id=999)
    matcher = SimpleNamespace()

    stacks = asyncio.run(
        duel_round_engine.play_duel_rounds(
            matcher,
            bot,
            3003,
            "111",
            "222",
            round_pause_sec=(0.0, 0.0),
            total_rounds=1,
        )
    )

    assert stacks is not None
    assert stacks.surrender_by == "challenger"
    assert duel_surrender.get_duel_surrender_control(3003) is None
    assert sent
    assert "举手投降" in sent[-1]
    assert "不战而胜" in sent[-1]
