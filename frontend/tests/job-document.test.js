import assert from 'node:assert/strict'
import test from 'node:test'
import { documentBlocks, inlineText } from '../src/features/jobs/document.js'

test('document formatting preserves all paragraphs, headings, bullets and literal unsafe text', () => {
  const text = '## Overview\nA complete paragraph.\nSecond line.\n\n## Responsibilities\n- Build **accessible** applications.\n- Maintain tests.\n\n<script>alert(1)</script>'
  const blocks = documentBlocks(text)
  assert.deepEqual(blocks.map(block => block.type), ['heading', 'paragraph', 'heading', 'list', 'paragraph'])
  assert.equal(blocks[1].text, 'A complete paragraph.\nSecond line.')
  assert.equal(blocks[3].items.length, 2)
  assert.equal(blocks[4].text, '<script>alert(1)</script>')
  assert.deepEqual(inlineText(blocks[3].items[0]), [{ bold: false, text: 'Build ' }, { bold: true, text: 'accessible' }, { bold: false, text: ' applications.' }])
})
