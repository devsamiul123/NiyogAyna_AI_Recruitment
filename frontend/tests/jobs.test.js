import assert from 'node:assert/strict'
import test from 'node:test'
import { useJobWorkspace } from '../src/composables/useJobWorkspace.js'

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

test('draft submission and polling preserve the job title and load validated sections', async () => {
  const timer = clock()
  let finished = false
  const api = async (path, options) => {
    if (metadata(path)) return metadata(path)
    if (path === '/jobs/generate') {
      assert.equal(JSON.parse(options.body).title, 'Frontend Developer')
      return { id: 'job', title: 'Frontend Developer', generation_status: 'queued' }
    }
    if (path === '/jobs?limit=20') return [{ id: 'job', title: 'Frontend Developer', generation_status: finished ? 'succeeded' : 'queued' }]
    if (path === '/jobs/job/detail') return { id: 'job', title: 'Frontend Developer', generation_status: finished ? 'succeeded' : 'queued', generation: { output_chars: finished ? 500 : 0 }, sections: finished ? { skills: ['Vue'] } : null }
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
  assert.deepEqual(workspace.selected.value.sections.skills, ['Vue'])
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

test('model selection ignores an older provider response', async () => {
  let release
  const api = path => path.includes('provider=ollama') ? new Promise(resolve => { release = () => resolve([{ id: 'local' }]) }) : Promise.resolve([{ id: 'cloud' }])
  const workspace = useJobWorkspace(api)
  const older = workspace.chooseProvider('ollama')
  await workspace.chooseProvider('groq')
  release()
  await older
  assert.deepEqual(workspace.models.value, [{ id: 'cloud' }])
  workspace.stop()
})
