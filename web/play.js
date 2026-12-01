/**
 * 《未知探险》真人玩家独立操作台脚本（/play）
 * 严格隔离视角：仅拉取 /api/human/state?token=... 获取本人合法可见信息。
 */

const $ = (id) => document.getElementById(id);

const qs = new URLSearchParams(window.location.search);
let token = qs.get("token") || localStorage.getItem("ua_human_token") || "";
if (qs.get("token")) {
  localStorage.setItem("ua_human_token", token);
}
if (qs.get("room")) {
  $("inputRoomCode").value = qs.get("room").toUpperCase();
}

let currentState = null;
let renderedPromptId = null;
let privacyMasked = false;
let sse = null;

async function refreshLobbyHint() {
  if (token) return;
  try {
    const info = await (await fetch("/api/lobby", { cache: "no-store" })).json();
    if (info.room_code && !$("inputRoomCode").value.trim()) {
      $("inputRoomCode").value = info.room_code;
    }
  } catch (_) {}
}

async function fetchMyState() {
  if (!token) {
    showSection("join");
    refreshLobbyHint();
    return;
  }
  const resp = await fetch(`/api/human/state?token=${encodeURIComponent(token)}`, { cache: "no-store" });
  const data = await resp.json();
  if (!data.ok) {
    localStorage.removeItem("ua_human_token");
    token = "";
    $("joinErr").textContent = data.error || "令牌已失效，请重新加入房间";
    showSection("join");
    return;
  }
  currentState = data;
  if (data.status === "waiting") {
    showSection("wait");
    renderWaiting(data);
  } else {
    showSection("game");
    renderGame(data);
  }
}

function showSection(which) {
  $("joinCard").classList.toggle("hidden", which !== "join");
  $("waitCard").classList.toggle("hidden", which !== "wait");
  $("gameWrap").classList.toggle("hidden", which !== "game");
}

function renderWaiting(data) {
  const lobby = data.lobby || {};
  $("phSeat").textContent = `${data.nickname} · 等待开局`;
  $("waitRoomCode").textContent = lobby.room_code || "房间";
  $("waitSummary").textContent = `当前已加入 ${lobby.human_count || 0} / 8 名真人玩家，开局时剩余 ${lobby.ai_fill_count ?? 8} 个空位将自动由 AI 补齐。`;
  const box = $("waitPlayers");
  box.innerHTML = "";
  for (const p of lobby.players || []) {
    const chip = document.createElement("span");
    chip.className = "player-chip";
    chip.textContent = p.nickname;
    box.appendChild(chip);
  }
}

