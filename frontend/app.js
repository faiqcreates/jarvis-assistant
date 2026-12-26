"use strict";

// Model output is untrusted: only ever set textContent, never innerHTML.

const $ = (id) => document.getElementById(id);
const MIN_AUDIO_BYTES = 9600; // 0.3 seconds
const LABELS = {
  ready: "Ready",
  opening: "Opening microphone…",
  listening: "Listening… release to finish",
  transcribing: "Transcribing…",
  thinking: "Thinking…",
  speaking: "Speaking…",
  waiting: "Waiting for you: check the text, then Send",
  error: "Error",
};
const BUSY = ["opening", "listening", "transcribing", "thinking"];

let controller = null; // AbortController for the request in progress
let phase = "ready";
let turn = 0; // goes up on Stop and on each new action, so late results are ignored
let talking = false; // the Talk button is held down
let spokenDraft = false; // the message box holds text that was spoken
let voice = { ready: false, problem: "Voice isn't ready yet.", auto_send: false, max_seconds: 30 };

async function api(path, options = {}) {
  const init = { credentials: "same-origin", ...options };
  if (init.body !== undefined) {
    const raw = init.body instanceof ArrayBuffer;
    init.headers = { "Content-Type": raw ? "application/octet-stream" : "application/json" };
    if (!raw) init.body = JSON.stringify(init.body);
  }
  const res = await fetch(path, init);
  let data = {};
  try {
    data = await res.json();
  } catch (err) {
    if (err.name === "AbortError") throw err; // Stop was pressed while the answer arrived
    data = { status: "error", message: `Unexpected response (HTTP ${res.status}).` };
  }
  if (res.status === 401) {
    showProblem("Session ended. Open JARVIS again using the link in the terminal.");
  }
  return { ok: res.ok, status: res.status, data };
}

function showProblem(text) {
  const box = $("problem");
  box.textContent = text || "";
  box.hidden = !text;
}

function setPhase(next) {
  phase = next;
  const busy = BUSY.includes(phase);
  $("state").textContent = LABELS[phase];
  $("state").dataset.phase = phase;
  Orb.setPhase(phase);
  $("send").disabled = busy;
  $("stop").disabled = !busy && phase !== "speaking";
  // aria-disabled, not disabled: keeps keyboard focus on the button between recordings.
  $("talk").setAttribute("aria-disabled", String(!voice.ready || (busy && !talking)));
  $("talk").setAttribute("aria-pressed", String(phase === "listening"));
}

function idlePhase() {
  return spokenDraft ? "waiting" : "ready";
}

function addMessage(role, text, extra) {
  const li = document.createElement("li");
  li.className = `msg ${role}`;
  const who = document.createElement("span");
  who.className = "who";
  who.textContent = role === "user" ? "You" : role === "assistant" ? "JARVIS" : "Notice";
  const body = document.createElement("div");
  body.className = "body";
  body.textContent = text;
  li.append(who, body);
  if (extra) {
    const meta = document.createElement("span");
    meta.className = "meta";
    meta.textContent = extra;
    li.append(meta);
  }
  $("messages").append(li);
  window.scrollTo(0, document.documentElement.scrollHeight);
}

async function loadStatus() {
  const { ok, data } = await api("/api/status");
  if (!ok) return;
  const badge = $("badge");
  badge.textContent = `${data.badge} · ${data.model}`;
  badge.classList.toggle("cloud", !data.is_local);
  badge.classList.toggle("local", data.is_local);
  showProblem(data.ready ? "" : data.problem);
}

async function loadVoice() {
  const { ok, data } = await api("/api/voice/status");
  if (ok) voice = data;
  $("voice-note").textContent = voice.ready ? "" : voice.problem;
  $("voice-note").hidden = voice.ready;
  setPhase(phase);
}

const TOOL_NAMES = { search_files: "Search files", read_file: "Read file", open_app: "Open app" };
const TOOL_STATUS = { running: "Running…", ok: "Done", refused: "Refused", error: "Failed", cancelled: "Stopped" };
let activityShown = "";

async function loadActivity() {
  const { ok, data } = await api("/api/activity");
  if (!ok) return;
  const snapshot = JSON.stringify(data);
  if (snapshot === activityShown) return; // no redraw, so screen readers aren't interrupted
  activityShown = snapshot;
  $("activity-note").textContent = !data.enabled
    ? "Files and apps are off with a cloud model. Set LLM_PROVIDER=ollama in .env to use them."
    : `${data.problem || `Files: ${data.folder} (read only).`} Apps: ${data.apps}.`;
  const list = $("activity-items");
  list.replaceChildren();
  for (const item of data.items) {
    const li = document.createElement("li");
    li.className = `act ${item.status}`;
    const parts = [
      ["act-head", `${TOOL_STATUS[item.status]}: ${TOOL_NAMES[item.tool] || item.tool}`],
      ["act-target", item.target],
      ["act-message", item.message],
      ["act-meta", `${new Date(item.ts).toLocaleTimeString()} · permission: ${item.level}`],
    ];
    for (const [name, text] of parts) {
      if (!text) continue;
      const line = document.createElement("div");
      line.className = name;
      line.textContent = text;
      li.append(line);
    }
    list.append(li);
  }
}

