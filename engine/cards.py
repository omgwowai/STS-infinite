"""卡牌框架：Card 数据类 + 全局注册表。

具体卡牌定义请放到 engine/card_library.py，本文件不直接定义任何卡牌。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, Literal, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from engine.game import GameState  # noqa: F401

CardType = Literal["attack", "skill", "power", "status"]
# 目标类型：None=无目标；"hand_other"=出牌时再选一张手牌（不能是自己）
TargetKind = Optional[Literal["hand_other"]]


@dataclass
class Card:
    id: str
    name: str
    cost: int
    type: CardType
    text: str
    effect: Callable[["GameState"], None] = field(repr=False)
    playable: bool = True   # False 表示该牌永远不能被打出（如眩晕）
    target: TargetKind = None  # 需要选择目标的卡（如燃烧契约）
    # 状态相关的"可出"条件：返回 False 表示当前局面下该牌不可出（如急躁需要手里无攻击）。
    # None 表示无额外条件。和 playable 的区别：playable 是静态属性，can_play 看运行时状态。
    can_play: Optional[Callable[["GameState"], bool]] = field(default=None, repr=False)


CARD_REGISTRY: Dict[str, Card] = {}


def register(card: Card) -> Card:
    if card.id in CARD_REGISTRY:
        raise ValueError(f"重复注册卡牌 id: {card.id}")
    CARD_REGISTRY[card.id] = card
    return card


def get_card(card_id: str) -> Card:
    if card_id not in CARD_REGISTRY:
        raise KeyError(f"未知卡牌 id: {card_id}")
    return CARD_REGISTRY[card_id]


def list_cards() -> list[dict]:
    """构筑界面用的卡牌池：不可出的状态/诅咒类不会出现。"""
    return [
        {
            "id": c.id,
            "name": c.name,
            "cost": c.cost,
            "type": c.type,
            "text": c.text,
            "target": c.target,
        }
        for c in CARD_REGISTRY.values()
        if c.playable
    ]
