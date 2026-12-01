/**
 * 《未知探险》极简浅色对局演播台前端控制脚本
 * - 克制淡色界面，突出表现：对局发言、行动出牌、任务事件三类关键信息
 * - 实时 SSE 合并拉取 + 上帝/探险者视角切换 + 16:9 录屏模式
 */

import { UnknownAdventureStudio3D } from "/studio3d.js";

const SEAT_POS = {
  1: { x: 35, y: 18 },
  2: { x: 65, y: 18 },
  3: { x: 85, y: 38 },
  4: { x: 85, y: 70 },
  5: { x: 65, y: 86 },
  6: { x: 35, y: 86 },
  7: { x: 15, y: 70 },
  8: { x: 15, y: 38 },
};

// 低饱和柔和莫兰迪头像底色（与 8 套人设一一对应，不刺眼又易分辨）
const SOFT_PALETTE = {
  glasses_prism: { bg: "#e8f1f8", stroke: "#2c4c6b" },
  wolf_visor: { bg: "#f6eae8", stroke: "#7a3535" },
  fox_mask: { bg: "#f8f0e3", stroke: "#8a5a2b" },
  compass_helm: { bg: "#e7f3ee", stroke: "#285c4b" },
  eye_monocle: { bg: "#f0ecf7", stroke: "#554275" },
  dice_crown: { bg: "#f7ecec", stroke: "#7c3f49" },
  shield_crest: { bg: "#e8f3f2", stroke: "#2c5d5c" },
  mic_spark: { bg: "#f6f2e2", stroke: "#756026" },
};

const CARD_META = {
  1: { short: "1号·暗查", cls: "card-inspect" },
  2: { short: "2号·险抽", cls: "card-utility" },
  3: { short: "3号·邻击", cls: "card-attack" },
  4: { short: "4号·权票", cls: "card-utility" },
  5: { short: "5号·强杀", cls: "card-attack" },
  6: { short: "6号·防护", cls: "card-shield" },
};

const EVENT_RULE_SHORT = {
  safe: "全员无扣血 · 2号牌摸2张",
  mild: "全员 -1 体力（行动干扰者公示后 -2）",
  moderate: "出牌者 -1 / 未出牌者 -2（无视6号盾）",
  severe: "全员 -2 体力（6号盾可全免）",
};

const TAB_ID = `tab_${Math.random().toString(36).slice(2, 10)}`;
const audioBus = typeof BroadcastChannel !== "undefined" ? new BroadcastChannel("ua_audio_mutex") : null;

const appState = {
  view: "god",
  dimMode: "2d",           // "2d" | "3d"
  cameraMode: "auto",
  filter: "all",
  pinnedBeatId: null,
  data: null,
  sse: null,
  // 语音播报与严格防重复状态
  playedBeatIds: new Set(),
  playSeq: 0,
  playingBeatId: null,
  audioLoadingBeatId: null,
  audioBlockedBeatId: null,
  activeAudio: null,
  activeBlobUrl: null,
  previewAudio: null,
  previewPlayingId: null,
};

const $ = (id) => document.getElementById(id);
let studio3d = null;

function stripLeadingEmoji(str) {
  return String(str || "")
    .replace(/^[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\uFE0F\s]+/u, "")
    .trim();
}

// ----------------------------------------------------------------------
// 淡雅线描风格 8 人设矢量头像（情感词驱动微表情）
// ----------------------------------------------------------------------
function classifyMood(emotion, alive) {
  if (!alive) return "dead";
  const e = String(emotion || "");
  if (/笑|窃喜|兴致|挑眉|玩味|胜券|温和|轻描/.test(e)) return "smirk";
  if (/警觉|冷|质问|逼|杀|戒备|蹙眉|凝重|拍桌|反驳|施压/.test(e)) return "intense";
  if (/恍然|惊|震|慌/.test(e)) return "shock";
  return "calm";
}

function renderAvatarSVG(persona, emotion, alive, size = 64) {
  const motif = persona?.avatar_motif || "glasses_prism";
  const pal = SOFT_PALETTE[motif] || { bg: "#eef2f6", stroke: "#334155" };
  const stroke = alive ? pal.stroke : "#64748b";
  const bg = alive ? pal.bg : "#e5e7eb";
  const mood = classifyMood(emotion, alive);

  let eyes = `<circle cx="24" cy="31" r="2.2" fill="${stroke}"/><circle cx="40" cy="31" r="2.2" fill="${stroke}"/>`;
  let brows = `<path d="M19 25 Q24 23.5 28 25" stroke="${stroke}" stroke-width="1.8" fill="none" stroke-linecap="round"/><path d="M36 25 Q40 23.5 45 25" stroke="${stroke}" stroke-width="1.8" fill="none" stroke-linecap="round"/>`;
  let mouth = `<path d="M27 42 Q32 43.8 37 42" stroke="${stroke}" stroke-width="1.8" stroke-linecap="round" fill="none"/>`;

  if (mood === "smirk") {
    eyes = `<path d="M20 31 Q24 28.5 28 31" stroke="${stroke}" stroke-width="2" fill="none" stroke-linecap="round"/><path d="M36 31 Q40 28.5 44 31" stroke="${stroke}" stroke-width="2" fill="none" stroke-linecap="round"/>`;
    brows = `<path d="M19 24.5 Q24 23 28 24.5" stroke="${stroke}" stroke-width="1.8" fill="none"/><path d="M36 22.5 Q41 21 45 24" stroke="${stroke}" stroke-width="1.8" fill="none"/>`;
    mouth = `<path d="M26 42 Q33 45.5 40 40" stroke="${stroke}" stroke-width="2" stroke-linecap="round" fill="none"/>`;
  } else if (mood === "intense") {
    eyes = `<rect x="20.5" y="29.5" width="6.5" height="2.6" rx="1.2" fill="${stroke}"/><rect x="37" y="29.5" width="6.5" height="2.6" rx="1.2" fill="${stroke}"/>`;
    brows = `<path d="M19 24 L29 27" stroke="${stroke}" stroke-width="2.1" stroke-linecap="round"/><path d="M45 24 L35 27" stroke="${stroke}" stroke-width="2.1" stroke-linecap="round"/>`;
    mouth = `<path d="M27 42.5 L37 42" stroke="${stroke}" stroke-width="2" stroke-linecap="round"/>`;
  } else if (mood === "shock") {
    eyes = `<circle cx="24" cy="31" r="3" fill="none" stroke="${stroke}" stroke-width="1.8"/><circle cx="40" cy="31" r="3" fill="none" stroke="${stroke}" stroke-width="1.8"/>`;
    mouth = `<circle cx="32" cy="42.5" r="2.8" fill="none" stroke="${stroke}" stroke-width="1.8"/>`;
  } else if (mood === "dead") {
    eyes = `<path d="M20 28 L27 34 M27 28 L20 34 M37 28 L44 34 M44 28 L37 34" stroke="${stroke}" stroke-width="2" stroke-linecap="round"/>`;
    brows = "";
    mouth = `<path d="M26 44 Q32 41 38 44" stroke="${stroke}" stroke-width="1.8" fill="none"/>`;
  }

  let accessory = "";
  switch (motif) {
    case "glasses_prism":
      accessory = `<rect x="17" y="27.5" width="12.5" height="7.2" rx="2" fill="rgba(255,255,255,0.55)" stroke="${stroke}" stroke-width="1.6"/><rect x="34.5" y="27.5" width="12.5" height="7.2" rx="2" fill="rgba(255,255,255,0.55)" stroke="${stroke}" stroke-width="1.6"/><line x1="29.5" y1="31" x2="34.5" y2="31" stroke="${stroke}" stroke-width="1.6"/>`;
      break;
    case "wolf_visor":
      accessory = `<polygon points="16,19 21,9 26,18" fill="${stroke}" opacity="0.22" stroke="${stroke}" stroke-width="1.4"/><polygon points="48,19 43,9 38,18" fill="${stroke}" opacity="0.22" stroke="${stroke}" stroke-width="1.4"/>`;
      break;
    case "fox_mask":
      accessory = `<polygon points="15,20 20,9 27,17" fill="${stroke}" opacity="0.24" stroke="${stroke}" stroke-width="1.4"/><polygon points="49,20 44,9 37,17" fill="${stroke}" opacity="0.24" stroke="${stroke}" stroke-width="1.4"/>`;
      break;
    case "compass_helm":
      accessory = `<polygon points="32,7 34.5,14 41,14 35.5,17.5 32,20 28.5,17.5 23,14 29.5,14" fill="${stroke}" opacity="0.28" stroke="${stroke}" stroke-width="1.2"/>`;
      break;
    case "eye_monocle":
      accessory = `<circle cx="40" cy="31" r="7" fill="rgba(255,255,255,0.5)" stroke="${stroke}" stroke-width="1.6"/><line x1="46.5" y1="35" x2="49" y2="52" stroke="${stroke}" stroke-width="1.2" stroke-dasharray="2,2"/>`;
      break;
    case "dice_crown":
      accessory = `<polygon points="19,18 23,10 28,15 32,8 36,15 41,10 45,18" fill="${stroke}" opacity="0.24" stroke="${stroke}" stroke-width="1.4"/>`;
      break;
    case "shield_crest":
      accessory = `<path d="M16 51 L32 58 L48 51" stroke="${stroke}" stroke-width="1.8" fill="none" stroke-linecap="round"/>`;
      break;
    case "mic_spark":
      accessory = `<path d="M14 31 A18 18 0 0 1 50 31" stroke="${stroke}" stroke-width="1.8" fill="none"/><path d="M48 33 L42 42" stroke="${stroke}" stroke-width="1.8" stroke-linecap="round"/><circle cx="41" cy="43" r="2" fill="${stroke}"/>`;
      break;
  }

  return `
    <svg viewBox="0 0 64 64" width="${size}" height="${size}" xmlns="http://www.w3.org/2000/svg">
      <rect width="64" height="64" fill="${bg}"/>
      <path d="M13 64 C16 50, 48 50, 51 64 Z" fill="${stroke}" opacity="0.14"/>
      <circle cx="32" cy="33" r="16" fill="#ffffff" stroke="${stroke}" stroke-width="1.8"/>
      ${brows}
      ${eyes}
      ${mouth}
      ${accessory}
    </svg>
  `;
}

