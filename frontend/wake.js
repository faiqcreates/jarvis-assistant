"use strict";

// The "Hey Jarvis" switch. The microphone opens only when the user turns it on. It closes when
// it is turned off, after 30 minutes without use, on any problem and when the page closes.
// Sound goes only to the local JARVIS server. The server decides what was said.

const SEND_SAMPLES = 1280 * 4; // about 3 requests a second
const MAX_WAITING = 40; // about 13 seconds of unsent sound
const SILENT_MS = 5000; // no sound data at all for this long: the microphone stopped
const DEAF_MS = 400; // don't record our own "I'm listening" sound
const SETTLE_MS = 600; // let the spoken reply fade before listening for the name again

const Wake = {
  current: null, // what is needed to listen, or null when off
  // Set by app.js: onWoke, onQuestion(run), onNothing, onLevel(rms) and onChange(message),
  // which is called whenever the switch goes on or off.
  events: {},

  get on() {
    return Boolean(this.current && this.current.run);
  },

  async start() {
    if (this.current) return;
    // mode: "paused" (sound is thrown away), "waiting" (for the name) or "question".
    const s = { mode: "paused", changes: 0, queue: [], filled: 0, energy: 0, counted: 0 };
    s.part = new Int16Array(SEND_SAMPLES);
    this.current = s;
    this.showSign(true);
    try {
      s.stream = await openMicrophone();
      if (this.current !== s) return this.release(s);
      s.context = new AudioContext({ sampleRate: SAMPLE_RATE });
      await s.context.audioWorklet.addModule("/static/recorder-worklet.js");
      await s.context.resume();
      if (this.current !== s) return this.release(s);
      const { ok, data } = await api("/api/wake/on", { method: "POST", body: {} });
      if (!ok) throw new Error(data.message);
      if (this.current !== s) {
        this.tellServerOff(data.run);
        return this.release(s);
      }
      s.run = data.run;
    } catch (err) {
      if (this.current !== s) return this.release(s);
      this.close(this.explain(err));
      return;
    }
    const node = new AudioWorkletNode(s.context, "recorder");
    node.port.onmessage = ({ data }) => this.collect(s, data);
    s.context.createMediaStreamSource(s.stream).connect(node).connect(s.context.destination);
    s.stream.getTracks()[0].onended = () => {
      if (this.current === s) this.close("The microphone was disconnected.");
    };
    s.last = performance.now();
    s.watch = setInterval(() => {
      if (performance.now() - s.last > SILENT_MS) this.close("The microphone stopped sending sound.");
    }, 1000);
    this.events.onChange("");
  },

  // Closes the microphone first, then tells the server.
  close(message) {
    const s = this.current;
    if (!s) return;
    this.current = null;
    this.release(s);
    this.showSign(false);
    if (s.run) this.tellServerOff(s.run);
    this.events.onChange(message || "");
  },

  release(s) {
    clearInterval(s.watch);
    s.queue = [];
    if (s.stream) s.stream.getTracks().forEach((t) => t.stop());
    if (s.context && s.context.state !== "closed") s.context.close();
  },

  tellServerOff(run) {
    // keepalive: also arrives when the page is closing.
    api(`/api/wake/off?run=${run}`, { method: "POST", body: {}, keepalive: true }).catch(() => {});
  },

  explain(err) {
    if (MIC_ERRORS[err.name]) return MIC_ERRORS[err.name];
    if (err instanceof TypeError) return "Can't reach the JARVIS server. Is it still running?";
    return err.message || 'Couldn\'t start "Hey Jarvis".';
  },

  showSign(on) {
    $("mic-sign").hidden = !on;
    document.title = on ? "● Microphone on: JARVIS" : "JARVIS";
  },

  // Drops sound and answers that belong to the previous mode.
  setMode(s, mode) {
    s.mode = mode;
    s.changes++;
    s.queue = [];
    s.filled = 0;
    s.resumeAt = 0;
    s.resume = false;
  },

  // app.js calls this on every state change. The name only counts while JARVIS is idle, so it
  // can't wake itself or interrupt Talk.
  setIdle(idle) {
    const s = this.current;
    if (!s || !s.run) return;
    if (idle && s.mode !== "waiting") {
      this.setMode(s, "paused");
      s.resumeAt = performance.now() + SETTLE_MS;
    } else if (!idle && s.mode !== "question") {
      this.setMode(s, "paused");
    }
  },

  collect(s, samples) {
    if (this.current !== s || samples === "end") return;
    const now = performance.now();
    s.last = now;
    if (s.mode === "paused") {
      // Checked here, not with a timer: browsers slow down timers in hidden tabs.
      if (s.resumeAt && now >= s.resumeAt) {
        s.resumeAt = 0;
        s.resume = true;
        this.pump(s);
      }
      return;
    }
    if (s.mode === "question") {
      if (now < s.deafUntil) return;
      this.measure(s, samples);
    }
    for (const x of samples) {
      s.part[s.filled++] = Math.round(Math.max(-1, Math.min(1, x)) * 32767);
      if (s.filled === SEND_SAMPLES) {
        s.queue.push(s.part.buffer);
        s.part = new Int16Array(SEND_SAMPLES);
        s.filled = 0;
      }
    }
    if (s.queue.length > MAX_WAITING) this.close("The computer couldn't keep up with the sound.");
    else this.pump(s);
  },

  measure(s, samples) {
    for (const x of samples) s.energy += x * x;
    s.counted += samples.length;
    if (s.counted < LEVEL_SAMPLES) return;
    this.events.onLevel(Math.sqrt(s.energy / s.counted));
    s.energy = s.counted = 0;
  },

  // One request at a time, so the server hears everything in order.
  async pump(s) {
    if (s.sending) return;
    s.sending = true;
    try {
      while (this.current === s && (s.resume || s.queue.length)) {
        const changes = s.changes;
        const resuming = s.resume;
        s.resume = false;
        const path = resuming ? "resume" : "audio";
        const body = resuming ? {} : s.queue.shift();
        const { ok, data } = await api(`/api/wake/${path}?run=${s.run}`, { method: "POST", body });
        if (this.current !== s) return;
        if (!ok) throw new Error(data.message);
        if (data.state === "off") this.close(data.message);
        else if (changes !== s.changes) continue; // Stop, Talk or typing came first
        else if (resuming) this.setMode(s, "waiting");
        else this.handle(s, data.state);
      }
    } catch (err) {
      if (this.current === s) this.close(this.explain(err));
    } finally {
      s.sending = false;
    }
  },

  handle(s, state) {
    if (state === "woke") {
      this.setMode(s, "question");
      s.deafUntil = performance.now() + DEAF_MS;
      this.beep(s.context);
      this.events.onWoke();
    } else if (state === "question") {
      this.setMode(s, "paused");
      this.events.onQuestion(s.run);
    } else if (state === "nothing") {
      this.setMode(s, "paused");
      this.events.onNothing();
    } else if (state === "busy") {
      this.setMode(s, "paused");
      s.resumeAt = performance.now();
    }
  },

  beep(context) {
    const tone = context.createOscillator();
    const volume = context.createGain();
    const now = context.currentTime;
    tone.frequency.value = 880;
    volume.gain.setValueAtTime(0.2, now);
    volume.gain.exponentialRampToValueAtTime(0.001, now + 0.2);
    tone.connect(volume).connect(context.destination);
    tone.start(now);
    tone.stop(now + 0.2);
  },
};
