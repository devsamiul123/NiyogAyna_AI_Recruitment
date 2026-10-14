import assert from 'node:assert/strict'
import test from 'node:test'
import { useAssessments } from '../src/composables/useAssessments.js'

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
