<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { request } from '../../../shared/services/api.js'
import { renderMermaid } from './mermaid.js'

const diagrams = ref([])
const selected = ref('')
const loading = ref(false)
const rendering = ref(false)
const error = ref('')
const imageError = ref('')
const imageUrl = ref('')
const current = computed(() => diagrams.value.find((entry) => entry.id === selected.value))
let stopped = false
let generation = 0
let requestVersion = 0

function clearImage() {
  if (imageUrl.value) URL.revokeObjectURL(imageUrl.value)
  imageUrl.value = ''
}
async function generate() {
  const diagram = current.value
  const version = ++generation
  clearImage()
  imageError.value = ''
  if (!diagram) return
  rendering.value = true
  try {
    const svg = await renderMermaid('workflow-' + version, diagram.mermaid)
    if (!stopped && version === generation) imageUrl.value = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }))
  } catch {
    if (!stopped && version === generation) imageError.value = 'Diagram could not be rendered. Try generating again.'
  } finally {
    if (!stopped && version === generation) rendering.value = false
  }
}
async function load() {
  const version = ++requestVersion
  loading.value = true
  error.value = ''
  try {
    const result = await request('/admin/workflow-diagrams')
    if (stopped || version !== requestVersion) return
    diagrams.value = result
    selected.value = result.some((item) => item.id === selected.value) ? selected.value : result[0]?.id || ''
  } catch (exception) {
    if (!stopped && version === requestVersion) error.value = exception.message
  } finally {
    if (!stopped && version === requestVersion) loading.value = false
  }
}
watch(current, generate)
onMounted(load)
onUnmounted(() => {
  stopped = true
  generation++
  requestVersion++
  clearImage()
})
</script>

<template>
  <div>
    <header class="page-header">
      <div><p class="eyebrow">Admin workspace</p><h1>Workflow diagrams</h1></div>
      <button class="secondary" :disabled="loading" @click="load">Refresh workflows</button>
    </header>
    <p v-if="loading" class="notice" role="status">Loading workflow definitions…</p>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <section v-if="diagrams.length" class="panel">
      <label for="workflow-diagram">Workflow</label>
      <select id="workflow-diagram" v-model="selected">
        <option v-for="diagram in diagrams" :key="diagram.id" :value="diagram.id">{{ diagram.title }}</option>
      </select>
      <template v-if="current">
        <div class="diagram-actions">
          <button :disabled="rendering" @click="generate">{{ rendering ? 'Rendering…' : 'Generate diagram' }}</button>
          <a v-if="imageUrl" class="button secondary" :href="imageUrl" :download="current.id + '.svg'">Download SVG</a>
        </div>
        <p class="muted">Definitions show processing order and retry paths. Download the SVG to inspect it at full size.</p>
        <p v-if="imageError" class="notice error" role="alert">{{ imageError }}</p>
        <img v-if="imageUrl" class="workflow-diagram" :src="imageUrl" :alt="current.title + ' workflow diagram'" />
        <details><summary>Mermaid source</summary><pre>{{ current.mermaid }}</pre></details>
      </template>
    </section>
  </div>
</template>

<style scoped>
.diagram-actions { display: flex; flex-wrap: wrap; gap: .75rem; margin: .75rem 0; }
.workflow-diagram { display: block; width: 100%; max-width: 980px; height: min(48vh, 440px); object-fit: contain; margin: .75rem auto; border: 1px solid #d8e2ef; border-radius: .6rem; background: #fff; }
pre { overflow: auto; padding: 1rem; background: #f8fafc; }
</style>