function renderGame(data) {
  const view = data.view;
  const me = view.self;
  const prog = data.progress || {};

  $("phSeat").textContent = `${me.name} (${data.nickname})`;
  $("mySeatTitle").textContent = `你是 ${me.name}`;
  $("myPersonaLine").textContent = `当前状态：${me.alive ? "存活" : "已出局"} · 体力 ${me.hp}/5 · 相邻：${(me.living_neighbors || []).map((s) => `${s}号`).join("、") || "无"}`;

  const roleBadge = $("myRoleBadge");
  roleBadge.className = "role-badge";
  if (privacyMasked) {
    roleBadge.textContent = "身份已遮挡";
    roleBadge.classList.add("masked");
  } else {
    roleBadge.textContent = me.role_zh;
    if (me.camp === "saboteur") roleBadge.classList.add("saboteur");
  }

  // 血量条
  const hpRow = $("myHpRow");
  hpRow.innerHTML = "";
  for (let i = 0; i < 5; i++) {
    const seg = document.createElement("div");
    seg.className = `hp-seg ${i < me.hp ? "on" : ""} ${me.hp <= 2 ? "low" : ""}`;
    hpRow.appendChild(seg);
  }

  // 干扰者机密情报
  const sabBox = $("saboteurIntelBox");
  if (view.saboteur_intel) {
    sabBox.classList.remove("hidden");
    const intel = view.saboteur_intel;
    $("saboteurTeammate").textContent = `你的队友：${intel.teammate_name}（${intel.teammate_role_zh}，${intel.teammate_alive ? "存活" : "已出局"}）`;
    $("saboteurSeq").innerHTML = (intel.full_event_sequence || [])
      .map((e) => `<div class="ev-mini">R${e.round} ${e.event_zh}</div>`)
      .join("");
  } else {
    sabBox.classList.add("hidden");
  }

  // 剩余事件计数
  const rem = view.remaining_event_counts || {};
  $("remainingStrip").textContent = `剩余未知事件池：安全×${rem.safe ?? 0} · 轻度×${rem.mild ?? 0} · 中度×${rem.moderate ?? 0} · 重度×${rem.severe ?? 0}`;

  // 1 号私查记录
  const inspBox = $("myInspectionsBox");
  if (me.inspections && me.inspections.length > 0) {
    inspBox.classList.remove("hidden");
    $("myInspectionsList").innerHTML = me.inspections
      .map((n) => `<div>第 ${n.round} 轮暗查 ${n.target_seat}号玩家 → <b>${n.target_camp_zh}阵营（${n.target_role_zh}）</b></div>`)
      .join("");
  } else {
    inspBox.classList.add("hidden");
  }

  // 我的手牌
  $("handCountHint").textContent = `共 ${(me.hand_detail || []).length} 张`;
  $("myHandGrid").innerHTML = (me.hand_detail || []).length
    ? me.hand_detail
        .map(
          (c) => `
          <div class="hand-card-item">
            <div class="hand-card-title">${escapeHtml(c.name)}</div>
            <div class="hand-card-desc">${escapeHtml(c.desc)}</div>
          </div>`
        )
        .join("")
    : `<div class="muted">当前无手牌</div>`;

  // 全桌公开状态
  $("tableMiniGrid").innerHTML = (view.players || [])
    .map((p) => {
      const cls = `mini-seat ${p.seat === me.seat ? "me" : ""} ${!p.alive ? "dead" : ""}`;
      const rev = p.public_revealed_role ? ` · ${p.public_revealed_role}` : "";
      return `<div class="${cls}"><div>${p.name}${p.seat === me.seat ? "(你)" : ""}</div><div class="muted">体力 ${p.hp}/5 · 牌 ${p.hand_count}${rev}</div></div>`;
    })
    .join("");

  // 公共日志
  const logs = (view.recent_log || []).slice(-16).reverse();
  $("publicLogList").innerHTML = logs
    .map((l) => {
      const cls = l.kind === "host" ? "host" : ["pre_mic", "solo_speech", "post_mic"].includes(l.kind) ? "speech" : "";
      const emo = l.emotion ? ` [${l.emotion}]` : "";
      return `<div class="log-row ${cls}"><b>R${l.round} ${escapeHtml(l.speaker)}${escapeHtml(emo)}：</b>${escapeHtml(l.text)}</div>`;
    })
    .join("");

  // 当前轮次与交互面板
  $("stageLine").textContent = data.winner
    ? `终局 · ${data.winner === "explorer" ? "探险者阵营获胜" : "干扰者阵营获胜"}`
    : `第 ${view.round_num} / 8 轮 · ${view.phase_zh}`;

  const prompt = data.pending_prompt;
  const actionCard = $("actionCard");
  if (data.winner) {
    actionCard.classList.remove("has-prompt");
    $("waitingBadge").textContent = "已终局";
    $("liveHint").textContent = data.win_reason || "对局已结束。";
    $("promptBody").innerHTML = "";
    renderedPromptId = null;
    return;
  }

  if (prompt) {
    actionCard.classList.add("has-prompt");
    $("waitingBadge").textContent = "轮到你操作！";
    $("liveHint").textContent = `${prompt.title} — ${prompt.description}`;
    if (renderedPromptId !== prompt.prompt_id) {
      renderedPromptId = prompt.prompt_id;
      renderPromptControls(prompt);
    }
  } else {
    actionCard.classList.remove("has-prompt");
    const waitList = (data.waiting_seats || []).map((s) => `${s}号`).join("、");
    $("waitingBadge").textContent = waitList ? `等待 ${waitList}` : "等待推进";
    $("liveHint").textContent = prog.live_status || "请等待主持人或其余玩家完成当前步骤...";
    $("promptBody").innerHTML = "";
    renderedPromptId = null;
  }
}

async function submitPrompt(promptId, payload) {
  const resp = await fetch("/api/human/submit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token, prompt_id: promptId, payload }),
  });
  const res = await resp.json();
  if (!res.ok) {
    alert(res.message || res.error || "提交失败");
    return;
  }
  renderedPromptId = null;
  $("promptBody").innerHTML = `<div class="muted">已提交，等待其他玩家与裁判结算...</div>`;
  fetchMyState();
}

