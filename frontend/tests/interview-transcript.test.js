import assert from 'node:assert/strict'
import test from 'node:test'
import vm from 'node:vm'
import { readFile } from 'node:fs/promises'
import { pcmWav } from '../src/features/interviews/audio.js'
import { useInterviewTranscript } from '../src/composables/useInterviewTranscript.js'
const flush = async () => { for (let index = 0; index < 6; index++) await new Promise((resolve) => setImmediate(resolve)) }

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
  assert.equal(chunks[0].samples.length, 48000)
  assert.equal(chunks[1].startFrame, 48000)
  assert.equal(chunks[1].samples.length, 16128)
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
  await flush()
  assert.equal(rows.length, 1)
  assert.equal(transcript.error.value, 'offline')
  assert.equal(transcript.turns.value.length, 1)
  fail = false
  await transcript.refresh()
  await flush()
  assert.equal(rows.length, 0)
  assert.equal(calls[0].body.get('client_id'), calls[1].body.get('client_id'))
  assert.equal(calls[1].body.get('offset_ms'), '4000')
  assert.equal(calls[1].body.has('speaker'), false)
  await transcript.stop()
})

test('new microphone chunks reach durable storage while an upload is still waiting', async () => {
  const rows = []
  let processor, resolveUpload, connectedSources = 0
  let number = 0
  class Context {
    constructor() { this.audioWorklet = { addModule: async () => {} }; this.destination = {} }
    createMediaStreamSource() { return { connect() { connectedSources++ }, disconnect() {} } }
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
  const session = { id: 'room', role: 'interviewer', started_at: '2026-10-10T00:00:00Z', server_now: '2026-10-10T00:00:00Z' }
  await flow.load(session)
  await flow.startCapture({}, { getAudioTracks: () => [{}] }, session)
  assert.equal(connectedSources, 2)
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

test('slow uploads do not block caption polling and completed rooms stop polling after draining', async () => {
  const rows = [{ client_id: 'key', session_id: 'room', role: 'candidate', offset_ms: 0, blob: pcmWav(new Float32Array(16000)) }]
  let release, polls = 0, scheduled = 0
  const flow = useInterviewTranscript({ queue: { list: async () => [...rows], remove: async () => rows.pop(), close() {} },
    schedule: () => ++scheduled, cancel() {}, api: async (path, options) => {
      if (options?.method) return new Promise((resolve) => { release = resolve })
      polls++
      return { turns: [{ id: 'caption', text: 'Live caption', end_ms: 1000 }], total: 1, pending: 0, errors: [] }
    } })
  await flow.load({ id: 'room', role: 'candidate', status: 'in_progress' })
  await flush()
  await flow.refresh()
  assert.equal(polls, 2)
  assert.equal(flow.turns.value[0].text, 'Live caption')
  assert.equal(rows.length, 1)
  release({ status: 'queued' })
  await flush()
  flow.updateSession({ id: 'room', status: 'completed' })
  const before = scheduled
  await flow.refresh()
  assert.equal(scheduled, before)
  await flow.stop()
})

test('worklet flushes a phrase on a pause and suppresses silence without losing time offsets', async () => {
  let Processor
  const chunks = []
  class Base { constructor() { this.port = { postMessage: (value) => chunks.push(value) } } }
  vm.runInNewContext(await readFile(new URL('../public/audio/interview-processor.js', import.meta.url), 'utf8'), {
    AudioWorkletProcessor: Base, sampleRate: 16000, registerProcessor: (name, Class) => { Processor = Class }, Float32Array
  })
  const recorder = new Processor()
  for (let i = 0; i < 500; i++) recorder.process([[new Float32Array(128)]])
  assert.equal(chunks.length, 0)
  for (let i = 0; i < 125; i++) recorder.process([[new Float32Array(128).fill(.1)]])
  for (let i = 0; i < 60; i++) recorder.process([[new Float32Array(128)]])
  assert.equal(chunks.length, 1)
  assert.equal(chunks[0].startFrame, 60800)
  assert(chunks[0].samples.length < 64000)
})