// Refreshes the panel while a message is being answered. Returns a function that stops it.
function watchActivity() {
  let timer = null;
  let active = true;
  const tick = async () => {
    await loadActivity().catch(() => {});
    if (active) timer = setTimeout(tick, 1000);
  };
  timer = setTimeout(tick, 500);
  return () => {
    active = false;
    clearTimeout(timer);
    loadActivity().catch(() => {});
  };
}

function send(event) {
  event.preventDefault();
  const input = $("input");
  const text = input.value.trim();
  if (!text || BUSY.includes(phase)) return;
  const spoken = spokenDraft;
  input.value = "";
  spokenDraft = false;
  submitText(text, spoken);
  input.focus();
}

async function submitText(text, spoken) {
  Speaker.cancel();
  const mine = ++turn;
  addMessage("user", text);
  controller = new AbortController();
  setPhase("thinking");
  const stopWatching = watchActivity();
  let reply = null;
  let after = "error";
  try {
    const { ok, data } = await api("/api/chat", {
      method: "POST",
      body: { message: text },
      signal: controller.signal,
    });
    if (ok && data.status === "ok") {
      const u = data.usage || {};
      addMessage("assistant", data.reply, `${data.provider} · ${data.model} · ${u.prompt_tokens}+${u.completion_tokens} tokens`);
      showProblem("");
      reply = data.reply;
      after = null;
    } else if (data.status === "cancelled") {
      addMessage("notice", "Stopped.");
      after = null;
    } else {
      addMessage("notice", data.message || "Something went wrong.");
    }
  } catch (err) {
    if (err.name === "AbortError") {
      addMessage("notice", "Stopped.");
      after = null;
    } else {
      addMessage("notice", "Can't reach the JARVIS server. Is it still running?");
    }
  } finally {
    controller = null;
    stopWatching();
    setPhase(after || idlePhase());
  }
  if (reply && spoken && mine === turn && $("speak-replies").checked) await speakReply(reply, mine);
}

async function speakReply(text, mine) {
  setPhase("speaking");
  const result = await Speaker.speak(text);
  if (mine !== turn) return;
  if (result === "no_voice") {
    addMessage("notice", "No English Windows voice is installed, so the reply is text only.");
  }
  setPhase(idlePhase());
}

async function talkStart() {
  if (talking || BUSY.includes(phase)) return;
  if (!voice.ready) {
    showProblem(voice.problem);
    return;
  }
  Speaker.cancel();
  const mine = ++turn;
  talking = true;
  showProblem("");
  setPhase("opening");
  try {
    const started = await Recorder.start(voice.max_seconds, talkEnd, (rms) => Orb.setLevel(rms));
    if (started && mine === turn) setPhase("listening");
  } catch (err) {
    if (mine !== turn) return;
    talking = false;
    addMessage("notice", err.message);
    setPhase("error");
  }
}

async function talkEnd() {
  if (!talking) return;
  talking = false;
  if (phase !== "listening") {
    // Released before the microphone opened, for example to answer the permission prompt.
    turn++;
    Recorder.abort();
    addMessage("notice", "Hold Talk until it says Listening, then speak.");
    setPhase(idlePhase());
    return;
  }
  const mine = turn;
  setPhase("transcribing");
  const audio = await Recorder.finish();
  if (mine !== turn) return;
  if (!audio || audio.byteLength < MIN_AUDIO_BYTES) {
    addMessage("notice", "Hold the button while you talk.");
    setPhase(idlePhase());
    return;
  }

  let text = null;
  let after = "error";
  controller = new AbortController();
  try {
    const { ok, data } = await api("/api/voice/transcribe", {
      method: "POST",
      body: audio,
      signal: controller.signal,
    });
    if (mine !== turn || data.status === "cancelled") {
      addMessage("notice", "Stopped.");
      after = null;
    } else if (ok && data.status === "ok") {
      text = data.text;
      after = null;
    } else if (ok && data.status === "no_speech") {
      addMessage("notice", "I didn't hear any words. Try again, closer to the microphone.");
      after = null;
    } else {
      addMessage("notice", data.message || "Something went wrong.");
    }
  } catch (err) {
    if (err.name === "AbortError") {
      addMessage("notice", "Stopped.");
      after = null;
    } else {
      addMessage("notice", "Can't reach the JARVIS server. Is it still running?");
    }
  } finally {
    controller = null;
    setPhase(after || idlePhase());
  }
  if (text) useTranscript(text);
}

