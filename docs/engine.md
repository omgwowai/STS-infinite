# 引擎说明：钩子、结算队列、抽牌时机

本文档说明 `engine/game.py` 的核心机制，给后续添加卡牌、能力、遗物的人参考。

---

## 1. 总览

引擎用三个概念组合实现卡牌交互：

1. **直接 API**（`deal_damage / take_damage / gain_block / lose_hp / gain_energy / draw / shuffle_into_draw / exhaust_self / exhaust_from_hand / exhaust_non_attacks_from_hand / add_to_discard / add_to_hand / play_top_of_draw_and_exhaust / add_buff`）——卡牌效果函数（`Card.effect`）通过这些方法操作游戏状态。
2. **事件钩子**（`register_hook / emit`）——能力、遗物、buff 在事件发生时被回调。
3. **结算队列** `_queue`——把"延迟到下一个稳定时刻再发生"的副作用排队，按 FIFO 消费；外层用 `_settle_until_stable()` 推到不动点。

钩子里通常做两件事：要么直接修改状态（如无惧疼痛 +4 格挡），要么往结算队列追加任务（如进化追加"抽 2 张"）。

---

## 2. 事件清单

定义在 `game.py` 顶部：

| 事件常量 | 何时 emit | payload |
| --- | --- | --- |
| `EVT_CARD_DRAWN`     | `_do_draw` 抽完一批后，**逐张**为每张实际抽到的牌 emit | `{"card_id": str}` |
| `EVT_CARD_PLAYED`    | 出牌：从手牌取出、扣完费、**effect 执行前** | `{"card_id": str}` |
| `EVT_CARD_RESOLVED`  | 卡牌 effect 已执行、卡已"归位"（弃 / 消耗 / 能力消失）后 | `{"card_id": str, "destination": "discard"|"exhaust"|"power"}` |
| `EVT_TURN_START`     | 战斗开始、抽起手 5 张**之前** | `{}` |
| `EVT_DAMAGE_DEALT`   | `deal_damage(amount)` 中、累加伤害后 | `{"amount": int}` |
| `EVT_RESHUFFLE`      | 弃牌堆**真的**被洗回抽牌堆后（discard 空时不 emit） | `{"unmet": bool}`，详见 §6 |
| `EVT_PLAY_SETTLED`   | 一次 `play()`（或开局抽 5）的主结算队列已 drain 完，循环邻近不动点时 emit | `{}`，详见 §3.4 |

注册钩子：`state.register_hook(EVT_XXX, callback)`，`callback(state, payload)`。

---

## 3. 抽牌路径（关键）

抽牌有两条路径，**语义不同**：

### 3.1 `state.draw(n)` —— 同步立即抽

> 卡牌的 `effect` 函数里调用 `draw(n)` 走这条。

实现：直接调 `_do_draw(n)`，当场抽完。

为什么不入队？因为此时**当前卡还在 `resolving_card` 槽里**，它既不在抽牌堆也不在弃牌堆，所以不会被洗回来。这正好实现"耸肩无视(`抽 1`)裸出时抽不到自己"——它要等结算完才进弃牌堆，结算结束时它的 `draw(1)` 已经执行完了。

`_do_draw(n)` 里抽到的每一张都会 emit `EVT_CARD_DRAWN`。监听者（如进化）在收到事件时，**不应该立即调用 `draw`**——而应该把延迟任务推到 `_queue`，否则就成了"在当前卡的同步抽牌过程中又同步抽，可能洗到当前卡"。

### 3.2 入 `_queue` —— 延迟到下一个稳定时刻

> 触发器（能力、遗物）想要"等当前卡完全结算完再抽"走这条。

写法：

```python
state._queue.append({"kind": "draw", "n": k})
```

`_queue` 在两个时刻被 `_drain_queue()` 消费：

1. 开局：`emit(EVT_TURN_START)` → `_do_draw(5)` → `_drain_queue()`。开局抽 5 触发的进化等延迟任务在这里消费。
2. 每次 `play()` 完成后：卡 effect 执行 → 卡归位（弃/消耗/能力消失） → `emit(EVT_CARD_RESOLVED)` → `_drain_queue()` → 记录 hash + 检查胜负。

`_drain_queue()` 一次取一项，调用 `_do_draw`，期间又触发的事件可以继续往队尾追加——所以"进化抽到状态牌再抽，又抽到状态牌再抽"会自然链式展开，不需要递归。

### 3.3 直观对照表

| 调用者 | 用法 | 时机 |
| --- | --- | --- |
| 卡牌 effect 函数（亮剑、耸肩、祭品、剑柄打击）| `state.draw(n)` | 同步、立即；当前卡还在 resolving 槽 |
| 能力/遗物钩子（进化、黑暗之拥、算盘） | `state._queue.append({"kind":"draw","n":k})` 或直接修改状态 | 当前 effect 链结束后由 `_drain_queue` 消费 |
| 最低优先级被动（陀螺）| 在 `EVT_PLAY_SETTLED` 钩子里再 `_queue.append(...)` | 队列已空、effect 已结算后才检测；详见 §3.4 |

