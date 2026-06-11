"""能力（开局自带的被动）。

构筑界面里可选若干"能力"，开局通过 apply() 一次性生效。
能力的具体逻辑用钩子（state.register_hook）挂到对应事件上。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, TYPE_CHECKING

if TYPE_CHECKING:
    from engine.game import GameState


@dataclass
class Ability:
    id: str
    name: str
    text: str
    apply: Callable[["GameState"], None] = field(repr=False)


ABILITY_REGISTRY: Dict[str, Ability] = {}


def register(ability: Ability) -> Ability:
    if ability.id in ABILITY_REGISTRY:
        raise ValueError(f"重复注册能力 id: {ability.id}")
    ABILITY_REGISTRY[ability.id] = ability
    return ability


def get_ability(ability_id: str) -> Ability:
    if ability_id not in ABILITY_REGISTRY:
        raise KeyError(f"未知能力 id: {ability_id}")
    return ABILITY_REGISTRY[ability_id]


def list_abilities() -> list[dict]:
    return [{"id": a.id, "name": a.name, "text": a.text} for a in ABILITY_REGISTRY.values()]


# ============================================================
# 能力定义
# ============================================================

EVOLVE_DRAW = 2


def _evolve_apply(state: "GameState") -> None:
    from engine.cards import get_card
    from engine.game import EVT_CARD_DRAWN

    def on_drawn(s: "GameState", payload):
        cid = payload["card_id"]
        if get_card(cid).type == "status":
            s._queue.append({"kind": "draw", "n": EVOLVE_DRAW})
            s.log_msg(
                f"进化触发：抽到状态牌「{get_card(cid).name}」，"
                f"将「抽 {EVOLVE_DRAW} 张」加入结算队列。"
            )

    state.register_hook(EVT_CARD_DRAWN, on_drawn)


register(
    Ability(
        id="evolve",
        name="进化",
        text="每次抽到状态牌时，额外抽 2 张牌。",
        apply=_evolve_apply,
    )
)


def _dark_embrace_apply(state: "GameState") -> None:
    from engine.game import EVT_CARD_RESOLVED

    def on_resolved(s: "GameState", payload):
        if payload.get("destination") == "exhaust":
            s._queue.append({"kind": "draw", "n": 1})
            s.log_msg("黑暗之拥触发：将「抽 1 张」加入结算队列。")

    state.register_hook(EVT_CARD_RESOLVED, on_resolved)


register(
    Ability(
        id="dark_embrace",
        name="黑暗之拥",
        text="每当有卡牌被消耗，抽 1 张牌。",
        apply=_dark_embrace_apply,
    )
)


def _feel_no_pain_apply(state: "GameState") -> None:
    from engine.game import EVT_CARD_RESOLVED

    FNP_BLOCK = 4

    def on_resolved(s: "GameState", payload):
        if payload.get("destination") == "exhaust":
            s.gain_block(FNP_BLOCK)
            s.log_msg(f"无惧疼痛触发：获得 {FNP_BLOCK} 点护甲。")

    state.register_hook(EVT_CARD_RESOLVED, on_resolved)


register(
    Ability(
        id="feel_no_pain",
        name="无惧疼痛",
        text="每当有卡牌被消耗，获得 4 点护甲。",
        apply=_feel_no_pain_apply,
    )
)


def _juggernaut_apply(state: "GameState") -> None:
    from engine.game import EVT_BLOCK_GAINED

    JUG_DAMAGE = 5

    def on_block(s: "GameState", payload):
        s.log_msg(f"势不可挡触发：造成 {JUG_DAMAGE} 点伤害。")
        s.deal_damage(JUG_DAMAGE)

    state.register_hook(EVT_BLOCK_GAINED, on_block)


register(
    Ability(
        id="juggernaut",
        name="势不可挡",
        text="每当获得护甲，造成 5 点伤害。",
        apply=_juggernaut_apply,
    )
)
