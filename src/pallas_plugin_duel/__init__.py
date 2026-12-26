import re

from nonebot import get_driver, logger, on_message
from nonebot.adapters import Bot
from nonebot.adapters.onebot.v11 import (
    GroupMessageEvent,
    Message,
    MessageSegment,
    permission,
)
from nonebot.plugin import PluginMetadata
from nonebot.rule import Rule
from nonebot.typing import T_State
from packages.help.plugin_manager import is_plugin_disabled
from pallas.api.logging import format_plugin_event, register_plugin_startup_ready
from pallas.api.metadata import (
    PLUGIN_EXTRA_VERSION,
    PLUGIN_HOMEPAGE,
    PLUGIN_MENU_TEMPLATE,
    SCENE_GROUP,
    join_usage,
    usage_line,
)
from pallas.api.perm import group_message_permission_for_command
from pallas.api.platform import (
    bind_group_owned_gate,
    llm_command_tool_row,
    release_group_owned_gate_sync,
    text_matches_plugin_fanout,
)
from pallas.product.llm.knowledge.declare import knowledge_source_row

from pallas_plugin_duel import duel_penalty  # noqa: F401 — 注册惩罚消息 matcher
from pallas_plugin_duel.config import plugin_config
from pallas_plugin_duel.duel_bots import (
    duel_narrator_bot_id,
    infer_duel_defender_when_at_self_hidden,
    is_bot_qq,
    parse_duel_at_qqs,
    raw_message_has_at,
    resolve_duel_round_count,
)
from pallas_plugin_duel.duel_penalty import apply_duel_penalties, resolve_winner_loser
from pallas_plugin_duel.duel_qte import complete_duel_qte, duel_qte_exact_rule, has_qte_session
from pallas_plugin_duel.duel_round_engine import (
    begin_duel_command,
    end_duel_group,
    play_duel_rounds,
    reload_event_pools,
    try_claim_duel_message,
    try_claim_duel_user_reply,
)
from pallas_plugin_duel.duel_session import clear_duel_pair, start_duel_pair
from pallas_plugin_duel.duel_surrender import (
    can_surrender_now,
    get_duel_surrender_control,
    is_surrender_phrase,
    request_duel_surrender,
)


@get_driver().on_startup
async def _register_duel_plugin_coord() -> None:
    from pallas.api.platform_fleet_probe import register_fleet_probe
    from pallas.core.plugin_coord.duel import register_duel_coord

    from pallas_plugin_duel.arknights_ops import reload_operators_cache
    from pallas_plugin_duel.duel_bots import (
        list_group_online_bot_ids,
        list_local_fleet_bots_in_group,
    )
    from pallas_plugin_duel.duel_qte import (
        apply_cluster_qte_greeting,
        bot_qte_success_rate,
        duel_qte_blocks_greeting_user,
        pick_bot_wrong_qte_reply,
    )
    from pallas_plugin_duel.duel_session import (
        get_duel_pair,
        is_duel_paired_bot_traffic,
        should_skip_repeater_learn,
    )

    register_duel_coord(
        get_duel_pair=get_duel_pair,
        should_skip_repeater_learn=should_skip_repeater_learn,
        is_duel_paired_bot_traffic=is_duel_paired_bot_traffic,
        duel_qte_blocks_greeting_user=duel_qte_blocks_greeting_user,
        bot_qte_success_rate=bot_qte_success_rate,
        pick_bot_wrong_qte_reply=pick_bot_wrong_qte_reply,
        apply_cluster_qte_greeting=apply_cluster_qte_greeting,
        reload_operators_cache=reload_operators_cache,
    )
    register_fleet_probe(
        list_group_online_bot_ids=list_group_online_bot_ids,
        list_local_fleet_bots_in_group=list_local_fleet_bots_in_group,
    )
    register_plugin_startup_ready("duel", detail="已注册决斗坐标与舰队探测")


