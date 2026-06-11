from __future__ import annotations

import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from engine.abilities import get_ability
from engine.cards import Card, get_card
from engine.relics import get_relic

# 事件名常量
EVT_CARD_DRAWN = "card_drawn"            # payload: {"card_id": str}
EVT_CARD_PLAYED = "card_played"          # payload: {"card_id": str}（出牌扣完费、effect 执行前）
EVT_CARD_RESOLVED = "card_resolved"      # payload: {"card_id": str, "destination": str}（已归位）
EVT_TURN_START = "turn_start"            # payload: {}
EVT_DAMAGE_DEALT = "damage_dealt"        # payload: {"amount": int}
EVT_RESHUFFLE = "reshuffle"              # payload: {"unmet": bool}（unmet=True：这次抽牌请求 N>draw+discard）
EVT_PLAY_SETTLED = "play_settled"        # payload: {}（一次 play() 的主队列已 drain 完，是"低优先级"被动的触发点，例如陀螺）
EVT_BLOCK_GAINED = "block_gained"        # payload: {"amount": int}（每次 gain_block 实际增加 amount>0 后 emit）


@dataclass
class GameState:
    draw_pile: List[str] = field(default_factory=list)
    hand: List[str] = field(default_factory=list)
    discard_pile: List[str] = field(default_factory=list)

    energy: int = 0
    max_energy: int = 4
    max_hand_size: int = 10
    initial_deck: List[str] = field(default_factory=list)

    hp: int = 80
    max_hp: int = 80
    block: int = 0

    buffs: Dict[str, int] = field(default_factory=dict)

    # 已装备的能力 / 遗物 id 列表（仅用于展示）
    active_abilities: List[str] = field(default_factory=list)
    active_relics: List[str] = field(default_factory=list)
    # 遗物的可叠层状态（如日晷层数），与 buffs 分开
    relic_state: Dict[str, int] = field(default_factory=dict)

    damage_dealt: int = 0
    log: List[str] = field(default_factory=list)

    # currently resolving card id (not present in any pile during effect)
    resolving_card: Optional[str] = None
    # set by effects (e.g. 祭品) to make the resolving card vanish instead of discard
    _exhaust_current: bool = False
    # 出牌时玩家选择的目标手牌索引（hand 中、不含正在结算的本张）；effect 内通过它定位目标
    _pending_target_idx: Optional[int] = None
    exhausted_count: int = 0
    # 结算队列：每个元素形如 {"kind": "draw", "n": 5}。
    # 卡牌的 effect 直接修改状态；遗物/能力等被动触发的"待结算事件"放进这个队列，
    # 在"眼下的事情"（当前 effect / 当前队列项）结算完后再依次处理。
    _queue: List[Dict] = field(default_factory=list)

    # 已挂载的"卡牌级"一次性 hook（防止反复出同一张能力型卡导致 hook 多次注册）
    _installed_card_hooks: set = field(default_factory=set)

    # 事件钩子：listeners[event_name] -> [callback(state, payload), ...]
    # 通过 register_hook(event, fn) 注册，能力 / 遗物 / 卡牌 buff 都用同一套接口
    listeners: Dict[str, List[Callable[["GameState", Dict[str, Any]], None]]] = field(
        default_factory=lambda: defaultdict(list)
    )

    # 状态历史：以"必须完全一致的部分"（牌堆/手牌/弃牌堆计数）为桶 key，
    # 桶里存若干 (monotone_snapshot, damage_dealt) 记录。
    # 判无限时：在同桶里找一条"被当前 dominate"且 damage 严格更小的记录。
    state_history: Dict[Tuple, List[Tuple[Dict[str, Any], int, int]]] = field(default_factory=dict)

    status: str = "playing"  # playing / won / lost
    message: str = ""
    mode: str = "normal"  # normal / heart
    score: Optional[int] = None  # 仅在 status=won 时设置
    # 主动出牌历史（每次 play() 调用追加一项，havoc 内部嵌套结算的牌不计入）；
    # 用于在判赢时回溯本次循环用了哪些卡（=无限组件）
    _play_log: List[str] = field(default_factory=list)
    # 仅在 status=won 时设置：循环中按出牌顺序使用的卡（含重复）；同时收录循环期间被触发的能力/遗物
    infinite_components: Optional[List[Dict[str, str]]] = None
    # 触发日志：每条 = (kind, id)，kind ∈ {"card","ability","relic"}；与 _play_log 是不同维度
    _trigger_log: List[tuple] = field(default_factory=list)
    # 当前正在 apply 的能力/遗物（kind, id），用于 register_hook 自动包装回调以记录触发
    _installing: Optional[tuple] = None

    rng: random.Random = field(default_factory=random.Random, repr=False)

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------
    def start(
        self,
        deck: List[str],
        seed: Optional[int] = None,
        abilities: Optional[List[str]] = None,
        relics: Optional[List[str]] = None,
        mode: str = "normal",
    ) -> None:
        if seed is not None:
            self.rng = random.Random(seed)
        self.initial_deck = list(deck)
        self.draw_pile = list(deck)
        self.hand = []
        self.discard_pile = []
        self.energy = self.max_energy
        self.hp = self.max_hp
        self.block = 0
        self.buffs = {}
        self.active_abilities = []
        self.active_relics = []
        self.relic_state = {}
        self.damage_dealt = 0
        self.log = []
        self.resolving_card = None
        self._exhaust_current = False
        self._pending_target_idx = None
        self.exhausted_count = 0
        self._queue = []
        self._installed_card_hooks = set()
        self.listeners = defaultdict(list)
        self.state_history = {}
        self.status = "playing"
        self.message = ""
        self.mode = mode
        self.score = None
        self._play_log = []
        self.infinite_components = None
        self._trigger_log = []
        self._installing = None

        self._shuffle_draw_pile()

        # 心脏反伤的执行点直接硬编码在 play() 里（effect 结算完之后），
        # 这样卡 effect / 卡的钩子（如狂怒）产出的 block 能先到位再被吃。

        for rid in relics or []:
            r = get_relic(rid)
            self.active_relics.append(rid)
            self._installing = ("relic", rid)
            try:
                r.apply(self)
            finally:
                self._installing = None
            self.log_msg(f"获得遗物：{r.name}")

        for aid in abilities or []:
            ab = get_ability(aid)
            self.active_abilities.append(aid)
            self._installing = ("ability", aid)
            try:
                ab.apply(self)
            finally:
                self._installing = None
            self.log_msg(f"获得能力：{ab.name}")

        self.emit(EVT_TURN_START, {})
        self.log_msg(f"回合开始，洗牌后抽 5 张。能量 {self.energy}/{self.max_energy}")
        self._do_draw(5)
        # 开局抽 5 中触发的进化等延迟任务（队列里）也要消费
        self._settle_until_stable()

        self._record_state()
        self._check_loss()

    # ------------------------------------------------------------------
    # Hook system
    # ------------------------------------------------------------------
    def register_hook(
        self,
        event: str,
        callback: Callable[["GameState", Dict[str, Any]], None],
    ) -> None:
        """注册一个事件监听器。能力/遗物/卡牌 buff 都用这个接口接事件。

        callback 通常是把"待结算的副作用"放进 self._queue，或直接修改状态。
        callback 可能在 effect 执行中或 _drain_queue 中被调用，
        副作用 enqueue 后会按 FIFO 在合适时机结算。

        如果当前在 apply 一个能力/遗物（self._installing 非空），自动包装回调：
        每次触发时把 ("ability"|"relic", id) 追加到 _trigger_log，用于"无限组件"统计。
        """
        if self._installing is not None:
            kind, owner_id = self._installing
            inner = callback

            def wrapped(s: "GameState", payload):
                # 用回调前后的"行为指纹"判断它是否真触发了：
                # 改了 block/hp/energy/buffs/relic_state/_queue 长度任一即记一次。
                before = (
                    s.block, s.hp, s.energy,
                    tuple(sorted(s.buffs.items())),
                    tuple(sorted(s.relic_state.items())),
                    len(s._queue),
                    s.damage_dealt,
                )
                inner(s, payload)
                after = (
                    s.block, s.hp, s.energy,
                    tuple(sorted(s.buffs.items())),
                    tuple(sorted(s.relic_state.items())),
                    len(s._queue),
                    s.damage_dealt,
                )
                if before != after:
                    s._trigger_log.append((kind, owner_id))

            self.listeners[event].append(wrapped)
        else:
            self.listeners[event].append(callback)

    def emit(self, event: str, payload: Optional[Dict[str, Any]] = None) -> None:
        """触发一个事件，依次调用所有 listener。"""
        if payload is None:
            payload = {}
        for cb in list(self.listeners.get(event, ())):
            cb(self, payload)

    # ------------------------------------------------------------------
    # Pile manipulation
    # ------------------------------------------------------------------
    def _shuffle_draw_pile(self) -> None:
        self.rng.shuffle(self.draw_pile)

    def _reshuffle_discard_into_draw(self, unmet: bool = False) -> None:
        if not self.discard_pile:
            return
        self.draw_pile.extend(self.discard_pile)
        self.discard_pile = []
        self._shuffle_draw_pile()
        self.log_msg("抽牌堆空，洗弃牌堆作为新抽牌堆。")
        self.emit(EVT_RESHUFFLE, {"unmet": unmet})

    def draw(self, n: int) -> None:
        """卡牌效果直接调用的抽牌：立即执行（同步）。

        这条路径用于卡牌 effect 里"自己想要抽 n 张"——
        此时该卡还在 resolving 槽里（不在任何牌堆中），所以不会被洗回来。

        触发器（如进化、黑暗之拥）想"延迟到当前卡完全归位后再抽"的情况，
        应直接把任务追加到 self._queue，而不是调用 self.draw()。
        """
        if n <= 0:
            return
        self._do_draw(n)

    def _drain_queue(self) -> None:
        """把队列里所有任务依次结算完毕。"""
        while self._queue:
            task = self._queue.pop(0)
            if task["kind"] == "draw":
                self._do_draw(task["n"])
            else:
                raise RuntimeError(f"未知队列任务：{task}")

    def _settle_until_stable(self) -> None:
        """drain → emit PLAY_SETTLED（低优先级被动）→ 若又有任务继续 drain，循环到稳定。

        陀螺这种"手牌为空再抽 1"属于最低优先级被动：要等所有正常结算完
        （例如最后一张牌的"抽 1"已经执行）才判断；但它自身又可能继续触发
        进化等连锁，所以仍要回到队列处理流程。设个上限避免病态死循环。
        """
        for _ in range(64):
            self._drain_queue()
            before = (len(self._queue), len(self.hand), len(self.draw_pile), len(self.discard_pile))
            self.emit(EVT_PLAY_SETTLED, {})
            after = (len(self._queue), len(self.hand), len(self.draw_pile), len(self.discard_pile))
            if not self._queue and before == after:
                return
        raise RuntimeError("settle 循环未在 64 轮内收敛，疑似无限触发链。")

    def _do_draw(self, n: int) -> None:
        # 日晷潜规则用：本次任务一开始时，"想抽的 n" 是否严格 > 当前 draw+discard
        unmet_at_start = n > (len(self.draw_pile) + len(self.discard_pile))
        triggered_reshuffle = False

        drawn = 0
        skipped_full = 0
        drawn_ids: List[str] = []
        for _ in range(n):
            if len(self.hand) >= self.max_hand_size:
                skipped_full += 1
                continue
            if not self.draw_pile:
                if not triggered_reshuffle:
                    self._reshuffle_discard_into_draw(unmet=unmet_at_start)
                    triggered_reshuffle = True
                else:
                    # 已经洗过一次，弃牌堆还是空，确实没牌可抽
                    break
            if not self.draw_pile:
                break
            card_id = self.draw_pile.pop()
            self.hand.append(card_id)
            drawn_ids.append(card_id)
            drawn += 1
        if drawn:
            names = ", ".join(get_card(cid).name for cid in drawn_ids)
            self.log_msg(f"抽到 {drawn} 张：{names}")
        if skipped_full:
            self.log_msg(f"手牌已满（{self.max_hand_size}），未抽 {skipped_full} 张。")

        # 逐张发"抽到了一张牌"事件；监听者（如进化）按需把待结算副作用 enqueue
        for cid in drawn_ids:
            self.emit(EVT_CARD_DRAWN, {"card_id": cid})

    # ------------------------------------------------------------------
    # Playing cards
    # ------------------------------------------------------------------
    def play(self, hand_idx: int, target_idx: Optional[int] = None) -> None:
        if self.status == "lost":
            raise RuntimeError("游戏已结束（失败），无法继续出牌。")
        if hand_idx < 0 or hand_idx >= len(self.hand):
            raise IndexError("手牌索引越界。")

        card_id = self.hand[hand_idx]
        card = get_card(card_id)

        if not card.playable:
            raise RuntimeError(f"{card.name} 不能被打出。")
        if card.cost > self.energy:
            raise RuntimeError(
                f"能量不足：需要 {card.cost}，当前 {self.energy}。"
            )
        if card.can_play is not None and not card.can_play(self):
            raise RuntimeError(f"{card.name} 当前不满足出牌条件。")

        # 目标校验
        if card.target == "hand_other":
            if len(self.hand) < 2:
                raise RuntimeError(f"{card.name} 需要选择另一张手牌作为目标，手里没有别的牌。")
            if target_idx is None:
                raise RuntimeError(f"{card.name} 需要选择目标手牌。")
            if target_idx == hand_idx:
                raise RuntimeError("不能选自己作为目标。")
            if target_idx < 0 or target_idx >= len(self.hand):
                raise IndexError("目标手牌索引越界。")
        elif target_idx is not None:
            raise RuntimeError(f"{card.name} 不需要目标。")

        # Move out of hand into "resolving" slot
        # 注意：先 pop 本张，目标的索引可能变化
        self.hand.pop(hand_idx)
        if card.target == "hand_other":
            # 如果目标在本张之后，pop 本张后它的下标 -1
            self._pending_target_idx = (
                target_idx - 1 if target_idx > hand_idx else target_idx
            )
        else:
            self._pending_target_idx = None
        self.resolving_card = card_id
        self._exhaust_current = False
        self.energy -= card.cost
        self._play_log.append(card_id)
        self.log_msg(
            f"出牌：{card.name}（{card.cost}费）。剩余能量 {self.energy}。"
        )
        self.emit(EVT_CARD_PLAYED, {"card_id": card_id})

        # Resolve effect (may draw cards; the currently resolving card is NOT
        # in any pile, so reshuffles cannot include it.)
        card.effect(self)

        # 心脏反伤：在 effect 结算完之后立刻发生。
        # 这样卡本身的 effect 以及 effect 路径上 emit 的钩子（如狂怒在 PLAYED 时 +block）
        # 都已经把 block 加好，反伤先扣 block 再扣 hp。
        if self.mode == "heart" and self.status != "lost":
            HEART_DAMAGE = 2
            self.log_msg(f"心脏反击：对你造成 {HEART_DAMAGE} 点伤害。")
            self.take_damage(HEART_DAMAGE)

        # After resolution: where does the card go?
        if self._exhaust_current:
            destination = "exhaust"
            self.exhausted_count += 1
            self.log_msg(f"{card.name} 被消耗，彻底移出战斗。")
        elif card.type == "power":
            destination = "power"
            self.log_msg(f"{card.name} 作为能力生效，移出战斗。")
        else:
            destination = "discard"
            self.discard_pile.append(card_id)

        self.resolving_card = None
        self._exhaust_current = False
        self._pending_target_idx = None
        self.emit(EVT_CARD_RESOLVED, {"card_id": card_id, "destination": destination})

        # 当前牌已经归位，再统一消费结算队列里的延迟任务（如进化补抽）；
        # 然后 emit 低优先级的 PLAY_SETTLED（如陀螺），它可能再追加任务，
        # 因此循环 drain 到稳定。
        self._settle_until_stable()

        # Record state and check for infinite / loss
        if not self._check_infinite_and_record():
            self._check_loss()

    # ------------------------------------------------------------------
    # Effects API (called from card effect functions)
    # ------------------------------------------------------------------
    def deal_damage(self, amount: int) -> None:
        if amount <= 0:
            return
        self.damage_dealt += amount
        self.log_msg(f"对木桩造成 {amount} 点伤害（累计 {self.damage_dealt}）。")
        self.emit(EVT_DAMAGE_DEALT, {"amount": amount})

    def gain_energy(self, amount: int) -> None:
        self.energy += amount
        self.log_msg(f"获得 {amount} 点能量。当前能量 {self.energy}。")

    def gain_block(self, amount: int) -> None:
        if amount <= 0:
            return
        self.block += amount
        self.log_msg(f"获得 {amount} 点格挡（当前 {self.block}）。")
        self.emit(EVT_BLOCK_GAINED, {"amount": amount})

    def lose_hp(self, amount: int) -> None:
        """直接失去生命（无视护甲，如祭品）。"""
        if amount <= 0:
            return
        self.hp = max(0, self.hp - amount)
        self.log_msg(f"失去 {amount} 点生命（剩余 {self.hp}/{self.max_hp}）。")
        if self.hp == 0:
            self._lose("生命归零，战斗失败。")

    def take_damage(self, amount: int) -> None:
        """受到伤害：先扣护甲，溢出再扣生命。"""
        if amount <= 0:
            return
        absorbed = min(self.block, amount)
        self.block -= absorbed
        remain = amount - absorbed
        if absorbed:
            self.log_msg(f"受到 {amount} 点伤害，{absorbed} 被护甲吸收（剩余护甲 {self.block}）。")
        if remain:
            self.hp = max(0, self.hp - remain)
            self.log_msg(f"受到 {remain} 点伤害穿透护甲（剩余 {self.hp}/{self.max_hp}）。")
            if self.hp == 0:
                self._lose("生命归零，战斗失败。")

    def exhaust_self(self) -> None:
        """卡牌效果中调用：让本张正在结算的牌结算后被消耗。"""
        self._exhaust_current = True

    def exhaust_from_hand(self, idx: int) -> None:
        """卡牌效果中调用：把手牌里第 idx 张牌当场消耗（不算本张归位事件）。

        会触发 EVT_CARD_RESOLVED(destination=exhaust)，让黑暗之拥/无惧疼痛等
        监听消耗的钩子正常 fire。
        """
        if idx < 0 or idx >= len(self.hand):
            raise IndexError("exhaust_from_hand: 索引越界。")
        cid = self.hand.pop(idx)
        self.exhausted_count += 1
        self.log_msg(f"消耗手牌：{get_card(cid).name}。")
        self.emit(EVT_CARD_RESOLVED, {"card_id": cid, "destination": "exhaust"})

    def shuffle_into_draw(self, card_id: str) -> None:
        """把一张牌随机洗入抽牌堆。"""
        self.draw_pile.append(card_id)
        self._shuffle_draw_pile()
        self.log_msg(f"将 1 张「{get_card(card_id).name}」洗入抽牌堆。")

    def add_to_discard(self, card_id: str) -> None:
        """直接在弃牌堆塞一张。"""
        self.discard_pile.append(card_id)
        self.log_msg(f"将 1 张「{get_card(card_id).name}」加入弃牌堆。")

    def add_to_hand(self, card_id: str, count: int = 1) -> int:
        """把若干张某牌加入手牌；超过上限的部分塞不进，返回实际加入数。"""
        added = 0
        for _ in range(count):
            if len(self.hand) >= self.max_hand_size:
                self.log_msg(
                    f"手牌已满（{self.max_hand_size}），「{get_card(card_id).name}」未加入。"
                )
                break
            self.hand.append(card_id)
            added += 1
        if added:
            self.log_msg(f"将 {added} 张「{get_card(card_id).name}」加入手牌。")
        return added

    def exhaust_non_attacks_from_hand(self) -> int:
        """消耗所有非 attack 类型的手牌（status 也算非攻击）。返回消耗张数。

        触发 EVT_CARD_RESOLVED(destination=exhaust) 让黑暗之拥/无惧疼痛等正常 fire。
        """
        # 倒序遍历以便边删边算
        ids_to_exhaust = [(i, cid) for i, cid in enumerate(self.hand) if get_card(cid).type != "attack"]
        if not ids_to_exhaust:
            return 0
        # 直接重建手牌
        self.hand = [cid for cid in self.hand if get_card(cid).type == "attack"]
        for _, cid in ids_to_exhaust:
            self.exhausted_count += 1
            self.log_msg(f"消耗手牌：{get_card(cid).name}。")
            self.emit(EVT_CARD_RESOLVED, {"card_id": cid, "destination": "exhaust"})
        return len(ids_to_exhaust)

    def play_top_of_draw_and_exhaust(self) -> None:
        """从抽牌堆顶抽一张并立刻使用，然后消耗（破灭专用）。

        - 不扣能量、不校验 cost / playable。
        - 仍 emit EVT_CARD_PLAYED 和 EVT_CARD_RESOLVED(destination=exhaust)。
        - 抽不到牌（堆+弃都空）时什么都不做。
        - 注意：执行期间会临时占用 resolving_card 槽（"嵌套结算"），结束后恢复原槽。
        """
        # 取一张牌（必要时洗牌）
        if not self.draw_pile:
            self._reshuffle_discard_into_draw(unmet=False)
        if not self.draw_pile:
            self.log_msg("抽牌堆与弃牌堆都为空，破灭无牌可使用。")
            return
        cid = self.draw_pile.pop()
        c = get_card(cid)
        self.log_msg(f"破灭：抽到「{c.name}」并立刻使用，随后消耗。")

        # 嵌套结算：保存外层 resolving_card / _exhaust_current，临时让本张占据
        outer_resolving = self.resolving_card
        outer_exhaust = self._exhaust_current
        self.resolving_card = cid
        self._exhaust_current = False
        self._play_log.append(cid)
        self.emit(EVT_CARD_PLAYED, {"card_id": cid})
        try:
            c.effect(self)
        finally:
            # 不管 effect 自己有没有要求 exhaust，破灭里都强制消耗
            self.resolving_card = outer_resolving
            self._exhaust_current = outer_exhaust
        self.exhausted_count += 1
        self.log_msg(f"{c.name} 被消耗（破灭强制）。")
        self.emit(EVT_CARD_RESOLVED, {"card_id": cid, "destination": "exhaust"})

    def add_buff(self, name: str, value: int = 1) -> None:
        self.buffs[name] = self.buffs.get(name, 0) + value
        self.log_msg(f"获得 buff：{name} +{value}（当前 {self.buffs[name]}）。")

    # ------------------------------------------------------------------
    # State hashing & infinite detection
    # ------------------------------------------------------------------
    def _exact_key(self) -> Tuple:
        """必须完全一致的部分：三个牌区的牌计数。"""
        return (
            tuple(sorted(Counter(self.draw_pile).items())),
            tuple(sorted(Counter(self.hand).items())),
            tuple(sorted(Counter(self.discard_pile).items())),
        )

    def _monotone_snapshot(self) -> Dict[str, Any]:
        """单调维度：当前 >= 历史 即视为"不更差"。

        生命、护甲、能量、buff 各层数、relic_state 各层数都属于这一类。
        """
        return {
            "hp": self.hp,
            "block": self.block,
            "energy": self.energy,
            "buffs": dict(self.buffs),
            "relic_state": dict(self.relic_state),
        }

    def _dominates(self, prev: Dict[str, Any]) -> bool:
        """当前在所有单调维度上都 >= prev 才算支配。

        缺失的 key 视为 0（buff/relic 层数没记录就当 0）。
        """
        cur = self._monotone_snapshot()
        if cur["hp"] < prev["hp"]:
            return False
        if cur["block"] < prev["block"]:
            return False
        if cur["energy"] < prev["energy"]:
            return False
        for k, v in prev["buffs"].items():
            if cur["buffs"].get(k, 0) < v:
                return False
        for k, v in prev["relic_state"].items():
            if cur["relic_state"].get(k, 0) < v:
                return False
        return True

    def _record_state(self) -> None:
        key = self._exact_key()
        bucket = self.state_history.setdefault(key, [])
        # 同时记录 play_log / trigger_log 的长度，判赢时回溯本次循环里出的牌和触发过的能力/遗物
        bucket.append((
            self._monotone_snapshot(),
            self.damage_dealt,
            len(self._play_log),
            len(self._trigger_log),
        ))

    def _check_infinite_and_record(self) -> bool:
        key = self._exact_key()
        bucket = self.state_history.get(key)
        if bucket and self.status == "playing":
            for prev_snap, prev_damage, prev_play_len, prev_trig_len in bucket:
                if self.damage_dealt > prev_damage and self._dominates(prev_snap):
                    self.status = "won"
                    self.score = self._compute_score()
                    plays = list(self._play_log[prev_play_len:])
                    triggers = list(self._trigger_log[prev_trig_len:])
                    self.infinite_components = (
                        [{"kind": "card", "id": cid} for cid in plays]
                        + [{"kind": kind, "id": tid} for (kind, tid) in triggers]
                    )
                    dmg = self.damage_dealt - prev_damage
                    self.message = (
                        f"无限达成！出牌 {len(plays)} 次，造成伤害 {dmg} 点。"
                        f" 得分：{self.score}。"
                    )
                    self.log_msg(self.message)
                    return True
        # 未触发：记录当前局面（同桶可能有多条不同 monotone 维度的记录）
        self._record_state()
        return False

    def _compute_score(self) -> int:
        # 满分 100：心脏战、无遗物、无能力。
        # 普通战 -20；每装备一个能力或遗物 -10；日晷额外 -10（鼓励不靠它做无限）。
        score = 100
        if self.mode != "heart":
            score -= 20
        score -= 10 * len(self.active_abilities)
        score -= 10 * len(self.active_relics)
        if "sundial" in self.active_relics:
            score -= 10
        return score

    def _check_loss(self) -> None:
        if self.status != "playing":
            return
        # Can we play any card? Need at least one playable + affordable card
        # whose conditional can_play (if any) is also satisfied.
        for cid in self.hand:
            c = get_card(cid)
            if not c.playable or c.cost > self.energy:
                continue
            if c.can_play is not None and not c.can_play(self):
                continue
            return
        # Hand has unplayable cards (or empty), and nothing else to do.
        # (Single-turn rules: failing to find an infinite means loss.)
        self._lose("无法继续出牌，未实现无限。")

    def _lose(self, reason: str) -> None:
        self.status = "lost"
        self.message = reason
        self.log_msg(f"失败：{reason}")

    # ------------------------------------------------------------------
    # Misc
    # ------------------------------------------------------------------
    def log_msg(self, msg: str) -> None:
        self.log.append(msg)

    def to_dict(self) -> dict:
        from engine.abilities import get_ability
        from engine.relics import get_relic

        def _component_view(comp: Dict[str, str]) -> dict:
            kind = comp["kind"]
            cid = comp["id"]
            if kind == "card":
                name = get_card(cid).name
            elif kind == "ability":
                name = get_ability(cid).name
            elif kind == "relic":
                name = get_relic(cid).name
            else:
                name = cid
            return {"kind": kind, "id": cid, "name": name}

        def card_view(cid: str) -> dict:
            c = get_card(cid)
            cond_ok = True
            if c.playable and c.can_play is not None:
                try:
                    cond_ok = bool(c.can_play(self))
                except Exception:
                    cond_ok = False
            return {
                "id": c.id,
                "name": c.name,
                "cost": c.cost,
                "type": c.type,
                "text": c.text,
                "playable": c.playable,
                "cond_ok": cond_ok,
                "target": c.target,
            }

        relics_view = []
        for rid in self.active_relics:
            r = get_relic(rid)
            counter_key = f"{rid}_counter"
            entry = {"id": rid, "name": r.name, "text": r.text}
            if counter_key in self.relic_state:
                entry["counter"] = self.relic_state[counter_key]
            relics_view.append(entry)

        abilities_view = []
        for aid in self.active_abilities:
            ab = get_ability(aid)
            abilities_view.append({"id": aid, "name": ab.name, "text": ab.text})

        return {
            "status": self.status,
            "message": self.message,
            "mode": self.mode,
            "score": self.score,
            "infinite_components": (
                [_component_view(c) for c in self.infinite_components]
                if self.infinite_components is not None else None
            ),
            "energy": self.energy,
            "max_energy": self.max_energy,
            "hp": self.hp,
            "max_hp": self.max_hp,
            "block": self.block,
            "damage_dealt": self.damage_dealt,
            "buffs": dict(self.buffs),
            "relics": relics_view,
            "abilities": abilities_view,
            "draw_count": len(self.draw_pile),
            "discard_count": len(self.discard_pile),
            "exhausted_count": self.exhausted_count,
            "hand": [card_view(cid) for cid in self.hand],
            "log": list(self.log),
        }
