import assert from 'node:assert/strict'
import test from 'node:test'
import { useInvitations } from '../src/features/interviews/schedule/useInvitations.js'

function clock() {
  const callbacks = new Map()
  let next = 0
  return {
    callbacks,
    schedule: (callback) => { callbacks.set(++next, callback); return next },
    cancel: (id) => callbacks.delete(id),
  }
}
const history = { configured: true, invitations: [], total: 0, reserved_cv_ids: [] }

test('invitation loading and polling never send mail', async () => {
  const calls = []
  const timer = clock()
  const mail = useInvitations(async (path, options) => {
    calls.push({ path, options })
    return history
  }, timer.schedule, timer.cancel)
  await mail.load('job')
  await timer.callbacks.values().next().value()
  assert.equal(calls.length, 2)
  assert.ok(calls.every((call) => !call.options?.method))
  mail.stop()
  assert.equal(timer.callbacks.size, 0)
})

test('sending queues only explicitly reviewed selected scores and interview details', async () => {
  const actions = []
  const mail = useInvitations(async (path, options) => {
    if (options?.method) actions.push({ path, options })
    return history
  }, () => 1, () => {})
  await mail.load('job')
  const payload = {
    score_ids: ['selected-score'], scheduled_at: '2030-01-01T10:00:00Z',
    meeting_url: 'https://meet.example.com/room', message: 'Bring a portfolio', contacts_reviewed: true,
  }
  assert.equal(await mail.send(payload), true)
  assert.equal(actions.length, 1)
  assert.equal(actions[0].path, '/interviews/invitations/jobs/job')
  assert.deepEqual(JSON.parse(actions[0].options.body), payload)
  mail.stop()
})

test('retry and cancel target saved invitations without constructing another mail request', async () => {
  const actions = []
  const mail = useInvitations(async (path, options) => {
    if (options?.method) actions.push(path)
    return history
  }, () => 1, () => {})
  await mail.load('job')
  await mail.retry('failed')
  await mail.cancelInvitation('queued')
  assert.deepEqual(actions, ['/interviews/invitations/jobs/job/failed/retry', '/interviews/invitations/jobs/job/queued/cancel'])
  mail.stop()
})

test('old invitation history cannot replace the selected job after navigation', async () => {
  let release
  const mail = useInvitations(async (path) => path.includes('/old?')
    ? new Promise((resolve) => { release = resolve })
    : { ...history, total: 2 }, () => 1, () => {})
  const pending = mail.load('old')
  await mail.load('new')
  release({ ...history, total: 99 })
  await pending
  assert.equal(mail.data.value.total, 2)
  mail.stop()
})

test('a repeated click while sending queues only once and failures preserve a reviewable error', async () => {
  let release
  let sends = 0
  const mail = useInvitations(async (path, options) => {
    if (options?.method) {
      sends++
      await new Promise((resolve) => { release = resolve })
      throw new Error('SMTP is unavailable')
    }
    return history
  }, () => 1, () => {})
  await mail.load('job')
  const pending = mail.send({ score_ids: ['chosen'] })
  assert.equal(await mail.send({ score_ids: ['chosen'] }), false)
  release()
  assert.equal(await pending, false)
  assert.equal(sends, 1)
  assert.equal(mail.error.value, 'SMTP is unavailable')
  mail.stop()
})
