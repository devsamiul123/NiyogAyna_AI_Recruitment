import assert from 'node:assert/strict'
import test from 'node:test'
import { isFormEditLink, postingText } from '../src/features/jobs/publishing/preview.js'

test('live post draft includes both links and preserves Unicode within the Bluesky limit', () => {
  const job = { title: 'বাংলা Developer 😀 '.repeat(30), description: 'Full saved description' }
  const application = 'https://careers.test/apply?job=example'
  const form = 'https://forms.gle/example'
  const short = postingText(job, 'bluesky', application, form)
  assert.ok(Array.from(short.text).length <= 300)
  assert.ok(short.text.endsWith(application + '\n' + form))
  assert.equal(short.tooLong, false)
  const full = postingText(job, 'blogger', application, form)
  assert.ok(full.text.includes(job.description))
  assert.ok(full.text.endsWith(application + '\nGoogle Form: ' + form))
  assert.equal(postingText(job, 'bluesky', application, 'https://forms.gle/' + 'a'.repeat(300)).tooLong, true)
  assert.equal(isFormEditLink('https://docs.google.com/forms/d/editable/edit?usp=sharing'), true)
  assert.equal(isFormEditLink('https://docs.google.com/forms/d/e/public/viewform'), false)
  assert.equal(isFormEditLink('https://docs.google.com.evil.test/forms/d/id/edit'), false)
})
