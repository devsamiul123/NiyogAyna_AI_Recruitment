import assert from 'node:assert/strict'
import { test } from 'node:test'
import { accessRedirect, loginDestination } from '../src/shared/auth/access.js'
import { request } from '../src/shared/services/api.js'
import { useAuth } from '../src/shared/auth/useAuth.js'

const interviewer = { id: 'interviewer-id', role: 'interviewer', email: 'interviewer@example.com', full_name: 'Sample Interviewer' }
const candidate = { id: 'candidate-id', role: 'candidate', email: 'candidate@example.com', full_name: 'Sample Candidate' }
const admin = { id: 'admin-id', role: 'admin', email: 'admin@example.com', full_name: 'Sample Admin' }
const response = (data, status = 200) => new Response(data === null ? null : JSON.stringify(data), { status })

test('route policy restricts direct navigation and validates return paths', () => {
  for (const path of ['/', '/jobs', '/candidates', '/interviews', '/ai', '/profile']) {
    const to = { path, meta: { interviewer: true } }
    assert.deepEqual(accessRedirect(null, to), { path: '/login', query: { next: path } })
    assert.equal(accessRedirect(candidate, to), '/candidate/jobs')
    assert.equal(accessRedirect(interviewer, to), undefined)
    assert.equal(accessRedirect(admin, to), '/admin')
  }
  assert.equal(accessRedirect(candidate, { path: '/login', meta: { guest: true } }), '/candidate/jobs')
  assert.equal(accessRedirect(interviewer, { path: '/login', meta: { guest: true } }), '/')
  assert.equal(accessRedirect(candidate, { path: '/candidate', meta: {} }), undefined)
  assert.equal(accessRedirect(interviewer, { path: '/candidate', meta: {} }), '/')
  assert.equal(accessRedirect(admin, { path: '/candidate', meta: {} }), '/admin')
  assert.equal(loginDestination(interviewer, '/jobs'), '/jobs')
  assert.equal(loginDestination(candidate, '/jobs'), '/candidate/jobs')
  assert.equal(loginDestination(candidate), '/candidate/jobs')
  assert.equal(loginDestination(candidate, '/candidate/interviews'), '/candidate/interviews')
  assert.equal(loginDestination(admin, '/jobs'), '/admin')
  for (const next of ['https://example.com', '//example.com', '/reports', ['/jobs']]) assert.equal(loginDestination(interviewer, next), '/')
})

test('registration is public and the admin panel requires the admin role', () => {
  const register = { path: '/register', meta: { guest: true } }
  const panel = { path: '/admin', meta: { admin: true } }
  assert.equal(accessRedirect(null, register), undefined)
  assert.equal(accessRedirect(candidate, register), '/candidate/jobs')
  assert.equal(accessRedirect(admin, register), '/admin')
  assert.deepEqual(accessRedirect(null, panel), { path: '/login', query: { next: '/admin' } })
  assert.equal(accessRedirect(candidate, panel), '/candidate/jobs')
  assert.equal(accessRedirect(interviewer, panel), '/')
  assert.equal(accessRedirect(admin, panel), undefined)
})

test('API requests carry cookies and the CSRF header and report expired sessions', async (t) => {
  const events = []
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, '/api/v1/jobs')
    assert.equal(options.cache, 'no-store')
    assert.equal(options.credentials, 'same-origin')
    assert.equal(options.headers['X-Requested-With'], 'NiyogAyna')
    assert.ok(options.signal instanceof AbortSignal)
    return response({ detail: 'Please sign in' }, 401)
  })
  globalThis.window = { dispatchEvent: (event) => events.push(event.type) }
  t.after(() => { delete globalThis.window })
  await assert.rejects(request('/jobs'), (error) => error.status === 401 && error.message === 'Please sign in')
  assert.deepEqual(events, ['session-expired'])
})

test('session restoration retries after outages, retains failed logout, and switches roles', async (t) => {
  const auth = useAuth()
  t.mock.method(globalThis, 'fetch', async () => { throw new Error('Offline') })
  await assert.rejects(auth.restore(), /Offline/)
  assert.equal(auth.user.value, null)
  assert.equal(auth.sessionError.value, 'Offline')
  t.mock.method(globalThis, 'fetch', async () => response(candidate))
  await auth.restore()
  assert.deepEqual(auth.user.value, candidate)
  assert.equal(auth.home.value, '/candidate/jobs')
  assert.equal(auth.sessionError.value, '')
  t.mock.method(globalThis, 'fetch', async () => response({ detail: 'Database temporarily unavailable' }, 503))
  await assert.rejects(auth.logout(), (error) => error.status === 503)
  assert.equal(auth.user.value.role, 'candidate')
  t.mock.method(globalThis, 'fetch', async () => response(null, 204))
  await auth.logout()
  assert.equal(auth.user.value, null)
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, '/api/v1/auth/login')
    assert.deepEqual(JSON.parse(options.body), { email: interviewer.email, password: 'sample-password-123' })
    return response(interviewer)
  })
  await auth.login({ email: interviewer.email, password: 'sample-password-123' })
  assert.equal(auth.user.value.role, 'interviewer')
  assert.equal(auth.home.value, '/')
})

test('anonymous restoration clears an outage message after the API recovers', async (t) => {
  const { useAuth: isolatedAuth } = await import('../src/shared/auth/useAuth.js?anonymous')
  const auth = isolatedAuth()
  t.mock.method(globalThis, 'fetch', async () => { throw new Error('Offline') })
  await assert.rejects(auth.restore(), /Offline/)
  t.mock.method(globalThis, 'fetch', async () => response({ detail: 'Please sign in' }, 401))
  await auth.restore()
  assert.equal(auth.user.value, null)
  assert.equal(auth.sessionError.value, '')
})
