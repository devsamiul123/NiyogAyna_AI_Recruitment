import assert from 'node:assert/strict'
import test from 'node:test'
import { recipientRows } from '../src/features/interviews/schedule/recipients.js'

test('application identity keeps a single applicant row when the reviewed email changes', () => {
  const applicants = [{ id: 'person', full_name: 'Fictional applicant', email: 'old@example.com' }]
  const scores = [{ id: 'score', candidate_id: 'person', cv_id: 'cv', contact: { email: 'reviewed@example.com' } }]
  const rows = recipientRows(applicants, scores, ['cv'])
  assert.equal(rows.length, 1)
  assert.equal(rows[0].id, 'person')
  assert.equal(rows[0].score_id, 'score')
  assert.equal(rows[0].contact.email, 'reviewed@example.com')
  assert.equal(rows[0].reserved, true)
})

test('bulk-uploaded CVs use an existing session identity and exclude unscored applicants', () => {
  const applicants = [{ id: 'person', full_name: 'Fictional applicant', email: 'account@example.com' },
    { id: 'unscored', full_name: 'Another applicant', email: 'another@example.com' }]
  const scores = [{ id: 'score', cv_id: 'cv', contact: { email: 'reviewed@example.com' } }]
  const rows = recipientRows(applicants, scores, [], [{ cv_id: 'cv', candidate_id: 'person' }])
  assert.deepEqual(rows.map(row => row.id), ['person'])
  assert.equal(rows[0].cv_id, 'cv')
  assert(!rows.some(row => row.id === 'unscored'))
})
