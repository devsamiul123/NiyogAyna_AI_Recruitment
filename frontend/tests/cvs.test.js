import assert from 'node:assert/strict'
import test from 'node:test'
import { useCVWorkspace } from '../src/composables/useCVWorkspace.js'

const jobId = '11111111-1111-4111-8111-111111111111'
const jobs = [{ id: jobId, title: 'Developer', stats: { total: 1, stored: 1 } }]
const value = (id = jobId) => ({ job: { id, title: 'Developer' }, stats: { total: 1, stored: 1, ready: 0, queued: 0, running: 0, failed: 0 }, files: [], active_batches: [], file_count: 0 })
const fixture = handler => async (path, options = {}) => {
  if (options.method) return handler?.(path, options)
  if (path.startsWith('/cvs/jobs?')) return jobs
  if (path === '/ai/providers') return [{ id: 'ollama', configured: true, local: true }]
  if (path === '/ai/worker-status') return { online: true }
  if (path.includes('/batches')) return { batches: [], total: 0 }
  if (path.includes('/files/')) return { id: 'cv', status: 'stored', sections: null, profile: null }
  if (path.includes('/cvs/jobs/')) return value(path.split('/')[3].split('?')[0])
  return []
}

function timers() {
  const pending = new Map()
  let id = 0
  return { pending, schedule: callback => { pending.set(++id, callback); return id }, cancel: id => pending.delete(id),
    tick: async () => { const entry = pending.entries().next().value; if (entry) { pending.delete(entry[0]); await entry[1]() } } }
}

test('CV uploads store files explicitly without triggering extraction', async () => {
  const calls = []
  const clock = timers()
  const cv = useCVWorkspace(fixture(async (path, options) => { calls.push({ path, options }); return { results: [], stored: 2 } }), clock.schedule, clock.cancel)
  await cv.load()
  await cv.selectJob(jobId)
  assert.equal(await cv.upload([new File(['PDF'], 'cv.pdf'), new File(['DOCX'], 'cv.docx')]), true)
  assert.equal(calls.length, 1)
  assert.equal(calls[0].path, '/cvs/jobs/' + jobId + '/upload')
  assert.equal(calls[0].options.body.getAll('files').length, 2)
  assert.ok(cv.notice.value.includes('wait until you click Extract text'))
  cv.stop()
  assert.equal(clock.pending.size, 0)
})

test('extraction uses a single durable submission and polling never resubmits it', async () => {
  const calls = []
  const clock = timers()
  const cv = useCVWorkspace(fixture(async (path, options) => { calls.push({ path, options }); return { sequence: 2, total: 3 } }), clock.schedule, clock.cancel)
  await cv.selectJob(jobId)
  await cv.process('text', { timeout_seconds: 120, max_attempts: 3 })
  await clock.tick()
  await clock.tick()
  assert.equal(calls.length, 1)
  assert.deepEqual(JSON.parse(calls[0].options.body), { timeout_seconds: 120, max_attempts: 3, retry_failed: false })
  assert.ok(cv.notice.value.includes('sign out'))
  cv.stop()
})

test('retry requests only the failed CV and does not include successful files', async () => {
  let payload
  const cv = useCVWorkspace(fixture(async (path, options) => { payload = JSON.parse(options.body); return { sequence: 3, total: 1 } }), () => 1, () => {})
  await cv.selectJob(jobId)
  await cv.process('analysis', { provider: 'ollama', model: 'local-model' }, 'failed-cv', true)
  assert.deepEqual(payload.cv_ids, ['failed-cv'])
  assert.equal(payload.retry_failed, true)
  cv.stop()
})

test('switching jobs ignores a slow earlier workspace response', async () => {
  const other = '22222222-2222-4222-8222-222222222222'
  let release
  const base = fixture()
  const cv = useCVWorkspace(async path => path.startsWith('/cvs/jobs/' + jobId + '?') ? new Promise(resolve => { release = resolve }) : base(path), () => 1, () => {})
  const first = cv.selectJob(jobId)
  await cv.selectJob(other)
  release(value(jobId))
  await first
  assert.equal(cv.workspace.value.job.id, other)
  cv.stop()
})

test('model discovery ignores an older provider response', async () => {
  let release
  const cv = useCVWorkspace(async path => path.includes('provider=ollama') ? new Promise(resolve => { release = resolve }) : [{ id: 'new-model' }], () => 1, () => {})
  const old = cv.chooseProvider('ollama')
  await cv.chooseProvider('gemini')
  release([{ id: 'old-model' }])
  await old
  assert.equal(cv.models.value[0].id, 'new-model')
  cv.stop()
})

test('connection errors keep saved progress and recover without creating work', async () => {
  const clock = timers()
  let fail = false
  const base = fixture()
  const cv = useCVWorkspace(async (path, options) => { if (fail) throw Error('offline'); return base(path, options) }, clock.schedule, clock.cancel)
  await cv.selectJob(jobId)
  fail = true
  await clock.tick()
  assert.equal(cv.workspace.value.job.id, jobId)
  assert.equal(cv.connectionError.value, 'offline')
  fail = false
  await clock.tick()
  assert.equal(cv.connectionError.value, '')
  cv.stop()
})

test('a late upload result cannot show another job’s files or clear its selection', async () => {
  let release
  const cv = useCVWorkspace(fixture(() => new Promise(resolve => { release = resolve })), () => 1, () => {})
  await cv.selectJob(jobId)
  const pending = cv.upload([new File(['PDF'], 'cv.pdf')])
  await cv.selectJob('another-job')
  release({ results: [{ filename: 'old.pdf' }], stored: 1 })
  assert.equal(await pending, false)
  assert.equal(cv.uploadResults.value, null)
  assert.equal(cv.workspace.value.job.id, 'another-job')
  cv.stop()
})


test('all failed CVs queue together and cancellation uses the selected batch item', async () => {
  const calls = []
  const cv = useCVWorkspace(fixture(async (path, options) => { calls.push({path, options}); return { sequence: 4, total: 2 } }), () => 1, () => {})
  await cv.selectJob(jobId)
  await cv.process('analysis', {provider: 'gemini', model: 'fast', timeout_seconds: 60, max_attempts: 2}, ['failed-1', 'failed-2'], true)
  assert.ok(calls[0].path.endsWith('/analyze'))
  assert.deepEqual(JSON.parse(calls[0].options.body).cv_ids, ['failed-1', 'failed-2'])
  await cv.cancelBatch('batch-id', 'item-id')
  assert.ok(calls[1].path.endsWith('/batches/batch-id/items/item-id/cancel'))
  assert.ok(cv.notice.value.includes('next file'))
  await cv.cancelBatch('batch-id')
  assert.ok(calls[2].path.endsWith('/batches/batch-id/cancel'))
  cv.stop()
})
