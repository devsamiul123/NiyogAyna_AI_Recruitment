import assert from 'node:assert/strict'
import test from 'node:test'
import { openInterview } from '../src/features/interviews/room/invitationAccess.js'
import { formatMailTime, renderBody } from '../src/features/interviews/schedule/invitationTemplate.js'

test('invitation token is removed from the URL before exchanging it in a POST body', async () => {
  const calls = []
  const location = { hash: '#invite=fictional-secret', pathname: '/interviews/room', search: '' }
  const history = { state: { current: '/interviews/room#invite=fictional-secret' }, replaceState(state, unused, url) { calls.push(['replace', url, state]); location.hash = '' } }
  const api = async (url, options) => { calls.push([url, options]); return { guest: true } }
  assert.deepEqual(await openInterview('room', api, location, history), { guest: true })
  assert.equal(calls[0][0], 'replace')
  assert.equal(calls[0][1], '/interviews/room')
  assert.equal(calls[0][2].current, '/interviews/room')
  assert.equal(calls[1][0], '/interviews/sessions/room/access')
  assert.deepEqual(JSON.parse(calls[1][1].body), { token: 'fictional-secret' })
  assert.equal(calls[2][0], '/interviews/sessions/room/access-status')
})

test('room reload checks the scoped cookie without retaining or replaying a link token', async () => {
  const calls = []
  await openInterview('room', async url => { calls.push(url); return { guest: true } }, { hash: '', pathname: '/interviews/room', search: '' })
  assert.deepEqual(calls, ['/interviews/sessions/room/access-status'])
})

test('mail preview uses the delivery UTC time format and never expands inserted names recursively', () => {
  assert.equal(formatMailTime('2030-01-01T10:30:00+06:00'), '01 Jan 2030 at 04:30 UTC')
  assert.equal(renderBody('Hello {{candidate_name}} {{meeting_url}}', { candidate_name: '{{meeting_url}}', meeting_url: 'https://example.com' }), 'Hello {{meeting_url}} https://example.com')
})
