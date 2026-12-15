from types import SimpleNamespace
from unittest.mock import AsyncMock

import nonebot

nonebot.init()


def test_parse_duel_at_qqs_ignores_non_numeric_target() -> None:
    from pallas_plugin_duel.duel_bots import parse_duel_at_qqs

    event = SimpleNamespace(
        message=[
            SimpleNamespace(type="at", data={"qq": "啥比牛子"}),
            SimpleNamespace(type="at", data={"qq": "3023094357"}),
        ],
        raw_message="牛牛决斗 [CQ:at,qq=啥比牛子]",
    )

    assert parse_duel_at_qqs(event) == ["3023094357"]


def test_round_count_error_gives_copyable_range() -> None:
    from pallas_plugin_duel import duel_bots
    from pallas_plugin_duel.config import plugin_config

    event = SimpleNamespace(get_plaintext=lambda: "牛牛决斗 @1 99幕")

    rounds, error = duel_bots.resolve_duel_round_count(event)

    assert rounds == plugin_config.duel_total_rounds
    assert error == f"博士，幕数只能在 1～{plugin_config.duel_player_rounds_max} 之间，例如「1幕」。"


def test_duel_qte_replies_are_not_forced_to_the_host_bot() -> None:
    from pallas_plugin_duel import __plugin_meta__

    ingress = __plugin_meta__.extra["hosted_activity_ingress"]
    assert ingress["speak_at_fleet_bot_only"] is True
    assert __plugin_meta__.extra["ingress_route"]["passive"] is True


def test_list_group_online_bot_ids_stops_on_fleet_probe_timeout(monkeypatch) -> None:
    import asyncio

    from pallas_plugin_duel import duel_bots

    duel_bots.clear_group_online_cache()
    monkeypatch.setattr(duel_bots, "resolve_shard_group_online_bot_ids", AsyncMock(side_effect=TimeoutError))

    assert asyncio.run(duel_bots.list_group_online_bot_ids(1)) == []


def test_list_local_fleet_bots_in_group_does_not_hang_on_member_list(monkeypatch) -> None:
    import asyncio

    from pallas.api import platform

    from pallas_plugin_duel import duel_bots

    class FakeBot:
        async def get_group_member_list(self, **_kwargs):
            await asyncio.sleep(60)

    monkeypatch.setattr(platform, "get_catalog_bot_ids", lambda: {1, 2})
    monkeypatch.setattr(duel_bots, "get_bots", lambda: {"1": FakeBot()})
    monkeypatch.setattr(duel_bots, "probe_fleet_bots_in_group", AsyncMock(return_value=[]))

    result = asyncio.run(duel_bots.list_local_fleet_bots_in_group(123))
    assert result == []


def test_unified_resolver_prefers_recent_local_observations(monkeypatch) -> None:
    import asyncio

    from pallas.api import platform

    from pallas_plugin_duel import duel_bots

    class FakeBot:
        async def get_group_member_list(self, **_kwargs):
            raise AssertionError("member list should not be queried when local observation exists")

    monkeypatch.setattr(platform, "get_catalog_bot_ids", lambda: {1, 2})
    monkeypatch.setattr(duel_bots, "get_bots", lambda: {"1": FakeBot()})
    local = [1]
    monkeypatch.setattr(duel_bots, "resolve_local_connected_bots_in_group", AsyncMock(return_value=local))
    probe = AsyncMock(side_effect=AssertionError("full probe should not run"))
    monkeypatch.setattr(duel_bots, "probe_fleet_bots_in_group", probe)

    assert asyncio.run(duel_bots.resolve_unified_group_online_bot_ids(123)) == local
    probe.assert_not_awaited()
