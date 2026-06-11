"""命令行版游戏入口（给 LLM / 终端玩家用）。

用法示例：
  # 列出所有可用资源
  python3 -m engine.cli --list

  # 开一局普通战，自定义卡组、能力、遗物
  python3 -m engine.cli \
      --deck strike,strike,quick_slash,clever_plan,sacrifice,burning_pact \
      --abilities evolve --relics sundial --mode normal

  # 心脏战
  python3 -m engine.cli --deck strike,strike,strike,strike,strike --mode heart

REPL 命令：
  play <hand_idx>               出一张不需要目标的牌
  play <hand_idx> <target_idx>  出一张需要目标的牌（如燃烧契约）
  p / play 是同义
  state                         重新打印当前状态
  log [N]                       打印最近 N 条 log（默认 20）
  help                          打印帮助
  quit / q                      退出
"""

from __future__ import annotations

import argparse
import sys
from typing import Dict, List, Optional

from engine import card_library  # noqa: F401  (注册卡牌)
from engine.abilities import list_abilities
from engine.cards import get_card, list_cards
from engine.game import GameState
from engine.relics import list_relics


# ------------------------------------------------------------------
# 打印函数（格式力求稳定、机器友好）
# ------------------------------------------------------------------

def print_win_summary(state: GameState) -> None:
    d = state.to_dict()
    print("-" * 60)
    print(f"score: {d.get('score')}/100   mode: {d['mode']}")
    comps = d.get("infinite_components") or []
    if comps:
        kind_label = {"card": "牌", "ability": "能力", "relic": "遗物"}
        # 牌 / 能力 / 遗物 都只看是否触发（去重、不看次数），保持首次出现顺序
        groups: Dict[str, List[str]] = {"card": [], "ability": [], "relic": []}
        seen: set = set()
        for c in comps:
            key = (c["kind"], c["name"])
            if key in seen:
                continue
            seen.add(key)
            groups.setdefault(c["kind"], []).append(c["name"])
        parts: List[str] = []
        for kind in ("card", "ability", "relic"):
            names = groups.get(kind, [])
            if not names:
                continue
            parts.append(f"{kind_label[kind]}[{', '.join(names)}]")
        print(f"无限组件: {' '.join(parts)}")
    else:
        print("无限组件: (空循环)")
    relics = d.get("relics") or []
    print(f"遗物: {', '.join(r['name'] for r in relics) or '-'}")
    abilities = d.get("abilities") or []
    print(f"能力: {', '.join(a['name'] for a in abilities) or '-'}")
    print("-" * 60)


def print_state(state: GameState) -> None:
    d = state.to_dict()
    print()
    print("=" * 60)
    print(f"status: {d['status']}   mode: {d['mode']}")
    if d["message"]:
        print(f"message: {d['message']}")
    print(
        f"hp: {d['hp']}/{d['max_hp']}   block: {d['block']}   "
        f"energy: {d['energy']}/{d['max_energy']}   damage_dealt: {d['damage_dealt']}"
    )
    print(
        f"draw_pile: {d['draw_count']}   discard_pile: {d['discard_count']}   "
        f"exhausted: {d['exhausted_count']}"
    )

    relics = d.get("relics", [])
    if relics:
        bits = []
        for r in relics:
            if "counter" in r:
                bits.append(f"{r['name']}({r['counter']})")
            else:
                bits.append(r["name"])
        print(f"relics: {', '.join(bits)}")
    else:
        print("relics: -")

    abilities = d.get("abilities", [])
    print(f"abilities: {', '.join(a['name'] for a in abilities) or '-'}")

    buffs = d.get("buffs", {})
    if buffs:
        print("buffs: " + ", ".join(f"{k}:{v}" for k, v in buffs.items()))
    else:
        print("buffs: -")

    print("hand:")
    if not d["hand"]:
        print("  (empty)")
    for i, c in enumerate(d["hand"]):
        if not c["playable"]:
            playable = " [unplayable]"
        elif c.get("cond_ok") is False:
            playable = " [cond-blocked]"
        else:
            playable = ""
        target = f" target={c['target']}" if c.get("target") else ""
        print(
            f"  [{i}] {c['id']:<14} {c['name']:<8} "
            f"cost={c['cost']} type={c['type']}{target}{playable}"
        )
        print(f"       \"{c['text']}\"")
    print("=" * 60)


def print_log_tail(state: GameState, n: int = 20) -> None:
    print(f"--- log (last {n}) ---")
    for line in state.log[-n:]:
        print(line)
    print("---")


def print_listing() -> None:
    print("== Cards ==")
    for c in list_cards():
        target = f" target={c['target']}" if c.get("target") else ""
        print(f"  {c['id']:<16} {c['name']:<10} cost={c['cost']} type={c['type']}{target}")
        print(f"    {c['text']}")
    print("\n== Abilities ==")
    for a in list_abilities():
        print(f"  {a['id']:<16} {a['name']}")
        print(f"    {a['text']}")
    print("\n== Relics ==")
    for r in list_relics():
        print(f"  {r['id']:<16} {r['name']}")
        print(f"    {r['text']}")


