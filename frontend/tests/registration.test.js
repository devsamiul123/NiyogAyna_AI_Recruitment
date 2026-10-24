import assert from 'node:assert/strict'
import { test } from 'node:test'
import { accountPayload } from '../src/shared/auth/registration.js'
import { request } from '../src/shared/services/api.js'
import { useAuth } from '../src/shared/auth/useAuth.js'

const form = { full_name: 'Sample User', email: 'sample@example.com', password: 'sample-password-123', confirm_password: 'sample-password-123', role: 'admin' }

test('public registration omits role and confirmation while staff creation validates roles', () => {
  const publicPayload = accountPayload(form)
  assert.deepEqual(publicPayload, { full_name: form.full_name, email: form.email, password: form.password })
  assert.equal(accountPayload(form, ['interviewer', 'admin']).role, 'admin')
  assert.equal(accountPayload({ ...form, role: 'interviewer' }, ['interviewer', 'admin']).role, 'interviewer')
  assert.throws(() => accountPayload({ ...form, confirm_password: 'different' }), /Passwords do not match/)
  assert.throws(() => accountPayload({ ...form, role: 'candidate' }, ['interviewer', 'admin']), /Select a valid role/)
})

test('registration request uses the public API without authenticating the new account', async (t) => {
  const auth = useAuth()
  const previous = auth.user.value
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, '/api/v1/auth/register')
    assert.equal(options.method, 'POST')
    assert.equal(options.headers['X-Requested-With'], 'NiyogAyna')
    assert.equal(options.credentials, 'same-origin')
    assert.deepEqual(JSON.parse(options.body), accountPayload(form))
    return new Response(JSON.stringify({ id: 'new', full_name: form.full_name, email: form.email, role: 'candidate' }), { status: 201 })
  })
  const created = await request('/auth/register', { method: 'POST', body: JSON.stringify(accountPayload(form)) })
  assert.equal(created.role, 'candidate')
  assert.equal(auth.user.value, previous)
})

test('admin account creation reports duplicate-email failures', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, '/api/v1/admin/users')
    assert.equal(JSON.parse(options.body).role, 'admin')
    return new Response(JSON.stringify({ detail: 'An account with that email already exists' }), { status: 409 })
  })
  await assert.rejects(request('/admin/users', { method: 'POST', body: JSON.stringify(accountPayload(form, ['admin', 'interviewer'])) }), (error) => error.status === 409 && error.message.includes('already exists'))
})
