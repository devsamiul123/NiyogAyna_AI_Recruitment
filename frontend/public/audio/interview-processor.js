class InterviewProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.samples = new Float32Array(sampleRate * 4)
    this.used = 0
    this.total = 0
    this.port.onmessage = ({ data }) => { if (data === 'flush') this.flush() }
  }
  flush() {
    if (!this.used) return
    const samples = this.samples.slice(0, this.used)
    this.port.postMessage({ samples, startFrame: this.total - this.used, sampleRate }, [samples.buffer])
    this.used = 0
  }
  process(inputs) {
    const source = inputs[0]?.[0]
    if (source) {
      for (const value of source) {
        this.samples[this.used++] = value
        this.total++
        if (this.used === this.samples.length) this.flush()
      }
    }
    return true
  }
}
registerProcessor('interview-capture', InterviewProcessor)
