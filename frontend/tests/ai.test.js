import assert from 'node:assert/strict'
import { test } from 'node:test'
import { useAIWorkflow } from '../src/composables/useAIWorkflow.js'
import { activeStatuses, canRetry, statusLabel } from '../src/features/ai/status.js'

const job = { id: 'job-1', status: 'queued', provider: 'ollama', model: 'sample', progress: 0, attempts: 0, max_attempts: 3 }
function clock() {
  const pending = new Map()
  let id = 0
  return { pending, schedule: (callback, delay) => { pending.set(++id, { callback, delay }); return id }, clear: (key) => pending.delete(key),
    tick: async () => { const [key, task] = pending.entries().next().value; pending.delete(key); await task.callback() } }
}

test('AI status policy distinguishes active work and manual retry', () => {
  for (const status of ['queued', 'running', 'retry_wait']) assert.ok(activeStatuses.has(status))
  for (const status of ['succeeded', 'failed']) assert.ok(!activeStatuses.has(status))
  assert.equal(statusLabel('retry_wait'), 'Retry scheduled')
  assert.ok(canRetry({ status: 'failed' }))
  assert.ok(!canRetry(job))
})

test('queued request polls progress until completion and stops when unmounted', async () => {
  const timer = clock()
  let jobs = []
  const calls = []
  const api = async (path, options) => {
    calls.push(path)
    if (path === '/ai/providers') return [{ id: 'ollama', configured: true }]
    if (path === '/ai/worker-status') return { online: true }
    if (path === '/ai/jobs?limit=20') return jobs
    if (path.endsWith('/events')) return [{ id: 'event', message: 'Progress updated' }]
    if (path === '/ai/jobs' && options?.method === 'POST') { jobs = [job]; return job }
    throw new Error(path)
  }
  const state = useAIWorkflow(api, timer.schedule, timer.clear)
  await state.load()
  assert.equal(state.jobs.value.length, 0)
  assert.ok(await state.submit({ provider: 'ollama', model: 'sample', prompt: 'sample prompt' }))
  assert.equal(state.selected.value.status, 'queued')
  assert.equal(timer.pending.size, 1)
  jobs = [{ ...job, status: 'retry_wait', attempts: 1, error_message: 'Rate limited' }]
  await timer.tick()
  assert.equal(state.selected.value.status, 'retry_wait')
  assert.equal(timer.pending.size, 1)
  jobs = [{ ...job, status: 'succeeded', progress: 100, result: 'Answer' }]
  await timer.tick()
  assert.equal(state.selected.value.result, 'Answer')
  assert.equal(timer.pending.size, 0)
  await state.submit({ provider: 'ollama', model: 'sample', prompt: 'another prompt' })
  state.stop()
  assert.equal(timer.pending.size, 0)
  assert.ok(calls.includes('/ai/jobs/job-1/events'))
})

test('temporary polling failures reconnect automatically without resubmitting AI work', async () => {
  const timer = clock()
  let fail = false
  let writes = 0
  const api = async (path, options) => {
    if (options?.method === 'POST') writes++
    if (path === '/ai/providers') return []
    if (path === '/ai/worker-status') return { online: true }
    if (path === '/ai/jobs?limit=20') { if (fail) throw new Error('Offline'); return [job] }
    if (path.endsWith('/events')) return []
    throw new Error(path)
  }
  const state = useAIWorkflow(api, timer.schedule, timer.clear)
  await state.load()
  fail = true
  await timer.tick()
  assert.equal(state.connectionError.value, 'Offline')
  assert.equal([...timer.pending.values()][0].delay, 4000)
  fail = false
  await timer.tick()
  assert.equal(state.connectionError.value, '')
  assert.equal(writes, 0)
  state.stop()
})

test('model selection ignores older responses after the provider changes', async () => {
  let finish
  const api = (path) => path.includes('provider=ollama') ? new Promise((resolve) => { finish = resolve }) : Promise.resolve([{ id: 'new-model' }])
  const state = useAIWorkflow(api)
  const first = state.chooseProvider('ollama')
  await state.chooseProvider('groq')
  finish([{ id: 'old-model' }])
  await first
  assert.equal(state.models.value[0].id, 'new-model')
  assert.equal(state.modelsLoading.value, false)
  state.stop()
})

test('failed AI job can be requeued while server rejection is shown as an error', async () => {
  const timer = clock()
  let reject = false
  const api = async (path, options) => {
    if (path.endsWith('/retry')) { assert.equal(options.method, 'POST'); if (reject) throw new Error('Already retrying'); return job }
    if (path.endsWith('/events')) return []
    throw new Error(path)
  }
  const state = useAIWorkflow(api, timer.schedule, timer.clear)
  await state.retryJob({ ...job, status: 'failed' })
  assert.equal(state.selected.value.status, 'queued')
  assert.equal(timer.pending.size, 1)
  reject = true
  await state.retryJob(job)
  assert.equal(state.error.value, 'Already retrying')
  state.stop()
})

test('offline worker status is visible and automatically reconnects without faking progress', async () => {
  const timer = clock()
  let online = false
  const api = async (path) => {
    if (path === '/ai/providers') return []
    if (path === '/ai/worker-status') return { online }
    if (path === '/ai/jobs?limit=20') return []
    throw new Error(path)
  }
  const state = useAIWorkflow(api, timer.schedule, timer.clear)
  await state.load()
  assert.equal(state.workerStatus.value.online, false)
  assert.equal(timer.pending.size, 1)
  online = true
  await timer.tick()
  assert.equal(state.workerStatus.value.online, true)
  assert.equal(timer.pending.size, 0)
  state.stop()
})
