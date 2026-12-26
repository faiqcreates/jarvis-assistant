"use strict";

// The orb beside the status words. It is only given the name of the current state and one
// loudness number, never chat or file text. Its looks and movement are in styles.css.

const Orb = {
  level: 0,

  setPhase(phase) {
    document.getElementById("orb").dataset.phase = phase;
    if (phase !== "listening") this.draw(0);
  },

  // rms: how loud the last bit of sound was, from 0 to 1. Ignored unless listening.
  setLevel(rms) {
    if (document.getElementById("orb").dataset.phase !== "listening") return;
    const loudness = Math.min(1, Math.sqrt(rms) * 2); // speech is quiet: about 0.02 to 0.2
    this.draw(Math.max(loudness, this.level * 0.85)); // grows at once, shrinks gently
  },

  draw(level) {
    this.level = level;
    document.getElementById("orb").style.setProperty("--level", level.toFixed(3));
  },
};
