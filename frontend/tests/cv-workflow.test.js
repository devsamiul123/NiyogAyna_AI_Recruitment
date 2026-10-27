import assert from 'node:assert/strict'
import test from 'node:test'
import { useCVWorkflow } from '../src/features/cv_workspace/useCVWorkflow.js'

function clock() {
  const calls = new Map()
  let id = 0
  return { calls, schedule(fn) { calls.set(++id, fn); return id }, cancel(key) { calls.delete(key) },
    async tick() { const entry = calls.entries().next().value; if (entry) { calls.delete(entry[0]); await entry[1]() } } }
}

test('one CV workflow request persists all stage progress without polling resubmitting work', async () => {
  const timer = clock(), writes = []
  let active = false
  const api = async (path, options = {}) => {
    if (options.method) { writes.push({ path, body: JSON.parse(options.body) }); active = true; return {} }
    return active ? [{ id: 'run', stage: 'analysis', status: 'running', steps: { text: { passed: 8 } } }] : []
  }
  const flow = useCVWorkflow(api, timer.schedule, timer.cancel)
  await flow.load('job')
  assert.equal(writes.length, 0)
  assert.equal(await flow.start({ provider: 'gemini', model: 'text-model' }), true)
  await timer.tick(); await timer.tick()
  assert.deepEqual(writes, [{ path: '/cv-workspace/workflows/jobs/job', body: { provider: 'gemini', model: 'text-model' } }])
  assert.equal(flow.active.value.steps.text.passed, 8)
  flow.stop()
  assert.equal(timer.calls.size, 0)
})

test('late workflow reads and start responses cannot replace another job', async () => {
  const timer = clock()
  let release
  const flow = useCVWorkflow(async (path, options = {}) => {
    if (options.method) return new Promise(resolve => { release = resolve })
    return [{ id: path.split('/').at(-1), status: 'completed', steps: {} }]
  }, timer.schedule, timer.cancel)
  await flow.load('first')
  const pending = flow.start({ provider: 'gemini', model: 'text' })
  await flow.load('second')
  release({ id: 'old' })
  assert.equal(await pending, false)
  assert.equal(flow.latest.value.id, 'second')
  flow.stop()
})

test('cancel targets only the active durable workflow and failures stay visible', async () => {
  const timer = clock(), writes = []
  let cancelled = false
  const flow = useCVWorkflow(async (path, options = {}) => {
    if (options.method) { writes.push(path); cancelled = true; return {} }
    return [{ id: 'run', status: cancelled ? 'cancelled' : 'running', stage: 'semantic', steps: {} }]
  }, timer.schedule, timer.cancel)
  await flow.load('job')
  assert.equal(await flow.cancel(), true)
  assert.deepEqual(writes, ['/cv-workspace/workflows/jobs/job/run/cancel'])
  assert.equal(flow.active.value, undefined)
  flow.stop()
})
