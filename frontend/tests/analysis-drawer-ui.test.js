import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

async function compile(url) {
  const { descriptor } = parse(await readFile(url, 'utf8'))
  let code = compileScript(descriptor, { id: url.pathname, inlineTemplate: true }).content
  code = code.replace(/import ['"][^'"]+\.css['"];?/g, '').replace(/Transition as /g, 'BaseTransition as ')
  for (const match of [...code.matchAll(/from ['"]([^'"]+)['"]/g)]) {
    const name = match[1]
    const target = name.startsWith('.') ? name.endsWith('.vue') ? await compile(new URL(name, url)) : new URL(name, url).href : import.meta.resolve(name)
    code = code.replace(match[0], 'from ' + JSON.stringify(target))
  }
  return 'data:text/javascript;base64,' + Buffer.from(code).toString('base64')
}
const Page = (await import(await compile(new URL('../src/features/post_interview/PostInterviewPage.vue', import.meta.url)))).default
const listeners = new Map()
globalThis.Document = class {}
globalThis.document = Object.assign(new Document(), { activeElement: null, body: { style: { overflow: 'auto' } },
  addEventListener(name, fn) { listeners.set(name, fn) }, removeEventListener(name) { listeners.delete(name) } })
const nodes = root => [root, ...root.children.flatMap(nodes)]
const text = root => (root.text || '') + root.children.map(text).join(' ')
function element(type, value = '') {
  const el = { type, text: value, props: {}, children: [], parent: null, value: '', tagName: type.toUpperCase(),
    focus() { document.activeElement = el }, getClientRects: () => [{}], getRootNode: () => document,
    addEventListener() {}, removeEventListener() {} }
  Object.defineProperty(el, 'options', { get: () => nodes(el).filter(child => child.type === 'option') })
  Object.defineProperty(el, 'selectedIndex', { set: index => el.options.forEach((option, position) => { option.selected = index === position }) })
  return el
}
const renderer = createRenderer({
  createElement: element, createText: value => element('#text', value), createComment: () => element('#comment'),
  setText: (el, value) => { el.text = value }, setElementText: (el, value) => { el.text = value; el.children = [] },
  patchProp: (el, name, old, value) => { el.props[name] = value; if (name === 'value') { el.value = value; el._value = value } },
  insert(el, parent, anchor) { if (el.parent) el.parent.children.splice(el.parent.children.indexOf(el), 1); el.parent = parent; const index = anchor ? parent.children.indexOf(anchor) : -1; parent.children.splice(index < 0 ? parent.children.length : index, 0, el) },
  remove: el => el.parent?.children.splice(el.parent.children.indexOf(el), 1), parentNode: el => el.parent,
  nextSibling: el => el.parent?.children[el.parent.children.indexOf(el) + 1] || null,
})
async function flush() { for (let index = 0; index < 20; index++) { await Promise.resolve(); await nextTick() } }

test('analysis findings are inside a closable drawer and failed history stays collapsed', async () => {
  const oldFetch = globalThis.fetch
  globalThis.fetch = async path => {
    const value = path.includes('/post-interview/') ? { job_id: 'job', candidate_name: 'Candidate', job_title: 'Role', interview_id: 'round', analyses: [{ kind: 'qa', status: 'succeeded', progress: 100, result: { summary: 'Saved findings', pairs: [], coverage: [], warnings: [] }, source: { turns: [] } }] }
      : path.includes('/jobs?') ? [{ id: 'job', title: 'Role' }]
      : path.includes('/batches/history') ? [{ id: 'batch', kind: 'qa', status: 'failed', total: 1, counts: { succeeded: 0, queued: 0, running: 0, failed: 1 }, items: [{ interview_id: 'round', error_message: 'Provider failed safely' }] }]
      : path.includes('/reviews/') ? { entries: [{ id: 'round', name: 'Candidate', scheduled_at: '2030-01-01T10:00:00Z', status: 'attention', message: 'Model failed', selectable: true }], total: 1, counts: { attention: 1 } }
      : []
    return new Response(JSON.stringify(value), { status: 200 })
  }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/interview-analysis/:interviewId?', component: Page }, { path: '/interviews/:id', component: {} }] })
  await router.push('/interview-analysis/round')
  const root = element('root'), app = renderer.createApp({ render: () => h(Page) })
  app.use(router); app.mount(root)
  try {
    await flush()
    const dialog = nodes(root).find(el => el.props.role === 'dialog')
    assert(dialog && dialog.props['aria-modal'] === 'true')
    assert(text(dialog).includes('Saved findings'))
    assert.equal(document.body.style.overflow, 'hidden')
    const history = nodes(root).find(el => el.type === 'details' && text(el).includes('View issues (1)'))
    assert(history && !history.props.open)
    assert(nodes(root).some(el => el.type === 'summary' && text(el) === 'Details'))
    await nodes(dialog).find(el => el.props['aria-label'] === 'Close interview details').props.onClick()
    await flush()
    assert.equal(router.currentRoute.value.path, '/interview-analysis')
    assert.equal(nodes(root).find(el => el.props.role === 'dialog'), undefined)
    assert.equal(document.body.style.overflow, 'auto')
    await router.push('/interview-analysis/round'); await flush()
    listeners.get('keydown')({ key: 'Escape', preventDefault() {} })
    await flush()
    assert.equal(router.currentRoute.value.path, '/interview-analysis')
    assert.equal(nodes(root).find(el => el.props.role === 'dialog'), undefined)
  } finally { app.unmount(); globalThis.fetch = oldFetch }
})