@get_driver().on_startup
async def _ensure_duel_arknights_resources() -> None:
    from pallas.core.shared.utils.arknights_duel_resource import (
        schedule_arknights_duel_resource_sync,
    )

    schedule_arknights_duel_resource_sync(
        sync_json=plugin_config.duel_auto_sync_operators,
        bulk_avatars=plugin_config.duel_avatar_download_on_startup,
    )


__plugin_meta__ = PluginMetadata(
    name="牛牛决斗",
    description="泰拉风味多幕决斗，支持群友、双牛与八角笼。",
    usage=join_usage(
        usage_line("牛牛决斗 @对手", "与一名对手对决；可选加幕数"),
        usage_line("牛牛决斗 @对手 1幕", "示例：指定为 1 幕"),
        usage_line("牛牛决斗 @牛A @牛B", "指定两只牛牛对决"),
        usage_line("八角笼牛", "随机两只在线牛牛；可选加幕数"),
        usage_line("八角笼牛 1幕", "示例：指定为 1 幕"),
        usage_line("决斗事件重载", "热更新剧情包与干员表"),
    ),
    type="application",
    homepage=PLUGIN_HOMEPAGE,
    supported_adapters={"~onebot.v11"},
    extra={
        "help_tag": "fun",
        "version": PLUGIN_EXTRA_VERSION,
        "menu_template": PLUGIN_MENU_TEMPLATE,
        "ingress_route": {"passive": True},
        "command_permissions": [
            {"id": "duel.duel", "label": "牛牛决斗", "default": "everyone"},
            {"id": "duel.cage", "label": "八角笼牛", "default": "everyone"},
            {
                "id": "duel.reload_events",
                "label": "决斗事件重载",
                "default": "group_moderator",
            },
        ],
        "command_limits": [
            {"id": "duel.duel", "cd_sec": 5},
            {"id": "duel.cage", "cd_sec": 5},
            {"id": "duel.reload_events", "cd_sec": 10},
        ],
        "llm_tools": [
            llm_command_tool_row(
                name="duel.cage",
                command_id="duel.cage",
                description="随机两只在线牛牛开八角笼决斗。用户要求决斗、八角笼、对战时使用。",
                parameters={"type": "object", "properties": {}},
                command_template="八角笼牛",
                hints=["决斗", "八角笼", "对战", "来场决斗"],
            ),
            llm_command_tool_row(
                name="duel.duel",
                command_id="duel.duel",
                description="与指定 QQ 决斗。需提供对手 QQ；用户明确点名决斗时使用。",
                parameters={
                    "type": "object",
                    "properties": {
                        "opponent_qq": {
                            "type": "string",
                            "description": "对手 QQ 号",
                        },
                    },
                    "required": ["opponent_qq"],
                },
                command_template="牛牛决斗 [CQ:at,qq={opponent_qq}]",
                hints=["决斗", "跟他决斗", "点名决斗"],
            ),
        ],
        "ingress_fanout": {
            "scope": "always",
            "regexes": [r"^八角笼(?:牛|斗)(?:\s*\d{1,2}\s*(?:幕|回合))?\s*$"],
        },
        "hosted_activity_ingress": {
            "plugin_key": "duel",
            "activity_namespace": "duel_group",
            "command_prefixes": [
                "牛牛决斗",
                "八角笼牛",
                "八角笼斗",
                "决斗事件重载",
                "投降",
                "认输",
                "我投降",
                "我认输",
            ],
            "always_pass_prefixes": ["牛牛决斗", "八角笼牛", "八角笼斗"],
            "session_flag": "session_pair",
            "speak_at_fleet_bot_only": True,
        },
        "menu_data": [
            {
                "func": "牛牛决斗",
                "group": "开局与模式",
                "trigger_method": "on_message",
                "trigger_scene": SCENE_GROUP,
                "trigger_condition": "牛牛决斗 @一名对手（可选加幕数，如 1幕）",
                "command_permission": "duel.duel",
                "brief_des": "与 @ 的群友多幕对决，结果可触发限时惩罚",
                "detail_des": (
                    "必须 @ 一名群成员；幕数为可选，写数字加「幕」或「回合」，例如「牛牛决斗 @对手 1幕」，"
                    "幕数从 1 起，最大幕数由配置决定，不写则使用默认幕数；按终局血量判胜负。"
                    "若主持牛牛具备群管理权限，胜负可能触发限时群名片及发言相关惩罚；时长由配置决定。"
                ),
            },
            {
                "func": "双牛决斗",
                "group": "开局与模式",
                "trigger_method": "on_message",
                "trigger_scene": SCENE_GROUP,
                "trigger_condition": "牛牛决斗 @牛A @牛B（可选加幕数）",
                "command_permission": "duel.duel",
                "brief_des": "指定两只牛牛同台对决",
                "detail_des": (
                    "必须恰好 @ 两只牛牛；幕数写法同单人决斗，例如「牛牛决斗 @牛A @牛B 1幕」。"
                    "对战期间两头牛在本群互可见消息；胜负可能影响两只牛牛的群名片及发言，惩罚期满恢复。"
                ),
            },
            {
                "func": "八角笼牛",
                "group": "开局与模式",
                "trigger_method": "on_message",
                "trigger_scene": SCENE_GROUP,
                "trigger_condition": "八角笼牛 / 八角笼斗（可选幕数，如 1幕）",
                "command_permission": "duel.cage",
                "brief_des": "随机抽两只在线牛牛对决",
                "detail_des": (
                    "「八角笼牛」与「八角笼斗」均从本群在线牛牛中随机配对，至少需要两只，无需手动 @；"
                    "可选加幕数，例如「八角笼牛 1幕」，不写则用默认场数。"
                ),
            },
            {
                "func": "决斗抢答",
                "group": "对局流程",
                "trigger_method": "on_message",
                "trigger_scene": SCENE_GROUP,
                "trigger_condition": "按幕面提示发干员名或关键词",
                "brief_des": "限时抢答影响血量",
                "detail_des": (
                    "幕面出现抢答时，在时限内发送正确干员全名或关键词可占优；"
                    "干员乱入须喊出正确名字，认错会挨技能。发错、超时同样失利。"
                    "牛牛参与时可能自动应答。"
                ),
            },
            {
                "func": "决斗投降",
                "group": "对局流程",
                "trigger_method": "on_message",
                "trigger_scene": SCENE_GROUP,
                "trigger_condition": "对局中发送 投降 / 认输 / 我投降 / 我认输",
                "brief_des": "参战者认输并结束本场决斗",
                "detail_des": (
                    "仅参战的人类玩家本人可投降，例如发送「我认输了」；发送后立即结束本场决斗，"
                    "由对手获胜并照常结算胜负惩罚。"
                    "双牛对局不可投降。"
                ),
            },
            {
                "func": "决斗事件重载",
                "group": "维护",
                "trigger_method": "on_message",
                "trigger_scene": SCENE_GROUP,
                "trigger_condition": "决斗事件重载",
                "command_permission": "duel.reload_events",
                "brief_des": "热更新泰拉剧情包与干员名单",
                "detail_des": ("立即重载 default 剧情包与干员表，并取消进行中的抢答。"),
            },
        ],
        "knowledge_sources": [
            knowledge_source_row(
                source_id="duel.faq",
                title="牛牛决斗说明",
                description="泰拉风味多幕决斗玩法",
                chunks=[
                    {
                        "title": "如何发起决斗",
                        "content": (
                            "「牛牛决斗 @对手」与一名对手对决，可选在末尾加幕数，如「牛牛决斗 @对手 1幕」；"
                            "「牛牛决斗 @牛A @牛B」指定两只牛牛；"
                            "「八角笼牛」随机抽两只在线牛牛，也可写成「八角笼牛 1幕」。"
                        ),
                        "keywords": "决斗,牛牛决斗,八角笼,怎么玩,开战",
                    },
                    {
                        "title": "抢答与幕面",
                        "content": (
                            "每幕可能出现抢答，在时限内发送正确干员全名或关键词可占优；"
                            "认错或超时会失利，牛牛也可能自动应答。"
                        ),
                        "keywords": "抢答,干员,关键词,幕,回合",
                    },
                    {
                        "title": "对局中投降",
                        "content": (
                            "决斗进行中，参战的人类玩家发送「投降」或「认输」即可立即认输，"
                            "由对手获胜并结算胜负惩罚；非参战者或双牛对局发送无效。"
                        ),
                        "keywords": "投降,认输,放弃,结束决斗",
                    },
                    {
                        "title": "事件重载",
                        "content": ("群管可发送「决斗事件重载」热更新剧情包与干员表；进行中的抢答会被取消。"),
                        "keywords": "重载,事件,剧情,干员表",
                    },
                ],
            ),
        ],
    },
)

