import assert from 'node:assert/strict'
import test from 'node:test'
import { request } from '../src/shared/services/api.js'

test('document multipart uploads keep session protections and browser boundary', async () => {
  const original = globalThis.fetch
  let sent
  globalThis.fetch = async (url, options) => {
    sent = { url, options }
    return { ok: true, json: async () => ({ status: 'queued' }) }
  }
  try {
    const form = new FormData()
    form.append('file', new Blob(['sample']), 'company.pdf')
    assert.deepEqual(await request('/admin/documents', { method: 'POST', body: form }), { status: 'queued' })
    assert.equal(sent.url, '/api/v1/admin/documents')
    assert.equal(sent.options.body, form)
    assert.equal(sent.options.credentials, 'same-origin')
    assert.equal(sent.options.headers['X-Requested-With'], 'NiyogAyna')
    assert.equal(sent.options.headers['Content-Type'], undefined)
  } finally {
    globalThis.fetch = original
  }
})
