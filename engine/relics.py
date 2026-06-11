"""遗物（被动效果）。

构筑界面里可选若干"遗物"，开局通过 apply() 一次性挂钩子。
和 abilities 用同一套钩子接口（state.register_hook），只是分类与命名上区分开。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, TYPE_CHECKING

if TYPE_CHECKING:
    from engine.game import GameState


@dataclass
class Relic:
    id: str
    name: str
    text: str
    apply: Callable[["GameState"], None] = field(repr=False)


RELIC_REGISTRY: Dict[str, Relic] = {}


def register(relic: Relic) -> Relic:
    if relic.id in RELIC_REGISTRY:
        raise ValueError(f"重复注册遗物 id: {relic.id}")
    RELIC_REGISTRY[relic.id] = relic
    return relic


def get_relic(relic_id: str) -> Relic:
    if relic_id not in RELIC_REGISTRY:
        raise KeyError(f"未知遗物 id: {relic_id}")
    return RELIC_REGISTRY[relic_id]


def list_relics() -> list[dict]:
    return [{"id": r.id, "name": r.name, "text": r.text} for r in RELIC_REGISTRY.values()]


# ============================================================
# 遗物定义
# ============================================================

SUNDIAL_THRESHOLD = 3
SUNDIAL_ENERGY = 2


def _sundial_apply(state: "GameState") -> None:
    from engine.game import EVT_RESHUFFLE

    # 层数存在 relic_state 里（不是 buffs）；relic_state 也参与 hash
    state.relic_state.setdefault("sundial_counter", 0)

    def on_reshuffle(s: "GameState", payload):
        inc = 2 if payload.get("unmet") else 1
        cur = s.relic_state.get("sundial_counter", 0) + inc
        s.log_msg(f"日晷：+{inc} 层（当前 {cur}/{SUNDIAL_THRESHOLD}）。")
        # 每攒满一次阈值就给一次能量
        gained = 0
        while cur >= SUNDIAL_THRESHOLD:
            cur -= SUNDIAL_THRESHOLD
            gained += 1
        s.relic_state["sundial_counter"] = cur
        if gained:
            s.gain_energy(SUNDIAL_ENERGY * gained)
            s.log_msg(f"日晷：达到阈值，获得 {SUNDIAL_ENERGY * gained} 点能量，层数清零（剩 {cur}）。")

    state.register_hook(EVT_RESHUFFLE, on_reshuffle)


register(
    Relic(
        id="sundial",
        name="日晷",
        text="每次牌堆洗混时叠 1 层。每攒满 3 层获得 2 点能量，层数清零。",
        apply=_sundial_apply,
    )
)


# ---- 算盘：每次洗牌获得 6 格挡（unmet 时双倍） ----

ABACUS_BLOCK = 6


def _abacus_apply(state: "GameState") -> None:
    from engine.game import EVT_RESHUFFLE

    def on_reshuffle(s: "GameState", payload):
        n = 2 if payload.get("unmet") else 1
        gained = ABACUS_BLOCK * n
        s.log_msg(f"算盘触发：获得 {gained} 点护甲。")
        s.gain_block(gained)

    state.register_hook(EVT_RESHUFFLE, on_reshuffle)


register(
    Relic(
        id="abacus",
        name="算盘",
        text=f"每次牌堆洗混时获得 {ABACUS_BLOCK} 点护甲。",
        apply=_abacus_apply,
    )
)


# ---- 陀螺：手牌为空时抽 1 张（PLAY_SETTLED 低优先级触发） ----

def _spinning_top_apply(state: "GameState") -> None:
    from engine.game import EVT_PLAY_SETTLED

    def on_settled(s: "GameState", payload):
        if not s.hand and (s.draw_pile or s.discard_pile):
            s.log_msg("陀螺触发：手牌为空，将「抽 1 张」加入结算队列。")
            s._queue.append({"kind": "draw", "n": 1})

    state.register_hook(EVT_PLAY_SETTLED, on_settled)


register(
    Relic(
        id="spinning_top",
        name="陀螺",
        text="若手牌为空，则抽 1 张牌。",
        apply=_spinning_top_apply,
    )
)


# ---- 卡戎之灰：每次有牌被消耗时造成 3 点伤害 ----

CHARON_DAMAGE = 3


def _charons_ashes_apply(state: "GameState") -> None:
    from engine.game import EVT_CARD_RESOLVED

    def on_resolved(s: "GameState", payload):
        if payload.get("destination") == "exhaust":
            s.log_msg(f"卡戎之灰触发：造成 {CHARON_DAMAGE} 点伤害。")
            s.deal_damage(CHARON_DAMAGE)

    state.register_hook(EVT_CARD_RESOLVED, on_resolved)


register(
    Relic(
        id="charons_ashes",
        name="卡戎之灰",
        text=f"每次有牌被消耗，造成 {CHARON_DAMAGE} 点伤害。",
        apply=_charons_ashes_apply,
    )
)
