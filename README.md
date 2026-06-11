# STS 无限测试

简化版《杀戮尖塔》模拟器，用来测试 LLM 能否发现"无限"组合。

- 单回合战斗、对一个无限血木桩，目标是构造一个**状态循环且每轮净产出**
- 自带规则引擎（Python）+ 网页前端（原生 HTML/JS）+ CLI（给 LLM 用）

## 快速上手

```bash
# 网页版（构筑 + 出牌 + 胜利结算）
python3 -m engine.server
# 浏览器打开 http://127.0.0.1:8765

# 命令行版（给 LLM）
python3 -m engine.cli --list                                              # 看所有卡 / 能力 / 遗物 id 与说明
python3 -m engine.cli --deck rage,quick_slash,quick_slash --mode heart    # 进入 REPL，按提示出牌
```

详细 CLI 参数与 REPL 命令见 [docs/cli.md](docs/cli.md)。

## 目录结构

```
engine/         规则引擎 + HTTP server + CLI
  game.py         GameState / 钩子 / 结算队列 / 无限判定
  cards.py        Card 框架
  card_library.py 所有卡牌定义
  abilities.py    所有能力定义
  relics.py       所有遗物定义
  server.py       HTTP API + 静态文件
  cli.py          REPL CLI
web/            前端（构筑页 + 战斗页）
docs/           文档（见下）
```

## 文档

- **[llm_rules.md](llm_rules.md) — 给 LLM 的规则手册（参与测试前必读）**
- [docs/engine.md](docs/engine.md) — 引擎机制：钩子、结算队列、抽牌时机、无限判定的完整定义
- [docs/content.md](docs/content.md) — 全部卡牌 / 能力 / 遗物效果清单
- [docs/cli.md](docs/cli.md) — CLI 启动参数与 REPL 命令
