import assert from 'node:assert/strict'
import { test } from 'node:test'

const account = { id: 'candidate-id', role: 'candidate', full_name: 'Sample Candidate', email: 'candidate@example.com' }
const response = (data, status = 200) => new Response(data === null ? null : JSON.stringify(data), { status })

test('profile editing updates the cached account from the authorized API response', async (t) => {
  const { useAuth } = await import('../src/shared/auth/useAuth.js?profile')
  const auth = useAuth()
  t.mock.method(globalThis, 'fetch', async () => response(account))
  await auth.restore()
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, '/api/v1/auth/me')
    assert.equal(options.method, 'PATCH')
    assert.deepEqual(JSON.parse(options.body), { full_name: 'Updated Candidate', email: 'updated@example.com' })
    return response({ ...account, full_name: 'Updated Candidate', email: 'updated@example.com' })
  })
  await auth.updateProfile({ full_name: 'Updated Candidate', email: 'updated@example.com' })
  assert.equal(auth.user.value.full_name, 'Updated Candidate')
  assert.equal(auth.user.value.role, 'candidate')
})

test('candidate deletion keeps the session on failure and clears it only after server success', async (t) => {
  const { useAuth } = await import('../src/shared/auth/useAuth.js?delete')
  const auth = useAuth()
  t.mock.method(globalThis, 'fetch', async () => response(account))
  await auth.restore()
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, '/api/v1/auth/me')
    assert.equal(options.method, 'DELETE')
    assert.deepEqual(JSON.parse(options.body), { password: 'wrong' })
    return response({ detail: 'Password is incorrect' }, 403)
  })
  await assert.rejects(auth.deleteAccount('wrong'), (error) => error.status === 403)
  assert.equal(auth.user.value.id, account.id)
  t.mock.method(globalThis, 'fetch', async () => response(null, 204))
  await auth.deleteAccount('sample-password-123')
  assert.equal(auth.user.value, null)
})

test('expired profile requests trigger the same login redirect event as protected data requests', async (t) => {
  const { request } = await import('../src/shared/services/api.js')
  const events = []
  globalThis.window = { dispatchEvent: (event) => events.push(event.type) }
  t.after(() => { delete globalThis.window })
  t.mock.method(globalThis, 'fetch', async () => response({ detail: 'Please sign in' }, 401))
  await assert.rejects(request('/auth/me', { method: 'PATCH', body: '{}' }), (error) => error.status === 401)
  assert.deepEqual(events, ['session-expired'])
})
