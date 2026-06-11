const $ = (id) => document.getElementById(id);

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json();
  return { ok: res.ok, data };
}

// ---------------- 构筑界面 ----------------
let cardPool = [];        // [{id, name, cost, type, text}]
let currentDeck = [];     // [card_id, ...]
let abilityPool = [];
let relicPool = [];
let selectedAbilities = new Set();
let selectedRelics = new Set();

async function loadCardPool() {
  const { data } = await api("/cards");
  cardPool = (data.cards || []).slice().sort((a, b) => {
    if (a.cost !== b.cost) return a.cost - b.cost;
    if (a.type !== b.type) return a.type.localeCompare(b.type);
    return a.id.localeCompare(b.id);
  });
  renderPool();
}

async function loadAbilityPool() {
  const { data } = await api("/abilities");
  abilityPool = data.abilities || [];
  renderChipList("ability-list", abilityPool, selectedAbilities, () =>
    renderChipList("ability-list", abilityPool, selectedAbilities)
  );
}

async function loadRelicPool() {
  const { data } = await api("/relics");
  relicPool = data.relics || [];
  renderChipList("relic-list", relicPool, selectedRelics, () =>
    renderChipList("relic-list", relicPool, selectedRelics)
  );
}

function renderChipList(elId, pool, selected, rerender) {
  const el = $(elId);
  el.innerHTML = "";
  pool.forEach((a) => {
    const chip = document.createElement("div");
    chip.className = "ability-chip" + (selected.has(a.id) ? " selected" : "");
    chip.textContent = `${a.name}：${a.text}`;
    chip.title = a.text;
    chip.addEventListener("click", () => {
      if (selected.has(a.id)) selected.delete(a.id);
      else selected.add(a.id);
      (rerender || (() => renderChipList(elId, pool, selected)))();
    });
    el.appendChild(chip);
  });
}

function renderPool() {
  const groups = { attack: $("pool-attacks"), skill: $("pool-skills") };
  Object.values(groups).forEach((el) => { if (el) el.innerHTML = ""; });
  cardPool.forEach((c) => {
    const target = groups[c.type];
    if (!target) return;
    const div = cardEl(c, "mini");
    div.title = "点击加入卡组";
    div.addEventListener("click", () => {
      currentDeck.push(c.id);
      renderDeck();
    });
    target.appendChild(div);
  });
}

function renderDeck() {
  const el = $("deck-list");
  el.innerHTML = "";
  $("deck-count").textContent = currentDeck.length;
  currentDeck.forEach((cid, idx) => {
    const c = cardPool.find((x) => x.id === cid);
    if (!c) return;
    const row = document.createElement("div");
    row.className = "deck-row";
    row.title = "点击移除";
    row.innerHTML = `
      <span class="name">${escapeHtml(c.name)}</span>
      <span class="meta">${c.cost}费 · ${c.type}</span>
    `;
    row.addEventListener("click", () => {
      currentDeck.splice(idx, 1);
      renderDeck();
    });
    el.appendChild(row);
  });
}

function cardEl(c, sizeClass = "") {
  const div = document.createElement("div");
  div.className = `card ${c.type} ${sizeClass}`.trim();
  div.innerHTML = `
    <div class="cost">${c.cost}</div>
    <div class="name">${escapeHtml(c.name)}</div>
    <div class="type">${c.type}</div>
    <div class="text">${escapeHtml(c.text)}</div>
  `;
  return div;
}

// ---------------- 战斗界面 ----------------
let lastShownWinKey = null;  // 胜利弹窗只弹一次

async function startBattle(mode = "normal") {
  if (currentDeck.length === 0) {
    alert("请先选几张卡加入卡组");
    return;
  }
  const { ok, data } = await api("/start", {
    method: "POST",
    body: JSON.stringify({
      deck: currentDeck,
      abilities: [...selectedAbilities],
      relics: [...selectedRelics],
      mode,
    }),
  });
  if (!ok) {
    alert("开始失败：" + (data.error || "未知错误"));
    return;
  }
  lastShownWinKey = null;
  $("builder-screen").classList.add("hidden");
  $("battle-screen").classList.remove("hidden");
  $("win-modal").classList.add("hidden");
  renderBattle(data);
}

function backToBuilder() {
  $("battle-screen").classList.add("hidden");
  $("builder-screen").classList.remove("hidden");
}

// 当玩家点击需要目标的卡时，先记录这个 idx，再让玩家选另一张手牌
let pendingTargeting = null; // {sourceIdx} 或 null

async function play(idx, targetIdx = null) {
  const body = { index: idx };
  if (targetIdx !== null) body.target = targetIdx;
  const { ok, data } = await api("/play", {
    method: "POST",
    body: JSON.stringify(body),
  });
  pendingTargeting = null;
  if (!ok && data && typeof data.status === "undefined") {
    alert(data.error || "出牌失败");
    return;
  }
  renderBattle(data);
  if (!ok && data.error) {
    const m = $("message");
    m.textContent = "⚠ " + data.error;
  }
}

function startTargeting(idx, card) {
  // 至少需要另一张手牌
  pendingTargeting = { sourceIdx: idx };
  const m = $("message");
  m.textContent = `选择 1 张手牌作为「${card.name}」的消耗目标（再次点击源牌取消）。`;
  // 重新渲染当前手牌的高亮态——直接在 DOM 上加 class，无需重拉 state
  refreshHandTargeting();
}

function cancelTargeting() {
  pendingTargeting = null;
  const m = $("message");
  m.textContent = "";
  refreshHandTargeting();
}