BLOCK_LIST: list[int] = []


async def duel_plugin_disabled(bot: Bot, event: GroupMessageEvent) -> bool:
    return event.group_id in BLOCK_LIST or await is_plugin_disabled(
        "duel", event.group_id, int(event.self_id), bot=bot, event=event
    )


async def is_reload_duel_events(bot: Bot, event: GroupMessageEvent, state: T_State) -> bool:
    if await duel_plugin_disabled(bot, event):
        return False
    return event.get_plaintext().strip() == "决斗事件重载"


async def is_duel_msg(bot: Bot, event: GroupMessageEvent, state: T_State) -> bool:
    if await duel_plugin_disabled(bot, event):
        return False
    return event.get_plaintext().strip().startswith("牛牛决斗")


async def is_cage_msg(bot: Bot, event: GroupMessageEvent, state: T_State) -> bool:
    if await duel_plugin_disabled(bot, event):
        return False
    return text_matches_plugin_fanout(event.get_plaintext(), "duel")


async def is_duel_qte_msg(bot: Bot, event: GroupMessageEvent, state: T_State) -> bool:
    return not await duel_plugin_disabled(bot, event) and await duel_qte_exact_rule(bot, event, state)


async def is_duel_surrender_msg(bot: Bot, event: GroupMessageEvent, state: T_State) -> bool:
    if not is_surrender_phrase(event.get_plaintext()):
        return False
    if await duel_plugin_disabled(bot, event):
        return False
    return can_surrender_now(get_duel_surrender_control(event.group_id), event.get_user_id())


