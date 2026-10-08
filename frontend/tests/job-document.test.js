import assert from 'node:assert/strict'
import test from 'node:test'
import { documentBlocks, executionEvents, inlineText } from '../src/features/jobs/document.js'

test('document formatting preserves all paragraphs, headings, bullets and literal unsafe text', () => {
  const text = '## Overview\nA complete paragraph.\nSecond line.\n\n## Responsibilities\n- Build **accessible** applications.\n- Maintain tests.\n\n<script>alert(1)</script>'
  const blocks = documentBlocks(text)
  assert.deepEqual(blocks.map(block => block.type), ['heading', 'paragraph', 'heading', 'list', 'paragraph'])
  assert.equal(blocks[1].text, 'A complete paragraph.\nSecond line.')
  assert.equal(blocks[3].items.length, 2)
  assert.equal(blocks[4].text, '<script>alert(1)</script>')
  assert.deepEqual(inlineText(blocks[3].items[0]), [{ bold: false, text: 'Build ' }, { bold: true, text: 'accessible' }, { bold: false, text: ' applications.' }])
})

test('execution messages are newest first with stable original execution numbers across pagination', () => {
  const events = [
    { id: 'retry', job_id: 'new', sequence: 103, created_at: '2026-10-08T12:00:00Z' },
    { id: 'old', job_id: 'old', sequence: 1, created_at: '2026-10-08T10:00:00Z' },
    { id: 'start', job_id: 'new', sequence: 102, created_at: '2026-10-08T11:00:00Z' },
  ]
  assert.deepEqual(executionEvents(events, 'new').map(event => event.id), ['retry', 'start'])
  assert.deepEqual(executionEvents(events, 'new').map(event => event.sequence), [103, 102])
  assert.deepEqual(executionEvents([{ ...events[0], sequence: null }, { ...events[2], sequence: null }], 'new').map(event => event.sequence), [2, 1])
  assert.equal(events[0].id, 'retry')
})