function renderHostAvatarSVG(size = 64) {
  return `
    <svg viewBox="0 0 64 64" width="${size}" height="${size}" xmlns="http://www.w3.org/2000/svg">
      <rect width="64" height="64" fill="#eaedf3"/>
      <path d="M12 64 C15 49, 49 49, 52 64 Z" fill="#334155" opacity="0.22"/>
      <polygon points="27,52 32,56 37,52 32,59" fill="#334155"/>
      <rect x="26" y="14" width="12" height="22" rx="6" fill="#ffffff" stroke="#334155" stroke-width="2"/>
      <line x1="29" y1="21" x2="35" y2="21" stroke="#64748b" stroke-width="1.5"/>
      <line x1="29" y1="26" x2="35" y2="26" stroke="#64748b" stroke-width="1.5"/>
      <path d="M21 31 A11 11 0 0 0 43 31" fill="none" stroke="#334155" stroke-width="2" stroke-linecap="round"/>
      <line x1="32" y1="42" x2="32" y2="48" stroke="#334155" stroke-width="2"/>
      <line x1="25" y1="48" x2="39" y2="48" stroke="#334155" stroke-width="2" stroke-linecap="round"/>
    </svg>
  `;
}

const PHASE_STEPS_DEF = [
  { key: "pre_open_mic", idx: 1, label: "行动前公麦" },
  { key: "action_select", idx: 2, label: "暗置行动牌" },
  { key: "reveal_resolve", idx: 3, label: "公布与结算" },
  { key: "solo_speech", idx: 4, label: "单独发言" },
  { key: "post_open_mic", idx: 5, label: "投票前公麦" },
  { key: "voting", idx: 6, label: "投票淘汰" },
];

// ----------------------------------------------------------------------
// 数据拉取与渲染（合并高频 SSE 通知）
// ----------------------------------------------------------------------
let _fetchInFlight = false;
let _fetchQueued = false;
let _sseTimer = null;

async function fetchState() {
  if (_fetchInFlight) {
    _fetchQueued = true;
    return;
  }
  _fetchInFlight = true;
  try {
    const resp = await fetch(`/api/state?view=${appState.view}`, { cache: "no-store" });
    if (!resp.ok) return;
    appState.data = await resp.json();
    renderAll();
  } finally {
    _fetchInFlight = false;
    if (_fetchQueued) {
      _fetchQueued = false;
      fetchState();
    }
  }
}

function scheduleFetchState() {
  if (_sseTimer) clearTimeout(_sseTimer);
  _sseTimer = setTimeout(() => {
    _sseTimer = null;
    fetchState();
  }, 80);
}

function getActiveBeat() {
  const beats = appState.data?.beats || [];
  if (!beats.length) return null;
  if (appState.pinnedBeatId !== null) {
    const found = beats.find((b) => b.beat_id === appState.pinnedBeatId);
    if (found) return found;
  }
  return beats[beats.length - 1];
}

function renderAll() {
  const data = appState.data;
  if (!data || data.error) return;

  document.body.classList.toggle("view-god", appState.view === "god");
  document.body.classList.toggle("view-explorer", appState.view === "explorer");

  const studio = data.studio || {};
  $("metaMode").textContent =
    studio.mode === "glm" ? `GLM · ${studio.model || "glm-4.7"}` : "离线模拟";
  $("metaRound").textContent = data.winner
    ? `终局 · ${data.winner === "explorer" ? "探险者胜" : "干扰者胜"}`
    : `第 ${data.round_num} / 8 轮 · ${data.phase_zh}`;
  $("metaDeck").textContent = `牌库 ${data.deck_remaining}`;

  // GLM 真实调用状态条（显式回报调用成功与报错，绝不静默掩盖）
  const teleEl = $("metaTelemetry");
  const tele = studio.telemetry || {};
  if (studio.mode === "glm") {
    teleEl.classList.remove("hidden", "telemetry-ok", "telemetry-err");
    if (tele.last_error) {
      teleEl.textContent = `GLM 异常(回退${tele.fallback_count || 0}): ${tele.last_error.slice(0, 36)}`;
      teleEl.classList.add("telemetry-err");
      teleEl.title = tele.last_error;
    } else if (tele.calls_ok > 0) {
      teleEl.textContent = `GLM 正常 · 已调用 ${tele.calls_ok} 次 (${tele.last_latency_ms || 0}ms)`;
      teleEl.classList.add("telemetry-ok");
      teleEl.title = `Prompt tokens: ${tele.prompt_tokens || 0}, Completion tokens: ${tele.completion_tokens || 0}`;
    } else {
      teleEl.textContent = studio.has_api_key ? "GLM 已就绪" : "未配置 GLM Key";
      teleEl.classList.add(studio.has_api_key ? "telemetry-ok" : "telemetry-err");
    }
  } else {
    teleEl.classList.add("hidden");
  }

  const isBusy = Boolean(studio.busy);
  const isAuto = Boolean(studio.auto_running);
  const finished = data.phase === "game_over";

  $("btnStep").disabled = isBusy || finished;
  $("btnCinemaStep").disabled = isBusy || finished;
  $("btnStep").textContent = isBusy ? "思考中..." : finished ? "已终局" : "下一步";

  $("btnAuto").disabled = finished;
  $("btnAuto").classList.toggle("playing", isAuto);
  $("btnAuto").textContent = isAuto ? "暂停播放" : "自动播放";
  $("btnCinemaAuto").textContent = isAuto ? "暂停 (P)" : "自动播放 (P)";

  // 语音开关按钮状态
  const voiceBtn = $("btnVoiceToggle");
  const voiceOn = Boolean(studio.voice_enabled && studio.has_minimax_key);
  voiceBtn.classList.toggle("voice-on", voiceOn);
  voiceBtn.textContent = !studio.has_minimax_key
    ? "语音: 无Key"
    : voiceOn
      ? `语音: 开 ${studio.voice_speed || 1.1}x`
      : "语音: 关";
  voiceBtn.title = studio.last_tts_error
    ? `TTS 异常: ${studio.last_tts_error}`
    : `已定制声线 ${studio.custom_voices_count || 0}/${studio.total_voices_count || 9}`;

  $("hudRoundTag").textContent = `第 ${data.round_num} / 8 轮 · ${data.phase_zh}`;
  $("hudViewTag").textContent = appState.view === "god" ? "上帝视角" : "探险者视角";

  renderEventRail(data);
  renderPhaseBar(data);
  const activeBeat = getActiveBeat();
  renderCenterTable(data, activeBeat);
  renderSeats(data, activeBeat);
  renderTacticalLinks(activeBeat);
  renderDirectorOverlay(data, activeBeat);
  renderCamera(activeBeat);
  renderScriptFeed(data, activeBeat);
  if (appState.dimMode === "3d" && studio3d) {
    studio3d.update(data, appState.view, appState.cameraMode, activeBeat);
  }
  maybeTriggerBeatAudio(data, studio);
}

