# CLI 操作说明

`engine/cli.py` 提供命令行版战斗，方便 LLM / 终端玩家使用。无需启动 web 服务。

---

## 1. 启动方式

```bash
# 列出所有可用卡 / 能力 / 遗物（含 id 和效果）后退出
python3 -m engine.cli --list

# 开一局
python3 -m engine.cli \
    --deck <id1>,<id2>,... \
    [--abilities <id>,<id>,...] \
    [--relics <id>,<id>,...] \
    [--mode normal|heart] \
    [--seed <int>]
```

参数：

| 参数 | 必需 | 说明 |
| --- | --- | --- |
| `--deck` | 是 | 逗号分隔的卡 id，可重复（例如 `strike,strike,quick_slash`） |
| `--abilities` | 否 | 逗号分隔的能力 id |
| `--relics` | 否 | 逗号分隔的遗物 id |
| `--mode` | 否 | `normal`（默认）或 `heart`（每出一张牌受 2 点伤害，先扣甲） |
| `--seed` | 否 | 洗牌随机种子，用于复现局面 |
| `--list` | 否 | 仅打印所有可用资源后退出 |

示例：

```bash
python3 -m engine.cli \
  --deck strike,quick_slash,clever_plan,sacrifice,burning_pact \
  --abilities evolve --relics sundial --mode normal
```

---

## 2. REPL 命令

启动后进入 REPL，每次操作完会自动重打印一份状态。

| 命令 | 作用 |
| --- | --- |
| `play <i>` | 出手牌第 `i` 张（0 索引） |
| `play <i> <j>` | 出需要目标的卡（`target=hand_other`，如燃烧契约/坚毅），第 `j` 张作为消耗目标 |
| `p ...` | `play` 的简写 |
| `state` | 重新打印当前状态 |
| `log [N]` | 打印最近 N 条 log（默认 20） |
| `help` | 命令帮助 |
| `quit` / `q` / `exit` | 退出 |

出牌失败（能量不够、目标不合法、牌不可出等）会打印 `⚠ 出牌失败：…`，状态不变，可继续操作。

---

## 3. 状态打印格式

```
============================================================
status: playing   mode: normal
hp: 80/80   block: 0   energy: 4/4   damage_dealt: 0
draw_pile: 0   discard_pile: 0   exhausted: 0
relics: 日晷(0), 陀螺
abilities: 进化
buffs: -
hand:
  [0] strike         打击       cost=1 type=attack
       "造成 6 点伤害。"
  [1] burning_pact   燃烧契约    cost=1 type=skill target=hand_other
       "消耗 1 张手牌。抽 3 张牌。"
  ...
============================================================
```

要点：
- `relics` 后面括号里是该遗物的层数（如日晷的 sundial_counter）；没有可叠层状态的遗物只显示名字
- `mode` 显示当前是普通战还是心脏战
- 手牌每张两行：`[idx] id name cost=… type=… [target=…] [unplayable]` + 引号里的效果文字。`target` 字段告诉你这张牌是否需要选目标
- 一局结束（won/lost）会在状态后多打一行结果，CLI 进程自动退出（won → exit 0；lost → exit 1）

---

## 4. 给 LLM 用的提示

- 卡 id、target 字段都稳定可解析，建议让 LLM 按 id 决策、按手牌索引出牌
- 输出全部走 stdout，没有 ANSI 转义
- 用 `--seed` 固定洗牌后，同一组操作序列结果可复现
- 用 `--list` 给 LLM 喂一份资源清单当上下文比硬编码描述更稳

---

## 5. 与 web 版的关系

CLI 和 web 版共用同一份 `GameState`，规则完全一致（包括无限判定、心脏伤害、所有钩子）。差别只在交互层：CLI 是单进程 REPL，web 是 HTTP + 前端。新增卡/能力/遗物只在 `engine/` 下加一次，两边都自动看到。
