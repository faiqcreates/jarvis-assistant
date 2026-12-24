"use strict";

// Model output is untrusted: only ever set textContent, never innerHTML.

const $ = (id) => document.getElementById(id);
let controller = null; // AbortController for the request in progress

async function api(path, options = {}) {
  const init = { credentials: "same-origin", ...options };
  if (init.body !== undefined) {
    init.headers = { "Content-Type": "application/json", ...(init.headers || {}) };
    init.body = JSON.stringify(init.body);
  }
  const res = await fetch(path, init);
  let data = {};
  try {
    data = await res.json();
  } catch {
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

function setState(text, busy) {
  $("state").textContent = text;
  $("send").disabled = busy;
  $("stop").disabled = !busy;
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
  li.scrollIntoView({ block: "end" });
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

async function send(event) {
  event.preventDefault();
  const input = $("input");
  const text = input.value.trim();
  if (!text || controller) return;
  addMessage("user", text);
  input.value = "";
  controller = new AbortController();
  setState("Thinking…", true);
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
    } else if (data.status === "cancelled") {
      addMessage("notice", "Stopped.");
    } else {
      addMessage("notice", data.message || "Something went wrong.");
    }
  } catch (err) {
    if (err.name === "AbortError") {
      addMessage("notice", "Stopped.");
    } else {
      addMessage("notice", "Can't reach the JARVIS server. Is it still running?");
    }
  } finally {
    controller = null;
    setState("Ready", false);
    input.focus();
  }
}

async function stop() {
  // Tell the server first so it cancels the model call, then drop the browser request.
  await api("/api/stop", { method: "POST", body: {} }).catch(() => {});
  if (controller) controller.abort();
}

async function reset() {
  if (controller) await stop();
  await api("/api/reset", { method: "POST", body: {} });
  $("messages").replaceChildren();
  addMessage("notice", "New chat started. Earlier messages are forgotten.");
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
      [e.ts.replace("T", " ").replace("+00:00", ""), e.event, e.status, e.provider, e.model, e.error_code, tokens, e.latency_ms]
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
    if (e.key === "Escape" && controller) stop();
  });
  loadStatus();
  $("input").focus();
});