function renderPhaseBar(data) {
  const container = $("phaseSteps");
  const prog = data.progress || {};
  const studio = data.studio || {};
  const curPhase = data.phase;
  const curIdx = PHASE_STEPS_DEF.findIndex((s) => s.key === curPhase);
  const isSafe = Boolean(prog.is_safe_revealed);

  container.innerHTML = "";
  PHASE_STEPS_DEF.forEach((step, i) => {
    if (i > 0) {
      const arrow = document.createElement("span");
      arrow.className = "phase-arrow";
      arrow.textContent = "›";
      container.appendChild(arrow);
    }

    const el = document.createElement("span");
    el.className = "phase-step";
    const isSkipped = isSafe && (step.key === "post_open_mic" || step.key === "voting");

    if (curPhase === "game_over") {
      el.classList.add("done");
    } else if (isSkipped) {
      el.classList.add("skipped");
    } else if (i < curIdx) {
      el.classList.add("done");
    } else if (i === curIdx) {
      el.classList.add("active");
    }

    let suffix = "";
    if (i === curIdx && curPhase === "pre_open_mic" && prog.mic_limit) {
      suffix = ` ${prog.mic_done || 0}/${prog.mic_limit}`;
    } else if (i === curIdx && curPhase === "post_open_mic" && prog.mic_limit) {
      suffix = ` ${prog.mic_done || 0}/${prog.mic_limit}`;
    } else if (i === curIdx && curPhase === "solo_speech" && prog.solo_total) {
      suffix = ` ${prog.solo_done || 0}/${prog.solo_total}`;
    } else if (isSkipped) {
      suffix = "(跳过)";
    }

    el.innerHTML = `<span class="step-idx">${i < curIdx && !isSkipped ? "✓" : step.idx}</span><span>${step.label}${suffix}</span>`;
    container.appendChild(el);
  });

  const dot = $("phaseLiveDot");
  dot.classList.toggle("busy", Boolean(studio.busy));
  const statusStr = prog.live_status || (prog.next_hint ? `待推进：${prog.next_hint}` : "");
  if (statusStr) $("liveStatusText").textContent = statusStr;
}

function renderEventRail(data) {
  const rail = $("eventRail");
  rail.innerHTML = "";
  for (const item of data.event_deck || []) {
    const slot = document.createElement("div");
    slot.className = "event-slot";
    if (item.round === data.round_num && data.phase !== "game_over") slot.classList.add("current");
    else if (item.round < data.round_num) slot.classList.add("past");

    slot.innerHTML = `
      <span class="r-num">第${item.round}轮</span>
      <span class="ev-badge ev-${item.event}">${item.event_zh}</span>
    `;
    rail.appendChild(slot);
  }
}

function renderCenterTable(data, activeBeat) {
  const card = $("centerEventCard");
  card.classList.remove("ev-card-safe", "ev-card-mild", "ev-card-moderate", "ev-card-severe");

  const curEventItem = (data.event_deck || []).find((e) => e.round === data.round_num);
  const rem = data.remaining_event_counts || {};
  const ruleEl = $("centerEventRule");

  $("centerRoundLabel").textContent = data.winner
    ? "终局判定"
    : `第 ${data.round_num} 轮 · ${data.phase_zh}`;

  if (data.winner) {
    $("centerEventTitle").textContent =
      data.winner === "explorer" ? "探险者阵营获胜" : "干扰者阵营获胜";
    ruleEl.classList.add("hidden");
    card.classList.add(data.winner === "explorer" ? "ev-card-safe" : "ev-card-severe");
  } else if (
    curEventItem &&
    curEventItem.event !== "unknown" &&
    data.phase !== "pre_open_mic" &&
    data.phase !== "action_select"
  ) {
    $("centerEventTitle").textContent = curEventItem.event_zh;
    ruleEl.textContent = EVENT_RULE_SHORT[curEventItem.event] || "";
    ruleEl.classList.remove("hidden");
    card.classList.add(`ev-card-${curEventItem.event}`);
  } else if (appState.view === "god" && curEventItem) {
    $("centerEventTitle").textContent = `底牌：${curEventItem.event_zh}`;
    ruleEl.textContent = EVENT_RULE_SHORT[curEventItem.event] || "";
    ruleEl.classList.remove("hidden");
  } else {
    $("centerEventTitle").textContent = "任务待公布";
    ruleEl.classList.add("hidden");
  }

  $("centerEventSub").textContent =
    `剩余：安全×${rem.safe ?? 0} · 轻度×${rem.mild ?? 0} · 中度×${rem.moderate ?? 0} · 重度×${rem.severe ?? 0}`;
}

function getLatestRoundPlayedCards(data) {
  const summaries = data.round_summaries || [];
  const curSummary = summaries.find((s) => s.round === data.round_num);
  return curSummary ? curSummary.played_cards || {} : {};
}