> **加新被动时检查清单**：要不要"延迟到当前卡之后"？要 → 入队；不要 → 直接调用 API。要不要"等所有自动效果都结束了才检测条件"？要 → 监听 `EVT_PLAY_SETTLED`。

### 3.4 `_settle_until_stable()` —— 推到不动点

陀螺这种"手牌为空再抽 1"的被动有一个微妙要求：它**不能**在卡 effect 中间或队列还有东西时就触发。比如最后一张牌是亮剑（自带抽 1），那么 effect 里的 `draw(1)` 跑完后陀螺看到手不空，就不该触发。

实现：

```
_settle_until_stable():
    loop:
        _drain_queue()          # 消化进化/黑暗之拥/算盘等"中等优先级"任务
        emit(EVT_PLAY_SETTLED)  # 陀螺这类最低优先级钩子在这里检测条件，按需 enqueue
        if 队列还是空 且 上下文没变化: 收敛，return
        else: 继续 loop（陀螺塞了抽 1 → 又触发洗牌、进化…）
```

最大迭代上限 64，超过即抛错（防病态死循环）。

每次 `play()` 走 `_settle_until_stable()` 而不是裸 `_drain_queue()`；开局也一样。

---

## 4. 出牌完整时序（`play()`）

```
1. 校验：游戏未结束 / 索引合法 / 牌可打 / 能量够
2. hand.pop(idx) → resolving_card = card_id
3. 扣能量
4. emit(EVT_CARD_PLAYED, {card_id})
5. card.effect(state)             ← 直接 API 调用全部同步发生
6. 决定归位：
     - _exhaust_current → 消耗（exhausted_count += 1）
     - type == "power" → 作为能力消失
     - 否则             → discard_pile.append
7. resolving_card = None
8. emit(EVT_CARD_RESOLVED, {card_id, destination})
9. _settle_until_stable()         ← drain 队列 → emit PLAY_SETTLED → 若又有任务再 drain，循环到稳定
10. 记录 hash + 检测无限/失败
```

要点：
- 第 5 步里同步抽到的牌可以触发 `EVT_CARD_DRAWN`，`evolve` 收到后**只把任务推入队列**，并不在第 5 步里抽。
- 第 9 步消费队列，进化此时抽牌；当前卡已经在弃牌堆里（如果是普通卡），所以可能被洗回来——这是想要的。

---

## 5. "无限"判定（支配 / dominate 语义）

判定不再要求局面"完全相同"——而是要求"牌堆/手牌/弃牌堆完全一致"且"其它资源没有变差"。

### 5.1 拆成两类维度

**严格相等（`_exact_key`）**——必须完全一致才算"同桶"：
- `draw_pile` 的 Counter（按 id 计数，无序）
- `hand` 的 Counter
- `discard_pile` 的 Counter

**单调（`_monotone_snapshot`）**——只要"现在 ≥ 历史"就视为不更差：
- `hp`
- `block`
- `energy`
- `buffs` dict（每个 key 都不能少）
- `relic_state` dict（每个 key 都不能少，如 `sundial_counter`）

**不参与判定的字段**：`exhausted_count`、`damage_dealt`、消耗堆、resolving_card、_queue、_pending_target_idx、log、状态历史本身、active_relics/abilities。

### 5.2 判赢条件（`_check_infinite_and_record`）

每次轮到玩家出牌前打一次：
1. 用 `_exact_key()` 找历史里"同桶"的所有记录；
2. 桶里若存在某条记录 `prev`，满足：当前在所有单调维度上都 `≥ prev` **且** `damage_dealt > prev.damage_dealt` —— 判赢。
3. 否则把当前 `(monotone_snapshot, damage_dealt)` 追加到桶里。

直觉：piles+hand 回到了过去某一刻，而**资源没有变差且累计伤害严格更高**——下一轮可以重复同样的操作并且只赚不亏，构成无限。

### 5.3 为什么这样设计

旧实现要求 hp/energy/buff/relic_state 都完全相等才判，这会漏掉很多明显的无限——比如某个循环每轮回血、每轮抽日晷层数。新语义里这些都算无限，因为下一轮你的处境只会更好。

打 hash 的时机：每次轮到玩家出牌前——等价于"上一张牌完全归位且队列已 drain 之后"。开局抽完 5 张并 drain 一次后也会记录一次。

---

## 6. 洗牌与日晷的"潜规则"

`_reshuffle_discard_into_draw(unmet=...)`：

- 弃牌堆是空的就直接 return，**不洗牌、不 emit `EVT_RESHUFFLE`**。这正确实现"弃牌堆空就不叠日晷"。
- 真正洗牌后 emit `EVT_RESHUFFLE`，payload 里带 `unmet: bool`。

