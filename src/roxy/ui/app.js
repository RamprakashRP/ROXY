const CREDS_KEY = "roxy_ui_creds_v1";

const state = {
  serverUrl: "",
  token: "",
  deviceId: "",
  ws: null,
  wsRetries: 0,
  reconnectTimer: null,
  ttsEnabled: true,
  isRecording: false,
  audioQueue: [],
  playingAudio: null,
  activePreset: "british_playful",
  recordingCtx: null,
  recordingStream: null,
  recordingChunks: [],
  recordingSampleRate: 48000,
  deferredInstallPrompt: null,
  offlineQueue: [],
  thinkingEl: null,
  thinkingTimer: null,
  tvInstalledApps: [],
};

const $ = (id) => document.getElementById(id);

function getBaseUrl() {
  return (state.serverUrl || window.location.origin).replace(/\/+$/, "");
}

function getWsUrl() {
  const base = getBaseUrl();
  const wsProto = base.startsWith("https://") ? "wss://" : "ws://";
  const hostPart = base.replace(/^https?:\/\//, "");
  return `${wsProto}${hostPart}/v1/ws?token=${encodeURIComponent(state.token)}`;
}

function showToast(msg, durationMs = 4000) {
  const box = $("toast-container");
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => el.remove(), durationMs);
}

function setOrbState(mode) {
  for (const id of ["top-orb", "mic-orb-btn", "hud-voice-btn"]) {
    const el = $(id);
    if (!el) continue;
    el.classList.remove("idle", "listening", "thinking", "speaking");
    el.classList.add(mode);
    if (mode !== "listening") {
      el.style.removeProperty("--mic-level");
    }
  }
  const badge = $("core-state-badge");
  if (badge) {
    const badges = {
      idle: "STANDBY",
      listening: "LISTENING",
      thinking: "PROCESSING",
      speaking: "SPEAKING",
    };
    badge.textContent = badges[mode] || "STANDBY";
  }
  const telemetry = $("neural-telemetry");
  if (telemetry) {
    const statusMap = {
      idle: "ROXY Core Online · Pure Crimson Matrix",
      listening: "Voice Capture Active · Acoustic Lock",
      thinking: "Neural Core Processing · Routing Request...",
      speaking: "Voice Synthesis Active · Streaming Output",
    };
    telemetry.textContent = statusMap[mode] || "ROXY Core Online";
  }
  $("neural-dot")?.classList.toggle("active", mode !== "idle");
  $("live-eq-bars")?.classList.toggle("animated", mode === "listening" || mode === "speaking" || mode === "thinking");
  $("hud-eq")?.classList.toggle("animated", mode === "listening" || mode === "speaking" || mode === "thinking");

  const hudStatus = $("hud-status-text");
  if (hudStatus) {
    const labels = {
      idle: "Neural Core Standby",
      listening: "Listening to your voice...",
      thinking: "Processing your request...",
      speaking: "Speaking...",
    };
    hudStatus.textContent = labels[mode] || "Neural Core Standby";
  }
}

function clearThinkingIndicator() {
  if (state.thinkingTimer) {
    clearInterval(state.thinkingTimer);
    state.thinkingTimer = null;
  }
  if (state.thinkingEl) {
    state.thinkingEl.remove();
    state.thinkingEl = null;
  }
}

function showThinkingIndicator(initialLabel = "Routing query...") {
  clearThinkingIndicator();
  const list = $("chat-messages");
  const welcome = list.querySelector(".welcome-card");
  if (welcome) welcome.remove();

  const row = document.createElement("div");
  row.className = "msg-row assistant";

  const bubble = document.createElement("div");
  bubble.className = "thinking-bubble";

  const spinner = document.createElement("div");
  spinner.className = "think-spinner";

  const waves = document.createElement("div");
  waves.className = "think-waves";
  for (let i = 0; i < 5; i += 1) {
    waves.appendChild(document.createElement("span"));
  }

  const info = document.createElement("div");
  info.className = "think-info";
  const stage = document.createElement("div");
  stage.className = "think-stage";
  stage.textContent = initialLabel;
  const timer = document.createElement("div");
  timer.className = "think-timer";
  timer.textContent = "ROXY Core · 0.0s";
  info.append(stage, timer);

  bubble.append(spinner, waves, info);
  row.appendChild(bubble);
  list.appendChild(row);
  list.scrollTop = list.scrollHeight;
  state.thinkingEl = row;

  const stages = [
    initialLabel,
    "Scanning context & personal memory...",
    "Synthesizing ROXY response...",
    "Refining tone & clarity...",
  ];
  const startedAt = performance.now();
  let stageIdx = 0;
  state.thinkingTimer = setInterval(() => {
    const elapsedSec = (performance.now() - startedAt) / 1000;
    timer.textContent = `ROXY Core · ${elapsedSec.toFixed(1)}s`;
    const nextIdx = Math.min(stages.length - 1, Math.floor(elapsedSec / 0.9));
    if (nextIdx !== stageIdx) {
      stageIdx = nextIdx;
      stage.textContent = stages[stageIdx];
    }
  }, 120);
}

function setConnState(status, label) {
  const pill = $("conn-pill");
  pill.classList.remove("online", "reconnecting", "offline");
  pill.classList.add(status);
  pill.textContent = label;
  const banner = $("offline-banner");
  if (status === "online") {
    banner.classList.add("hidden");
  } else if (state.token) {
    banner.classList.remove("hidden");
  }
}

async function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (state.token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${state.token}`);
  }
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(`${getBaseUrl()}${path}`, { ...options, headers });
  if (res.status === 401) {
    openAuthModal("Session token rejected or expired. Please reconnect.");
    throw new Error("Unauthorized");
  }
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      detail = errJson.detail || detail;
    } catch (_) {
      // ignore non-JSON error
    }
    throw new Error(detail);
  }
  const ct = res.headers.get("content-type") || "";
  return ct.includes("application/json") ? res.json() : res;
}

// --- Safe XSS-Free Rich Text & Code Renderer ---

function appendInlineFormatted(parent, text) {
  const tokenRe = /(`[^`]+`|\*\*[^*]+\*\*)/g;
  let lastIdx = 0;
  for (const match of text.matchAll(tokenRe)) {
    const idx = match.index ?? 0;
    if (idx > lastIdx) {
      parent.appendChild(document.createTextNode(text.slice(lastIdx, idx)));
    }
    const token = match[0];
    if (token.startsWith("`")) {
      const code = document.createElement("code");
      code.className = "inline-code";
      code.textContent = token.slice(1, -1);
      parent.appendChild(code);
    } else {
      const strong = document.createElement("strong");
      strong.textContent = token.slice(2, -2);
      parent.appendChild(strong);
    }
    lastIdx = idx + token.length;
  }
  if (lastIdx < text.length) {
    parent.appendChild(document.createTextNode(text.slice(lastIdx)));
  }
}