function renderSeats(data, activeBeat) {
  const layer = $("seatsLayer");
  layer.innerHTML = "";

  const focusSet = new Set(activeBeat?.focus_seats || []);
  const speakerSeat = activeBeat?.speaker_seat ?? null;
  const isCloseup = effectiveCamera(activeBeat) === "closeup" && speakerSeat !== null;
  const revealedPlayed = getLatestRoundPlayedCards(data);
  const linkTargets = new Set((activeBeat?.links || []).map((l) => l.to));

  for (const p of data.players || []) {
    const pos = SEAT_POS[p.seat];
    const el = document.createElement("div");
    el.className = "seat-card";
    el.style.left = `${pos.x}%`;
    el.style.top = `${pos.y}%`;

    if (!p.alive) el.classList.add("eliminated");
    if (speakerSeat === p.seat) el.classList.add("speaking");
    else if (linkTargets.has(p.seat) && activeBeat?.kind === "resolve") el.classList.add("action-focus");
    else if (isCloseup && !focusSet.has(p.seat)) el.classList.add("dimmed");

    const shortRole = (r, zh) => {
      if (r === "linguistic") return "语言干扰";
      if (r === "action") return "行动干扰";
      return zh || "探险者";
    };
    let roleHtml = `<span class="role-tag role-unknown">身份未知</span>`;
    if (appState.view === "god" && p.role) {
      roleHtml = `<span class="role-tag role-${p.role}">${shortRole(p.role, p.role_zh)}</span>`;
    } else if (p.public_revealed_role) {
      roleHtml = `<span class="role-tag role-action">公示·行动干扰</span>`;
    }

    const hpPips = Array.from({ length: p.max_hp }, (_, idx) => {
      const on = idx < p.hp;
      const low = p.hp <= 2;
      return `<span class="hp-pip ${on ? "on" : ""} ${low ? "low" : ""}"></span>`;
    }).join("");

    // 右上角高亮出牌/状态徽章（突出“出了什么牌”）
    let statusBadge = "";
    const curCards = revealedPlayed[String(p.seat)] || [];
    if (!p.alive) {
      const why = p.eliminated_reason === "voted_out" ? "放逐" : "0血";
      statusBadge = `<span class="seat-status-badge dead">R${p.eliminated_round} ${why}</span>`;
    } else if (curCards.length > 0) {
      const primary = curCards[0];
      const meta = CARD_META[primary] || { short: `${primary}号牌`, cls: "" };
      const extra = curCards.length > 1 ? ` + ${curCards[1]}号` : "";
      const voteFlag = p.round_has_vote_boost ? " · 1.5票" : "";
      statusBadge = `<span class="seat-status-badge ${meta.cls}">出牌 ${meta.short}${extra}${voteFlag}</span>`;
    } else if (p.round_shield_active && (appState.view === "god" || data.phase !== "action_select")) {
      statusBadge = `<span class="seat-status-badge card-shield">6号·防护</span>`;
    } else if (appState.view === "god" && (p.round_hidden_card || p.round_extra_card5)) {
      const parts = [];
      if (p.round_hidden_card) parts.push(`暗置${p.round_hidden_card}号`);
      if (p.round_extra_card5) parts.push("明打5号");
      const meta = CARD_META[p.round_hidden_card || 5] || { cls: "" };
      statusBadge = `<span class="seat-status-badge ${meta.cls}">${parts.join("+")}</span>`;
    }

    let handHtml = "";
    if (appState.view === "god" && Array.isArray(p.hand)) {
      const chips = p.hand.map((c) => `<span class="mini-card">${c}</span>`).join("");
      handHtml = `<div class="hand-row">${chips || '<span class="mini-card">空</span>'}</div>`;
    }

    const activeEmo =
      speakerSeat === p.seat && activeBeat?.emotion ? activeBeat.emotion : p.last_emotion;
    const isSpeakingAudio =
      speakerSeat === p.seat &&
      activeBeat &&
      appState.playingBeatId === activeBeat.beat_id;
    const waveHtml = isSpeakingAudio
      ? `<span class="voice-wave" title="语音播报中"><i></i><i></i><i></i></span>`
      : "";

    el.innerHTML = `
      ${statusBadge}
      <div class="seat-top">
        <div class="seat-avatar">${renderAvatarSVG(p.persona, activeEmo, p.alive, 36)}</div>
        <div class="seat-id-block">
          <div class="seat-name-row">
            <span class="seat-name">${p.name}${waveHtml}</span>
            ${roleHtml}
          </div>
          <div class="seat-persona">${p.persona.codename} · 体力 ${p.hp}/${p.max_hp}</div>
        </div>
      </div>
      <div class="hp-bar">${hpPips}</div>
      <div class="seat-footer">
        <span class="emo-pill">${activeEmo || "观察中"}</span>
        <span class="card-count-pill">手牌 ${p.hand_count}</span>
      </div>
      ${handHtml}
    `;
    layer.appendChild(el);
  }
}

function renderTacticalLinks(activeBeat) {
  const svg = $("tacticalLinks");
  const links = activeBeat?.links || [];
  if (!links.length) {
    svg.innerHTML = "";
    return;
  }

  const colorMap = {
    attack: "#c2410c",
    snipe: "#c81e1e",
    inspect: "#1d4ed8",
    vote: "#b45309",
    shield: "#047857",
  };

  let defs = `<defs>`;
  for (const [k, col] of Object.entries(colorMap)) {
    defs += `
      <marker id="arrow_${k}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="${col}" />
      </marker>`;
  }
  defs += `</defs>`;

  let body = "";
  for (const lnk of links) {
    const p1 = SEAT_POS[lnk.from];
    const p2 = SEAT_POS[lnk.to];
    if (!p1 || !p2) continue;
    const col = colorMap[lnk.kind] || "#1d4ed8";
    const x1 = p1.x * 10;
    const y1 = p1.y * 5.62;
    const x2 = p2.x * 10;
    const y2 = p2.y * 5.62;

    if (lnk.from === lnk.to) {
      body += `<circle cx="${x1}" cy="${y1}" r="50" fill="none" stroke="${col}" stroke-width="2.5" stroke-dasharray="6 4" opacity="0.85"/>`;
      continue;
    }

    const cx = ((x1 + x2) / 2) * 0.72 + 500 * 0.28;
    const cy = ((y1 + y2) / 2) * 0.72 + 281 * 0.28;
    const sw = lnk.kind === "snipe" ? 3.2 : 2.2;
    const dash = lnk.kind === "inspect" ? 'stroke-dasharray="6 4"' : "";

    // 将标签落在靠近出手端的贝塞尔点 (t=0.26)，避开圆桌中央的事件卡文字
    const t = 0.26;
    const lx = (1 - t) * (1 - t) * x1 + 2 * (1 - t) * t * cx + t * t * x2;
    const ly = (1 - t) * (1 - t) * y1 + 2 * (1 - t) * t * cy + t * t * y2;
    const shortLabel = String(lnk.label || "").replace(/\(无视6号\)/g, "");
    const pillW = Math.max(66, shortLabel.length * 10 + 18);

    body += `
      <path d="M ${x1} ${y1} Q ${cx} ${cy} ${x2} ${y2}"
            fill="none" stroke="${col}" stroke-width="${sw}" ${dash}
            marker-end="url(#arrow_${lnk.kind})" opacity="0.88"/>
      <rect x="${lx - pillW / 2}" y="${ly - 10}" width="${pillW}" height="19" rx="5" fill="#ffffff" stroke="${col}" stroke-width="1.2"/>
      <text x="${lx}" y="${ly + 3}" text-anchor="middle" fill="${col}" font-size="10.5" font-weight="800">${escapeHtml(shortLabel)}</text>
    `;
  }

  svg.innerHTML = defs + body;
}

