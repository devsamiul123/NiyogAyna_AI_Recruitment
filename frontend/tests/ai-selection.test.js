import assert from 'node:assert/strict'
import test from 'node:test'
import { createAISelection, DEFAULT_MODEL, DEFAULT_PROVIDER } from '../src/composables/useAISelection.js'

const catalog = [{ id: 'gemini', configured: true }, { id: 'ollama', configured: true, local: true }]
function storage() {
  const values = new Map()
  return { getItem: key => values.get(key), setItem: (key, value) => values.set(key, value) }
}
const api = async path => path === '/ai/providers' ? catalog : path.includes('provider=gemini') ? [{ id: DEFAULT_MODEL }] : [{ id: 'local-model' }]

test('global AI defaults to Gemini Flash Lite and shares immutable request snapshots', async () => {
  const ai = createAISelection(api, storage)
  await ai.initialize('interviewer')
  assert.equal(ai.ready.value, true)
  assert.deepEqual(ai.selection(), { provider: DEFAULT_PROVIDER, model: DEFAULT_MODEL })
  const queued = ai.selection()
  await ai.chooseProvider('ollama')
  assert.deepEqual(ai.selection(), { provider: 'ollama', model: 'local-model' })
  assert.deepEqual(queued, { provider: DEFAULT_PROVIDER, model: DEFAULT_MODEL })
})

test('selection persists per interviewer and is cleared in memory on logout or account switch', async () => {
  const saved = storage()
  const ai = createAISelection(api, () => saved)
  await ai.initialize('one')
  await ai.chooseProvider('ollama')
  ai.reset()
  assert.equal(ai.ready.value, false)
  await ai.initialize('two')
  assert.equal(ai.provider.value, DEFAULT_PROVIDER)
  await ai.initialize('one')
  assert.equal(ai.model.value, 'local-model')
  const restored = createAISelection(api, () => saved)
  await restored.initialize('one')
  assert.equal(restored.provider.value, 'ollama')
})

test('a missing default model blocks new requests until an available model is explicitly chosen', async () => {
  const ai = createAISelection(async path => path === '/ai/providers' ? catalog : [{ id: 'another-gemini' }], storage)
  await ai.initialize('one')
  assert.equal(ai.model.value, DEFAULT_MODEL)
  assert.equal(ai.ready.value, false)
  assert.match(ai.error.value, /Default model unavailable/)
  ai.chooseModel('invented')
  assert.equal(ai.ready.value, false)
  ai.chooseModel('another-gemini')
  assert.equal(ai.ready.value, true)
})

test('unconfigured default does not silently choose another provider and refresh detects configuration changes', async () => {
  let configured = false
  const ai = createAISelection(async path => path === '/ai/providers' ? [{ id: 'gemini', configured }, catalog[1]] : [{ id: DEFAULT_MODEL }], storage)
  await ai.initialize('one')
  assert.equal(ai.provider.value, DEFAULT_PROVIDER)
  assert.equal(ai.ready.value, false)
  configured = true
  await ai.refresh()
  assert.equal(ai.ready.value, true)
})

test('older discovery results cannot overwrite a new provider or restore data after logout', async () => {
  let release, slow = false
  const ai = createAISelection(path => slow && path.includes('provider=gemini') ? new Promise(resolve => { release = resolve }) : api(path), storage)
  await ai.initialize('one')
  slow = true
  const old = ai.refresh()
  await Promise.resolve()
  await ai.chooseProvider('ollama')
  release([{ id: 'old-result' }])
  await old
  assert.equal(ai.provider.value, 'ollama')
  assert.equal(ai.models.value[0].id, 'local-model')
  const pending = ai.chooseProvider('gemini')
  ai.reset()
  release([{ id: DEFAULT_MODEL }])
  await pending
  assert.equal(ai.models.value.length, 0)
  assert.equal(ai.ready.value, false)
})

test('catalog failures can be retried and unavailable browser storage does not break selection', async () => {
  let fail = true
  const ai = createAISelection(path => { if (fail) throw Error('offline'); return api(path) }, () => { throw Error('storage blocked') })
  await ai.initialize('one')
  assert.equal(ai.loading.value, false)
  assert.equal(ai.ready.value, false)
  assert.equal(ai.error.value, 'offline')
  fail = false
  await ai.refresh()
  assert.equal(ai.ready.value, true)
})
