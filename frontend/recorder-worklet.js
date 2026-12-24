"use strict";

// Passes microphone samples to the page. Runs on the audio thread.
class RecorderProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.done = false;
    this.port.onmessage = () => {
      this.done = true;
      this.port.postMessage("end"); // arrives after every block already sent
    };
  }

  process(inputs) {
    const channel = inputs[0][0];
    if (channel && !this.done) this.port.postMessage(channel.slice());
    return !this.done;
  }
}

registerProcessor("recorder", RecorderProcessor);