function renderDirectorOverlay(data, activeBeat) {
  // 1. 顶部关键高光提示条（干净文字，去除浮夸 emoji）
  const banner = $("varietyBanner");
  banner.classList.remove("banner-danger", "banner-safe", "banner-warn");
  if (activeBeat?.highlight) {
    banner.textContent = stripLeadingEmoji(activeBeat.highlight);
    if (["skill", "elimination"].includes(activeBeat.kind) || /突发|强杀|淘汰|放逐/.test(activeBeat.highlight)) {
      banner.classList.add("banner-danger");
    } else if (/神盾|安全|探险者阵营获胜|精准投出/.test(activeBeat.highlight)) {
      banner.classList.add("banner-safe");
    } else {
      banner.classList.add("banner-warn");
    }
    banner.classList.remove("hidden");
  } else {
    banner.classList.add("hidden");
  }

  // 2. 底部发言栏整体边框强调类型
  const dock = $("subtitleDock");
  dock.classList.remove("dock-host", "dock-speech", "dock-event", "dock-safe");
  const kindTag = $("subKindTag");
  kindTag.className = "sub-kind-tag";

  const kindMeta = {
    host: ["主持人 · 控场", "tag-host", "dock-host"],
    pre_mic: ["行动前公麦", "tag-speech", "dock-speech"],
    solo_speech: ["单独发言", "tag-speech", "dock-speech"],
    post_mic: ["投票前公麦", "tag-speech", "dock-speech"],
    action_submit: ["行动落子", "tag-vote", "dock-speech"],
    reveal: ["任务公布", "tag-event", "dock-event"],
    skill: ["技能触发", "tag-event", "dock-event"],
    resolve: ["本轮结算", "tag-event", "dock-event"],
    vote: ["投票结果", "tag-vote", "dock-event"],
    elimination: ["淘汰出局", "tag-event", "dock-event"],
    game_over: ["终局揭晓", "tag-safe", "dock-safe"],
    system: ["对局进度", "", ""],
  };
  const [label, tagCls, dockCls] = kindMeta[activeBeat?.kind] || ["裁判", "", ""];
  kindTag.textContent = label;
  if (tagCls) kindTag.classList.add(tagCls);
  if (dockCls) {
    if (activeBeat?.kind === "reveal" && activeBeat?.payload?.event === "safe") {
      kindTag.className = "sub-kind-tag tag-safe";
      dock.classList.add("dock-safe");
    } else {
      dock.classList.add(dockCls);
    }
  }

  // 3. 上帝视角内心博弈卡片
  const osCard = $("mindOsCard");
  if (appState.view === "god" && activeBeat?.thought) {
    $("mindOsWho").textContent = activeBeat.speaker_seat ? `${activeBeat.speaker_seat}号玩家` : "上帝视角";
    $("mindOsBody").textContent = activeBeat.thought;
    osCard.classList.remove("hidden");
  } else {
    osCard.classList.add("hidden");
  }

  // 4. 说话人头像、姓名、情感词与正文
  const speakerPlayer = activeBeat?.speaker_seat
    ? (data.players || []).find((p) => p.seat === activeBeat.speaker_seat)
    : null;

  if (speakerPlayer) {
    $("subAvatar").innerHTML = renderAvatarSVG(
      speakerPlayer.persona,
      activeBeat.emotion || speakerPlayer.last_emotion,
      speakerPlayer.alive,
      64
    );
    $("subSpeaker").textContent = speakerPlayer.name;
    $("subPersona").textContent = `${speakerPlayer.persona.codename} · ${speakerPlayer.persona.archetype}`;
    $("subPersona").classList.remove("hidden");
  } else if (activeBeat?.kind === "host") {
    $("subAvatar").innerHTML = renderHostAvatarSVG(64);
    $("subSpeaker").textContent = "现场主持人";
    $("subPersona").textContent = stripLeadingEmoji(activeBeat.title || "").replace(/^主持人\s*[·・]\s*/, "");
    $("subPersona").classList.remove("hidden");
  } else {
    $("subAvatar").innerHTML = renderHostAvatarSVG(64);
    $("subSpeaker").textContent = stripLeadingEmoji(activeBeat?.title || "裁判播报");
    $("subPersona").classList.add("hidden");
  }

  if (activeBeat?.emotion) {
    $("subEmotion").textContent = activeBeat.emotion;
    $("subEmotion").classList.remove("hidden");
  } else {
    $("subEmotion").classList.add("hidden");
  }

  if (activeBeat?.sfx_cue) {
    $("subSfx").textContent = `音效: ${activeBeat.sfx_cue}`;
    $("subSfx").classList.remove("hidden");
  } else {
    $("subSfx").classList.add("hidden");
  }

  // 底部声波与手动播放/重播按钮
  const audioUrl = activeBeat?.payload?.audio_url;
  const isPlayingThis = Boolean(activeBeat && appState.playingBeatId === activeBeat.beat_id);
  const isLoadingThis = Boolean(activeBeat && appState.audioLoadingBeatId === activeBeat.beat_id);
  const isBlockedThis = Boolean(activeBeat && appState.audioBlockedBeatId === activeBeat.beat_id);
  $("subVoiceWave").classList.toggle("hidden", !isPlayingThis);
  const playBtn = $("btnPlaySubAudio");
  if (audioUrl) {
    playBtn.classList.remove("hidden");
    playBtn.textContent = isLoadingThis
      ? "合成语音中..."
      : isPlayingThis
        ? "播放中"
        : isBlockedThis
          ? "点击播放语音"
          : "重播语音";
    playBtn.disabled = isLoadingThis || isPlayingThis;
  } else {
    playBtn.classList.add("hidden");
  }

  $("subText").textContent = stripLeadingEmoji(activeBeat?.public_text || "");
}

// ----------------------------------------------------------------------
// MiniMax 语音自动播报与防重复引擎
// - 全局单例音频 + fetch(Blob) 一次拉取杜绝 Range 重播
// - playedBeatIds 严格去重 + BroadcastChannel 跨标签页音频互斥（杜绝双窗口叠音）
// ----------------------------------------------------------------------
if (audioBus) {
  audioBus.onmessage = (ev) => {
    const msg = ev.data || {};
    if (msg.tabId === TAB_ID) return;
    if (msg.type === "claim_audio") {
      if (msg.beatId) appState.playedBeatIds.add(msg.beatId);
      stopActiveAudio(false);
    }
  };
}

function stopActiveAudio(notifyDone = false) {
  const prevBeat = appState.playingBeatId || appState.audioLoadingBeatId;
  appState.playSeq += 1;
  if (appState.activeAudio) {
    try {
      appState.activeAudio.onended = null;
      appState.activeAudio.onerror = null;
      appState.activeAudio.onplaying = null;
      appState.activeAudio.pause();
      appState.activeAudio.removeAttribute("src");
      appState.activeAudio.load();
    } catch (_) {}
    appState.activeAudio = null;
  }
  if (appState.activeBlobUrl) {
    try {
      URL.revokeObjectURL(appState.activeBlobUrl);
    } catch (_) {}
    appState.activeBlobUrl = null;
  }
  appState.playingBeatId = null;
  appState.audioLoadingBeatId = null;
  appState.audioBlockedBeatId = null;
  if (notifyDone && prevBeat) {
    notifySpeechDone(prevBeat);
  }
}

async function notifySpeechDone(beatId) {
  try {
    await fetch("/api/speech-done", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ beat_id: beatId }),
    });
  } catch (_) {}
}

