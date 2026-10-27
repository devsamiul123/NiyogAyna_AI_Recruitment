<script setup>
import { reactive, ref, watch } from 'vue'
import DetailsDrawer from '../../../shared/components/DetailsDrawer.vue'

const props = defineProps({ open: Boolean, page: Object, criterion: Object, jobId: String, loading: Boolean, busy: Boolean, error: String })
const emit = defineEmits(['close', 'page', 'review'])
const editing = ref(null), form = reactive({})
watch(() => [props.page, props.open], () => { editing.value = null })
function edit(entry) {
  editing.value = entry
  Object.assign(form, { state: entry.cell.state, location: entry.cell.location || '', quote: entry.cell.quote || '',
    observed_years: entry.cell.observed_years ?? '', reason: 'Reviewed against the saved CV' })
}
function save() {
  emit('review', editing.value.cv_id, { ...form, criterion_id: props.criterion.id, source_hash: editing.value.source_hash,
    snapshot_hash: props.page.snapshot_hash, location: form.state === 'unknown' ? null : form.location,
    quote: form.state === 'unknown' ? null : form.quote,
    observed_years: form.state !== 'unknown' && props.criterion.kind === 'experience' && form.observed_years !== '' ? Number(form.observed_years) : null })
}
</script>

<template>
  <DetailsDrawer :open="open" :title="'Evidence: ' + (criterion?.label || 'Requirement')" close-label="Close requirement evidence" @close="emit('close')">
    <p v-if="loading" class="muted" role="status">Reading saved source evidence…</p>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p class="muted">These are documented CV statements, not verified ability. Missing evidence remains unknown. Contact text may be redacted.</p>
    <template v-if="page">
      <article v-for="entry in page.entries" :key="entry.cv_id" class="requirement-evidence-entry">
        <header><h3>Applicant record {{ entry.record }}</h3><span class="pill">{{ entry.cell.state === 'not_supported' ? 'Explicit gap' : entry.cell.state }}</span><span v-if="entry.cell.reviewed" class="pill">Reviewed</span></header>
        <blockquote v-if="entry.cell.quote">{{ entry.cell.quote }}</blockquote>
        <small v-if="entry.cell.location">{{ entry.cell.location }}</small>
        <p>{{ entry.cell.reason }}</p>
        <p v-if="entry.cell.observed_years != null" class="muted">Explicitly stated experience: {{ entry.cell.observed_years }} years</p>
        <div class="actions"><a :href="'/api/v1/cv-workspace/jobs/' + jobId + '/files/' + entry.cv_id + '/download'" class="button secondary">Download source CV</a><button class="secondary" :disabled="busy || !entry.source_hash" @click="edit(entry)">Review finding</button></div>
        <form v-if="editing?.cv_id === entry.cv_id" class="requirement-review-form" @submit.prevent="save">
          <label>Finding<select v-model="form.state" :disabled="busy"><option value="supported">Supporting evidence</option><option value="not_supported">Explicit evidence of a gap</option><option value="unknown">Insufficient evidence</option></select></label>
          <template v-if="form.state !== 'unknown'">
            <label>Source location<input v-model="form.location" required maxlength="150" :disabled="busy" /></label>
            <label>Exact saved CV excerpt<textarea v-model="form.quote" required maxlength="1500" rows="3" :disabled="busy"></textarea></label>
            <label v-if="criterion.kind === 'experience'">Years explicitly stated in this excerpt<input v-model="form.observed_years" required type="number" min="0" max="60" step="0.5" :disabled="busy" /></label>
          </template>
          <label>Review note<input v-model="form.reason" maxlength="600" :disabled="busy" /></label>
          <div class="actions"><button :disabled="busy">Save reviewed finding</button><button type="button" class="secondary" :disabled="busy" @click="editing = null">Cancel</button></div>
        </form>
      </article>
      <div class="actions"><button class="secondary" :disabled="busy || !page.offset" @click="emit('page', Math.max(0, page.offset - 10))">Previous</button><span>{{ page.offset + 1 }}–{{ Math.min(page.offset + 10, page.total) }} of {{ page.total }}</span><button class="secondary" :disabled="busy || page.offset + 10 >= page.total" @click="emit('page', page.offset + 10)">Next</button></div>
    </template>
  </DetailsDrawer>
</template>

<style scoped>
.requirement-evidence-entry { padding: 16px 0; border-bottom: 1px solid #d8e2ef; }
.requirement-evidence-entry header { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.requirement-evidence-entry h3 { margin: 0 auto 0 0; }
blockquote { margin: 12px 0; padding: 10px 14px; border-left: 3px solid #2456a6; background: #f5f8fc; white-space: pre-wrap; overflow-wrap: anywhere; }
.requirement-review-form { display: grid; gap: 10px; margin-top: 14px; }
</style>
