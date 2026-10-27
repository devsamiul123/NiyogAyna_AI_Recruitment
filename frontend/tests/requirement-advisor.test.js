import assert from 'node:assert/strict'
import test from 'node:test'
import { useRequirementAdvisor } from '../src/features/jobs/feasibility/useRequirementAdvisor.js'
import { storeRequirementReview, takeRequirementReview } from '../src/features/jobs/feasibility/reviewDrafts.js'
import { appendScenarioChange } from '../src/features/jobs/feasibility/scenarioChanges.js'

const snapshot = (job = 'job', active = 0) => ({ job: { id: job, current_version: 2 }, configuration: { revision: 3, criteria: [] }, snapshot_hash: 'a'.repeat(64), readiness: { active }, history: [] })

test('opening and polling the advisor only reads data and stops on leaving', async () => {
  const calls = [], timers = new Map()
  const advisor = useRequirementAdvisor(async (...args) => { calls.push(args); return snapshot('job', 1) }, fn => { timers.set(1, fn); return 1 }, id => timers.delete(id))
  await advisor.load('job')
  assert.equal(calls[0][0], '/jobs/job/feasibility')
  await timers.get(1)()
  assert.equal(calls.length, 2)
  assert(calls.every(([, options]) => !options))
  advisor.stop()
  assert.equal(timers.size, 0)
  await advisor.refresh()
  assert.equal(calls.length, 2)
})

test('advisor submits version, model and snapshot for all job applicants to the dedicated workflow', async () => {
  const calls = [], advisor = useRequirementAdvisor(async (url, options) => { calls.push({ url, ...options }); return snapshot() })
  try {
    await advisor.load('job')
    await advisor.save([{ id: 'r1' }])
    await advisor.build({ provider: 'ollama', model: 'chosen' }, true)
    await advisor.analyze([{ criterion_id: 'r1', action: 'make_desirable' }])
    await advisor.inspect('r1', 10)
    const writes = calls.filter(row => row.method)
    assert.deepEqual(JSON.parse(writes[0].body), { criteria: [{ id: 'r1' }], base_version: 2, revision: 3 })
    assert.deepEqual(JSON.parse(writes[1].body), { provider: 'ollama', model: 'chosen', retry_failed: true })
    assert.equal(writes[2].url, '/jobs/job/feasibility/analyze')
    assert.equal(JSON.parse(writes[2].body).snapshot_hash, 'a'.repeat(64))
    assert.equal(writes[2].timeoutMs, 100000)
    assert.equal(writes[3].url, '/jobs/job/feasibility/inspect')
    assert.deepEqual(JSON.parse(writes[3].body), { criterion_id: 'r1', snapshot_hash: 'a'.repeat(64), offset: 10, limit: 10 })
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
    assert.deepEqual(calls, ['/jobs/job/feasibility', '/jobs/job/feasibility/analyze'])
    assert.equal(advisor.busy.value, '')
  } finally { advisor.stop() }
})

test('AI requirement drafts use the selected model and saved revision without saving the result', async () => {
  const calls = [], draft = { criteria: [{ id: 'r1', label: 'Python' }], warnings: [] }
  const advisor = useRequirementAdvisor(async (url, options) => {
    calls.push({ url, ...options })
    return options ? draft : snapshot()
  })
  try {
    await advisor.load('job')
    assert.deepEqual(await advisor.draftRequirements({ provider: 'ollama', model: 'chosen' }), draft)
    assert.deepEqual(JSON.parse(calls[1].body), { provider: 'ollama', model: 'chosen', base_version: 2, revision: 3 })
    assert.equal(calls[1].url, '/jobs/job/feasibility/requirements/draft')
    assert.equal(calls.length, 2)
    assert.deepEqual(advisor.workspace.value.configuration.criteria, [])
    assert.equal(advisor.busy.value, '')
  } finally { advisor.stop() }
})

test('late AI drafts are discarded on navigation and duplicate drafting is blocked', async () => {
  let finish
  const advisor = useRequirementAdvisor((url, options) => options ? new Promise(resolve => { finish = resolve }) : Promise.resolve(snapshot(url)))
  await advisor.load('old')
  const draft = advisor.draftRequirements({ provider: 'ollama', model: 'chosen' })
  assert.equal(advisor.busy.value, 'draft')
  assert.equal(await advisor.draftRequirements({}), null)
  await advisor.load('new')
  finish({ criteria: [{ id: 'old' }] })
  assert.equal(await draft, null)
  assert.equal(advisor.busy.value, '')
  advisor.stop()
})

test('failed AI drafts show an error without replacing saved requirements', async () => {
  const advisor = useRequirementAdvisor(async (url, options) => {
    if (options) throw new Error('Requirement drafting timed out')
    return snapshot()
  })
  try {
    await advisor.load('job')
    assert.equal(await advisor.draftRequirements({}), null)
    assert.match(advisor.error.value, /timed out/)
    assert.deepEqual(advisor.workspace.value.configuration.criteria, [])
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

const scenarioCriteria = () => Array.from({ length: 10 }, (_, index) => ({ id: 'r' + index, label: 'Skill ' + index, kind: 'skill', required: true, locked: index === 0 }))

test('custom selections default to desirable and allow nine unlocked requirements', () => {
  const criteria = scenarioCriteria()
  let changes = []
  for (const criterion of criteria.slice(1)) changes = appendScenarioChange(criteria, changes, criterion.id)
  assert.equal(changes.length, 9)
  assert(changes.every(row => row.action === 'make_desirable' && row.minimum_years === null))
  assert(criteria.every(row => row.required))
})

test('scenario selection rejects duplicates, locked criteria and removing the final mandatory criterion', () => {
  const criteria = scenarioCriteria()
  const changes = appendScenarioChange(criteria, [], 'r1')
  assert.throws(() => appendScenarioChange(criteria, changes, 'r1'), /already/)
  assert.throws(() => appendScenarioChange(criteria, changes, 'r0'), /unlocked/)
  criteria[0].locked = false
  let all = []
  for (const row of criteria.slice(1)) all = appendScenarioChange(criteria, all, row.id)
  assert.throws(() => appendScenarioChange(criteria, all, 'r0'), /at least one mandatory/)
  assert.equal(all.length, 9)
})

test('experience can default to desirable or explicitly use a lower numeric threshold', () => {
  const criteria = [...scenarioCriteria(), { id: 'years', required: true, locked: false, kind: 'experience', minimum_years: 5 }]
  assert.equal(appendScenarioChange(criteria, [], 'years')[0].action, 'make_desirable')
  assert.deepEqual(appendScenarioChange(criteria, [], 'years', 'lower_experience', 3)[0], { criterion_id: 'years', action: 'lower_experience', minimum_years: 3 })
  assert.throws(() => appendScenarioChange(criteria, [], 'years', 'lower_experience', 5), /lower/)
  assert.throws(() => appendScenarioChange(criteria, [], 'years', 'lower_experience', ''), /lower/)
})

test('the advisor sends every selected change to the simulation endpoint', async () => {
  let body
  const advisor = useRequirementAdvisor(async (url, options) => {
    if (options) body = JSON.parse(options.body)
    return snapshot()
  })
  try {
    await advisor.load('job')
    const changes = scenarioCriteria().slice(1).map(row => ({ criterion_id: row.id, action: 'make_desirable', minimum_years: null }))
    assert.equal(await advisor.analyze(changes), true)
    assert.deepEqual(body.changes, changes)
  } finally { advisor.stop() }
})