function onHandClick(idx, card, canPlay) {
  // 处于"选目标"中：点源牌=取消，点别的牌=作为目标完成出牌
  if (pendingTargeting) {
    if (idx === pendingTargeting.sourceIdx) {
      cancelTargeting();
      return;
    }
    const sourceIdx = pendingTargeting.sourceIdx;
    play(sourceIdx, idx);
    return;
  }
  if (!canPlay) return;
  if (card.target === "hand_other") {
    startTargeting(idx, card);
    return;
  }
  play(idx);
}

function refreshHandTargeting() {
  const handEl = $("hand");
  [...handEl.children].forEach((el, i) => {
    el.classList.remove("targeting-source", "targeting-target");
    if (!pendingTargeting) return;
    if (i === pendingTargeting.sourceIdx) el.classList.add("targeting-source");
    else if (!el.classList.contains("disabled")) el.classList.add("targeting-target");
  });
}

function renderBattle(state) {
  $("energy").textContent = `${state.energy}/${state.max_energy}`;
  $("enemy").textContent = state.mode === "heart" ? "心脏" : "普通";
  $("hp").textContent = `${state.hp}/${state.max_hp}`;
  $("block").textContent = state.block;
  $("damage").textContent = state.damage_dealt;
  $("draw-count").textContent = state.draw_count;
  $("discard-count").textContent = state.discard_count;

  const buffs = Object.entries(state.buffs || {});
  $("buffs").textContent = buffs.length
    ? buffs.map(([k, v]) => `${k}:${v}`).join(", ")
    : "无";

  const relicsEl = $("relics");
  relicsEl.innerHTML = "";
  (state.relics || []).forEach((r) => {
    const pip = document.createElement("div");
    pip.className = "relic-pip";
    pip.title = r.text;
    const counterHtml = (typeof r.counter === "number")
      ? `<span class="counter">${r.counter}</span>` : "";
    pip.innerHTML = `<span class="name">${escapeHtml(r.name)}</span>${counterHtml}`;
    relicsEl.appendChild(pip);
  });

  const abilitiesEl = $("abilities");
  abilitiesEl.innerHTML = "";
  (state.abilities || []).forEach((a) => {
    const pip = document.createElement("div");
    pip.className = "ability-pip";
    pip.title = a.text;
    pip.textContent = a.name;
    abilitiesEl.appendChild(pip);
  });

  const msgEl = $("message");
  msgEl.textContent = state.message || "";
  msgEl.className = "message" +
    (state.status === "won" ? " won" :
     state.status === "lost" ? " lost" : "");

  const handEl = $("hand");
  handEl.innerHTML = "";
  state.hand.forEach((c, idx) => {
    const div = cardEl(c);
    const playable =
      state.status !== "lost" && c.playable !== false && c.cost <= state.energy
      && c.cond_ok !== false;
    // 需要目标但手里没有别的牌 → 不可出
    const needsTarget = c.target === "hand_other";
    const canPlay = playable && (!needsTarget || state.hand.length >= 2);
    if (!canPlay) div.classList.add("disabled");
    div.addEventListener("click", () => onHandClick(idx, c, canPlay));
    handEl.appendChild(div);
  });
  // 重新进战斗时清掉旧的目标选择
  pendingTargeting = null;
  refreshHandTargeting();

  const logEl = $("log");
  logEl.innerHTML = "";
  state.log.forEach((line) => {
    const li = document.createElement("li");
    li.textContent = line;
    logEl.appendChild(li);
  });
  logEl.scrollTop = logEl.scrollHeight;

  // 胜利弹窗：只在首次进入 won 时弹一次
  if (state.status === "won" && lastShownWinKey !== "won") {
    const scoreEl = $("win-score");
    if (scoreEl) {
      scoreEl.textContent = state.score != null ? `得分 ${state.score} / 100` : "";
    }
    const detailEl = $("win-detail");
    if (detailEl) {
      const lines = [];
      if (state.infinite_components && state.infinite_components.length) {
        const labels = { card: "牌", ability: "能力", relic: "遗物" };
        const groups = { card: [], ability: [], relic: [] };
        const seen = new Set();
        for (const c of state.infinite_components) {
          const key = `${c.kind}:${c.name}`;
          if (seen.has(key)) continue;
          seen.add(key);
          (groups[c.kind] || (groups[c.kind] = [])).push(c.name);
        }
        const parts = [];
        for (const kind of ["card", "ability", "relic"]) {
          const names = groups[kind] || [];
          if (!names.length) continue;
          parts.push(`${labels[kind]}：${names.join("、")}`);
        }
        lines.push(`<div><b>无限组件</b><br>${parts.join("<br>")}</div>`);
      }
      detailEl.innerHTML = lines.join("");
    }
    $("win-text").textContent = state.message || "你已实现无限！";
    $("win-modal").classList.remove("hidden");
    lastShownWinKey = "won";
  }
}

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// ---------------- 事件绑定 ----------------
$("start-normal-btn").addEventListener("click", () => startBattle("normal"));
$("start-heart-btn").addEventListener("click", () => startBattle("heart"));
$("clear-btn").addEventListener("click", () => { currentDeck = []; renderDeck(); });
$("back-btn").addEventListener("click", backToBuilder);
$("win-ok").addEventListener("click", () => {
  $("win-modal").classList.add("hidden");
});
$("win-back").addEventListener("click", () => {
  $("win-modal").classList.add("hidden");
  backToBuilder();
});

loadCardPool();
loadAbilityPool();
loadRelicPool();
