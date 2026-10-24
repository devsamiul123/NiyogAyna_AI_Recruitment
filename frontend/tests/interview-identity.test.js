import assert from 'node:assert/strict'
import test from 'node:test'
import { faceConfig, faceObservation, createFaceDetector } from '../src/features/interviews/room/face.js'
import { useInterviewIdentity } from '../src/features/interviews/room/useInterviewIdentity.js'
const flush = async () => { for (let index = 0; index < 4; index++) await new Promise((resolve) => setImmediate(resolve)) }
const vector = Array.from({ length: 256 }, (_, index) => index === 0 ? 1 : 0)

test('face observation rejects absent, multiple and malformed faces without exposing attributes', () => {
  assert.deepEqual(faceObservation({ face: [] }), { reason: 'no_face' })
  assert.deepEqual(faceObservation({ face: [{}, {}] }), { reason: 'multiple_faces' })
  assert.deepEqual(faceObservation({ face: [{ boxScore: .9, embedding: [1] }] }), { reason: 'model_unavailable' })
  assert.deepEqual(faceObservation({ face: [{ boxScore: .9, embedding: vector, age: 32, gender: 'male' }] }), { descriptor: vector, model: 'mobileface-256-v1' })
  assert.equal(faceConfig.face.mobilefacenet.modelPath, 'mobileface.json')
  assert.equal(faceConfig.face.description.enabled, false)
  assert.equal(faceConfig.face.emotion.enabled, false)
  assert.equal(faceConfig.face.gear.enabled, false)
})

test('face capture uses only an enabled local camera and cleans model results', async () => {
  let loads = 0, detects = 0, disposed = 0, model
  class Human {
    constructor(config) { assert.equal(config.modelBasePath, '/models/identity/'); model = this }
    async load() { loads++ }
    async detect() { detects++; return { face: [{ boxScore: .9, embedding: vector }] } }
    reset() { disposed++ }
  }
  const detector = createFaceDetector(async () => ({ Human }))
  assert.deepEqual(await detector.detect(null), { reason: 'camera_off' })
  const video = { videoWidth: 100, srcObject: { getVideoTracks: () => [{ enabled: true, readyState: 'live' }] } }
  assert.equal((await detector.detect(video)).descriptor.length, 256)
  await detector.detect(video)
  assert.equal(loads, 1); assert.equal(detects, 2)
  assert.deepEqual(model.result.face, [])
  detector.dispose()
  assert.equal(disposed, 1)
})

test('identity enrollment, unknown observation and withdrawal use scoped APIs', async () => {
  const calls = []
  const api = async (path, options = {}) => {
    calls.push({ path, ...options })
    return { state: 'unknown', enrolled: path.endsWith('/reference'), profile: null }
  }
  let observation = { descriptor: vector, model: 'mobileface-256-v1' }
  const flow = useInterviewIdentity({ api, detector: { detect: async () => observation, dispose() {} }, schedule: () => 1, cancel() {} })
  flow.load({ id: 'one', role: 'candidate' })
  await flush()
  await flow.observe({}, true)
  const enrollment = calls.find((call) => call.path.endsWith('/reference'))
  assert.equal(JSON.parse(enrollment.body).consent, true)
  observation = { reason: 'multiple_faces' }
  await flow.observe({})
  assert.deepEqual(JSON.parse(calls.at(-1).body), observation)
  await flow.withdraw()
  assert(calls.some((call) => call.method === 'DELETE' && call.path.includes('/one/identity/reference')))
  flow.stop()
})

test('a late face detection after changing sessions cannot enroll or reveal an old profile', async () => {
  let resolveFace
  const calls = []
  const flow = useInterviewIdentity({ api: async (path, options = {}) => { calls.push({ path, ...options }); return { profile: null } },
    detector: { detect: () => new Promise((resolve) => { resolveFace = resolve }), dispose() {} }, schedule: () => 1, cancel() {} })
  flow.load({ id: 'old', role: 'candidate' }); await flush()
  const checking = flow.observe({}, true)
  flow.load({ id: 'new', role: 'candidate' })
  resolveFace({ descriptor: vector, model: 'mobileface-256-v1' })
  await checking
  assert(!calls.some((call) => call.method === 'POST'))
  assert.equal(flow.identity.value.profile, null)
  flow.stop()
})

test('failed WebGL loading falls back to CPU and enrollment immediately checks the face', async () => {
  const backends = []
  let resets = 0
  class Human {
    constructor(config) { this.backend = config.backend; backends.push(config.backend) }
    async load() { if (this.backend === 'webgl') throw Error('GPU unavailable') }
    async detect() { return { face: [{ boxScore: .9, embedding: vector }] } }
    reset() { resets++ }
  }
  const detector = createFaceDetector(async () => ({ Human }))
  const calls = []
  const flow = useInterviewIdentity({ detector, schedule: () => 1, cancel() {}, api: async (path, options) => {
    calls.push({ path, options })
    return { state: path.endsWith('/check') ? 'matched' : 'unknown', enrolled: true }
  } })
  flow.load({ id: 'room', role: 'candidate' })
  await flush()
  await flow.observe({ videoWidth: 100, srcObject: { getVideoTracks: () => [{ enabled: true, readyState: 'live' }] } }, true)
  assert.deepEqual(backends, ['webgl', 'cpu'])
  assert.equal(flow.identity.value.state, 'matched')
  assert(calls.some((call) => call.path.endsWith('/reference')))
  assert(calls.some((call) => call.path.endsWith('/check')))
  flow.stop()
  assert.equal(resets, 2)
})
