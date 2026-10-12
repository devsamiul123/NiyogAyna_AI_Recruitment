class InterviewProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.samples = new Float32Array(sampleRate * 3)
    this.used = 0
    this.total = 0
    this.silence = 0
    this.speaking = false
    this.port.onmessage = ({ data }) => { if (data === 'flush') this.flush() }
  }
  flush() {
    if (!this.used) return
    const samples = this.samples.slice(0, this.used)
    if (this.speaking) this.port.postMessage({ samples, startFrame: this.total - this.used, sampleRate }, [samples.buffer])
    this.used = 0
    this.silence = 0
    this.speaking = false
  }
  process(inputs) {
    const source = inputs[0]?.[0]
    if (source) {
      let energy = 0
      for (const value of source) energy += value * value
      const voiced = Math.sqrt(energy / source.length) >= 0.006
      if (voiced) {
        if (!this.speaking && this.used > sampleRate * 0.2) {
          const keep = Math.round(sampleRate * 0.2)
          this.samples.copyWithin(0, this.used - keep, this.used)
          this.used = keep
        }
        this.speaking = true
        this.silence = 0
      }
      else this.silence += source.length
      for (const value of source) {
        this.samples[this.used++] = value
        this.total++
        if (this.used === this.samples.length) this.flush()
      }
      if (this.speaking && this.used >= sampleRate * 1.2 && this.silence >= sampleRate * 0.45) this.flush()
    }
    return true
  }
}
registerProcessor('interview-capture', InterviewProcessor)
