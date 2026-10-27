<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { request } from '../../../shared/services/api.js'

const values = ref(null), saved = ref(''), loading = ref(true), busy = ref(false), error = ref(''), notice = ref('')
let stopped = false
const valid = computed(() => values.value && Number.isInteger(values.value.timeout_seconds) &&
  values.value.timeout_seconds >= 5 && values.value.timeout_seconds <= 600 &&
  Number.isInteger(values.value.max_attempts) && values.value.max_attempts >= 1 && values.value.max_attempts <= 5)
const changed = computed(() => values.value?.version === 0 || JSON.stringify(values.value) !== saved.value)
async function load() {
  loading.value = true
  error.value = notice.value = ''
  try {
    const result = await request('/admin/processing-limits')
    if (!stopped) {
      values.value = result
      saved.value = JSON.stringify(result)
    }
  } catch (exception) {
    if (!stopped) error.value = exception.message
  } finally {
    if (!stopped) loading.value = false
  }
}
async function save() {
  if (!valid.value || !changed.value || busy.value || loading.value) return
  busy.value = true
  error.value = notice.value = ''
  try {
    const result = await request('/admin/processing-limits', { method: 'PUT', body: JSON.stringify(values.value) })
    if (!stopped) {
      values.value = result
      saved.value = JSON.stringify(result)
      notice.value = 'Processing limits saved. New requests will use these settings.'
    }
  } catch (exception) {
    if (!stopped) error.value = exception.message
  } finally {
    if (!stopped) busy.value = false
  }
}
onMounted(load)
onUnmounted(() => { stopped = true })
</script>

<template>
  <header class="page-header"><p class="eyebrow">ADMIN</p><h1>Processing limits</h1><p class="muted">Manage shared time limits and retries for background processing.</p></header>
  <p v-if="loading" role="status">Loading processing limits…</p>
  <p v-if="error" class="notice error" role="alert">{{ error }}</p>
  <p v-if="notice" class="notice" role="status">{{ notice }}</p>
  <section v-if="values && !loading" class="panel processing-limits-panel">
    <h2>Time &amp; attempts</h2>
    <p class="muted">Applies to CV text extraction, AI analysis, scoring, synthetic interview transcripts and job/text generation. Queued and running requests keep their saved limits.</p>
    <form @submit.prevent="save">
      <fieldset :disabled="busy">
        <div class="processing-limit-fields">
          <div><label for="processing-timeout">Seconds per attempt</label><input id="processing-timeout" v-model.number="values.timeout_seconds" type="number" min="5" max="600" step="1" required aria-describedby="processing-timeout-help" /><small id="processing-timeout-help">5–600 seconds for each attempt.</small></div>
          <div><label for="processing-attempts">Total attempts</label><input id="processing-attempts" v-model.number="values.max_attempts" type="number" min="1" max="5" step="1" required aria-describedby="processing-attempts-help" /><small id="processing-attempts-help">1–5 attempts, including the first run.</small></div>
        </div>
        <p v-if="!valid" class="notice error">Enter whole numbers within the allowed ranges.</p>
        <div class="actions"><button type="submit" :disabled="!valid || !changed || busy">{{ busy ? 'Saving…' : 'Save limits' }}</button><button type="button" class="secondary" :disabled="busy" @click="load">Reload saved settings</button></div>
      </fieldset>
    </form>
  </section>
  <button v-else-if="!loading" class="secondary" @click="load">Retry</button>
</template>

<style scoped>
.processing-limits-panel { max-width: 760px; }
.processing-limit-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; }
.processing-limit-fields small { color: #64748b; font-size: 12px; }
@media (max-width: 560px) { .processing-limit-fields { grid-template-columns: 1fr; gap: 10px; } }
</style>
