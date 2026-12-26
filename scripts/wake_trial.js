"use strict";

// The microphone opens only after a test button is pressed, and closes when the test ends,
// on Stop, on any problem and when the page closes. Sound goes only to the local trial server.

const $ = (id) => document.getElementById(id);
const SEND_SAMPLES = 1280 * 4; // about 3 requests a second
const MAX_WAITING = 40; // about 13 seconds of unsent sound
const SILENT_MS = 5000; // no sound data at all for this long: the microphone stopped

let current = null; // the test in progress

async function api(path, body) {
  const raw = body instanceof ArrayBuffer;
  const init = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": raw ? "application/octet-stream" : "application/json" },
    body: raw ? body : JSON.stringify(body),
  };
  let res;
  try {
    res = await fetch(path, init);
  } catch {
    throw new Error("Can't reach the trial. Is it still running in the terminal?");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.message || "Something went wrong.");
  return data;
}

function showProblem(text) {
  $("problem").textContent = text;
  $("problem").hidden = !text;
}

function show(view) {
  $("prompt").textContent = view.prompt;
  $("note").textContent = view.note;
}

function showMicrophone(on) {
  $("mic").textContent = on ? "● Microphone ON" : "Microphone off";
  $("mic").classList.toggle("cloud", on);
  $("stop").disabled = !on;
  document.querySelectorAll("[data-test]").forEach((b) => { b.disabled = on; });
}

function close(test) {
  if (current === test) {
    current = null;
    showMicrophone(false);
  }
  clearInterval(test.watch);
  if (test.stream) test.stream.getTracks().forEach((t) => t.stop());
  if (test.context && test.context.state !== "closed") test.context.close();
  if (test.awake) test.awake.release().catch(() => {});
}

async function stop(problem) {
  const test = current;
  if (!test) return;
  close(test);
  show({ prompt: "Stopped", note: "This test was not finished, so it doesn't count." });
  showProblem(problem || "");
  await api("/api/stop", {}).catch(() => {});
}

async function start(name) {
  if (current) return;
  const test = { waiting: [], part: new Int16Array(SEND_SAMPLES), filled: 0, sending: false, last: 0 };
  current = test;
  showProblem("");
  showMicrophone(true);
  show({ prompt: "Opening microphone…", note: "" });
  try {
    // The same microphone settings as JARVIS.
    test.stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
    });
    if (current !== test) return close(test);
    test.context = new AudioContext({ sampleRate: 16000 });
    await test.context.audioWorklet.addModule("/static/recorder-worklet.js");
    await test.context.resume();
    if (current !== test) return close(test);
    const view = await api("/api/start", { test: name });
    if (current !== test) {
      close(test);
      await api("/api/stop", {}).catch(() => {});
      return;
    }
    test.run = view.run;
    show(view);
  } catch (err) {
    const wasCurrent = current === test;
    close(test);
    if (!wasCurrent) return;
    show({ prompt: "Not started", note: "" });
    const blocked = "Microphone access is blocked. Allow it from the icon in the address bar.";
    showProblem(err.name === "NotAllowedError" ? blocked : err.message);
    return;
  }
  const node = new AudioWorkletNode(test.context, "recorder");
  node.port.onmessage = ({ data }) => collect(test, data);
  test.context.createMediaStreamSource(test.stream).connect(node).connect(test.context.destination);
  test.stream.getTracks()[0].onended = () => {
    if (current === test) stop("The microphone was disconnected.");
  };
  test.last = performance.now();
  test.watch = setInterval(() => {
    if (current === test && performance.now() - test.last > SILENT_MS) stop("The microphone stopped sending sound.");
  }, 1000);
  // Keeps the screen on, and so the laptop awake, while this page is in view.
  if (navigator.wakeLock) {
    navigator.wakeLock.request("screen").then((lock) => {
      test.awake = lock;
      if (current !== test) lock.release().catch(() => {});
    }).catch(() => {});
  }
}

function collect(test, samples) {
  if (current !== test || samples === "end") return;
  test.last = performance.now();
  for (const s of samples) {
    test.part[test.filled++] = Math.round(Math.max(-1, Math.min(1, s)) * 32767);
    if (test.filled === SEND_SAMPLES) {
      test.waiting.push(test.part.buffer);
      test.part = new Int16Array(SEND_SAMPLES);
      test.filled = 0;
    }
  }
  if (test.waiting.length > MAX_WAITING) stop("The laptop couldn't keep up with the sound.");
  else send(test);
}

async function send(test) {
  if (test.sending) return;
  test.sending = true;
  try {
    while (current === test && test.waiting.length) {
      const view = await api(`/api/audio?run=${test.run}`, test.waiting.shift());
      if (current !== test) return;
      show(view);
      if (view.done) {
        close(test);
        await loadResults();
        return;
      }
    }
  } catch (err) {
    if (current === test) stop(err.message);
  } finally {
    test.sending = false;
  }
}

async function loadResults() {
  const { summary } = await api("/api/results");
  $("results").replaceChildren(...summary.map((line) => {
    const row = document.createElement("tr");
    if (line.outcome === "Failed") row.className = "error";
    for (const text of [line.check, line.value, line.outcome]) {
      const cell = document.createElement("td");
      cell.textContent = text;
      row.append(cell);
    }
    return row;
  }));
}

document.addEventListener("DOMContentLoaded", () => {
  // Large enough to read from 2 metres.
  Object.assign($("prompt").style, { fontSize: "min(11vw, 7rem)", margin: "2rem 0 0", lineHeight: "1.1" });
  $("note").style.fontSize = "1.5rem";
  document.querySelectorAll("[data-test]").forEach((b) => {
    b.addEventListener("click", () => start(b.dataset.test));
  });
  $("stop").addEventListener("click", () => stop());
  window.addEventListener("pagehide", () => {
    if (current) close(current);
  });
  loadResults().catch((err) => showProblem(err.message));
});
