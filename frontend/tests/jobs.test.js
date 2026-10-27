import assert from 'node:assert/strict'
import test from 'node:test'
import { useJobWorkspace } from '../src/features/jobs/useJobWorkspace.js'

function clock() {
  let task
  return { schedule(callback) { task = callback; return 1 }, unschedule() { task = null }, async tick() { const callback = task; task = null; if (callback) await callback() }, get pending() { return Boolean(task) } }
}
function metadata(path) {
  if (path === '/ai/providers') return [{ id: 'ollama', configured: true }]
  if (path === '/jobs/company-documents') return [{ id: 'document', filename: 'overview.docx' }]
  if (path === '/ai/worker-status') return { online: true }
  return null
}

test('job workspace loads title summaries and opens detail only after selection', async () => {
  const calls = []
  const api = async path => {
    calls.push(path)
    if (metadata(path)) return metadata(path)
    if (path === '/jobs?limit=20') return [{ id: 'job', title: 'Frontend Developer', generation_status: 'succeeded' }]
    if (path === '/jobs/job/detail') return { id: 'job', title: 'Frontend Developer', sections: { company_overview: 'Company source' }, generation: { status: 'succeeded' } }
    if (path === '/jobs/job/events') return []
    throw Error('Unexpected route ' + path)
  }
  const workspace = useJobWorkspace(api)
  await workspace.load()
  assert.equal(workspace.selected.value, null)
  assert.equal(workspace.jobs.value[0].title, 'Frontend Developer')
  assert.ok(!calls.some(path => path.endsWith('/detail') || path.startsWith('/ai/jobs')))
  await workspace.selectJob('job')
  assert.equal(workspace.selected.value.sections.company_overview, 'Company source')
  workspace.stop()
})

test('draft submission and polling preserve the title and load the full document', async () => {
  const timer = clock()
  let finished = false
  const api = async (path, options) => {
    if (metadata(path)) return metadata(path)
    if (path === '/jobs/generate') {
      assert.equal(JSON.parse(options.body).title, 'Frontend Developer')
      return { id: 'job', title: 'Frontend Developer', generation_status: 'queued' }
    }
    if (path === '/jobs?limit=20') return [{ id: 'job', title: 'Frontend Developer', generation_status: finished ? 'succeeded' : 'queued' }]
    if (path === '/jobs/job/detail') return { id: 'job', title: 'Frontend Developer', generation_status: finished ? 'succeeded' : 'queued', generation: { output_chars: finished ? 500 : 0 }, description: finished ? '## Skills\nVue application development' : '', missing_information: finished ? [{ kind: 'missing', message: 'Confirm salary.' }] : [] }
    if (path === '/jobs/job/events') return []
    throw Error('Unexpected route ' + path)
  }
  const workspace = useJobWorkspace(api, timer.schedule, timer.unschedule)
  await workspace.load()
  const job = await workspace.submit({ title: 'Frontend Developer', requirements: 'Vue', model: 'model', provider: 'ollama' })
  await workspace.selectJob(job.id)
  finished = true
  await timer.tick()
  assert.equal(workspace.selected.value.generation_status, 'succeeded')
  assert.equal(workspace.selected.value.description, '## Skills\nVue application development')
  assert.equal(workspace.selected.value.missing_information[0].message, 'Confirm salary.')
  assert.equal(workspace.jobs.value[0].title, 'Frontend Developer')
  assert.equal(timer.pending, false)
  workspace.stop()
})

test('switching jobs ignores a slower older detail response and unmount stops polling', async () => {
  const timer = clock()
  let release
  const api = async path => {
    if (metadata(path)) return metadata(path)
    if (path === '/jobs?limit=20') return []
    if (path === '/jobs/old/detail') return new Promise(resolve => { release = () => resolve({ id: 'old', generation_status: 'queued' }) })
    if (path === '/jobs/new/detail') return { id: 'new', title: 'New job', generation_status: 'queued' }
    throw Error('Unexpected route ' + path)
  }
  const workspace = useJobWorkspace(api, timer.schedule, timer.unschedule)
  await workspace.load()
  const previous = workspace.selectJob('old')
  await workspace.selectJob('new')
  release()
  await previous
  assert.equal(workspace.selected.value.id, 'new')
  assert.equal(timer.pending, true)
  workspace.stop()
  assert.equal(timer.pending, false)
})

test('refresh after revision submission starts polling without clearing the selected JD', async () => {
  const timer = clock()
  let revising = false
  const api = async path => {
    if (metadata(path)) return metadata(path)
    if (path === '/jobs?limit=20') return [{ id: 'job', generation_status: revising ? 'queued' : 'succeeded' }]
    if (path === '/jobs/job/detail') return { id: 'job', title: 'Edited title', description: 'Human body', current_version: 2,
      generation_status: revising ? 'queued' : 'succeeded', generation: { status: revising ? 'queued' : 'succeeded' }, versions: [], generation_history: [] }
    if (path === '/jobs/job/events') return []
    throw Error('Unexpected route ' + path)
  }
  const workspace = useJobWorkspace(api, timer.schedule, timer.unschedule)
  await workspace.load()
  await workspace.selectJob('job')
  revising = true
  const pending = workspace.refreshSelected('job')
  assert.equal(workspace.selected.value.description, 'Human body')
  await pending
  assert.equal(workspace.selected.value.generation_status, 'queued')
  assert.equal(timer.pending, true)
  workspace.stop()
})

test('late retry response cannot replace a newly selected JD', async () => {
  let release
  const timer = clock()
  const api = async path => {
    if (path === '/jobs/old/retry') return new Promise(resolve => { release = resolve })
    if (path === '/jobs/old/detail') return { id: 'old', generation_status: 'failed', generation: { status: 'failed' } }
    if (path === '/jobs/old/events') return []
    if (path === '/jobs/new/detail') return { id: 'new', description: 'New JD', generation_status: 'manual' }
    throw Error('Unexpected route ' + path)
  }
  const workspace = useJobWorkspace(api, timer.schedule, timer.unschedule)
  await workspace.selectJob('old')
  const pending = workspace.retryJob()
  await workspace.selectJob('new')
  release({ status: 'queued' })
  await pending
  assert.equal(workspace.selected.value.id, 'new')
  assert.equal(workspace.selected.value.description, 'New JD')
  workspace.stop()
})

test('an older overlapping detail refresh cannot replace a newer saved JD', async () => {
  let release
  let reads = 0
  const api = async path => {
    if (path === '/jobs?limit=20') return []
    if (path === '/jobs/job/detail') {
      reads++
      if (reads === 2) return new Promise(resolve => { release = () => resolve({ id: 'job', description: 'Old body' }) })
      return { id: 'job', description: reads === 1 ? 'Initial body' : 'New saved body' }
    }
    throw Error('Unexpected route ' + path)
  }
  const workspace = useJobWorkspace(api)
  await workspace.selectJob('job')
  const older = workspace.refreshSelected('job')
  await workspace.refreshSelected('job')
  release()
  await older
  assert.equal(workspace.selected.value.description, 'New saved body')
  workspace.stop()
})