function useTranscript(text) {
  const input = $("input");
  const draft = input.value.trim();
  // Cloud model, or a half-typed message: the user checks the text before it is sent.
  if (voice.auto_send && !draft) {
    submitText(text, true);
    return;
  }
  input.value = (draft ? `${draft} ${text}` : text).slice(0, input.maxLength);
  spokenDraft = true;
  setPhase("waiting");
  input.focus();
}

async function stop() {
  // Silence and close the microphone first; these don't wait for the server.
  turn++;
  talking = false;
  Speaker.cancel();
  Recorder.abort();
  const pending = controller;
  if (!pending) setPhase(idlePhase());
  // The server cancels the model or transcription, then the browser request is dropped.
  await api("/api/stop", { method: "POST", body: {} }).catch(() => {});
  if (pending) pending.abort();
}

async function reset() {
  if (BUSY.includes(phase) || phase === "speaking") await stop();
  await api("/api/reset", { method: "POST", body: {} });
  $("messages").replaceChildren();
  loadActivity().catch(() => {});
  addMessage("notice", "New chat started. Earlier messages are forgotten.");
}

function setupTalkButton() {
  const talk = $("talk");
  talk.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    talk.setPointerCapture(e.pointerId); // still get the release if the pointer moves away
    talkStart();
  });
  talk.addEventListener("pointerup", talkEnd);
  talk.addEventListener("pointercancel", talkEnd);
  talk.addEventListener("contextmenu", (e) => e.preventDefault()); // long press on touch
  const isKey = (e) => e.key === " " || e.key === "Enter";
  talk.addEventListener("keydown", (e) => {
    if (!isKey(e)) return;
    e.preventDefault();
    if (!e.repeat) talkStart();
  });
  talk.addEventListener("keyup", (e) => {
    if (isKey(e)) talkEnd();
  });
  talk.addEventListener("blur", talkEnd);
  window.addEventListener("blur", talkEnd);
  window.addEventListener("pagehide", () => {
    Speaker.cancel();
    Recorder.abort();
  });
}

function cell(row, value) {
  const td = document.createElement("td");
  td.textContent = value === null || value === undefined ? "" : String(value);
  row.append(td);
}

async function loadLog() {
  const [usage, audit] = await Promise.all([api("/api/usage"), api("/api/audit?limit=100")]);
  if (usage.ok) {
    const tbody = $("usage-rows");
    tbody.replaceChildren();
    for (const u of usage.data.today) {
      const tr = document.createElement("tr");
      [u.provider, u.model, u.requests, u.prompt_tokens, u.completion_tokens].forEach((v) => cell(tr, v));
      tbody.append(tr);
    }
    const rl = usage.data.rate_limit || {};
    const parts = [];
    if (rl["x-ratelimit-remaining-requests"]) parts.push(`requests left today: ${rl["x-ratelimit-remaining-requests"]}`);
    if (rl["x-ratelimit-remaining-tokens"]) parts.push(`tokens left this minute: ${rl["x-ratelimit-remaining-tokens"]}`);
    $("rate-limit").textContent = parts.length ? `Groq says ${parts.join(", ")}.` : "";
  }
  if (audit.ok) {
    const tbody = $("audit-rows");
    tbody.replaceChildren();
    for (const e of audit.data.events) {
      const tr = document.createElement("tr");
      const tokens = e.prompt_tokens === null ? "" : `${e.prompt_tokens}+${e.completion_tokens}`;
      [e.ts.replace("T", " ").replace("+00:00", ""), e.event, e.status, e.provider, e.model, e.error_code, tokens, e.latency_ms, e.detail]
        .forEach((v) => cell(tr, v));
      tr.className = e.status;
      tbody.append(tr);
    }
  }
}

function showTab(name) {
  const chat = name === "chat";
  $("view-chat").hidden = !chat;
  $("view-log").hidden = chat;
  $("tab-chat").classList.toggle("active", chat);
  $("tab-log").classList.toggle("active", !chat);
  $("tab-chat").setAttribute("aria-selected", String(chat));
  $("tab-log").setAttribute("aria-selected", String(!chat));
  if (!chat) loadLog();
}

document.addEventListener("DOMContentLoaded", () => {
  $("chat-form").addEventListener("submit", send);
  $("input").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      $("chat-form").requestSubmit();
    }
  });
  $("stop").addEventListener("click", stop);
  $("reset").addEventListener("click", reset);
  $("tab-chat").addEventListener("click", () => showTab("chat"));
  $("tab-log").addEventListener("click", () => showTab("log"));
  $("refresh-log").addEventListener("click", loadLog);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("stop").disabled) stop();
  });
  $("input").addEventListener("input", () => {
    if (spokenDraft && !$("input").value.trim()) {
      spokenDraft = false;
      if (phase === "waiting") setPhase("ready");
    }
  });
  $("speak-replies").addEventListener("change", (e) => {
    if (!e.target.checked && phase === "speaking") stop();
  });
  setupTalkButton();
  loadStatus();
  loadVoice();
  loadActivity().catch(() => {});
  $("input").focus();
});