async function playBeatAudio(beat, notifyOnFinish = true) {
  const url = beat?.payload?.audio_url;
  if (!url) return;

  // 若页面处于后台隐藏且其他可见标签页在运行，不抢发声
  if (notifyOnFinish && document.visibilityState === "hidden") {
    return;
  }

  stopActiveAudio(false);
  const mySeq = ++appState.playSeq;
  const beatId = beat.beat_id;
  appState.playedBeatIds.add(beatId);
  if (audioBus) {
    audioBus.postMessage({ type: "claim_audio", tabId: TAB_ID, beatId });
  }

  appState.audioLoadingBeatId = beatId;
  appState.audioBlockedBeatId = null;
  const who = beat.speaker_seat ? `${beat.speaker_seat}号玩家` : "主持人";
  const spd = beat.payload?.voice_speed || 1.1;
  $("liveStatusText").textContent = `正在合成 ${who} 语音 (${spd}x)...`;
  $("phaseLiveDot").classList.add("busy");
  renderDirectorOverlay(appState.data, getActiveBeat());

  let blobUrl = null;
  try {
    const resp = await fetch(url, { cache: "force-cache" });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const blob = await resp.blob();
    if (mySeq !== appState.playSeq) return;
    blobUrl = URL.createObjectURL(blob);
  } catch (err) {
    if (mySeq !== appState.playSeq) return;
    appState.audioLoadingBeatId = null;
    $("phaseLiveDot").classList.remove("busy");
    $("liveStatusText").textContent = `${who} 语音合成失败，已自动放行推进`;
    if (notifyOnFinish) notifySpeechDone(beatId);
    renderAll();
    return;
  }

  const audio = new Audio();
  audio.preload = "auto";
  audio.src = blobUrl;
  appState.activeAudio = audio;
  appState.activeBlobUrl = blobUrl;

  let finished = false;
  const finish = () => {
    if (finished || mySeq !== appState.playSeq) return;
    finished = true;
    stopActiveAudio(false);
    $("phaseLiveDot").classList.remove("busy");
    if (notifyOnFinish) {
      notifySpeechDone(beatId);
    }
    renderAll();
  };

  audio.onplaying = () => {
    if (mySeq !== appState.playSeq) return;
    appState.audioLoadingBeatId = null;
    appState.playingBeatId = beatId;
    $("liveStatusText").textContent = `正在播放 ${who} 语音 (${spd}x)，播完自动进入下一位...`;
    renderAll();
  };
  audio.onended = finish;
  audio.onerror = () => {
    if (mySeq !== appState.playSeq) return;
    $("liveStatusText").textContent = `${who} 语音播放异常，已自动放行`;
    finish();
  };

  try {
    await audio.play();
  } catch (_) {
    if (mySeq !== appState.playSeq) return;
    appState.audioLoadingBeatId = null;
    appState.audioBlockedBeatId = beatId;
    $("liveStatusText").textContent = `浏览器拦截了自动发声，请点「点击播放语音」听 ${who} 发言`;
    renderAll();
  }
}

let _initialHistoryMarked = false;

function maybeTriggerBeatAudio(data, studio) {
  const beats = data.beats || [];
  if (!beats.length) return;
  const latest = beats[beats.length - 1];

  // 首次打开或刷新页面时，若后端未在等待当前最新拍音频，则将历史拍全部记为已播，防止刷新重播旧声音
  if (!_initialHistoryMarked) {
    _initialHistoryMarked = true;
    for (const b of beats) {
      if (b.beat_id !== studio?.pending_audio_beat_id) {
        appState.playedBeatIds.add(b.beat_id);
      }
    }
  }

  if (!studio?.voice_enabled || !studio?.has_minimax_key) return;
  const url = latest?.payload?.audio_url;
  if (!url) return;
  if (appState.playedBeatIds.has(latest.beat_id)) return;
  // 先同步记入集合，避免重入 renderAll() 在 fetch 完成前二次触发
  appState.playedBeatIds.add(latest.beat_id);
  playBeatAudio(latest, true);
}

// ----------------------------------------------------------------------
// 9 角色声线试听面板
// ----------------------------------------------------------------------
function stopPreviewAudio() {
  if (appState.previewAudio) {
    try {
      appState.previewAudio.pause();
      appState.previewAudio.src = "";
    } catch (_) {}
    appState.previewAudio = null;
  }
  appState.previewPlayingId = null;
  document.querySelectorAll(".voice-card").forEach((c) => c.classList.remove("playing"));
}

async function openVoicesModal() {
  $("voicesModal").classList.remove("hidden");
  $("voicesMeta").textContent = "正在加载 MiniMax 声线清单...";
  $("voicesGrid").innerHTML = "";
  const resp = await fetch("/api/voices", { cache: "no-store" });
  const info = await resp.json();
  const customCnt = (info.voices || []).filter((v) => v.is_custom).length;
  $("voicesMeta").textContent = info.has_minimax_key
    ? `MiniMax 密钥已就绪 · 默认语速 ${info.voice_speed}x · 已定制专属声线 ${customCnt}/${(info.voices || []).length}（其余使用官方系统音色兜底）`
    : "未检测到 MiniMax API Key（可配置 .minimax_key 或环境变量 MINIMAX_API_KEY）";

  const grid = $("voicesGrid");
  for (const v of info.voices || []) {
    const card = document.createElement("div");
    card.className = "voice-card";
    card.dataset.pid = v.id;
    card.innerHTML = `
      <div class="voice-card-head">
        <span class="voice-card-name">${escapeHtml(v.label)} · ${escapeHtml(v.gender || "")}</span>
        <span class="voice-tag ${v.is_custom ? "custom" : ""}">${v.is_custom ? "Voice Design 定制" : "系统兜底"}</span>
      </div>
      <div class="voice-card-desc">${escapeHtml(v.preview_text || v.prompt)}</div>
      <div class="voice-card-foot">
        <span class="voice-id-text" title="${escapeHtml(v.voice_id)}">${escapeHtml(v.voice_id)}</span>
        <button class="btn-mini" type="button">试听</button>
      </div>
    `;
    const btn = card.querySelector("button");
    btn.addEventListener("click", () => {
      if (appState.previewPlayingId === v.id) {
        stopPreviewAudio();
        btn.textContent = "试听";
        return;
      }
      stopPreviewAudio();
      document.querySelectorAll(".voice-card button").forEach((b) => (b.textContent = "试听"));
      btn.textContent = "加载中...";
      card.classList.add("playing");
      appState.previewPlayingId = v.id;
      const au = new Audio(`${v.preview_url}?t=${Date.now()}`);
      appState.previewAudio = au;
      au.addEventListener("playing", () => {
        if (appState.previewAudio === au) btn.textContent = "停止";
      });
      const done = () => {
        if (appState.previewAudio === au) {
          stopPreviewAudio();
          btn.textContent = "试听";
        }
      };
      au.addEventListener("ended", done);
      au.addEventListener("error", () => {
        done();
        btn.textContent = "失败";
      });
      au.play().catch(done);
    });
    grid.appendChild(card);
  }
}

function effectiveCamera(activeBeat) {
  if (appState.cameraMode !== "auto") return appState.cameraMode;
  return activeBeat?.camera || "wide";
}

function renderCamera(activeBeat) {
  const rig = $("cameraRig");
  const cam = effectiveCamera(activeBeat);
  const camLabel = { wide: "全景", closeup: "特写", dual: "双人", event_reveal: "事件", vote_board: "票板" };
  $("hudCamTag").textContent = `机位 · ${camLabel[cam] || cam}`;

  if (cam === "closeup" && activeBeat?.speaker_seat) {
    const pos = SEAT_POS[activeBeat.speaker_seat];
    if (pos) {
      const dx = (50 - pos.x) * 0.08;
      const dy = (50 - pos.y) * 0.07;
      rig.style.transform = `scale(1.04) translate(${dx}%, ${dy}%)`;
      return;
    }
  }
  rig.style.transform = "scale(1) translate(0%, 0%)";
}

