import assert from 'node:assert/strict'
import test from 'node:test'
import { useAssessments } from '../src/features/analysis_reports/assessments/useAssessments.js'
import { useCandidateComparison } from '../src/features/analysis_reports/assessments/useCandidateComparison.js'

test('assessment loading is read only and save sends the preview fingerprint', async () => {
  const calls = []
  const view = useAssessments(async (path, options) => {
    calls.push({ path, options })
    return options ? { id: 'saved', stale: false } : { preview: {}, source_hash: 'hash' }
  })
  await view.load('round')
  assert.equal(calls.length, 1)
  assert.equal(calls[0].options, undefined)
  await view.save()
  assert.deepEqual(JSON.parse(calls[1].options.body), { source_hash: 'hash' })
  assert.equal(view.workspace.value.saved.id, 'saved')
})

test('late assessment responses cannot restore another job or cleared selection', async () => {
  let finish
  const view = useAssessments(() => new Promise(resolve => { finish = resolve }))
  const pending = view.load('old')
  await view.load('')
  finish({ preview: { private: true } })
  await pending
  assert.equal(view.workspace.value, null)
})

test('revoked access while saving clears private assessment data', async () => {
  const view = useAssessments(async (path, options) => {
    if (options) throw Object.assign(new Error('Forbidden'), { status: 403 })
    return { source_hash: 'hash', preview: { private: true } }
  })
  await view.load('round')
  await view.save()
  assert.equal(view.workspace.value, null)
  assert.equal(view.error.value, 'Forbidden')
})

test('comparison reads only selected rounds and ignores responses after changing job', async () => {
  let finish
  let path
  let payload
  const view = useCandidateComparison((url, options) => { path = url; payload = JSON.parse(options.body); return new Promise(resolve => { finish = resolve }) })
  await view.compare('job', ['one'])
  assert.equal(path, undefined)
  const pending = view.compare('job', ['one', 'two'])
  assert.equal(path, '/analysis-reports/assessments/jobs/job/compare')
  assert.deepEqual(payload, { interview_ids: ['one', 'two'] })
  view.clear()
  finish({ candidates: [{ private: true }] })
  await pending
  assert.equal(view.result.value, null)
  assert.equal(view.busy.value, false)
})
