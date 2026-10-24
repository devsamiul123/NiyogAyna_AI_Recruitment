import assert from 'node:assert/strict'
import test from 'node:test'
import { useInterviewAnalysis } from '../src/features/analysis_reports/analysis/useInterviewAnalysis.js'

test('loading saved analysis never queues work and polls only active requests', async () => {
  const calls = [],
    timers = []
  const api = async (path, options) => {
    calls.push({ path, options })
    return { analyses: [{ status: 'running', progress: 35 }] }
  }
  const view = useInterviewAnalysis(
    api,
    (fn) => {
      timers.push(fn)
      return 1
    },
    () => {}
  )
  await view.load('one')
  assert.equal(calls.length, 1)
  assert.equal(calls[0].options, undefined)
  assert.equal(timers.length, 1)
  await view.act('qa', { model: 'text-model' })
  assert.equal(calls[1].options.method, 'POST')
  assert.equal(JSON.parse(calls[1].options.body).model, 'text-model')
  view.stop()
})

test('switching interview ignores old workspace responses', async () => {
  let finish
  const api = (path) =>
    path.endsWith('/one')
      ? new Promise((resolve) => {
          finish = resolve
        })
      : Promise.resolve({ interview_id: 'two', analyses: [] })
  const view = useInterviewAnalysis(api)
  const old = view.load('one')
  await view.load('two')
  finish({ interview_id: 'one', analyses: [] })
  await old
  assert.equal(view.workspace.value.interview_id, 'two')
  view.stop()
})

test('speaker review uses PUT and saving never starts AI analysis', async () => {
  const writes = []
  const api = async (path, options) => {
    if (options) writes.push({ path, options })
    return { analyses: [] }
  }
  const view = useInterviewAnalysis(api)
  await view.load('one')
  await view.act('transcript-review', { segments: [] }, 'PUT')
  assert.equal(writes.length, 1)
  assert.equal(writes[0].options.method, 'PUT')
  assert.ok(writes[0].path.endsWith('/transcript-review'))
  view.stop()
})

test('losing access clears the previously visible interview source and stops polling', async () => {
  let denied = false
  const timers = []
  const api = async () => {
    if (denied) throw Object.assign(new Error('Interviewer access required'), { status: 403 })
    return { analyses: [], candidate_name: 'Private candidate', turns: [{ text: 'Private transcript' }] }
  }
  const view = useInterviewAnalysis(api, (fn) => { timers.push(fn); return 1 }, () => {})
  await view.load('one')
  assert.equal(view.workspace.value.candidate_name, 'Private candidate')
  denied = true
  await view.refresh()
  assert.equal(view.workspace.value, null)
  assert.equal(timers.length, 0)
  view.stop()
})