function renderScriptFeed(data, activeBeat) {
  const feed = $("scriptFeed");
  const wasAtBottom = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 60;
  feed.innerHTML = "";

  const beats = (data.beats || []).filter((b) => {
    if (appState.filter === "speech") {
      return ["host", "pre_mic", "solo_speech", "post_mic", "skill"].includes(b.kind);
    }
    if (appState.filter === "action") {
      return ["action_submit", "reveal", "skill", "resolve", "vote", "elimination", "game_over"].includes(b.kind);
    }
    if (appState.filter === "highlight") {
      return Boolean(b.highlight);
    }
    return true;
  });

  for (const b of beats) {
    const item = document.createElement("div");
    item.className = "beat-item";
    if (activeBeat && b.beat_id === activeBeat.beat_id) item.classList.add("selected");

    if (b.kind === "host") {
      item.classList.add("kind-host");
    } else if (["pre_mic", "solo_speech", "post_mic"].includes(b.kind)) {
      item.classList.add("kind-speech");
    } else if (["action_submit", "vote"].includes(b.kind)) {
      item.classList.add("kind-action");
    } else if (b.kind === "reveal" && b.payload?.event === "safe") {
      item.classList.add("kind-safe");
    } else if (["reveal", "skill", "resolve", "elimination"].includes(b.kind)) {
      item.classList.add("kind-emergency");
    }

    const emoHtml = b.emotion ? `<span class="beat-emo">${escapeHtml(b.emotion)}</span>` : "";
    const hlHtml = b.highlight ? `<div class="beat-hl">${escapeHtml(stripLeadingEmoji(b.highlight))}</div>` : "";
    const thoughtHtml =
      appState.view === "god" && b.thought
        ? `<div class="beat-thought">内心博弈：${escapeHtml(b.thought)}</div>`
        : "";

    item.innerHTML = `
      <div class="beat-head">
        <span class="beat-num">R${b.round} #${b.beat_id}</span>
        <span class="beat-title">${escapeHtml(stripLeadingEmoji(b.title))}</span>
        ${emoHtml}
      </div>
      <div class="beat-text">${escapeHtml(stripLeadingEmoji(b.public_text))}</div>
      ${hlHtml}
      ${thoughtHtml}
    `;
    item.addEventListener("click", () => {
      appState.pinnedBeatId = b.beat_id;
      renderAll();
    });
    feed.appendChild(item);
  }

  if (appState.pinnedBeatId === null && wasAtBottom) {
    feed.scrollTop = feed.scrollHeight;
  }
}

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

// ----------------------------------------------------------------------
// 交互与 API 控制
// ----------------------------------------------------------------------
async function doStep() {
  stopActiveAudio(true);
  appState.pinnedBeatId = null;
  await fetch("/api/step", { method: "POST" });
  await fetchState();
}

async function toggleAuto() {
  const isAuto = Boolean(appState.data?.studio?.auto_running);
  appState.pinnedBeatId = null;
  if (isAuto) {
    await fetch("/api/auto/stop", { method: "POST" });
  } else {
    const delay = parseFloat($("cfgDelay").value) || 2.2;
    await fetch("/api/auto/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ delay_sec: delay }),
    });
  }
  await fetchState();
}

function setView(v) {
  appState.view = v;
  $("btnViewGod").classList.toggle("active", v === "god");
  $("btnViewExplorer").classList.toggle("active", v === "explorer");
  fetchState();
}

function setCameraMode(mode) {
  appState.cameraMode = mode;
  for (const id of ["btnCamAuto", "btnCamWide", "btnCamClose"]) {
    $(id).classList.toggle("active", $(id).dataset.cam === mode);
  }
  if (studio3d) studio3d.resetCameraToDirector();
  renderAll();
}

function setDimMode(dim) {
  appState.dimMode = dim;
  $("btnMode2D").classList.toggle("active", dim === "2d");
  $("btnMode3D").classList.toggle("active", dim === "3d");
  $("cameraRig").classList.toggle("hidden", dim === "3d");
  $("stage3d").classList.toggle("hidden", dim !== "3d");
  if (dim === "3d") {
    if (!studio3d) {
      studio3d = new UnknownAdventureStudio3D($("stage3d"));
      $("stage3d").addEventListener("dblclick", () => studio3d?.resetCameraToDirector());
    }
    studio3d.setVisible(true);
    studio3d.update(appState.data, appState.view, appState.cameraMode, getActiveBeat());
  } else if (studio3d) {
    studio3d.setVisible(false);
  }
}

function toggleCinema(force) {
  const on = typeof force === "boolean" ? force : !document.body.classList.contains("cinema-mode");
  document.body.classList.toggle("cinema-mode", on);
}

function openConfigModal() {
  const cfg = appState.data?.studio || {};
  $("cfgMode").value = cfg.mode || "mock";
  $("cfgEndpoint").value = cfg.endpoint_mode || "coding";
  $("cfgBaseUrl").value = cfg.custom_base_url || "";
  $("cfgModel").value = cfg.model || "glm-4.7";
  $("cfgPreMic").value = cfg.pre_mic_limit || 4;
  $("cfgPostMic").value = cfg.post_mic_limit || 4;
  $("cfgDelay").value = cfg.auto_delay_sec || 1.8;
  $("cfgVoiceEnabled").value = cfg.voice_enabled ? "true" : "false";
  $("cfgVoiceSpeed").value = cfg.voice_speed || 1.1;
  $("cfgVoiceScope").value = cfg.voice_scope || "all_speech";
  $("glmTestStatus").textContent = cfg.has_api_key ? "已检测到已配置的 GLM API Key（未显示明文）" : "";
  $("glmTestStatus").className = "test-status ok";
  syncGlmFieldVisibility();
  $("configModal").classList.remove("hidden");
}

function syncGlmFieldVisibility() {
  $("glmFields").classList.toggle("hidden", $("cfgMode").value !== "glm");
}

function collectConfigPayload() {
  return {
    mode: $("cfgMode").value,
    endpoint_mode: $("cfgEndpoint").value,
    custom_base_url: $("cfgBaseUrl").value.trim(),
    model: $("cfgModel").value.trim() || "glm-4.7",
    api_key: $("cfgApiKey").value.trim(),
    save_key_local: Boolean($("cfgSaveKeyLocal")?.checked),
    pre_mic_limit: parseInt($("cfgPreMic").value, 10) || 4,
    post_mic_limit: parseInt($("cfgPostMic").value, 10) || 4,
    auto_delay_sec: parseFloat($("cfgDelay").value) || 1.8,
    voice_enabled: $("cfgVoiceEnabled").value === "true",
    voice_speed: parseFloat($("cfgVoiceSpeed").value) || 1.1,
    voice_scope: $("cfgVoiceScope").value || "all_speech",
    seed: $("cfgSeed").value.trim(),
  };
}

function setupSSE() {
  if (appState.sse) appState.sse.close();
  const es = new EventSource("/api/events");
  es.addEventListener("beat", scheduleFetchState);
  es.addEventListener("state_changed", scheduleFetchState);
  es.addEventListener("status", scheduleFetchState);
  es.addEventListener("live_status", (ev) => {
    try {
      const payload = JSON.parse(ev.data || "{}");
      if (payload.live_status) $("liveStatusText").textContent = payload.live_status;
      $("phaseLiveDot").classList.toggle("busy", Boolean(payload.busy));
    } catch (_) {}
  });
  es.addEventListener("reset", () => {
    stopActiveAudio(false);
    appState.playedBeatIds.clear();
    appState.pinnedBeatId = null;
    scheduleFetchState();
  });
  es.addEventListener("lobby_changed", () => {
    if (!$("lobbyModal").classList.contains("hidden")) refreshLobbyModal();
    scheduleFetchState();
  });
  es.addEventListener("human_prompt", scheduleFetchState);
  appState.sse = es;
}