duel_msg = on_message(
    priority=3,
    block=True,
    rule=Rule(is_duel_msg),
    permission=group_message_permission_for_command("duel.duel"),
)
cage_msg = on_message(
    priority=3,
    block=True,
    rule=Rule(is_cage_msg),
    permission=group_message_permission_for_command("duel.cage"),
)
duel_qte_msg = on_message(
    priority=2,
    block=True,
    rule=Rule(is_duel_qte_msg),
    permission=permission.GROUP,
)
duel_surrender_msg = on_message(
    priority=2,
    block=True,
    rule=Rule(is_duel_surrender_msg),
    permission=permission.GROUP,
)
reload_duel_events_msg = on_message(
    priority=10,
    block=False,
    rule=Rule(is_reload_duel_events),
    permission=group_message_permission_for_command("duel.reload_events"),
)


duel_qte_msg.__pallas_event_prefilter__ = staticmethod(has_qte_session)
duel_msg.__pallas_plaintext_prefilter__ = staticmethod(lambda text: text.strip().startswith("牛牛决斗"))
cage_msg.__pallas_plaintext_prefilter__ = staticmethod(lambda text: text.strip().startswith("八角笼"))
duel_surrender_msg.__pallas_plaintext_prefilter__ = staticmethod(is_surrender_phrase)
reload_duel_events_msg.__pallas_plaintext_prefilter__ = staticmethod(lambda text: text.strip() == "决斗事件重载")


