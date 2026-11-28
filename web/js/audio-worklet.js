// AudioWorklet: mono mixdown + resampling to 16 kHz + 100 ms Int16 frames.
// Runs on the audio thread, so capture never stalls on UI work.
class Capture16k extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.pos = 0;          // fractional read position into the pending input
    this.pending = [];     // input samples not yet consumed
    this.out = new Int16Array(1600);
    this.n = 0;
    this.sumSq = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input.length) return true;
    const ch0 = input[0], ch1 = input[1];
    for (let i = 0; i < ch0.length; i++) {
      this.pending.push(ch1 ? 0.5 * (ch0[i] + ch1[i]) : ch0[i]);
    }
    // box-filter decimation: average the input samples that fall into each output sample
    while (this.pos + this.ratio <= this.pending.length) {
      const a = Math.floor(this.pos), b = Math.floor(this.pos + this.ratio);
      let s = 0;
      for (let k = a; k < b; k++) s += this.pending[k];
      const v = s / Math.max(1, b - a);
      this.sumSq += v * v;
      const c = Math.max(-1, Math.min(1, v));
      this.out[this.n++] = c < 0 ? c * 0x8000 : c * 0x7fff;
      this.pos += this.ratio;
      if (this.n === this.out.length) {
        const rms = Math.sqrt(this.sumSq / this.n);
        this.port.postMessage({ pcm: this.out.buffer, rms }, [this.out.buffer]);
        this.out = new Int16Array(1600);
        this.n = 0;
        this.sumSq = 0;
      }
    }
    const drop = Math.floor(this.pos);
    if (drop > 0) { this.pending.splice(0, drop); this.pos -= drop; }
    return true;
  }
}
registerProcessor("capture-16k", Capture16k);