async function refreshLobbyModal() {
  const info = await (await fetch("/api/lobby?host=1", { cache: "no-store" })).json();
  const hasRoom = info.status && info.status !== "idle";
  $("lobbyRoomBox").classList.toggle("hidden", !hasRoom);
  $("btnAddLocalHuman").disabled = !hasRoom || info.status !== "waiting" || (info.human_count || 0) >= 8;
  $("btnStartHumanMatch").disabled = !hasRoom || info.status !== "waiting" || (info.human_count || 0) < 1;

  if (!hasRoom) {
    $("lobbyInfoBanner").innerHTML =
      '点击「创建真人房间」生成 6 位房间码。好友打开 <code>/play</code> 输入房间码加入，也可点「+ 添加本地真人玩家」一键同机多开（支持 1～8 名真人，空位自动 AI 补齐）。';
    return;
  }

  const port = window.location.port || "8765";
  const joinUrl = `http://${info.lan_ip || window.location.hostname}:${port}/play?room=${info.room_code}`;
  $("lobbyCodeText").textContent = info.room_code;
  $("lobbyJoinUrl").textContent = joinUrl;
  $("linkOpenPlayPage").href = `/play?room=${info.room_code}`;
  $("lobbyInfoBanner").textContent =
    info.status === "playing"
      ? `房间 ${info.room_code} 对局进行中：${info.human_count} 名真人 + ${info.ai_fill_count} 名 AI。点击下方「打开手牌端」可切入任一真人视角。`
      : `房间 ${info.room_code} 等待开局：已入座 ${info.human_count} 名真人，剩余 ${info.ai_fill_count} 席将由 AI 自动补齐。`;

  const list = $("lobbyPlayersList");
  list.innerHTML = "";
  for (const p of info.players || []) {
    const row = document.createElement("div");
    row.className = "lobby-player-row";
    const seatStr = p.seat ? ` · ${p.seat}号玩家` : "";
    row.innerHTML = `
      <span><b>${escapeHtml(p.nickname)}</b>${seatStr}</span>
      <span class="lobby-player-actions">
        <a class="btn-mini" href="${p.play_url}" target="_blank">打开手牌端</a>
        ${info.status === "waiting" ? `<button class="btn-mini" data-rm="${p.token}" type="button">移除</button>` : ""}
      </span>
    `;
    const rmBtn = row.querySelector("[data-rm]");
    if (rmBtn) {
      rmBtn.addEventListener("click", async () => {
        await fetch("/api/lobby/remove", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ token: p.token }),
        });
        refreshLobbyModal();
      });
    }
    list.appendChild(row);
  }
}

function bindEvents() {
  $("btnViewGod").addEventListener("click", () => setView("god"));
  $("btnViewExplorer").addEventListener("click", () => setView("explorer"));

  $("btnMode2D").addEventListener("click", () => setDimMode("2d"));
  $("btnMode3D").addEventListener("click", () => setDimMode("3d"));

  $("btnCamAuto").addEventListener("click", () => setCameraMode("auto"));
  $("btnCamWide").addEventListener("click", () => setCameraMode("wide"));
  $("btnCamClose").addEventListener("click", () => setCameraMode("closeup"));

  $("btnStep").addEventListener("click", doStep);
  $("btnCinemaStep").addEventListener("click", doStep);
  $("btnAuto").addEventListener("click", toggleAuto);
  $("btnCinemaAuto").addEventListener("click", toggleAuto);
  $("btnCinemaView").addEventListener("click", () =>
    setView(appState.view === "god" ? "explorer" : "god")
  );

  $("btnVoiceToggle").addEventListener("click", async () => {
    const cur = Boolean(appState.data?.studio?.voice_enabled);
    if (cur) stopActiveAudio(true);
    await fetch("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ voice_enabled: !cur }),
    });
    fetchState();
  });

  $("btnVoices").addEventListener("click", openVoicesModal);

  $("btnHumanLobby").addEventListener("click", () => {
    $("lobbyModal").classList.remove("hidden");
    refreshLobbyModal();
  });
  $("btnCloseLobby").addEventListener("click", () => $("lobbyModal").classList.add("hidden"));
  $("btnCloseLobbyFooter").addEventListener("click", () => $("lobbyModal").classList.add("hidden"));
  $("btnCreateLobby").addEventListener("click", async () => {
    await fetch("/api/lobby/create", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fill_ai_mode: $("lobbyFillMode").value }),
    });
    refreshLobbyModal();
  });
  $("btnAddLocalHuman").addEventListener("click", async () => {
    const info = await (await fetch("/api/lobby?host=1")).json();
    const n = (info.human_count || 0) + 1;
    await fetch("/api/lobby/join", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ room_code: info.room_code, nickname: `真人${n}` }),
    });
    refreshLobbyModal();
  });
  $("btnStartHumanMatch").addEventListener("click", async () => {
    stopActiveAudio(false);
    appState.playedBeatIds.clear();
    _initialHistoryMarked = false;
    const resp = await fetch("/api/lobby/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ auto_run: true }),
    });
    const res = await resp.json();
    if (!res.ok) return alert(res.error || "开局失败");
    // 真人局主大屏默认切探险者视角防剧透（房主仍可随时手动切上帝视角）
    setView("explorer");
    refreshLobbyModal();
  });
  const closeVoices = () => {
    stopPreviewAudio();
    $("voicesModal").classList.add("hidden");
  };
  $("btnCloseVoices").addEventListener("click", closeVoices);
  $("btnCloseVoicesFooter").addEventListener("click", closeVoices);
  $("btnStopPreview").addEventListener("click", stopPreviewAudio);

  $("btnPlaySubAudio").addEventListener("click", () => {
    const activeBeat = getActiveBeat();
    if (activeBeat?.payload?.audio_url) {
      const isPending = appState.data?.studio?.pending_audio_beat_id === activeBeat.beat_id;
      playBeatAudio(activeBeat, isPending);
    }
  });

  $("btnCinema").addEventListener("click", () => toggleCinema(true));
  $("btnExitCinema").addEventListener("click", () => toggleCinema(false));

  $("btnExportMd").addEventListener("click", () => {
    window.open(`/api/export/markdown?view=${appState.view}`, "_blank");
  });
  $("btnExportSb").addEventListener("click", () => {
    window.open(`/api/export/storyboard`, "_blank");
  });

  $("btnConfig").addEventListener("click", openConfigModal);
  $("btnCloseModal").addEventListener("click", () => $("configModal").classList.add("hidden"));
  $("cfgMode").addEventListener("change", syncGlmFieldVisibility);

  $("btnTestGlm").addEventListener("click", async () => {
    const status = $("glmTestStatus");
    status.textContent = "正在连接智谱 GLM 接口...";
    status.className = "test-status";
    const resp = await fetch("/api/test-glm", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(collectConfigPayload()),
    });
    const res = await resp.json();
    status.textContent = res.message || (res.ok ? "连接成功" : "连接失败");
    status.className = `test-status ${res.ok ? "ok" : "err"}`;
  });

  $("btnSaveOnly").addEventListener("click", async () => {
    await fetch("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(collectConfigPayload()),
    });
    $("configModal").classList.add("hidden");
    fetchState();
  });

  $("btnStartNewGame").addEventListener("click", async () => {
    stopActiveAudio(false);
    appState.playedBeatIds.clear();
    _initialHistoryMarked = false;
    const payload = collectConfigPayload();
    await fetch("/api/new-game", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    appState.pinnedBeatId = null;
    $("configModal").classList.add("hidden");
    fetchState();
  });

  document.querySelectorAll(".chip[data-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      appState.filter = btn.dataset.filter;
      document.querySelectorAll(".chip[data-filter]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      renderAll();
    });
  });

  $("btnBackToLive").addEventListener("click", () => {
    appState.pinnedBeatId = null;
    renderAll();
  });

  window.addEventListener("beforeunload", () => {
    if (appState.sse) appState.sse.close();
  });

  window.addEventListener("keydown", (e) => {
    if (["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement?.tagName)) return;
    if (e.code === "Space") {
      e.preventDefault();
      doStep();
    } else if (e.key === "p" || e.key === "P") {
      toggleAuto();
    } else if (e.key === "g" || e.key === "G") {
      setView(appState.view === "god" ? "explorer" : "god");
    } else if (e.key === "Escape") {
      toggleCinema(false);
      $("configModal").classList.add("hidden");
      $("lobbyModal").classList.add("hidden");
      stopPreviewAudio();
      $("voicesModal").classList.add("hidden");
    }
  });
}

bindEvents();
setupSSE();
fetchState();