`unmet` 是怎么来的：在 `_do_draw(n)` 一开始计算 `unmet_at_start = n > (len(draw_pile) + len(discard_pile))`——也就是"这次抽 n 张严格多于全部可用卡牌"。这个值传到本次抽牌过程中**第一次也是唯一一次** reshuffle 调用上。

日晷（`engine/relics.py`）监听 `EVT_RESHUFFLE`：
- `unmet` 为真 → 层数 +2
- 否则 → +1
- 攒满 3 层 → 获得 2 能量、层数减 3（`while`，支持一次溢出多次）

层数存在 `state.relic_state["sundial_counter"]`（**不**在 `buffs` 里），**参与 hash**——这是有意的，不同层数算不同局面。`buffs` 留给真正的玩家 buff（debuff），遗物的可叠层状态归 `relic_state`。

---

## 7. 数据归属：buff / state 字段 / 不可见状态

| 内容 | 存哪 | 是否参与 hash | 例子 |
| --- | --- | --- | --- |
| 玩家可叠层 buff/debuff | `buffs: dict[str,int]` | 是 | （未来的力量/易伤等） |
| 遗物的可叠层状态 | `relic_state: dict[str,int]` | 是 | `sundial_counter` |
| 引擎核心字段 | `GameState` 顶层（hp/block/energy/...） | 看个例（hp/block/energy 是；exhaust 否） | `hp`、`block` |
| 临时只在结算中存在 | `resolving_card / _queue / _exhaust_current` | 否 | `_pending_*` 类 |
| 列表/统计数据 | `damage_dealt / exhausted_count / log / state_history` | 否 |  |
| 装备列表（仅展示） | `active_relics / active_abilities` | 否 |  |

要新加一种状态时先想：玩家能改变它吗？改变后是否影响 hash 判定？是 → 用 `buffs` 或加一个顶层字段并加进 `_state_key`。

---

## 8. 加新东西的范式

### 8.1 加一张普通卡

```python
# engine/card_library.py
def _foo_effect(state):
    state.deal_damage(5)
    state.draw(1)            # 同步抽，自己抽不到自己

register(Card(
    id="foo", name="某攻击", cost=1, type="attack",
    text="造成 5 点伤害。抽 1 张。",
    effect=_foo_effect,
))
```

### 8.2 加一个能力 / 遗物（被动）

```python
# engine/abilities.py 或 engine/relics.py
def _foo_apply(state):
    from engine.game import EVT_CARD_RESOLVED
    def on_resolved(s, payload):
        if payload["destination"] == "exhaust":
            # 直接修改：当前事件链里立刻发生
            s.gain_block(4)
            # 或：延迟到当前卡之后
            # s._queue.append({"kind":"draw","n":1})
    state.register_hook(EVT_CARD_RESOLVED, on_resolved)
```

判断要不要走队列的口诀：
- 影响**这张正在结算的卡的归宿**（让它被洗回来等）→ 走队列
- 只是给玩家加格挡/血/能量/buff → 直接调 API

### 8.3 加一种状态/诅咒牌

```python
register(Card(
    id="dazed", name="眩晕", cost=0, type="status",
    text="不能被打出。",
    effect=lambda s: None,
    playable=False,
))
```

`playable=False` 让它无法被 `play()`、也不会出现在构筑界面（`list_cards()` 过滤）。

### 8.4 加一种"条件可出"的卡

```python
def _impatience_can_play(state):
    return all(get_card(cid).type != "attack" for cid in state.hand)

register(Card(
    id="impatience", name="急躁", cost=0, type="skill",
    text="若手牌中没有攻击牌，抽 3 张牌。",
    effect=lambda s: s.draw(3),
    can_play=_impatience_can_play,
))
```

`can_play(state) -> bool` 在 `play()` 和 `_check_loss()` 里都会被检查；运行时为 `False` 时 `to_dict` 把 `cond_ok=false`，前端会灰掉。`can_play` 看到的 `state.hand` 已经把"正在结算的本张"取出（通过 `resolving_card`），所以条件判断不会被自身污染（其实条件检查发生在出牌前，那时本张还在手里——但因为本张是急躁、不是攻击，不影响结果）。

---

## 9. 当前已实现内容速查

**卡牌**：打击、亮剑、妙计、祭品、全身撞击、无谋冲锋、剑柄打击、燃烧契约、耸肩无视、愤怒、狂野打击、放血、硬撑、破灭、狂怒、坚毅、重振精神、深呼吸、急躁。

**能力**：进化（抽到状态牌时延迟抽 2）、黑暗之拥（卡牌被消耗时延迟抽 1）、无惧疼痛（卡牌被消耗时立刻 +4 格挡）。

**遗物**：日晷（洗牌叠层；满 3 层得 2 能量）、算盘（洗牌得 6 甲，过量双倍）、陀螺（手牌空时抽 1，最低优先级）、卡戎之灰（每次消耗造成 3 伤）。

**事件触点**：抽牌、出牌前、归位后、回合开始、造成伤害、洗牌、结算稳定。

新增内容时本文档若与代码不同步以代码为准——欢迎一起更新。