async def send_duel_user_reply(matcher, group_id: int, message: str | Message) -> None:
    if not await try_claim_duel_user_reply(group_id):
        return
    await matcher.send(message)


async def send_duel_user_reply_owned(
    matcher,
    group_id: int,
    message: str | Message,
    *,
    message_claimed: bool,
) -> bool:
    """已抢占同条群消息时直接发送，避免广播占位被协调耗时耗尽。"""
    if message_claimed or await try_claim_duel_user_reply(group_id):
        await matcher.send(message)
        return True
    return False


def duel_fight_start_message(a: str, b: str) -> Message:
    return (
        MessageSegment.text("战斗开始！")
        + MessageSegment.at(int(a))
        + MessageSegment.text(" 与 ")
        + MessageSegment.at(int(b))
        + MessageSegment.text(" 登台。")
    )


def duel_handler_is_narrator(
    event: GroupMessageEvent,
    challenger_id: str,
    defender_id: str,
    *,
    dual_bot: bool,
) -> bool:
    """非主持牛不抢跑开团、不发幕。"""
    narrator = duel_narrator_bot_id(challenger_id, defender_id, dual_bot=dual_bot)
    return narrator is None or int(event.self_id) == narrator


async def run_duel_match(
    matcher,
    bot: Bot,
    event: GroupMessageEvent,
    challenger_id: str,
    defender_id: str,
    *,
    dual_bot: bool = False,
    command_gate: str | None = None,  # "ok"：入口已 begin_duel_command
    total_rounds: int | None = None,
) -> None:
    """开团：群级占用与指令 CD；command_gate=ok 表示入口已抢占。"""
    if not duel_handler_is_narrator(event, challenger_id, defender_id, dual_bot=dual_bot):
        if command_gate == "ok":
            end_duel_group(event.group_id)
        return
    if duel_narrator_bot_id(challenger_id, defender_id, dual_bot=dual_bot) is None:
        if not await try_claim_duel_message(event):
            return

    challenger_is_bot = is_bot_qq(challenger_id)
    defender_is_bot = is_bot_qq(defender_id)
    bot_mode = dual_bot or (challenger_is_bot and defender_is_bot)

    if command_gate is None:
        gate = await begin_duel_command(event.group_id, command_id="duel.duel")
    else:
        gate = command_gate
    if gate == "busy":
        await send_duel_user_reply(matcher, event.group_id, "此群台上正有决斗未散，且待战歌落幕。")
        return
    if gate == "cooldown":
        await send_duel_user_reply(matcher, event.group_id, "博士，刚刚才开过战，稍等片刻再战。")
        return

    await bind_group_owned_gate("duel", event.group_id, int(event.self_id), gate_sec=7200)
    if bot_mode:
        await start_duel_pair(event.group_id, int(challenger_id), int(defender_id))
    logger.info(
        format_plugin_event(
            "duel_start",
            f"Bot [{event.self_id}] started a duel in group [{event.group_id}], "
            f"challenger [{challenger_id}] versus defender [{defender_id}]",
        )
    )

    try:
        stacks = await play_duel_rounds(
            matcher,
            bot,
            event.group_id,
            challenger_id,
            defender_id,
            bot_mode=bot_mode,
            challenger_is_bot=challenger_is_bot,
            defender_is_bot=defender_is_bot,
            total_rounds=total_rounds,
        )
    finally:
        release_group_owned_gate_sync("duel", event.group_id)
        end_duel_group(event.group_id)
        if bot_mode:
            await clear_duel_pair(event.group_id)

    if stacks is None:
        await send_duel_user_reply(
            matcher,
            event.group_id,
            "节庆剧目表暂时读不出来，请稍后再试。",
        )
        return

    pair = resolve_winner_loser(challenger_id, defender_id, stacks)
    logger.info(
        format_plugin_event(
            "duel_end",
            f"Bot [{event.self_id}] duel in group [{event.group_id}] ended, "
            f"challenger [{challenger_id}] versus defender [{defender_id}], winner [{pair[0] if pair else 'tie'}]",
        )
    )

    await apply_duel_penalties(
        event.group_id,
        int(event.self_id),
        challenger_id,
        defender_id,
        stacks,
        dual_bot=bot_mode,
    )