function renderPromptControls(prompt) {
  const box = $("promptBody");
  box.innerHTML = "";
  const opts = prompt.options || {};

  if (prompt.kind === "open_mic") {
    box.innerHTML = `
      <div class="field">
        <label>抢麦发言内容（若想沉默可直接点「本步沉默」）</label>
        <textarea id="pSpeech" placeholder="说一句试探或观点..."></textarea>
      </div>
      <div class="field">
        <label>情感状态词</label>
        <input type="text" id="pEmotion" value="冷静试探" maxlength="10" />
      </div>
      ${opts.allow_plan ? `<div class="field"><label>集体出牌计划提案（可选，≤30字）</label><input type="text" id="pPlan" placeholder="例如：低血挂6号盾，高血出牌保票" maxlength="30" /></div>` : ""}
      <div class="btn-row">
        <button class="btn-primary" id="btnMicSpeak" type="button">举手发言</button>
        <button class="btn-secondary" id="btnMicPass" type="button">本步沉默</button>
      </div>
    `;
    $("btnMicSpeak").onclick = () => {
      const sp = $("pSpeech").value.trim();
      if (!sp) return alert("请输入发言内容，或点击「本步沉默」");
      submitPrompt(prompt.prompt_id, {
        want_speak: true,
        urgency: 5,
        emotion: $("pEmotion").value.trim() || "认真表态",
        speech: sp,
        plan_proposal: $("pPlan") ? $("pPlan").value.trim() : "",
      });
    };
    $("btnMicPass").onclick = () => submitPrompt(prompt.prompt_id, { want_speak: false });
    return;
  }

  if (prompt.kind === "solo_speech") {
    box.innerHTML = `
      <div class="field">
        <label>你的单独发言</label>
        <textarea id="pSoloSpeech" placeholder="结合刚才的亮牌与扣血发表你的判断..."></textarea>
      </div>
      <div class="field">
        <label>情感状态词</label>
        <input type="text" id="pSoloEmo" value="认真分析" maxlength="10" />
      </div>
      <div class="btn-row">
        <button class="btn-primary" id="btnSoloSend" type="button">提交单独发言</button>
      </div>
    `;
    $("btnSoloSend").onclick = () => {
      const sp = $("pSoloSpeech").value.trim();
      if (!sp) return alert("请输入你的发言内容");
      submitPrompt(prompt.prompt_id, {
        emotion: $("pSoloEmo").value.trim() || "认真分析",
        speech: sp,
      });
    };
    return;
  }

  if (prompt.kind === "action") {
    const handDetail = opts.hand_detail || [];
    let selectedIdx = -1; // -1 表示不暗置
    const grid = document.createElement("div");
    grid.className = "hand-grid";

    const passItem = document.createElement("div");
    passItem.className = "hand-card-item selectable selected";
    passItem.innerHTML = `<div class="hand-card-title">本轮不暗置</div><div class="hand-card-desc">保留全部手牌（注意中度突发未出牌扣 2 血且无投票权）</div>`;
    grid.appendChild(passItem);

    const cardEls = [passItem];
    handDetail.forEach((c, idx) => {
      const el = document.createElement("div");
      el.className = "hand-card-item selectable";
      el.innerHTML = `<div class="hand-card-title">${escapeHtml(c.name)}</div><div class="hand-card-desc">${escapeHtml(c.desc)}</div>`;
      grid.appendChild(el);
      cardEls.push(el);
      el.onclick = () => {
        selectedIdx = idx;
        cardEls.forEach((x) => x.classList.remove("selected"));
        el.classList.add("selected");
        updateExtra5State();
      };
    });
    passItem.onclick = () => {
      selectedIdx = -1;
      cardEls.forEach((x) => x.classList.remove("selected"));
      passItem.classList.add("selected");
      updateExtra5State();
    };

    box.appendChild(grid);

    const extraWrap = document.createElement("label");
    extraWrap.style.cssText = "display:flex;align-items:center;gap:6px;font-size:13px;font-weight:700;margin-top:6px;";
    extraWrap.innerHTML = `<input type="checkbox" id="chkExtra5" /> <span>额外直接明打 1 张【5号·强杀牌】</span>`;
    box.appendChild(extraWrap);

    const updateExtra5State = () => {
      const pickedCard = selectedIdx >= 0 ? handDetail[selectedIdx].card : null;
      const rem5 = (opts.card5_count || 0) - (pickedCard === 5 ? 1 : 0);
      const chk = $("chkExtra5");
      chk.disabled = rem5 < 1;
      if (rem5 < 1) chk.checked = false;
      extraWrap.style.opacity = rem5 < 1 ? "0.45" : "1";
    };
    updateExtra5State();

    const btn = document.createElement("button");
    btn.className = "btn-primary";
    btn.style.marginTop = "8px";
    btn.textContent = "确认落子";
    btn.onclick = () => {
      const pickedCard = selectedIdx >= 0 ? handDetail[selectedIdx].card : null;
      submitPrompt(prompt.prompt_id, {
        hidden_card: pickedCard,
        extra_card5: Boolean($("chkExtra5").checked),
      });
    };
    box.appendChild(btn);
    return;
  }

  if (prompt.kind === "saboteur_reveal") {
    box.innerHTML = `
      <div class="field">
        <label>若公示身份，附带一句摊牌宣言（可选）</label>
        <input type="text" id="pRevSpeech" value="不装了，这轮轻度突发全员扣两点血吧！" />
      </div>
      <div class="btn-row">
        <button class="btn-danger" id="btnDoReveal" type="button">公示身份（全员扣血变 -2）</button>
        <button class="btn-secondary" id="btnKeepHidden" type="button">继续潜伏（维持 -1）</button>
      </div>
    `;
    $("btnDoReveal").onclick = () =>
      submitPrompt(prompt.prompt_id, { reveal: true, speech: $("pRevSpeech").value.trim() });
    $("btnKeepHidden").onclick = () => submitPrompt(prompt.prompt_id, { reveal: false });
    return;
  }

  if (prompt.kind === "card_target") {
    const row = document.createElement("div");
    row.className = "btn-row";
    for (const t of opts.valid_targets || []) {
      const b = document.createElement("button");
      b.className = "target-btn";
      b.textContent = `选择 ${t}号玩家`;
      b.onclick = () => submitPrompt(prompt.prompt_id, { target_seat: t });
      row.appendChild(b);
    }
    box.appendChild(row);
    return;
  }

  if (prompt.kind === "vote") {
    const row = document.createElement("div");
    row.className = "btn-row";
    for (const t of opts.eligible_targets || []) {
      const b = document.createElement("button");
      b.className = "target-btn";
      b.textContent = `投 ${t}号玩家`;
      b.onclick = () => submitPrompt(prompt.prompt_id, { target_seat: t });
      row.appendChild(b);
    }
    if (!opts.must_vote) {
      const ab = document.createElement("button");
      ab.className = "btn-secondary";
      ab.textContent = "本轮弃票";
      ab.onclick = () => submitPrompt(prompt.prompt_id, { target_seat: null });
      row.appendChild(ab);
    }
    box.appendChild(row);
  }
}

