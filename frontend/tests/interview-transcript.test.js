import assert from 'node:assert/strict'
import test from 'node:test'
import vm from 'node:vm'
import { readFile } from 'node:fs/promises'
import { pcmWav } from '../src/features/interviews/audio.js'
import { useInterviewTranscript } from '../src/composables/useInterviewTranscript.js'

test('microphone PCM is resampled to bounded mono 16 kHz WAV', async () => {
  const wav = pcmWav(new Float32Array(48000).fill(0.25), 48000)
  const buffer = await wav.arrayBuffer()
  const view = new DataView(buffer)
  assert.equal(view.getUint32(24, true), 16000)
  assert.equal(view.getUint16(22, true), 1)
  assert.equal(view.getUint16(34, true), 16)
  assert.equal(buffer.byteLength, 32044)
  assert.ok(view.getInt16(44, true) > 0)
})
test('continuous worklet sends complete chunks and flushes the final partial chunk', async () => {
  let Processor
  const chunks = []
  class Base { constructor() { this.port = { postMessage: (value) => chunks.push(value) } } }
  const scope = { AudioWorkletProcessor: Base, sampleRate: 16000, registerProcessor: (name, Class) => { Processor = Class }, Float32Array }
  vm.runInNewContext(await readFile(new URL('../public/audio/interview-processor.js', import.meta.url), 'utf8'), scope)
  const recorder = new Processor()
  for (let i = 0; i < 501; i++) recorder.process([[new Float32Array(128).fill(0.1)]])
  recorder.port.onmessage({ data: 'flush' })
  assert.equal(chunks[0].samples.length, 64000)
  assert.equal(chunks[1].startFrame, 64000)
  assert.equal(chunks[1].samples.length, 128)
})
test('stored unsent audio survives a failed upload and retries with the same id and timestamp', async () => {
  const rows = [{ client_id: 'audio-key', session_id: 'room', role: 'candidate', offset_ms: 4000, blob: pcmWav(new Float32Array(16000)) }]
  let fail = true
  const calls = []
  const queue = { list: async (id, role) => rows.filter((row) => row.session_id === id && row.role === role), remove: async (id) => rows.splice(rows.findIndex((row) => row.client_id === id), 1), close() {} }
  const transcript = useInterviewTranscript({ queue, schedule: () => 1, cancel: () => {}, api: async (path, options) => {
    if (options?.method) {
      calls.push(options)
      if (fail) throw Error('offline')
      return { status: 'queued' }
    }
    return { turns: [{ id: 'turn', text: 'Existing saved transcript' }], total: 1, pending: 0, errors: [] }
  } })
  await transcript.load({ id: 'room', role: 'candidate' })
  assert.equal(rows.length, 1)
  assert.equal(transcript.error.value, 'offline')
  assert.equal(transcript.turns.value.length, 1)
  fail = false
  await transcript.refresh()
  assert.equal(rows.length, 0)
  assert.equal(calls[0].body.get('client_id'), calls[1].body.get('client_id'))
  assert.equal(calls[1].body.get('offset_ms'), '4000')
  assert.equal(calls[1].body.has('speaker'), false)
  await transcript.stop()
})

test('new microphone chunks reach durable storage while an upload is still waiting', async () => {
  const rows = []
  let processor, resolveUpload
  let number = 0
  class Context {
    constructor() { this.audioWorklet = { addModule: async () => {} }; this.destination = {} }
    createMediaStreamSource() { return { connect() {}, disconnect() {} } }
    async resume() {}
    async close() {}
  }
  class Processor {
    constructor() { processor = this; this.port = { postMessage() {} } }
    connect() {}
    disconnect() {}
  }
  const queue = { list: async () => [...rows], put: async (row) => rows.push(row), remove: async (id) => rows.splice(rows.findIndex((row) => row.client_id === id), 1), close() {} }
  const flow = useInterviewTranscript({ queue, schedule: (fn, ms) => ms === 100 ? setTimeout(fn, 0) : 1, cancel() {},
    rtc: { AudioContext: Context, AudioWorkletNode: Processor, crypto: { randomUUID: () => String(++number) } },
    api: async (path, options) => options?.method ? new Promise((resolve) => { resolveUpload = resolve }) : { turns: [], total: 0, errors: [], pending: 0 } })
  const session = { id: 'room', role: 'candidate', started_at: '2026-10-10T00:00:00Z', server_now: '2026-10-10T00:00:00Z' }
  await flow.load(session)
  await flow.startCapture({}, session)
  const flush = async () => { for (let index = 0; index < 6; index++) await new Promise((resolve) => setImmediate(resolve)) }
  processor.port.onmessage({ data: { samples: new Float32Array(16000), sampleRate: 16000, startFrame: 0 } })
  await flush()
  processor.port.onmessage({ data: { samples: new Float32Array(16000), sampleRate: 16000, startFrame: 16000 } })
  await flush()
  assert.equal(rows.length, 2)
  assert.equal(rows[1].offset_ms, 1000)
  resolveUpload({ status: 'queued' })
  await flush()
  const retry = flow.refresh()
  await flush()
  resolveUpload({ status: 'queued' })
  await retry
  await flow.stop()
})