async def duel_bot_pair(
    matcher,
    bot: Bot,
    event: GroupMessageEvent,
    a: str,
    b: str,
    *,
    total_rounds: int | None = None,
) -> None:
    if a == b:
        await send_duel_user_reply(matcher, event.group_id, "博士，我就是我自己啊")
        return
    if not duel_handler_is_narrator(event, a, b, dual_bot=True):
        return
    gate = await begin_duel_command(event.group_id, command_id="duel.duel")
    if gate == "busy":
        await send_duel_user_reply(matcher, event.group_id, "此群台上正有决斗未散，且待战歌落幕。")
        return
    if gate == "cooldown":
        await send_duel_user_reply(matcher, event.group_id, "博士，刚刚才开过战，稍等片刻再战。")
        return
    try:
        await matcher.send(duel_fight_start_message(a, b))
        await run_duel_match(
            matcher,
            bot,
            event,
            a,
            b,
            dual_bot=True,
            command_gate="ok",
            total_rounds=total_rounds,
        )
    finally:
        end_duel_group(event.group_id)


async def duel(matcher, bot: Bot, event: GroupMessageEvent, state: T_State) -> None:
    total_rounds, round_err = resolve_duel_round_count(event)
    if round_err:
        await send_duel_user_reply(matcher, event.group_id, round_err)
        return

    ats = parse_duel_at_qqs(event)
    if len(ats) == 0:
        inferred = infer_duel_defender_when_at_self_hidden(event)
        if inferred:
            ats = [inferred]

    if len(ats) > 2:
        await send_duel_user_reply(matcher, event.group_id, "一次最多 @ 两位对手，请删去多余的 @ 再试。")
        return

    if len(ats) == 2:
        if not (is_bot_qq(ats[0]) and is_bot_qq(ats[1])):
            await send_duel_user_reply(
                matcher,
                event.group_id,
                "双 @ 决斗仅支持两名牛牛；人类请 @ 一名对手。",
            )
            return
        await duel_bot_pair(matcher, bot, event, ats[0], ats[1], total_rounds=total_rounds)
        return

    if len(ats) == 0:
        if raw_message_has_at(event):
            await send_duel_user_reply(matcher, event.group_id, "没有识别到有效的 @ 对象，请实际 @ 一名群友。")
            return
        if not await try_claim_duel_message(event):
            return
        logger.debug(
            "Bot [{}] declined a solo duel in group [{}] from user [{}] because no opponent was specified",
            event.self_id,
            event.group_id,
            event.user_id,
        )
        await send_duel_user_reply(matcher, event.group_id, "台上还缺一位对手，请 @ 一名群友后再开演。")
        return

    defender = ats[0]
    match = re.search(r"user_id=(\d+)", str(event.sender))
    if not match:
        await send_duel_user_reply(matcher, event.group_id, "无法识别挑战者。")
        return
    challenger = match.group(1)

    if challenger == defender:
        logger.debug(
            "Bot [{}] declined a solo duel in group [{}] from user [{}] because they challenged themselves",
            event.self_id,
            event.group_id,
            event.user_id,
        )
        await send_duel_user_reply(matcher, event.group_id, "左脚踩右脚也不能上天哦。")
        return

    if not duel_handler_is_narrator(event, challenger, defender, dual_bot=False):
        return

    await run_duel_match(matcher, bot, event, challenger, defender, total_rounds=total_rounds)


@duel_msg.handle()
async def _(bot: Bot, event: GroupMessageEvent, state: T_State) -> None:
    await duel(duel_msg, bot, event, state)