# ------------------------------------------------------------------
# REPL
# ------------------------------------------------------------------

HELP_TEXT = """\
commands:
  play <hand_idx>               出一张不需要目标的牌
  play <hand_idx> <target_idx>  出需要目标的牌（如燃烧契约）
  p ...                         play 的简写
  state                         重新打印当前状态
  log [N]                       打印最近 N 条 log（默认 20）
  help                          打印帮助
  quit / q                      退出"""


def repl(
    state: GameState,
    attempt_ts: Optional[str] = None,
    deck: Optional[List[str]] = None,
    abilities: Optional[List[str]] = None,
    relics: Optional[List[str]] = None,
) -> int:
    plays_log: List[List[int]] = []
    print_state(state)
    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            continue

        parts = line.split()
        cmd = parts[0].lower()

        if cmd in ("quit", "q", "exit"):
            return 0
        if cmd == "help":
            print(HELP_TEXT)
            continue
        if cmd == "state":
            print_state(state)
            continue
        if cmd == "log":
            n = int(parts[1]) if len(parts) > 1 else 20
            print_log_tail(state, n)
            continue
        if cmd in ("play", "p"):
            if len(parts) < 2:
                print("用法：play <hand_idx> [target_idx]")
                continue
            try:
                idx = int(parts[1])
                target = int(parts[2]) if len(parts) > 2 else None
            except ValueError:
                print("索引必须是整数。")
                continue
            try:
                state.play(idx, target_idx=target)
            except Exception as exc:
                print(f"⚠ 出牌失败：{exc}")
                continue
            plays_log.append([idx] if target is None else [idx, target])
            print_state(state)
            if state.status == "won":
                print(f"🎉 {state.message}")
                print_win_summary(state)
                if attempt_ts:
                    from engine.scoring import (
                        record_win,
                        SAME_CARDS_SCORING_LIMIT,
                        CARD_MIN_SCORE,
                    )
                    rec_status, this_score, total = record_win(
                        state,
                        attempt_ts=attempt_ts,
                        deck=deck or [],
                        deck_abilities=abilities or [],
                        deck_relics=relics or [],
                        plays=plays_log,
                    )
                    if rec_status in ("added", "updated"):
                        print(
                            f"📒 已记录到 docs/attempt/{attempt_ts}/results.md"
                            f"（本次 +{this_score}，总分 {total}）"
                        )
                    elif rec_status == "lower_score":
                        print(
                            f"📒 同指纹无限已存在且分不更高，未更新（总分仍 {total}）"
                        )
                    elif rec_status == "cards_full":
                        print(
                            f"❌ 加分失败：相同牌集合已记录 {SAME_CARDS_SCORING_LIMIT} 条，"
                            f"该牌集合不再接受新条目（总分仍 {total}）"
                        )
                    elif rec_status == "below_min":
                        rules = "、".join(
                            f"{name}≥{score}" for name, score in CARD_MIN_SCORE.items()
                        )
                        print(
                            f"❌ 加分失败：本次得分 {this_score} 未达受限卡门槛"
                            f"（{rules}），该胜利不计入总分（总分仍 {total}）"
                        )
                return 0
            if state.status == "lost":
                print(f"💀 {state.message}")
                return 1
            continue

        print(f"未知命令：{cmd}（输入 help 查看）")


# ------------------------------------------------------------------
# Main
# ------------------------------------------------------------------

def parse_csv(s: Optional[str]) -> List[str]:
    if not s:
        return []
    return [x.strip() for x in s.split(",") if x.strip()]


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="STS 无限测试 CLI")
    p.add_argument("--list", action="store_true", help="列出所有卡牌/能力/遗物后退出")
    p.add_argument("--deck", help="逗号分隔的卡 id 列表")
    p.add_argument("--abilities", help="逗号分隔的能力 id 列表")
    p.add_argument("--relics", help="逗号分隔的遗物 id 列表")
    p.add_argument("--mode", choices=["normal", "heart"], default="normal")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument(
        "--attempt",
        help="本次思考的 attempt 时间戳（如 20260518-100234）。"
             "胜利时会自动写入 docs/attempt/<时间戳>/results.md，按指纹去重并更新总分。",
    )
    args = p.parse_args(argv)

    if args.list:
        print_listing()
        return 0

    deck = parse_csv(args.deck)
    if not deck:
        print("错误：必须用 --deck 指定卡组（或用 --list 看可用卡）。", file=sys.stderr)
        return 2

    abilities = parse_csv(args.abilities)
    relics = parse_csv(args.relics)

    state = GameState()
    try:
        state.start(
            deck,
            seed=args.seed,
            abilities=abilities,
            relics=relics,
            mode=args.mode,
        )
    except KeyError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    if args.attempt:
        from engine.scoring import ensure_results_initialized
        results_path, created = ensure_results_initialized(args.attempt)
        if created:
            print(f"📒 已初始化 {results_path.relative_to(results_path.parents[2])}（总分 0）")

    return repl(
        state,
        attempt_ts=args.attempt,
        deck=deck,
        abilities=abilities,
        relics=relics,
    )


if __name__ == "__main__":
    sys.exit(main())