function renderRichText(container, rawText) {
  const text = String(rawText || "");
  const fenceRe = /```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g;
  let lastIdx = 0;

  for (const match of text.matchAll(fenceRe)) {
    const idx = match.index ?? 0;
    if (idx > lastIdx) {
      renderParagraphLines(container, text.slice(lastIdx, idx));
    }
    const codeText = match[2].replace(/\n$/, "");
    const wrapper = document.createElement("div");
    wrapper.className = "code-block";

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "copy-code-btn";
    copyBtn.textContent = "Copy";
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(codeText);
        copyBtn.textContent = "Copied";
        setTimeout(() => (copyBtn.textContent = "Copy"), 1400);
      } catch (_) {
        showToast("Clipboard permission unavailable.");
      }
    });

    const pre = document.createElement("pre");
    const code = document.createElement("code");
    code.textContent = codeText;
    pre.appendChild(code);
    wrapper.append(copyBtn, pre);
    container.appendChild(wrapper);
    lastIdx = idx + match[0].length;
  }

  if (lastIdx < text.length) {
    renderParagraphLines(container, text.slice(lastIdx));
  }
}

function renderParagraphLines(container, chunk) {
  const lines = chunk.split("\n");
  lines.forEach((line, i) => {
    appendInlineFormatted(container, line);
    if (i < lines.length - 1) {
      container.appendChild(document.createElement("br"));
    }
  });
}

// --- Chat Rendering & Interaction ---

function appendChatMessage({ role, text, metaText = "", pendingConfirmation = null }) {
  const list = $("chat-messages");
  const welcome = list.querySelector(".welcome-card");
  if (welcome) welcome.remove();

  const row = document.createElement("div");
  row.className = `msg-row ${role === "user" ? "user" : "assistant"}`;

  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";
  renderRichText(bubble, text);

  if (pendingConfirmation && role !== "user") {
    const card = document.createElement("div");
    card.className = "confirm-card";

    const title = document.createElement("div");
    title.textContent = `Confirm action: ${pendingConfirmation.tool_name || "Tier 2 Action"}`;
    card.appendChild(title);

    const btns = document.createElement("div");
    btns.className = "confirm-actions";

    const approveBtn = document.createElement("button");
    approveBtn.type = "button";
    approveBtn.className = "btn primary chip";
    approveBtn.textContent = "Approve";
    approveBtn.addEventListener("click", () => {
      card.remove();
      sendChatText("yes");
    });

    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "btn danger chip";
    cancelBtn.textContent = "Cancel";
    cancelBtn.addEventListener("click", () => {
      card.remove();
      sendChatText("no");
    });

    btns.append(approveBtn, cancelBtn);
    card.appendChild(btns);
    bubble.appendChild(card);
  }

  row.appendChild(bubble);

  if (metaText) {
    const meta = document.createElement("div");
    meta.className = "msg-meta";
    meta.textContent = metaText;
    row.appendChild(meta);
  }

  list.appendChild(row);
  list.scrollTop = list.scrollHeight;
}

function handleTurnPayload(payload) {
  clearThinkingIndicator();
  setOrbState("idle");
  const route = payload.route_tier || "fast";
  const tokens = payload.tokens_used ?? 0;
  const lat = payload.latency_ms ? `${Math.round(payload.latency_ms)}ms` : "";
  const meta = `${route} · ${tokens} tok${lat ? " · " + lat : ""}`;

  appendChatMessage({
    role: "assistant",
    text: payload.reply_text || "",
    metaText: meta,
    pendingConfirmation: payload.pending_confirmation || null,
  });

  const hudReply = $("hud-reply-box");
  if (hudReply && !$("hud-overlay").classList.contains("hidden")) {
    hudReply.textContent = payload.reply_text || "";
    hudReply.classList.remove("hidden");
  }

  // Refresh lightweight counters after turns
  refreshUsageOnly();
}

async function speakTextRest(text) {
  if (!state.ttsEnabled || !text) return;
  try {
    setOrbState("speaking");
    $("barge-in-btn").classList.remove("hidden");
    const res = await apiFetch("/v1/voice/speak", {
      method: "POST",
      body: JSON.stringify({ text }),
    });
    const blob = await res.blob();
    enqueueAudioBlob(blob);
  } catch (_) {
    setOrbState("idle");
    $("barge-in-btn").classList.add("hidden");
  }
}

function enqueueAudioBase64(b64, mimeType = "audio/mpeg") {
  if (!state.ttsEnabled || !b64) return;
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) {
    bytes[i] = bin.charCodeAt(i);
  }
  enqueueAudioBlob(new Blob([bytes], { type: mimeType }));
}

function enqueueAudioBlob(blob) {
  state.audioQueue.push(blob);
  if (!state.playingAudio) {
    playNextAudio();
  }
}

function playNextAudio() {
  if (state.audioQueue.length === 0) {
    state.playingAudio = null;
    setOrbState("idle");
    $("barge-in-btn").classList.add("hidden");
    return;
  }
  const blob = state.audioQueue.shift();
  const url = URL.createObjectURL(blob);
  const audio = new Audio(url);
  state.playingAudio = audio;
  setOrbState("speaking");
  $("barge-in-btn").classList.remove("hidden");

  const finish = () => {
    URL.revokeObjectURL(url);
    state.playingAudio = null;
    playNextAudio();
  };
  audio.addEventListener("ended", finish, { once: true });
  audio.addEventListener("error", finish, { once: true });
  audio.play().catch(finish);
}

function stopAllAudioAndBargeIn() {
  state.audioQueue = [];
  if (state.playingAudio) {
    state.playingAudio.pause();
    state.playingAudio = null;
  }
  $("barge-in-btn").classList.add("hidden");
  setOrbState("idle");
  if (state.ws && state.ws.readyState === WebSocket.OPEN) {
    state.ws.send(JSON.stringify({ type: "barge_in" }));
  }
}

async function sendChatText(text, { speakReply = false } = {}) {
  const clean = text.trim();
  if (!clean) return;
  if (!state.token) {
    openAuthModal("Connect a device first.");
    return;
  }

  appendChatMessage({ role: "user", text: clean });
  setOrbState("thinking");
  showThinkingIndicator("Routing query...");
  const tier = $("tier-select").value || null;
  const reqPayload = { text: clean, force_tier: tier, modality: "text" };

  if (state.ws && state.ws.readyState === WebSocket.OPEN && !speakReply) {
    state.ws.send(JSON.stringify({ type: "turn_request", ...reqPayload }));
    return;
  }

  try {
    const resp = await apiFetch("/v1/chat", {
      method: "POST",
      body: JSON.stringify(reqPayload),
    });
    handleTurnPayload(resp);
    if (speakReply || (state.ttsEnabled && (!state.ws || state.ws.readyState !== WebSocket.OPEN))) {
      await speakTextRest(resp.reply_text);
    }
  } catch (err) {
    clearThinkingIndicator();
    setOrbState("idle");
    if (String(err.message) !== "Unauthorized") {
      state.offlineQueue.push(reqPayload);
      showToast(`Queued message offline (${err.message})`);
    }
  }
}

// --- Browser 16kHz PCM16 WAV Recorder ---

function encodeWav16k(floatChunks, inputRate) {
  let totalLen = 0;
  for (const c of floatChunks) totalLen += c.length;
  const merged = new Float32Array(totalLen);
  let offset = 0;
  for (const c of floatChunks) {
    merged.set(c, offset);
    offset += c.length;
  }

  const targetRate = 16000;
  const ratio = inputRate / targetRate;
  const outLen = Math.max(1, Math.floor(merged.length / ratio));
  const pcm = new Int16Array(outLen);
  for (let i = 0; i < outLen; i += 1) {
    const sample = Math.max(-1, Math.min(1, merged[Math.floor(i * ratio)] || 0));
    pcm[i] = sample < 0 ? sample * 0x8000 : sample * 0x7fff;
  }

  const buf = new ArrayBuffer(44 + pcm.length * 2);
  const view = new DataView(buf);
  const writeStr = (off, s) => {
    for (let i = 0; i < s.length; i += 1) view.setUint8(off + i, s.charCodeAt(i));
  };
  writeStr(0, "RIFF");
  view.setUint32(4, 36 + pcm.length * 2, true);
  writeStr(8, "WAVE");
  writeStr(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, targetRate, true);
  view.setUint32(28, targetRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, "data");
  view.setUint32(40, pcm.length * 2, true);
  let byteOffset = 44;
  for (let i = 0; i < pcm.length; i += 1) {
    view.setInt16(byteOffset, pcm[i], true);
    byteOffset += 2;
  }
  return new Uint8Array(buf);
}

function uint8ToBase64(bytes) {
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

async function toggleMicRecording() {
  if (state.isRecording) {
    await stopMicRecording();
  } else {
    await startMicRecording();
  }
}

async function startMicRecording() {
  stopAllAudioAndBargeIn();
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    showToast("Microphone requires HTTPS or localhost.");
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    const ctx = new AudioCtx();
    const src = ctx.createMediaStreamSource(stream);
    const proc = ctx.createScriptProcessor(4096, 1, 1);

    state.recordingChunks = [];
    state.recordingSampleRate = ctx.sampleRate || 48000;
    state.recordingCtx = ctx;
    state.recordingStream = stream;

    proc.onaudioprocess = (ev) => {
      if (!state.isRecording) return;
      const buf = ev.inputBuffer.getChannelData(0);
      state.recordingChunks.push(new Float32Array(buf));
      let sum = 0;
      for (let i = 0; i < buf.length; i += 8) {
        sum += buf[i] * buf[i];
      }
      const rms = Math.sqrt(sum / Math.max(1, buf.length / 8));
      const level = Math.min(1, rms * 6.5);
      for (const id of ["mic-orb-btn", "hud-voice-btn"]) {
        $(id)?.style.setProperty("--mic-level", level.toFixed(3));
      }
    };
    src.connect(proc);
    proc.connect(ctx.destination);
    state.isRecording = true;
    setOrbState("listening");
  } catch (err) {
    showToast(`Microphone error: ${err.message}`);
  }
}

async function stopMicRecording() {
  state.isRecording = false;
  setOrbState("thinking");
  showThinkingIndicator("Transcribing & routing voice...");
  if (state.recordingStream) {
    state.recordingStream.getTracks().forEach((t) => t.stop());
    state.recordingStream = null;
  }
  if (state.recordingCtx) {
    await state.recordingCtx.close();
    state.recordingCtx = null;
  }

  const wavBytes = encodeWav16k(state.recordingChunks, state.recordingSampleRate);
  state.recordingChunks = [];
  const audioBase64 = uint8ToBase64(wavBytes);

  if (state.ws && state.ws.readyState === WebSocket.OPEN) {
    state.ws.send(
      JSON.stringify({
        type: "voice_turn",
        audio_base64: audioBase64,
        mime_type: "audio/wav",
        sample_rate: 16000,
      })
    );
    return;
  }

  try {
    const trans = await apiFetch("/v1/voice/transcribe", {
      method: "POST",
      body: JSON.stringify({ audio_base64: audioBase64, mime_type: "audio/wav", sample_rate: 16000 }),
    });
    if (trans.filtered_as_silence || !trans.text) {
      clearThinkingIndicator();
      setOrbState("idle");
      showToast("No speech detected.");
      return;
    }
    await sendChatText(trans.text, { speakReply: true });
  } catch (err) {
    clearThinkingIndicator();
    setOrbState("idle");
    showToast(`Voice error: ${err.message}`);
  }
}

// --- WebSocket Connection & Proactive Alerts ---

function connectWebSocket() {
  if (!state.token) return;
  if (state.ws && state.ws.readyState === WebSocket.OPEN) return;
  clearTimeout(state.reconnectTimer);
  setConnState("reconnecting", "Connecting");

  const ws = new WebSocket(getWsUrl());
  state.ws = ws;

  ws.addEventListener("open", () => {
    state.wsRetries = 0;
    setConnState("online", "Live");
    while (state.offlineQueue.length > 0) {
      const queued = state.offlineQueue.shift();
      ws.send(JSON.stringify({ type: "turn_request", ...queued }));
    }
  });

  ws.addEventListener("message", (event) => {
    let msg;
    try {
      msg = JSON.parse(event.data);
    } catch (_) {
      return;
    }
    if (msg.type === "turn_response" && msg.payload) {
      if (msg.transcript) {
        appendChatMessage({ role: "user", text: msg.transcript });
      }
      handleTurnPayload(msg.payload);
    } else if (msg.type === "silence_filtered") {
      clearThinkingIndicator();
      setOrbState("idle");
      showToast("No speech detected.");
    } else if (msg.type === "audio_chunk" && msg.audio_base64) {
      enqueueAudioBase64(msg.audio_base64, msg.mime_type || "audio/mpeg");
    } else if (msg.type === "proactive_push" && msg.payload) {
      const p = msg.payload;
      showToast(`${p.title}: ${p.message}`, 7000);
      appendChatMessage({ role: "assistant", text: `**${p.title}:** ${p.message}`, metaText: "proactive" });
      refreshDashboardData();
    } else if (msg.type === "error") {
      clearThinkingIndicator();
      setOrbState("idle");
      showToast(msg.detail || "Gateway error");
    }
  });

  ws.addEventListener("close", (ev) => {
    state.ws = null;
    if (ev.code === 4401) {
      setConnState("offline", "Auth failed");
      openAuthModal("Device token invalid or revoked.");
      return;
    }
    setConnState("reconnecting", "Reconnecting");
    const delay = Math.min(15000, 1000 * 2 ** Math.min(state.wsRetries, 4));
    state.wsRetries += 1;
    state.reconnectTimer = setTimeout(connectWebSocket, delay);
  });
}

// --- Bootstrap & Dashboard Hydration ---

async function refreshUsageOnly() {
  try {
    const usage = await apiFetch("/v1/usage");
    renderUsage(usage);
  } catch (_) {
    // ignore background error
  }
}

function renderUsage(usage) {
  const spent = usage.total_gemini_tokens ?? 0;
  const saved = usage.estimated_tokens_saved ?? 0;
  const budget = usage.daily_token_budget ?? 0;
  $("usage-mini").textContent = `Tokens: ${spent} (saved ~${saved})`;
  $("drawer-usage").textContent = `Spent: ${spent} | Saved: ~${saved} | Budget: ${budget}`;
  $("usage-detail").textContent = `Tier 0 hits: ${usage.local_tier0_hits ?? 0} · Cache hits: ${usage.cache_hits ?? 0} · Gemini calls: ${usage.gemini_calls ?? 0} · Total tokens: ${spent}/${budget}`;
}

async function refreshDashboardData() {
  try {
    const data = await apiFetch("/v1/ui/bootstrap");
    $("device-subtitle").textContent = `${data.device.device_name} (${data.device.room || "room"})`;
    $("welcome-honorific").textContent = data.persona.honorific || "Sir";
    $("persona-honorific").value = data.persona.honorific || "Sir";
    $("persona-flirt").value = data.persona.flirt_level || "playful";
    $("persona-mode").value = data.persona.response_mode || "conversational";

    renderVoicePresets(data.voice);
    renderUsage(data.usage);

    $("briefing-box").textContent = data.briefing || "";
    $("drawer-briefing").textContent = data.briefing || "";
    $("hud-briefing-text").textContent = data.briefing || "";

    renderReminders(data.reminders || []);
    renderEvents(data.events || []);
    renderCalendarStatus(data.calendar || {});
    renderDeals(data.deals || []);
    renderDevices(data.devices || []);
    state.tvInstalledApps = Array.isArray(data.tv_installed_apps) ? data.tv_installed_apps : [];
    if (typeof window.__roxyRenderFavChips === "function") {
      window.__roxyRenderFavChips();
    }

    const chatList = $("chat-messages");
    if (data.history && data.history.length > 0 && chatList.querySelectorAll(".msg-row").length === 0) {
      data.history.forEach((t) => {
        appendChatMessage({
          role: t.role,
          text: t.text,
          metaText: t.device_type ? `${t.device_type}` : "",
        });
      });
    }

    const [profData, memData, btData] = await Promise.all([
      apiFetch("/v1/ui/profile"),
      apiFetch("/v1/ui/memories"),
      apiFetch("/v1/ui/bluetooth"),
    ]);
    renderSafeProfile(profData);
    renderMemories(memData.memories || []);
    renderSavedChats(data.saved_chats || []);
    if (typeof window.__roxyRenderBtInventory === "function") {
      window.__roxyRenderBtInventory(btData?.inventory || {});
    }
  } catch (err) {
    if (String(err.message) !== "Unauthorized") {
      showToast(`Sync failed: ${err.message}`);
    }
  }
}

function renderVoicePresets(voice) {
  state.activePreset = voice.active_preset;
  const activeObj = (voice.presets || []).find((p) => p.preset_id === voice.active_preset);
  $("active-voice-label").textContent = activeObj ? activeObj.label.split(" ")[0] : voice.active_preset;

  const grid = $("voice-presets-grid");
  grid.innerHTML = "";
  (voice.presets || []).forEach((p) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `preset-card ${p.preset_id === voice.active_preset ? "active" : ""}`;

    const title = document.createElement("strong");
    title.textContent = p.label;
    const sub = document.createElement("div");
    sub.className = "small muted";
    sub.textContent = p.description;
    btn.append(title, sub);

    btn.addEventListener("click", async () => {
      const updated = await apiFetch("/v1/voice/presets/select", {
        method: "POST",
        body: JSON.stringify({ preset_id: p.preset_id }),
      });
      showToast(`Voice switched to ${updated.label}`);
      refreshDashboardData();
    });
    grid.appendChild(btn);
  });
}

function renderReminders(reminders) {
  const list = $("reminders-list");
  list.innerHTML = "";
  if (reminders.length === 0) {
    list.textContent = "None pending.";
    $("drawer-reminders").textContent = "None pending.";
    return;
  }
  $("drawer-reminders").textContent = reminders.slice(0, 3).map((r) => `• ${r.title}`).join("\n");
  reminders.forEach((r) => {
    const row = document.createElement("div");
    row.className = "item-row";
    const info = document.createElement("div");
    info.textContent = `[${r.kind}] ${r.title} (${r.trigger_at.slice(0, 16).replace("T", " ")})`;
    const del = document.createElement("button");
    del.type = "button";
    del.className = "btn chip danger";
    del.textContent = "Dismiss";
    del.addEventListener("click", async () => {
      await apiFetch(`/v1/ui/reminders/${encodeURIComponent(r.id)}`, { method: "DELETE" });
      refreshDashboardData();
    });
    row.append(info, del);
    list.appendChild(row);
  });
}

function renderEvents(events) {
  const list = $("events-list");
  list.innerHTML = "";
  if (events.length === 0) {
    list.textContent = "No upcoming events.";
    return;
  }
  events.forEach((e) => {
    const row = document.createElement("div");
    row.className = "item-row";
    const srcTag = e.source ? `[${e.source}] ` : "";
    const timeLabel = e.local_time_label || e.start_at.slice(0, 16).replace("T", " ");
    const loc = e.location ? ` @ ${e.location}` : "";
    row.textContent = `${srcTag}${e.title} — ${timeLabel}${loc}`;
    list.appendChild(row);
  });
}

function renderCalendarStatus(cal) {
  const gcal = cal && cal.google ? cal.google : cal || {};
  const m365 = cal && cal.outlook ? cal.outlook : {};

  const pill = $("gcal-status-pill");
  if (pill) {
    pill.classList.remove("online", "offline");
    if (gcal.connected) {
      pill.textContent = "Google Connected";
      pill.classList.add("online");
    } else if (gcal.configured) {
      pill.textContent = "Google Ready";
    } else {
      pill.textContent = "Google Off";
    }
  }

  const mPill = $("m365-status-pill");
  const discBtn = $("m365-disconnect-btn");
  if (mPill) {
    mPill.classList.remove("online", "offline");
    if (m365.connected) {
      mPill.textContent = m365.mode === "ics_feed" ? "Outlook Connected (.ics)" : "Outlook Connected";
      mPill.classList.add("online");
      if (discBtn) discBtn.classList.remove("hidden");
    } else if (m365.graph_configured) {
      mPill.textContent = "Outlook OAuth Ready";
      if (discBtn) discBtn.classList.add("hidden");
    } else {
      mPill.textContent = "Outlook Off";
      if (discBtn) discBtn.classList.add("hidden");
    }
  }
}

function renderDeals(deals) {
  const list = $("deals-list");
  list.innerHTML = "";
  if (deals.length === 0) {
    list.textContent = "No deals watched yet.";
    return;
  }
  deals.forEach((d) => {
    const row = document.createElement("div");
    row.className = "item-row";
    const price = d.max_price ? ` <= ${d.max_price} ${d.currency}` : "";
    const txt = document.createElement("div");
    txt.textContent = `${d.item_name}${price} (${d.category})`;
    const del = document.createElement("button");
    del.type = "button";
    del.className = "btn chip danger";
    del.textContent = "Remove";
    del.addEventListener("click", async () => {
      await apiFetch(`/v1/ui/deals/${encodeURIComponent(d.id)}`, { method: "DELETE" });
      refreshDashboardData();
    });
    row.append(txt, del);
    list.appendChild(row);
  });
}

function renderDevices(devices) {
  const list = $("devices-list");
  list.innerHTML = "";
  if (devices.length === 0) {
    list.textContent = "No registered devices.";
    return;
  }
  devices.forEach((d) => {
    const row = document.createElement("div");
    row.className = "item-row";
    const left = document.createElement("div");
    left.textContent = `${d.device_name} (${d.device_type} · ${d.room || "unknown"})`;
    const badge = document.createElement("span");
    badge.className = `status-pill ${d.online ? "online" : "offline"}`;
    badge.textContent = d.online ? "Online" : "Idle";
    row.append(left, badge);
    list.appendChild(row);
  });
}

function renderSafeProfile(prof) {
  $("redacted-badge").textContent = `${prof.redacted_local_only_count || 0} local-only hidden`;
  const box = $("profile-summary");
  const lines = [];
  if (prof.identity?.preferred_name || prof.identity?.full_name) {
    lines.push(`Name: ${prof.identity.preferred_name || prof.identity.full_name}`);
  }
  if (prof.identity?.location) lines.push(`Location: ${prof.identity.location}`);
  if (prof.identity?.occupation_or_role) lines.push(`Role: ${prof.identity.occupation_or_role}`);
  if (prof.goals?.length) lines.push(`Goals (${prof.goals.length}): ${prof.goals.map((g) => g.title).slice(0, 4).join(", ")}`);
  if (prof.people?.length) lines.push(`People (${prof.people.length}): ${prof.people.map((p) => p.name).slice(0, 6).join(", ")}`);
  box.textContent = lines.length ? lines.join("\n") : "No cloud-safe profile summary populated yet.";
  box.style.whiteSpace = "pre-line";
}

function renderMemories(memories) {
  const list = $("memories-list");
  list.innerHTML = "";
  if (memories.length === 0) {
    list.textContent = "No saved memories.";
    return;
  }
  memories.forEach((m) => {
    const row = document.createElement("div");
    row.className = "item-row";
    const info = document.createElement("div");
    info.className = "small";
    info.textContent = `[${m.kind}] ${m.content}`;
    const del = document.createElement("button");
    del.type = "button";
    del.className = "btn chip danger";
    del.textContent = "Forget";
    del.addEventListener("click", async () => {
      await apiFetch(`/v1/ui/memories/${encodeURIComponent(m.id)}`, { method: "DELETE" });
      refreshDashboardData();
    });
    row.append(info, del);
    list.appendChild(row);
  });
}

function renderSavedChats(savedChats) {
  const list = $("saved-chats-list");
  if (!list) return;
  list.innerHTML = "";
  if (!savedChats || savedChats.length === 0) {
    list.textContent = "No saved chats yet. Say 'Save this chat' or click Save Chat.";
    return;
  }
  savedChats.forEach((c) => {
    const wrap = document.createElement("div");
    wrap.className = "item-row";
    wrap.style.flexDirection = "column";
    wrap.style.alignItems = "stretch";
    wrap.style.gap = "6px";

    const top = document.createElement("div");
    top.style.display = "flex";
    top.style.justifyContent = "space-between";
    top.style.alignItems = "center";
    top.style.gap = "8px";

    const metaWrap = document.createElement("div");
    const titleEl = document.createElement("div");
    titleEl.className = "small";
    titleEl.style.fontWeight = "600";
    titleEl.textContent = c.title || "Saved Chat";

    const tagsEl = document.createElement("div");
    tagsEl.className = "small muted";
    const origin = c.origin_device ? `Origin: ${c.origin_device}` : "";
    const usedList = Array.isArray(c.used_devices) && c.used_devices.length
      ? `Used: ${c.used_devices.join(", ")}`
      : "";
    tagsEl.textContent = [`${c.turn_count || 0} msgs`, origin, usedList].filter(Boolean).join(" · ");
    metaWrap.append(titleEl, tagsEl);

    const actions = document.createElement("div");
    actions.style.display = "flex";
    actions.style.gap = "6px";

    const viewBtn = document.createElement("button");
    viewBtn.type = "button";
    viewBtn.className = "btn chip";
    viewBtn.textContent = "View";

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn chip danger";
    delBtn.textContent = "Delete";
    delBtn.addEventListener("click", async () => {
      await apiFetch(`/v1/ui/saved-chats/${encodeURIComponent(c.id)}`, { method: "DELETE" });
      showToast("Saved chat deleted.");
      refreshDashboardData();
    });

    actions.append(viewBtn, delBtn);
    top.append(metaWrap, actions);

    const preview = document.createElement("pre");
    preview.className = "small muted";
    preview.style.display = "none";
    preview.style.whiteSpace = "pre-wrap";
    preview.style.margin = "4px 0 0 0";
    preview.textContent = c.transcript || "";

    viewBtn.addEventListener("click", () => {
      const shown = preview.style.display !== "none";
      preview.style.display = shown ? "none" : "block";
      viewBtn.textContent = shown ? "View" : "Hide";
    });

    wrap.append(top, preview);
    list.appendChild(wrap);
  });
}

// --- Auth & Pairing ---

function detectDevicePreset() {
  const ua = navigator.userAgent.toLowerCase();
  const w = window.innerWidth;
  const isTouch = navigator.maxTouchPoints > 1;
  if (ua.includes("android") && w < 768) {
    return { id: "s26-ultra-web", type: "samsung-s26-ultra", name: "Samsung S26 Ultra Web" };
  }
  if (ua.includes("android") || (isTouch && w >= 768) || (ua.includes("ipad") && w >= 768)) {
    return { id: "tab-s12-ultra-web", type: "samsung-tab-ultra", name: "Galaxy Tab S12 Ultra Web" };
  }
  return { id: "omen16-web", type: "windows-laptop", name: "HP OMEN 16 Web" };
}

function openAuthModal(errMsg = "") {
  const preset = detectDevicePreset();
  $("pair-device-id").value = state.deviceId || preset.id;
  $("pair-device-type").value = preset.type;
  $("pair-device-name").value = preset.name;
  $("server-url-input").value = state.serverUrl || window.location.origin;
  $("pair-server-url-input").value = state.serverUrl || window.location.origin;

  const errEl = $("auth-error");
  if (errMsg) {
    errEl.textContent = errMsg;
    errEl.classList.remove("hidden");
  } else {
    errEl.classList.add("hidden");
  }
  $("auth-modal").classList.remove("hidden");
}

function saveCredentials({ serverUrl, token, deviceId }) {
  state.serverUrl = serverUrl.trim().replace(/\/+$/, "");
  state.token = token.trim();
  state.deviceId = deviceId || "";
  localStorage.setItem(CREDS_KEY, JSON.stringify({ serverUrl: state.serverUrl, token: state.token, deviceId: state.deviceId }));
}

function loadCredentials() {
  try {
    const raw = localStorage.getItem(CREDS_KEY);
    if (!raw) return false;
    const parsed = JSON.parse(raw);
    if (!parsed.token) return false;
    state.serverUrl = parsed.serverUrl || "";
    state.token = parsed.token;
    state.deviceId = parsed.deviceId || "";
    return true;
  } catch (_) {
    return false;
  }
}

// --- Clock & Initialization ---

function updateClocks() {
  const now = new Date();
  const hhmm = now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const dateStr = now.toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" });
  $("hud-clock").textContent = hhmm;
  $("hud-date").textContent = dateStr;
  $("drawer-clock").textContent = hhmm;
}

function wireEvents() {
  // Navigation tabs
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".nav-item").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
      btn.classList.add("active");
      $(`view-${btn.dataset.view}`).classList.add("active");
    });
  });

  // Auth modal tab toggle
  document.querySelectorAll("[data-auth-tab]").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll("[data-auth-tab]").forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
      const isToken = tab.dataset.authTab === "token";
      $("token-login-form").classList.toggle("hidden", !isToken);
      $("pair-device-form").classList.toggle("hidden", isToken);
    });
  });

  $("token-login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    saveCredentials({
      serverUrl: $("server-url-input").value,
      token: $("token-input").value,
      deviceId: state.deviceId,
    });
    $("token-input").value = "";
    $("auth-modal").classList.add("hidden");
    await refreshDashboardData();
    connectWebSocket();
  });

  $("pair-device-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const base = ($("pair-server-url-input").value || window.location.origin).trim().replace(/\/+$/, "");
    const adminKey = $("pair-admin-key").value.trim();
    const payload = {
      device_id: $("pair-device-id").value.trim(),
      device_type: $("pair-device-type").value,
      device_name: $("pair-device-name").value.trim(),
      room: $("pair-device-room").value.trim() || "bedroom",
    };
    try {
      const res = await fetch(`${base}/v1/devices/register`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Admin-Key": adminKey },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }
      const data = await res.json();
      $("pair-admin-key").value = "";
      saveCredentials({ serverUrl: base, token: data.bearer_token, deviceId: data.device.device_id });
      $("auth-modal").classList.add("hidden");
      showToast(`Paired ${data.device.device_name}`);
      await refreshDashboardData();
      connectWebSocket();
    } catch (err) {
      $("auth-error").textContent = `Pairing failed: ${err.message}`;
      $("auth-error").classList.remove("hidden");
    }
  });

  $("chat-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = $("chat-input");
    const txt = input.value;
    input.value = "";
    input.style.height = "auto";
    await sendChatText(txt);
  });

  $("chat-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      $("chat-form").requestSubmit();
    }
  });

  $("chat-input").addEventListener("input", (e) => {
    e.target.style.height = "auto";
    e.target.style.height = `${Math.min(e.target.scrollHeight, 130)}px`;
  });

  document.querySelectorAll(".quick-prompt").forEach((btn) => {
    btn.addEventListener("click", () => sendChatText(btn.dataset.prompt || ""));
  });

  $("mic-orb-btn").addEventListener("click", toggleMicRecording);
  $("hud-voice-btn").addEventListener("click", toggleMicRecording);
  $("barge-in-btn").addEventListener("click", stopAllAudioAndBargeIn);
  $("settings-btn").addEventListener("click", () => openAuthModal());
  $("usage-mini-btn")?.addEventListener("click", () => {
    document.querySelector('.nav-item[data-view="persona"]')?.click();
  });

  window.addEventListener("pointermove", (e) => {
    const glow = $("cursor-glow");
    if (!glow) return;
    glow.style.setProperty("--mouse-x", `${e.clientX}px`);
    glow.style.setProperty("--mouse-y", `${e.clientY}px`);
  });

  $("tts-toggle-btn").addEventListener("click", () => {
    state.ttsEnabled = !state.ttsEnabled;
    $("tts-toggle-label").textContent = state.ttsEnabled ? "On" : "Off";
    $("tts-toggle-btn").classList.toggle("active", state.ttsEnabled);
    if (!state.ttsEnabled) stopAllAudioAndBargeIn();
  });

  $("voice-swap-btn").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/v1/voice/presets/toggle", { method: "POST" });
      showToast(`Voice swapped to ${res.label}`);
      refreshDashboardData();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("hud-mode-btn").addEventListener("click", () => $("hud-overlay").classList.remove("hidden"));
  $("exit-hud-btn").addEventListener("click", () => $("hud-overlay").classList.add("hidden"));

  $("refresh-all-btn").addEventListener("click", refreshDashboardData);
  $("reload-memories-btn").addEventListener("click", refreshDashboardData);
  $("gcal-connect-btn")?.addEventListener("click", async () => {
    try {
      const res = await apiFetch("/v1/calendar/oauth/start");
      window.open(res.auth_url, "_blank", "noopener");
    } catch (err) {
      showToast(err.message);
    }
  });
  $("gcal-sync-btn")?.addEventListener("click", async () => {
    try {
      const res = await apiFetch("/v1/calendar/sync", { method: "POST" });
      showToast(`Synced ${res.synced_count} event(s) (Google: ${res.google_synced ?? res.synced_count}, Outlook: ${res.outlook_synced ?? 0}).`);
      refreshDashboardData();
    } catch (err) {
      showToast(err.message);
    }
  });
  $("m365-connect-btn")?.addEventListener("click", () => {
    $("m365-ics-form")?.classList.toggle("hidden");
  });
  $("m365-ics-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const url = ($("m365-ics-url")?.value || "").trim();
      const res = await apiFetch("/v1/calendar/outlook/ics", {
        method: "POST",
        body: JSON.stringify({ ics_url: url }),
      });
      $("m365-ics-url").value = "";
      $("m365-ics-form").classList.add("hidden");
      showToast(`Outlook connected! Synced ${res.synced_count} event(s).`);
      refreshDashboardData();
    } catch (err) {
      showToast(err.message);
    }
  });
  $("m365-oauth-btn")?.addEventListener("click", async () => {
    try {
      const res = await apiFetch("/v1/calendar/outlook/oauth/start");
      window.open(res.auth_url, "_blank", "noopener");
    } catch (err) {
      showToast(err.message);
    }
  });
  $("m365-disconnect-btn")?.addEventListener("click", async () => {
    try {
      await apiFetch("/v1/calendar/outlook/ics", { method: "DELETE" });
      showToast("Disconnected Outlook ICS feed.");
      refreshDashboardData();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("reminder-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiFetch("/v1/ui/reminders", {
        method: "POST",
        body: JSON.stringify({
          title: $("rem-title").value.trim(),
          kind: $("rem-kind").value,
          trigger_expression: $("rem-when").value.trim(),
          repeat_rule: $("rem-repeat").value,
        }),
      });
      $("rem-title").value = "";
      $("rem-when").value = "";
      showToast("Saved reminder/alarm.");
      refreshDashboardData();
    } catch (err) {
      showToast(err.message);
    }
  });

  $("deal-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const maxPrice = $("deal-price").value ? Number($("deal-price").value) : null;
      await apiFetch("/v1/ui/deals", {
        method: "POST",
        body: JSON.stringify({
          item_name: $("deal-name").value.trim(),
          max_price: maxPrice,
          category: $("deal-category").value,
          notes: $("deal-notes").value.trim() || null,
        }),
      });
      $("deal-name").value = "";
      $("deal-price").value = "";
      $("deal-notes").value = "";
      showToast("Added deal watch.");
      refreshDashboardData();
    } catch (err) {
      showToast(err.message);
    }
  });

  const FAV_APPS_STORAGE_KEY = "roxy_tv_favorite_apps";
  const DEFAULT_FAV_APPS = ["YouTube", "Netflix", "Spotify"];
  const POPULAR_TV_APPS = [
    "YouTube",
    "Netflix",
    "Spotify",
    "Prime Video",
    "Disney+",
    "Hotstar",
    "Crunchyroll",
    "Plex",
    "Stremio",
    "Cloudstream",
    "NetMirror",
    "Kodi",
    "VLC",
    "Twitch",
    "Tubi",
    "Play Store",
  ];
  let activeFavSlot = 0;

  function loadFavApps() {
    try {
      const parsed = JSON.parse(localStorage.getItem(FAV_APPS_STORAGE_KEY) || "null");
      if (Array.isArray(parsed) && parsed.length === 3) {
        return parsed.map((item, idx) => (String(item || "").trim() || DEFAULT_FAV_APPS[idx]));
      }
    } catch {
      // ignore malformed storage
    }
    return [...DEFAULT_FAV_APPS];
  }

  function saveFavAppSlot(slotIdx, label) {
    const clean = String(label || "").trim();
    if (!clean) return;
    const apps = loadFavApps();
    apps[slotIdx] = clean;
    localStorage.setItem(FAV_APPS_STORAGE_KEY, JSON.stringify(apps));
    renderFavApps();
    showToast(`Slot ${slotIdx + 1} set to ${clean}`);
  }

  async function sendTvAction(payload) {
    const res = await apiFetch("/v1/ui/tv", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    const detail = res.query
      ? `${res.query}${res.app ? ` on ${res.app}` : ""}`
      : res.app || res.command;
    showToast(`TV: ${detail}`);
    return res;
  }

  function renderFavAppChips() {
    const box = $("fav-app-chips");
    if (!box) return;
    box.innerHTML = "";
    const seen = new Set();
    const merged = [];
    (state.tvInstalledApps || []).forEach((item) => {
      const label = String(item?.label || "").trim();
      if (label && !seen.has(label.toLowerCase())) {
        seen.add(label.toLowerCase());
        merged.push(label);
      }
    });
    POPULAR_TV_APPS.forEach((label) => {
      if (!seen.has(label.toLowerCase())) {
        seen.add(label.toLowerCase());
        merged.push(label);
      }
    });
    merged.forEach((label) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "btn chip fav-app-chip";
      chip.textContent = label;
      chip.addEventListener("click", () => saveFavAppSlot(activeFavSlot, label));
      box.appendChild(chip);
    });
  }
  window.__roxyRenderFavChips = renderFavAppChips;

  function renderFavApps() {
    const container = $("remote-fav-apps");
    if (!container) return;
    const apps = loadFavApps();
    container.innerHTML = "";
    apps.forEach((appLabel, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "r-btn r-fav-btn";
      btn.textContent = appLabel;
      btn.title = `Open ${appLabel} on Google TV`;
      btn.addEventListener("click", async () => {
        try {
          await sendTvAction({ command: "open_app", app: appLabel });
        } catch (err) {
          showToast(err.message);
        }
      });
      container.appendChild(btn);
      const slotLbl = $(`fav-slot-lbl-${idx}`);
      if (slotLbl) slotLbl.textContent = appLabel;
    });
  }

  renderFavApps();
  renderFavAppChips();

  document.querySelectorAll(".fav-slot-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      activeFavSlot = Number(tab.dataset.slot || 0);
      document.querySelectorAll(".fav-slot-tab").forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
    });
  });

  const editFavBtn = $("edit-fav-apps-btn");
  const favEditor = $("fav-apps-editor");
  const favCustomForm = $("fav-custom-form");
  if (editFavBtn && favEditor) {
    editFavBtn.addEventListener("click", () => {
      renderFavAppChips();
      favEditor.classList.toggle("hidden");
    });
  }
  if (favCustomForm) {
    favCustomForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const input = $("fav-custom-input");
      const val = (input?.value || "").trim();
      if (!val) return;
      saveFavAppSlot(activeFavSlot, val);
      if (input) input.value = "";
    });
  }

  // Google TV Trackpad touch swipe support
  const trackpad = $("tv-trackpad");
  if (trackpad) {
    let startX = 0;
    let startY = 0;
    trackpad.addEventListener("pointerdown", (e) => {
      startX = e.clientX;
      startY = e.clientY;
    });
    trackpad.addEventListener("pointerup", async (e) => {
      const dx = e.clientX - startX;
      const dy = e.clientY - startY;
      if (Math.max(Math.abs(dx), Math.abs(dy)) < 26) return;
      const swipeCmd = Math.abs(dx) > Math.abs(dy)
        ? (dx > 0 ? "right" : "left")
        : (dy > 0 ? "down" : "up");
      try {
        await sendTvAction({ command: swipeCmd });
      } catch (err) {
        showToast(err.message);
      }
    });
  }

  const gtvAssistantBtn = $("gtv-assistant-btn");
  if (gtvAssistantBtn) {
    gtvAssistantBtn.addEventListener("click", () => {
      const queryInput = $("tv-media-query");
      if (queryInput) {
        queryInput.focus();
        showToast("Type what to play or tap ROXY Voice Orb.");
      }
    });
  }

  const tvMediaForm = $("tv-media-form");
  const tvOpenAppBtn = $("tv-open-app-btn");
  if (tvMediaForm) {
    tvMediaForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const app = ($("tv-media-app")?.value || "").trim() || null;
        const query = ($("tv-media-query")?.value || "").trim();
        if (!query && !app) {
          showToast("Enter an app name or a movie/series/song title.");
          return;
        }
        if (query) {
          await sendTvAction({ command: "play_media", app, query });
        } else {
          await sendTvAction({ command: "open_app", app });
        }
      } catch (err) {
        showToast(err.message);
      }
    });
  }
  if (tvOpenAppBtn) {
    tvOpenAppBtn.addEventListener("click", async () => {
      try {
        const app = ($("tv-media-app")?.value || "").trim();
        if (!app) {
          showToast("Enter an app name first (e.g., YouTube, Netflix, Spotify).");
          return;
        }
        await sendTvAction({ command: "open_app", app });
      } catch (err) {
        showToast(err.message);
      }
    });
  }

  // Bluetooth Audio Router (zero-token manual host <-> headset routing)
  window.__roxyRenderBtInventory = function renderBtInventory(inventory) {
    const box = $("bt-inventory-list");
    if (!box) return;
    clearEl(box);
    const entries = Object.entries(inventory || {});
    if (!entries.length) {
      box.textContent = "No paired Bluetooth inventory reported yet — tap Scan Paired.";
      return;
    }
    entries.forEach(([hostType, info]) => {
      const card = document.createElement("div");
      card.className = "item-card";
      const bonded = Array.isArray(info?.bonded) ? info.bonded : [];
      const names = bonded.map((b) => `${b.name}${b.connected ? " (Active)" : ""}`).join(", ") || "None";
      const title = document.createElement("strong");
      title.textContent = hostType;
      const meta = document.createElement("div");
      meta.className = "item-meta";
      meta.textContent = names;
      card.append(title, meta);
      box.appendChild(card);
    });
  };

  document.querySelectorAll(".bt-preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const input = $("bt-audio-name");
      if (input) input.value = btn.dataset.bt || "";
    });
  });

  // Remote Laptop Keyboard -> Smart Device (Google TV, S26 Ultra, Tab S12 Ultra, Watch9)
  const kbForm = $("remote-kb-form");
  const kbTargetEl = $("remote-kb-target");
  const kbInputEl = $("remote-kb-input");
  const kbLiveEl = $("remote-kb-live");
  const kbStatusEl = $("remote-kb-status");
  let kbLastSynced = "";
  let kbDebounceTimer = null;

  const sendRemoteKeyboard = async ({ action = "text", text = null, submit = false } = {}) => {
    const target_device = kbTargetEl?.value || "google-android-tv";
    if (kbStatusEl) kbStatusEl.textContent = `Sending ${action} to ${target_device}...`;
    const res = await apiFetch("/v1/ui/remote-keyboard", {
      method: "POST",
      body: JSON.stringify({ target_device, action, text, submit }),
    });
    if (kbStatusEl) {
      kbStatusEl.textContent = `Sent '${action}' → ${res.target_device}${res.submit ? " (submitted)" : ""}`;
    }
    return res;
  };

  const flushLiveDelta = async (submitAfter = false) => {
    if (!kbInputEl) return;
    const current = kbInputEl.value;
    if (current.startsWith(kbLastSynced)) {
      const delta = current.slice(kbLastSynced.length);
      if (delta) {
        kbLastSynced = current;
        await sendRemoteKeyboard({ action: "text", text: delta, submit: submitAfter });
      } else if (submitAfter) {
        await sendRemoteKeyboard({ action: "enter" });
      }
    } else if (kbLastSynced.startsWith(current) && kbLastSynced.length - current.length === 1) {
      kbLastSynced = current;
      await sendRemoteKeyboard({ action: "backspace" });
      if (submitAfter) {
        await sendRemoteKeyboard({ action: "enter" });
      }
    } else {
      kbLastSynced = current;
      await sendRemoteKeyboard({ action: "clear" });
      if (current) {
        await sendRemoteKeyboard({ action: "text", text: current, submit: submitAfter });
      } else if (submitAfter) {
        await sendRemoteKeyboard({ action: "enter" });
      }
    }
  };

  if (kbLiveEl && kbInputEl) {
    kbLiveEl.addEventListener("change", () => {
      kbLastSynced = kbInputEl.value;
      if (kbStatusEl) {
        kbStatusEl.textContent = kbLiveEl.checked
          ? `Live keystroke sync active → ${kbTargetEl?.value || "google-android-tv"}`
          : "Batch mode — press Enter or Send to type onto target device.";
      }
    });
    kbInputEl.addEventListener("input", () => {
      if (!kbLiveEl.checked) return;
      clearTimeout(kbDebounceTimer);
      kbDebounceTimer = setTimeout(() => {
        flushLiveDelta(false).catch((err) => showToast(err.message));
      }, 170);
    });
  }

  if (kbForm && kbInputEl) {
    kbForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        clearTimeout(kbDebounceTimer);
        if (kbLiveEl?.checked) {
          await flushLiveDelta(true);
          kbInputEl.value = "";
          kbLastSynced = "";
          return;
        }
        const raw = kbInputEl.value;
        if (!raw || !raw.trim()) {
          await sendRemoteKeyboard({ action: "enter" });
          return;
        }
        await sendRemoteKeyboard({ action: "text", text: raw.trim(), submit: true });
        kbInputEl.value = "";
        kbLastSynced = "";
      } catch (err) {
        showToast(err.message);
      }
    });
  }

  document.querySelectorAll(".remote-kb-key").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const action = btn.dataset.kbAction || "enter";
      try {
        clearTimeout(kbDebounceTimer);
        const query = action === "search" ? (kbInputEl?.value || "").trim() || null : null;
        await sendRemoteKeyboard({ action, text: query, submit: action === "search" });
        if (action === "clear" || action === "search") {
          if (kbInputEl) kbInputEl.value = "";
          kbLastSynced = "";
        }
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  const sendBtRoute = async (action) => {
    const host = $("bt-host-device")?.value || "samsung-s26-ultra";
    const fromHost = $("bt-from-device")?.value || "";
    const audioName = ($("bt-audio-name")?.value || "").trim();
    const res = await apiFetch("/v1/ui/bluetooth/route", {
      method: "POST",
      body: JSON.stringify({
        action: fromHost && action === "connect" ? "switch" : action,
        host_device: host,
        from_device: fromHost || null,
        audio_device: audioName || null,
      }),
    });
    showToast(`Bluetooth ${res.action} queued for ${res.host_device}`);
  };

  $("bt-route-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await sendBtRoute("connect");
    } catch (err) {
      showToast(err.message);
    }
  });

  $("bt-disconnect-btn")?.addEventListener("click", async () => {
    try {
      await sendBtRoute("disconnect");
    } catch (err) {
      showToast(err.message);
    }
  });

  $("bt-refresh-btn")?.addEventListener("click", async () => {
    try {
      await sendBtRoute("refresh");
      setTimeout(async () => {
        try {
          const btData = await apiFetch("/v1/ui/bluetooth");
          window.__roxyRenderBtInventory(btData?.inventory || {});
        } catch (_) {}
      }, 1200);
    } catch (err) {
      showToast(err.message);
    }
  });

  document.querySelectorAll(".tv-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const cmd = btn.dataset.tv;
        await sendTvAction({ command: cmd });
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  $("persona-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const res = await apiFetch("/v1/ui/persona", {
        method: "POST",
        body: JSON.stringify({
          honorific: $("persona-honorific").value.trim(),
          flirt_level: $("persona-flirt").value,
          response_mode: $("persona-mode").value,
        }),
      });
      $("welcome-honorific").textContent = res.honorific;
      showToast(`Persona saved (${res.honorific}, ${res.flirt_level}).`);
    } catch (err) {
      showToast(err.message);
    }
  });

  const saveChatBtn = $("save-chat-btn");
  if (saveChatBtn) {
    saveChatBtn.addEventListener("click", async () => {
      try {
        const customTitle = window.prompt("Optional title (leave blank to auto-title from chat):", "");
        if (customTitle === null) return;
        const res = await apiFetch("/v1/ui/saved-chats", {
          method: "POST",
          body: JSON.stringify(customTitle.trim() ? { title: customTitle.trim() } : {}),
        });
        $("chat-messages").innerHTML = "";
        showToast(`Saved chat: ${res.saved_chat?.title || "Archived"}`);
        refreshDashboardData();
      } catch (err) {
        showToast(err.message);
      }
    });
  }

  $("clear-history-btn").addEventListener("click", async () => {
    try {
      await apiFetch("/v1/ui/history/clear", { method: "POST" });
      $("chat-messages").innerHTML = "";
      showToast("Session history cleared.");
    } catch (err) {
      showToast(err.message);
    }
  });

  // Keyboard shortcuts: Alt+R toggles laptop mic; Alt+K jumps to Remote Laptop Keyboard
  window.addEventListener("keydown", (e) => {
    if (e.altKey && e.key.toLowerCase() === "r") {
      e.preventDefault();
      toggleMicRecording();
    } else if (e.altKey && e.key.toLowerCase() === "k") {
      e.preventDefault();
      document.querySelector('.nav-item[data-view="devices"]')?.click();
      setTimeout(() => {
        const kbInput = $("remote-kb-input");
        if (kbInput) kbInput.focus();
      }, 60);
    }
  });

  // PWA Install Prompt
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    state.deferredInstallPrompt = e;
    $("install-pwa-btn").classList.remove("hidden");
  });

  $("install-pwa-btn").addEventListener("click", async () => {
    if (!state.deferredInstallPrompt) return;
    state.deferredInstallPrompt.prompt();
    await state.deferredInstallPrompt.userChoice;
    state.deferredInstallPrompt = null;
    $("install-pwa-btn").classList.add("hidden");
  });
}

function handleLaunchAction() {
  const params = new URLSearchParams(window.location.search);
  const action = (params.get("action") || "").trim().toLowerCase();
  if (!action) return;

  if (action === "hud") {
    $("hud-overlay")?.classList.remove("hidden");
  } else if (action === "briefing") {
    document.querySelector('.nav-item[data-view="tasks"]')?.click();
  } else if (action === "listen") {
    document.querySelector('.nav-item[data-view="chat"]')?.click();
    setTimeout(() => {
      if (!state.isRecording) {
        toggleMicRecording();
      }
    }, 150);
  }

  try {
    const cleanUrl = `${window.location.pathname}${window.location.hash || ""}`;
    window.history.replaceState({}, document.title, cleanUrl);
  } catch (_) {
    // ignore URL cleanup error
  }
}

async function init() {
  updateClocks();
  setInterval(updateClocks, 15000);
  wireEvents();

  if ("serviceWorker" in navigator) {
    let swReloading = false;
    navigator.serviceWorker.addEventListener("controllerchange", () => {
      if (swReloading) return;
      swReloading = true;
      window.location.reload();
    });
    navigator.serviceWorker
      .register("/ui/sw.js", { scope: "/ui/" })
      .then((reg) => reg.update().catch(() => {}))
      .catch(() => {});
  }

  if (loadCredentials()) {
    await refreshDashboardData();
    connectWebSocket();
    handleLaunchAction();
  } else {
    openAuthModal();
  }
}

init();