function escapeHtml(s) {
  return String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

// 绑定事件
$("btnJoinRoom").addEventListener("click", async () => {
  $("joinErr").textContent = "";
  const room_code = $("inputRoomCode").value.trim();
  const nickname = $("inputNickname").value.trim();
  const resp = await fetch("/api/lobby/join", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ room_code, nickname }),
  });
  const res = await resp.json();
  if (!res.ok) {
    $("joinErr").textContent = res.error || "加入失败";
    return;
  }
  token = res.player.token;
  localStorage.setItem("ua_human_token", token);
  fetchMyState();
});

$("btnLeaveRoom").addEventListener("click", async () => {
  if (token) {
    await fetch("/api/lobby/remove", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token }),
    });
  }
  localStorage.removeItem("ua_human_token");
  token = "";
  fetchMyState();
});

$("btnTogglePrivacy").addEventListener("click", () => {
  privacyMasked = !privacyMasked;
  document.body.classList.toggle("privacy-masked", privacyMasked);
  $("btnTogglePrivacy").textContent = privacyMasked ? "防偷窥：显示身份" : "防偷窥：隐藏身份";
  if (currentState && currentState.status !== "waiting") renderGame(currentState);
});

function setupSSE() {
  if (sse) sse.close();
  sse = new EventSource("/api/events");
  const refresh = () => fetchMyState();
  sse.addEventListener("lobby_changed", refresh);
  sse.addEventListener("human_prompt", refresh);
  sse.addEventListener("state_changed", refresh);
  sse.addEventListener("beat", refresh);
  sse.addEventListener("reset", () => {
    renderedPromptId = null;
    fetchMyState();
  });
  window.addEventListener("beforeunload", () => sse?.close());
}

setupSSE();
fetchMyState();
