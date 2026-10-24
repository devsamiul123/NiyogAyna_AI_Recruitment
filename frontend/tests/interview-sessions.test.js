import assert from 'node:assert/strict'
import test from 'node:test'
import { useInterviewSession } from '../src/features/interviews/room/useInterviewSession.js'
import { candidateReturn, loginDestination } from '../src/shared/auth/access.js'

function timers() {
  let callback
  return { schedule: (fn) => { callback = fn; return 1 }, cancel: () => { callback = null }, tick: async () => { const fn = callback; callback = null; await fn?.() } }
}
test('session polls never join or start and explicit actions persist transitions', async () => {
  const calls = []
  let status = 'scheduled'
  const clock = timers()
  const room = useInterviewSession(async (path, options = {}) => {
    calls.push({ path, options })
    if (path.endsWith('/start')) status = 'in_progress'
    return { id: 'one', status }
  }, clock.schedule, clock.cancel)
  await room.load('one')
  await clock.tick()
  assert.equal(calls.filter((call) => call.options.method).length, 0)
  assert.equal(await room.act('join'), true)
  assert.equal(await room.act('start'), true)
  assert.equal(room.session.value.status, 'in_progress')
  assert.equal(calls.at(-1).options.method, 'POST')
  room.stop()
})
test('a stale session read cannot undo a transition or another room selection', async () => {
  let release
  const room = useInterviewSession(async (path, options) => options?.method ? { id: 'new', status: 'completed' }
    : path.endsWith('/old') ? new Promise((resolve) => { release = resolve }) : { id: 'new', status: 'scheduled' }, () => 1, () => {})
  const pending = room.load('old')
  await room.load('new')
  await room.act('end')
  release({ id: 'old', status: 'scheduled' })
  await pending
  assert.equal(room.session.value.id, 'new')
  assert.equal(room.session.value.status, 'completed')
  room.stop()
})
test('participant login preserves only a validated interview room path', () => {
  const id = '11111111-1111-4111-8111-111111111111'
  assert.equal(candidateReturn('/candidate/interviews/' + id), '/candidate/interviews/' + id)
  assert.equal(loginDestination({ role: 'interviewer' }, '/interviews/' + id), '/interviews/' + id)
  assert.equal(candidateReturn('/candidate/interviews/' + id + '?admin=true'), '')
})

for (const status of [401, 403, 404]) test(`session polling clears media session access after ${status}`, async () => {
  let allowed = true
  const clock = timers()
  const room = useInterviewSession(async () => {
    if (!allowed) throw Object.assign(new Error('Session unavailable'), { status })
    return { id: 'one', status: 'in_progress' }
  }, clock.schedule, clock.cancel)
  await room.load('one')
  assert.equal(room.session.value.id, 'one')
  allowed = false
  await clock.tick()
  assert.equal(room.session.value, null)
  room.stop()
})
