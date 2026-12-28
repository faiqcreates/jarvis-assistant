"use strict";

// Microphone recording and spoken replies. No audio or text leaves this computer from here:
// recordings go to the local JARVIS server, and only voices installed in Windows are used.

const SAMPLE_RATE = 16000;
const LEVEL_SAMPLES = 512; // work out the loudness about 30 times a second

const MIC_ERRORS = {
  NotAllowedError: "Microphone access is blocked. Allow it from the icon in the address bar, or type instead.",
  NotFoundError: "No microphone found. Plug one in, or type instead.",
  NotReadableError: "Another app is using the microphone, or Windows is blocking it.",
};

// The only place that opens the microphone.
function openMicrophone() {
  return navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
  });
}

const Recorder = {
  current: null, // the recording in progress
  attempt: 0, // goes up on every start and abort, so a late microphone is closed again

  // Resolves to true once recording, or false if abort() was called meanwhile.
  // onLevel gets the loudness (0 to 1) of the sound being recorded. It is not kept.
  async start(maxSeconds, onLimit, onLevel) {
    const mine = ++this.attempt;
    const rec = { chunks: [], samples: 0, max: maxSeconds * SAMPLE_RATE, onEnd: null, onFirst: null };
    let energy = 0;
    let counted = 0;
    try {
      rec.stream = await openMicrophone();
      if (mine !== this.attempt) return this.close(rec);
      rec.context = new AudioContext({ sampleRate: SAMPLE_RATE });
      await rec.context.audioWorklet.addModule("/static/recorder-worklet.js");
      await rec.context.resume();
      if (mine !== this.attempt) return this.close(rec);
    } catch (err) {
      this.close(rec);
      throw new Error(MIC_ERRORS[err.name] || "Couldn't start the microphone. You can still type.");
    }
    rec.node = new AudioWorkletNode(rec.context, "recorder");
    rec.node.port.onmessage = ({ data }) => {
      if (data === "end") {
        if (rec.onEnd) rec.onEnd();
        return;
      }
      if (rec.samples >= rec.max) return;
      if (rec.onFirst) rec.onFirst(true);
      rec.chunks.push(data);
      rec.samples += data.length;
      for (const sample of data) energy += sample * sample;
      counted += data.length;
      if (counted >= LEVEL_SAMPLES) {
        onLevel(Math.sqrt(energy / counted));
        energy = counted = 0;
      }
      if (rec.samples >= rec.max) onLimit();
    };
    const flowing = new Promise((resolve) => {
      rec.onFirst = resolve;
      setTimeout(() => resolve(false), 4000);
    });
    // The worklet outputs silence; connecting it keeps the audio graph running.
    rec.context.createMediaStreamSource(rec.stream).connect(rec.node).connect(rec.context.destination);
    // The first sound can take half a second. Waiting for it keeps the first word.
    const heard = await flowing;
    if (mine !== this.attempt) return this.close(rec);
    if (!heard) {
      this.close(rec);
      throw new Error("The microphone isn't sending any sound. Check it in Windows sound settings.");
    }
    this.current = rec;
    return true;
  },

  // Closes the microphone and returns 16-bit PCM, or null if there was no recording.
  async finish() {
    const rec = this.current;
    this.current = null;
    if (!rec) return null;
    await new Promise((resolve) => {
      rec.onEnd = resolve;
      setTimeout(resolve, 300);
      rec.node.port.postMessage("end");
    });
    this.close(rec);
    const pcm = new Int16Array(Math.min(rec.samples, rec.max));
    let i = 0;
    for (const chunk of rec.chunks) {
      for (const sample of chunk) {
        if (i === pcm.length) break;
        pcm[i++] = Math.round(Math.max(-1, Math.min(1, sample)) * 32767);
      }
    }
    return pcm.buffer;
  },

  abort() {
    this.attempt++;
    if (this.current) this.close(this.current);
    this.current = null;
  },

  close(rec) {
    if (rec.stream) rec.stream.getTracks().forEach((t) => t.stop());
    if (rec.context && rec.context.state !== "closed") rec.context.close();
    return false;
  },
};

const Speaker = {
  attempt: 0,
  finishCurrent: null,

  // Only voices that run on this computer. Edge's "Online (Natural)" voices send text to the cloud.
  localVoice() {
    const voices = speechSynthesis
      .getVoices()
      .filter((v) => v.localService === true && !/online/i.test(v.name) && /^en\b/i.test(v.lang));
    return voices.find((v) => /microsoft/i.test(v.name) && /^en.US/i.test(v.lang)) || voices[0] || null;
  },

  async waitForVoice() {
    if (!("speechSynthesis" in window)) return null;
    // Edge can list its cloud voices first and the Windows ones a moment later.
    for (let i = 0; i < 20 && !this.localVoice(); i++) {
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
    return this.localVoice();
  },

  sentences(text) {
    return text
      .replace(/```[\s\S]*?```/g, " (code shown on screen) ")
      .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
      .replace(/^\s*(#+|[-*])\s+/gm, "")
      .replace(/[*_`|]+/g, " ")
      .split(/(?<=[.!?])\s+|\n+/)
      .map((s) => s.trim())
      .filter(Boolean);
  },

  // Resolves to "done", "cancelled" or "no_voice".
  async speak(text) {
    const mine = ++this.attempt;
    const voice = await this.waitForVoice();
    if (mine !== this.attempt) return "cancelled";
    if (!voice) return "no_voice";
    for (const sentence of this.sentences(text)) {
      await new Promise((resolve) => {
        const u = new SpeechSynthesisUtterance(sentence);
        u.voice = voice;
        u.lang = voice.lang;
        u.onend = u.onerror = resolve;
        this.utterance = u; // keep a reference, or the browser may drop its events
        this.finishCurrent = resolve;
        speechSynthesis.speak(u);
      });
      if (mine !== this.attempt) return "cancelled";
    }
    return "done";
  },

  cancel() {
    this.attempt++;
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    if (this.finishCurrent) this.finishCurrent();
    this.finishCurrent = null;
  },
};