@cage_msg.handle()
async def _(bot: Bot, event: GroupMessageEvent, state: T_State) -> None:
    if event.group_id in BLOCK_LIST:
        return
    total_rounds, round_err = resolve_duel_round_count(event)
    if round_err:
        await send_duel_user_reply(cage_msg, event.group_id, round_err)
        return

    plain = (event.get_plaintext() or "").strip() or "八角笼牛"
    from pallas_plugin_duel.shard_cage import (
        cage_narrator_offline_for_reply,
        resolve_cage_duel_pair,
    )

    pair = await resolve_cage_duel_pair(bot, event, plain=plain)
    if not pair:
        if not await try_claim_duel_message(event):
            return
        await send_duel_user_reply(
            cage_msg,
            event.group_id,
            "没有另一位对手呢，博士，八角笼无法开演……",
        )
        return
    a, b = str(pair[0]), str(pair[1])
    narrator = min(int(a), int(b))
    if cage_narrator_offline_for_reply(narrator):
        if not await try_claim_duel_message(event):
            return
        await send_duel_user_reply(
            cage_msg,
            event.group_id,
            "主持牛暂未连线，八角笼改日再战。",
        )
        return
    if int(event.self_id) != narrator:
        return
    if not await try_claim_duel_message(event):
        logger.warning(
            "Duel cage message claim was lost in group [{}], narrator [{}], pair [{}]",
            event.group_id,
            narrator,
            pair,
        )
        return
    from pallas.core.platform.shard.coord.duel_group import (
        try_reclaim_orphan_duel_group,
    )

    await try_reclaim_orphan_duel_group(event.group_id)
    gate = await begin_duel_command(event.group_id, command_id="duel.cage")
    if gate == "busy":
        if not await send_duel_user_reply_owned(
            cage_msg,
            event.group_id,
            "此群台上正有决斗未散，且待战歌落幕。",
            message_claimed=True,
        ):
            logger.warning(
                "Duel cage is busy but the user reply slot was lost in group [{}], narrator [{}]",
                event.group_id,
                narrator,
            )
        return
    if gate == "cooldown":
        if not await send_duel_user_reply_owned(
            cage_msg,
            event.group_id,
            "博士，战鼓刚歇，稍待片刻再开八角笼。",
            message_claimed=True,
        ):
            logger.warning(
                "Duel cage is on cooldown but the user reply slot was lost in group [{}], narrator [{}]",
                event.group_id,
                narrator,
            )
        return
    try:
        await cage_msg.send(duel_fight_start_message(a, b))
        await run_duel_match(
            cage_msg,
            bot,
            event,
            a,
            b,
            dual_bot=True,
            command_gate="ok",
            total_rounds=total_rounds,
        )
    finally:
        end_duel_group(event.group_id)


@duel_qte_msg.handle()
async def _(bot: Bot, event: GroupMessageEvent, state: T_State) -> None:
    if event.group_id in BLOCK_LIST:
        return
    complete_duel_qte(event)


@duel_surrender_msg.handle()
async def _(bot: Bot, event: GroupMessageEvent, state: T_State) -> None:
    if event.group_id in BLOCK_LIST:
        return
    actor = request_duel_surrender(event.group_id, event.get_user_id())
    if actor is None:
        return
    logger.info(
        format_plugin_event(
            "duel_surrender",
            f"Bot [{event.self_id}] observed user [{event.get_user_id()}] surrendering a duel "
            f"in group [{event.group_id}], side [{actor}]",
        )
    )


@reload_duel_events_msg.handle()
async def _(bot: Bot, event: GroupMessageEvent, state: T_State) -> None:
    if event.group_id in BLOCK_LIST:
        return
    await reload_duel_events_msg.send(reload_event_pools())
    logger.info(
        format_plugin_event(
            "duel_reload",
            f"Bot [{event.self_id}] 在群 [{event.group_id}] 重载了决斗事件池",
        )
    )
