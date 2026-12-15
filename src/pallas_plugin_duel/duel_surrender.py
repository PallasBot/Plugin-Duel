"""决斗投降：进行中对局登记、投降信号与可中断等待。"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from typing import Any, Literal

from pallas_plugin_duel.duel_bots import is_bot_qq

Actor = Literal["challenger", "defender"]

_SURRENDER_PHRASE_RE = re.compile(r"^(?:我)?(?:投降|认输)(?:了)?[!！。.,，~～…]*$")


class DuelSurrenderError(Exception):
    """参战者投降，中断整场决斗。"""

    def __init__(self, actor: Actor) -> None:
        self.actor = actor
        super().__init__(actor)


@dataclass
class DuelSurrenderControl:
    group_id: int
    challenger_id: str
    defender_id: str
    challenger_can_surrender: bool
    defender_can_surrender: bool
    future: asyncio.Future[Actor]


_controls: dict[int, DuelSurrenderControl] = {}


def register_duel_surrender_control(
    group_id: int,
    challenger_id: str,
    defender_id: str,
    *,
    challenger_is_bot: bool = False,
    defender_is_bot: bool = False,
) -> DuelSurrenderControl:
    """登记当前群的对局，供投降消息匹配与打断等待。"""
    challenger = str(challenger_id)
    defender = str(defender_id)
    control = DuelSurrenderControl(
        group_id=int(group_id),
        challenger_id=challenger,
        defender_id=defender,
        challenger_can_surrender=not (challenger_is_bot or is_bot_qq(challenger)),
        defender_can_surrender=not (defender_is_bot or is_bot_qq(defender)),
        future=asyncio.get_running_loop().create_future(),
    )
    _controls[int(group_id)] = control
    return control


def clear_duel_surrender_control(group_id: int, control: DuelSurrenderControl | None = None) -> None:
    gid = int(group_id)
    current = _controls.get(gid)
    if current is None:
        return
    if control is not None and current is not control:
        return
    _controls.pop(gid, None)
    if not current.future.done():
        current.future.cancel()


def get_duel_surrender_control(group_id: int) -> DuelSurrenderControl | None:
    return _controls.get(int(group_id))


def is_surrender_phrase(text: str) -> bool:
    return bool(_SURRENDER_PHRASE_RE.fullmatch((text or "").strip()))


def surrender_actor_for_user(control: DuelSurrenderControl, user_id: str | int) -> Actor | None:
    uid = str(user_id)
    if control.challenger_can_surrender and uid == control.challenger_id:
        return "challenger"
    if control.defender_can_surrender and uid == control.defender_id:
        return "defender"
    return None


def can_surrender_now(control: DuelSurrenderControl | None, user_id: str | int) -> bool:
    if control is None or control.future.done():
        return False
    return surrender_actor_for_user(control, user_id) is not None


def request_duel_surrender(group_id: int, user_id: str | int) -> Actor | None:
    """登记投降并唤醒主流程；重复投降或非参战者返回 None。"""
    control = _controls.get(int(group_id))
    if control is None or control.future.done():
        return None
    actor = surrender_actor_for_user(control, user_id)
    if actor is None:
        return None
    control.future.set_result(actor)
    return actor


def completed_surrender_actor(control: DuelSurrenderControl) -> Actor | None:
    if not control.future.done() or control.future.cancelled():
        return None
    return control.future.result()


def raise_if_duel_surrendered(group_id: int) -> None:
    control = _controls.get(int(group_id))
    if control is None:
        return
    actor = completed_surrender_actor(control)
    if actor is not None:
        raise DuelSurrenderError(actor)


async def duel_sleep(group_id: int, delay: float) -> None:
    """可被投降立即打断的幕间等待。"""
    raise_if_duel_surrendered(group_id)
    if delay <= 0:
        return
    control = _controls.get(int(group_id))
    if control is None:
        await asyncio.sleep(delay)
        return
    done, _ = await asyncio.wait({control.future}, timeout=delay)
    if control.future in done:
        raise_if_duel_surrendered(group_id)


async def wait_duel_future(group_id: int, future: asyncio.Future[Any], *, timeout_sec: float) -> Any:
    """等待 QTE future；投降时取消 QTE 并抛出 DuelSurrenderError，超时抛出 TimeoutError。"""
    control = _controls.get(int(group_id))
    if control is None:
        return await asyncio.wait_for(future, timeout=timeout_sec)
    actor = completed_surrender_actor(control)
    if actor is not None:
        if not future.done():
            future.cancel()
        raise DuelSurrenderError(actor)
    done, _ = await asyncio.wait(
        {future, control.future},
        timeout=timeout_sec,
        return_when=asyncio.FIRST_COMPLETED,
    )
    if control.future in done:
        if not future.done():
            future.cancel()
        raise_if_duel_surrendered(group_id)
    if future in done:
        return future.result()
    future.cancel()
    raise TimeoutError
