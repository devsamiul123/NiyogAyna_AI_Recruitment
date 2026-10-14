import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, defineComponent, h, nextTick } from 'vue'

async function compile(url) {
  const { descriptor } = parse(await readFile(url, 'utf8'), { filename: url.pathname })
  let source = compileScript(descriptor, { id: url.pathname, inlineTemplate: true }).content
  source = source.replace(/import ['"][^'"]+\.css['"];?/g, '')
  for (const match of [...source.matchAll(/from ['"]([^'"]+)['"]/g)]) {
    const name = match[1]
    const dependency = name.startsWith('.') ? new URL(name.endsWith('.vue') || name.endsWith('.js') ? name : name + '.js', url) : null
    const target = dependency ? name.endsWith('.vue') ? await compile(dependency) : dependency.href : import.meta.resolve(name)
    source = source.replace(match[0], 'from ' + JSON.stringify(target))
  }
  return 'data:text/javascript;base64,' + Buffer.from(source).toString('base64')
}
const Page = (await import(await compile(new URL('../src/features/assessments/AssessmentsPage.vue', import.meta.url)))).default
globalThis.Document = class {}
globalThis.document = Object.assign(new Document(), { activeElement: null })
function element(type) {
  const value = { type, tagName: type.toUpperCase(), props: {}, children: [], listeners: {}, value: '',
    getRootNode() { return globalThis.document },
    addEventListener(name, callback) { (this.listeners[name] ||= []).push(callback) }, removeEventListener() {} }
  Object.defineProperty(value, 'options', { get() { return nodes(this).filter(child => child.type === 'option') } })
  Object.defineProperty(value, 'selectedIndex', { set(index) { this.options.forEach((option, position) => { option.selected = position === index }) } })
  return value
}
const renderer = createRenderer({
  createElement: element,
  createText: text => ({ text, children: [] }), createComment: text => ({ text: '', children: [] }),
  setText: (node, text) => { node.text = text }, setElementText: (node, text) => { node.text = text; node.children = [] },
  parentNode: node => node.parent, nextSibling: node => node.parent?.children[node.parent.children.indexOf(node) + 1] || null,
  patchProp: (node, key, old, value) => { node.props[key] = value; if (key === 'value') { node.value = value; node._value = value } },
  insert(node, parent, anchor) { if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1); node.parent = parent; const position = parent.children.indexOf(anchor); if (position >= 0) parent.children.splice(position, 0, node); else parent.children.push(node) },
  remove(node) { const position = node?.parent?.children.indexOf(node); if (position >= 0) node.parent.children.splice(position, 1) },
})
const nodes = root => [root, ...root.children.flatMap(nodes)]
const text = root => [root.text || '', ...root.children.map(text)].join(' ')
async function settle() { for (let index = 0; index < 10; index++) { await Promise.resolve(); await nextTick() } }
function mount(api) {
  const calls = []
  const oldFetch = globalThis.fetch
  globalThis.fetch = async (path, options) => {
    calls.push({ path, options })
    const data = await api(path, options)
    return { ok: true, json: async () => data }
  }
  const root = { children: [] }
  const app = renderer.createApp(Page)
  app.component('RouterLink', defineComponent({ props: ['to'], setup: (props, { slots }) => () => h('a', { href: props.to }, slots.default?.()) }))
  app.mount(root)
  return { root, calls, close() { app.unmount(); globalThis.fetch = oldFetch } }
}

test('assessment UI requires a completed round and current prerequisites without auto-saving', async () => {
  const view = mount(path => path.includes('/jobs?') ? [{ id: 'job', title: 'Role' }] : path.includes('/interviews?') ?
    [{ interview_id: 'round', name: 'Candidate', scheduled_at: '2026-10-14T10:00:00Z', candidate_id: 'candidate' }] :
    { preview: null, saved: null, error: 'Complete current question and answer analysis', source_hash: null })
  try {
    await settle()
    const selects = () => nodes(view.root).filter(node => node.type === 'select')
    selects()[0].props['onUpdate:modelValue']('job')
    await settle()
    selects()[1].props['onUpdate:modelValue']('round')
    await settle()
    assert.match(text(view.root), /Complete current question and answer analysis/)
    const save = nodes(view.root).find(node => node.type === 'button' && text(node).includes('Save assessment'))
    assert.equal(save.props.disabled, true)
    assert.ok(view.calls.every(call => !call.options.method))
    selects()[0].props['onUpdate:modelValue']('')
    await settle()
    assert.doesNotMatch(text(view.root), /Complete current question and answer analysis/)
  } finally { view.close() }
})

test('candidate comparison choices allow at most one saved round per candidate', async () => {
  const view = mount(path => path.includes('/jobs?') ? [{ id: 'job', title: 'Role' }] : [
    { interview_id: 'one', name: 'First', candidate_id: 'same', scheduled_at: '2026-10-14T10:00:00Z', assessment_id: 'a' },
    { interview_id: 'two', name: 'First', candidate_id: 'same', scheduled_at: '2026-10-15T10:00:00Z', assessment_id: 'b' },
    { interview_id: 'three', name: 'Second', candidate_id: 'other', scheduled_at: '2026-10-14T11:00:00Z', assessment_id: 'c' },
  ])
  try {
    await settle()
    nodes(view.root).find(node => node.type === 'select').props['onUpdate:modelValue']('job')
    await settle()
    const choices = () => nodes(view.root).filter(node => node.type === 'input' && node.props.type === 'checkbox')
    choices()[0].props['onUpdate:modelValue'](['one'])
    await settle()
    assert.equal(choices()[1].props.disabled, true)
    assert.equal(choices()[2].props.disabled, false)
  } finally { view.close() }
})
