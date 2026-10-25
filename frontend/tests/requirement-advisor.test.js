import assert from 'node:assert/strict'
import test from 'node:test'
import { useRequirementAdvisor } from '../src/features/jobs/feasibility/useRequirementAdvisor.js'
import { storeRequirementReview, takeRequirementReview } from '../src/features/jobs/feasibility/reviewDrafts.js'

const snapshot = (job = 'job', active = 0) => ({ job: { id: job, current_version: 2 }, configuration: { revision: 3, criteria: [] }, snapshot_hash: 'a'.repeat(64), readiness: { active }, history: [] })

test('opening and polling the advisor only reads data and stops on leaving', async () => {
  const calls = [], timers = new Map()
  const advisor = useRequirementAdvisor(async (...args) => { calls.push(args); return snapshot('job', 1) }, fn => { timers.set(1, fn); return 1 }, id => timers.delete(id))
  await advisor.load('job')
  assert.equal(calls[0][0], '/jobs/job/feasibility?pool=live')
  await timers.get(1)()
  assert.equal(calls.length, 2)
  assert(calls.every(([, options]) => !options))
  advisor.stop()
  assert.equal(timers.size, 0)
  await advisor.refresh()
  assert.equal(calls.length, 2)
})

test('advisor submits selected pool, version, model and snapshot to the dedicated workflow', async () => {
  const calls = [], advisor = useRequirementAdvisor(async (url, options) => { calls.push({ url, ...options }); return snapshot() })
  try {
    await advisor.load('job', 'synthetic')
    await advisor.save([{ id: 'r1' }])
    await advisor.build({ provider: 'ollama', model: 'chosen' }, true)
    await advisor.analyze([{ criterion_id: 'r1', action: 'make_desirable' }])
    await advisor.inspect('r1', 10)
    const writes = calls.filter(row => row.method)
    assert.deepEqual(JSON.parse(writes[0].body), { criteria: [{ id: 'r1' }], base_version: 2, revision: 3 })
    assert.deepEqual(JSON.parse(writes[1].body), { provider: 'ollama', model: 'chosen', pool: 'synthetic', retry_failed: true })
    assert.equal(writes[2].url, '/jobs/job/feasibility/analyze')
    assert.equal(JSON.parse(writes[2].body).snapshot_hash, 'a'.repeat(64))
    assert.equal(writes[2].timeoutMs, 100000)
    assert.equal(writes[3].url, '/jobs/job/feasibility/inspect')
    assert.deepEqual(JSON.parse(writes[3].body), { pool: 'synthetic', criterion_id: 'r1', snapshot_hash: 'a'.repeat(64), offset: 10, limit: 10 })
  } finally { advisor.stop() }
})

test('changing jobs discards late read and mutation responses', async () => {
  let finishRead, finishWrite
  const advisor = useRequirementAdvisor((url, options) => {
    if (url.includes('/old/')) return new Promise(resolve => { finishRead = resolve })
    if (options) return new Promise(resolve => { finishWrite = resolve })
    return Promise.resolve(snapshot(url.includes('/new/') ? 'new' : 'third'))
  })
  const old = advisor.load('old')
  await advisor.load('new')
  finishRead(snapshot('old')); await old
  assert.equal(advisor.workspace.value.job.id, 'new')
  const write = advisor.analyze()
  await advisor.load('third')
  finishWrite(snapshot('new')); await write
  assert.equal(advisor.workspace.value.job.id, 'third')
  assert.equal(advisor.busy.value, '')
  advisor.stop()
})

test('MCP failure remains an actionable error without retrying via another endpoint', async () => {
  const calls = [], advisor = useRequirementAdvisor(async (url, options) => {
    calls.push(url)
    if (options) throw new Error('Advisor tool service unavailable')
    return snapshot()
  })
  try {
    await advisor.load('job')
    assert.equal(await advisor.analyze(), false)
    assert.match(advisor.error.value, /tool service unavailable/)
    assert.deepEqual(calls, ['/jobs/job/feasibility?pool=live', '/jobs/job/feasibility/analyze'])
    assert.equal(advisor.busy.value, '')
  } finally { advisor.stop() }
})

test('JD review notes are single-use, owner/version scoped and never edit the job', () => {
  const job = { id: 'job', owner_id: 'owner', current_version: 2, description: 'Original JD' }
  const scenario = { description: 'Make AWS desirable', baseline: { evidence_supported: 1 }, counts: { evidence_supported: 4 } }
  storeRequirementReview(job, scenario)
  assert.match(takeRequirementReview(job), /Make AWS desirable/)
  assert.equal(job.description, 'Original JD')
  assert.equal(takeRequirementReview(job), '')
  storeRequirementReview(job, scenario)
  assert.equal(takeRequirementReview({ ...job, owner_id: 'other' }), '')
  storeRequirementReview(job, scenario)
  assert.equal(takeRequirementReview({ ...job, current_version: 3 }), '')
})
