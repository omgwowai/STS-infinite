"""卡牌库：所有卡牌定义都集中在这里。

每张卡：
  1. 写一个 effect 函数（接收 GameState），通过 state.deal_damage / draw /
     gain_energy / add_buff 等接口操作游戏状态。
  2. 用 register(Card(...)) 注册。

新增卡牌只要在本文件里加一个 effect 函数 + 一次 register，前端会自动看到。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from engine.cards import Card, get_card, register

if TYPE_CHECKING:
    from engine.game import GameState


# ============================================================
# 攻击牌
# ============================================================

def _strike_effect(state: "GameState") -> None:
    state.deal_damage(6)


register(
    Card(
        id="strike",
        name="打击",
        cost=1,
        type="attack",
        text="造成 6 点伤害。",
        effect=_strike_effect,
    )
)


def _quickslash_effect(state: "GameState") -> None:
    state.deal_damage(3)
    state.draw(1)


register(
    Card(
        id="quick_slash",
        name="亮剑",
        cost=0,
        type="attack",
        text="造成 3 点伤害。抽 1 张牌。",
        effect=_quickslash_effect,
    )
)


# ============================================================
# 技能牌
# ============================================================

def _clever_plan_effect(state: "GameState") -> None:
    state.gain_block(2)
    state.draw(1)


register(
    Card(
        id="clever_plan",
        name="妙计",
        cost=0,
        type="skill",
        text="获得 2 点格挡。抽 1 张牌。",
        effect=_clever_plan_effect,
    )
)


def _sacrifice_effect(state: "GameState") -> None:
    state.lose_hp(6)
    state.gain_energy(2)
    state.draw(5)
    state.exhaust_self()


register(
    Card(
        id="sacrifice",
        name="祭品",
        cost=0,
        type="skill",
        text="消耗。失去 6 点生命。获得 2 点能量。抽 5 张牌。",
        effect=_sacrifice_effect,
    )
)


def _body_slam_effect(state: "GameState") -> None:
    state.deal_damage(state.block)


register(
    Card(
        id="body_slam",
        name="全身撞击",
        cost=0,
        type="attack",
        text="造成等于你护甲值的伤害。",
        effect=_body_slam_effect,
    )
)


# ============================================================
# 状态牌 / 诅咒牌（不能被打出，也不会出现在构筑界面）
# ============================================================

def _noop(state: "GameState") -> None:
    return


register(
    Card(
        id="dazed",
        name="眩晕",
        cost=0,
        type="status",
        text="不能被打出。",
        effect=_noop,
        playable=False,
    )
)


def _reckless_charge_effect(state: "GameState") -> None:
    state.deal_damage(7)
    state.shuffle_into_draw("dazed")


register(
    Card(
        id="reckless_charge",
        name="无谋冲锋",
        cost=0,
        type="attack",
        text="造成 7 点伤害。将 1 张眩晕洗入抽牌堆。",
        effect=_reckless_charge_effect,
    )
)


def _pommel_strike_effect(state: "GameState") -> None:
    state.deal_damage(10)
    state.draw(2)


register(
    Card(
        id="pommel_strike",
        name="剑柄打击",
        cost=1,
        type="attack",
        text="造成 10 点伤害。抽 2 张牌。",
        effect=_pommel_strike_effect,
    )
)


def _burning_pact_effect(state: "GameState") -> None:
    # 出牌时选中的手牌索引存在 state._pending_target_idx
    idx = state._pending_target_idx
    if idx is not None:
        state.exhaust_from_hand(idx)
    state.draw(3)


register(
    Card(
        id="burning_pact",
        name="燃烧契约",
        cost=1,
        type="skill",
        text="消耗 1 张手牌。抽 3 张牌。",
        effect=_burning_pact_effect,
        target="hand_other",
    )
)


def _shrug_it_off_effect(state: "GameState") -> None:
    state.gain_block(8)
    state.draw(1)


register(
    Card(
        id="shrug_it_off",
        name="耸肩无视",
        cost=1,
        type="skill",
        text="获得 8 点护甲。抽 1 张牌。",
        effect=_shrug_it_off_effect,
    )
)


# ============================================================
# 新增：愤怒 / 狂野打击 / 放血 / 硬撑 / 破灭 / 狂怒 / 坚毅 / 重振精神
# ============================================================

def _anger_effect(state: "GameState") -> None:
    state.deal_damage(6)
    state.add_to_discard("anger")


register(
    Card(
        id="anger",
        name="愤怒",
        cost=0,
        type="attack",
        text="造成 6 点伤害。将 1 张愤怒加入弃牌堆。",
        effect=_anger_effect,
    )
)


def _wild_strike_effect(state: "GameState") -> None:
    state.deal_damage(12)
    state.shuffle_into_draw("dazed")


register(
    Card(
        id="wild_strike",
        name="狂野打击",
        cost=1,
        type="attack",
        text="造成 12 点伤害。将 1 张眩晕洗入抽牌堆。",
        effect=_wild_strike_effect,
    )
)


def _bloodletting_effect(state: "GameState") -> None:
    state.lose_hp(3)
    state.gain_energy(3)


register(
    Card(
        id="bloodletting",
        name="放血",
        cost=0,
        type="skill",
        text="失去 3 点生命。获得 3 点能量。",
        effect=_bloodletting_effect,
    )
)


def _entrench_effect(state: "GameState") -> None:
    state.gain_block(20)
    state.add_to_hand("dazed", 2)


register(
    Card(
        id="entrench",
        name="硬撑",
        cost=1,
        type="skill",
        text="获得 20 点护甲。将 2 张眩晕加入手牌。",
        effect=_entrench_effect,
    )
)


def _havoc_effect(state: "GameState") -> None:
    state.play_top_of_draw_and_exhaust()


register(
    Card(
        id="havoc",
        name="破灭",
        cost=0,
        type="skill",
        text="抽 1 张牌并立刻使用，随后消耗它。",
        effect=_havoc_effect,
    )
)


def _rage_effect(state: "GameState") -> None:
    from engine.cards import get_card as _get_card
    from engine.game import EVT_CARD_PLAYED

    RAGE_LAYERS = 5
    # 重置/刷新狂怒层数（多次出狂怒按 STS 习惯是叠加，这里也叠加）
    state.add_buff("rage", RAGE_LAYERS)

    if "rage" not in state._installed_card_hooks:
        state._installed_card_hooks.add("rage")

        def on_played(s: "GameState", payload):
            cid = payload.get("card_id")
            if not cid:
                return
            # 自身（rage）不触发，避免出狂怒立刻给狂怒护甲（STS 里 rage 只对其后的 attack 生效）
            if cid == "rage":
                return
            if _get_card(cid).type != "attack":
                return
            layers = s.buffs.get("rage", 0)
            if layers > 0:
                s.log_msg(f"狂怒触发：{_get_card(cid).name} 获得 {layers} 点护甲。")
                s.gain_block(layers)

        state.register_hook(EVT_CARD_PLAYED, on_played)


register(
    Card(
        id="rage",
        name="狂怒",
        cost=0,
        type="skill",
        text="获得 5 层狂怒（每次打出攻击牌时获得等量护甲）。",
        effect=_rage_effect,
    )
)


def _fortitude_effect(state: "GameState") -> None:
    idx = state._pending_target_idx
    if idx is not None:
        state.exhaust_from_hand(idx)
    state.gain_block(9)


register(
    Card(
        id="fortitude",
        name="坚毅",
        cost=1,
        type="skill",
        text="消耗 1 张手牌。获得 9 点护甲。",
        effect=_fortitude_effect,
        target="hand_other",
    )
)


def _deep_breath_effect(state: "GameState") -> None:
    # 弃牌堆为空时，_reshuffle_discard_into_draw 是 no-op（不会洗也不会 emit RESHUFFLE）。
    state._reshuffle_discard_into_draw(unmet=False)
    state.draw(2)


register(
    Card(
        id="deep_breath",
        name="深呼吸",
        cost=0,
        type="skill",
        text="将弃牌堆洗入抽牌堆，然后抽 2 张牌。",
        effect=_deep_breath_effect,
    )
)


def _impatience_can_play(state: "GameState") -> bool:
    # 当前正在结算的卡（resolving_card）已被从 hand 取出，所以这里看到的就是"剩余手牌"。
    for cid in state.hand:
        if get_card(cid).type == "attack":
            return False
    return True


def _impatience_effect(state: "GameState") -> None:
    state.draw(3)


register(
    Card(
        id="impatience",
        name="急躁",
        cost=0,
        type="skill",
        text="若手牌中没有攻击牌，抽 3 张牌。",
        effect=_impatience_effect,
        can_play=_impatience_can_play,
    )
)


def _second_wind_effect(state: "GameState") -> None:
    SW_BLOCK = 5
    n = state.exhaust_non_attacks_from_hand()
    if n > 0:
        state.gain_block(SW_BLOCK * n)


register(
    Card(
        id="second_wind",
        name="重振精神",
        cost=1,
        type="skill",
        text="消耗手里所有非攻击牌，每张消耗使你获得 5 点护甲。",
        effect=_second_wind_effect,
    )
)
