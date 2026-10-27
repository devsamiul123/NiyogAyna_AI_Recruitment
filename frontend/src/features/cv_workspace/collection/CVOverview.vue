<script setup>
import { computed, ref, watch } from 'vue'
import { request } from '../../../shared/services/api.js'
const props = defineProps({ cv: { type: Object, required: true }, match: Object, score: Object, jobId: String })
const categories = { personal_info: 'Personal information', skills: 'Skills', education: 'Education', experience: 'Experience', projects: 'Projects', certifications: 'Certifications', extracurricular: 'Extracurricular', others: 'Other information' }
const profile = computed(() => props.score?.result?.profile || props.cv.profile || {})
const contact = computed(() => savedContact.value || props.score?.contact || {})
const contactDraft = ref({}), saving = ref(false), contactError = ref(''), savedContact = ref(null)
watch(() => props.score?.contact, value => { savedContact.value = null; contactDraft.value = Object.fromEntries(['name', 'email', 'phone', 'address'].map(key => [key, value?.[key] || ''])) }, { immediate: true })
async function saveContact() {
  if (saving.value) return
  saving.value = true; contactError.value = ''
  try { savedContact.value = await request(`/cv-workspace/screening/jobs/${props.jobId}/files/${props.cv.id}/contact`, { method: 'PATCH', body: JSON.stringify(contactDraft.value) }) }
  catch (error) { contactError.value = error.message }
  finally { saving.value = false }
}
const percent = value => value === null || value === undefined ? '—' : Number(value).toFixed(1) + '%'
function summary(value) { return typeof value === 'string' ? value : Array.isArray(value) ? value.map(item => item.value).join('; ') : '' }
</script>
<template>
  <header class="cv-overview-header"><div><h2>{{ contact.name || cv.filename }}</h2><p class="muted">{{ cv.filename }}</p><p v-if="contact.email || contact.phone">{{ contact.email || 'Email not available' }} <span v-if="contact.phone">· {{ contact.phone }}</span></p></div><a class="button secondary" :href="'/api/v1/cv-workspace/jobs/' + jobId + '/files/' + cv.id + '/download'">Download CV</a></header>
  <div class="cv-overview-metrics">
    <div><small>Text extraction</small><strong>{{ cv.text_status === 'ready' ? 'Saved' : cv.text_status || 'Pending' }}</strong></div>
    <div><small>AI summary</small><strong>{{ cv.analysis_status === 'ready' ? 'Saved' : cv.analysis_status || 'Pending' }}</strong></div>
    <div><small>Semantic match</small><strong>{{ match?.stale ? 'Outdated' : match?.label || 'Not matched' }}</strong><small v-if="match">{{ percent(match.similarity) }} relevance</small></div>
    <div><small>CV score</small><strong>{{ score?.result?.total_score === undefined ? 'Not scored' : score.result.total_score.toFixed(1) + '/100' }}</strong></div>
  </div>
  <details v-if="score?.contact" class="cv-overview-section"><summary>Review invitation contact</summary><p v-if="contactError" class="notice error" role="alert">{{ contactError }}</p><p v-if="savedContact" role="status">Contact saved.</p><form @submit.prevent="saveContact"><label v-for="key in ['name', 'email', 'phone', 'address']" :key="key">{{ key }}<input v-model="contactDraft[key]" :type="key === 'email' ? 'email' : 'text'" :maxlength="key === 'address' ? 500 : key === 'email' ? 320 : key === 'phone' ? 80 : 200" :disabled="saving" /></label><button :disabled="saving">Save contact</button></form></details>
  <p v-if="cv.error_message" class="notice error">{{ cv.error_message }}</p>
  <p v-if="score?.stale || match?.stale" class="notice">Some findings refer to older job or CV content. Refresh the affected processing steps.</p>
  <section v-if="score?.result" class="cv-overview-section">
    <h3>Candidate strengths &amp; score</h3><p>{{ score.result.exceptional_highlight }}</p>
    <div v-for="(dimension, key) in score.result.dimensions" :key="key" class="cv-dimension-row"><span>{{ key.replaceAll('_', ' ') }}</span><progress :value="dimension.score || 0" max="100" :aria-label="key + ' score'"></progress><strong>{{ dimension.score ?? 'Not assessed' }}/100</strong></div>
    <details><summary>Scoring reasons &amp; CV evidence</summary><article v-for="(dimension, key) in score.result.dimensions" :key="key"><h4>{{ key.replaceAll('_', ' ') }}</h4><p>{{ dimension.reason }}</p><blockquote v-for="(evidence, index) in (Array.isArray(dimension.evidence) ? dimension.evidence : [dimension.evidence]).filter(Boolean)" :key="index">{{ evidence.quote || evidence }}</blockquote></article></details>
  </section>
  <div class="cv-overview-profile"><section v-for="(label, key) in categories" :key="key"><h3>{{ label }}</h3><p>{{ summary(profile[key]) || 'Not found in the saved CV information.' }}</p></section></div>
  <details v-if="match?.coverage?.length" class="cv-overview-section"><summary>Job requirement matches · {{ match.coverage.length }} requirements</summary><article v-for="(row, index) in match.coverage" :key="index"><h4>{{ row.requirement }}</h4><small>{{ row.location }} · {{ percent(row.similarity) }} similarity</small><blockquote>{{ row.quote }}</blockquote></article></details>
  <details v-if="cv.sections?.length" class="cv-overview-section"><summary>Full extracted text · {{ cv.sections.length }} sections</summary><article v-for="(section, index) in cv.sections" :key="index"><h4>{{ section.location }} <span v-if="section.method === 'ocr'" class="pill">OCR</span></h4><p class="cv-source-text">{{ section.text }}</p></article></details>
  <p class="muted">AI summaries and scores require review against the original CV. Missing details are not inferred.</p>
</template>
<style scoped>
.cv-overview-header { display: flex; justify-content: space-between; align-items: start; gap: 16px; }.cv-overview-header p { margin: 5px 0; font-size: 12px; }
.cv-overview-metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; margin: 18px 0; }.cv-overview-metrics > div { padding: 12px; border-radius: 8px; background: #f1f5f9; }.cv-overview-metrics small { display: block; color: #64748b; font-size: 11px; }.cv-overview-metrics strong { display: block; margin-top: 4px; font-size: 14px; }
.cv-overview-profile { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }.cv-overview-profile section, .cv-overview-section { padding: 14px; border: 1px solid #e2e8f0; border-radius: 8px; margin-bottom: 14px; min-width: 0; }.cv-overview-profile p { margin-bottom: 0; font-size: 12px; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }.cv-overview-profile h3, .cv-overview-section h3 { font-size: 14px; margin-top: 0; }
.cv-dimension-row { display: grid; grid-template-columns: 140px minmax(40px, 1fr) 80px; gap: 12px; align-items: center; font-size: 12px; margin: 10px 0; }.cv-dimension-row progress { width: 100%; height: 5px; }.cv-dimension-row strong { text-align: right; }.cv-overview-section summary { cursor: pointer; color: #2456a6; font-size: 12px; }.cv-source-text { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 12px; }
@media (max-width: 850px) { .cv-overview-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }.cv-overview-profile { grid-template-columns: 1fr; }.cv-dimension-row { grid-template-columns: 100px minmax(25px, 1fr) 65px; gap: 7px; font-size: 11px; } }
</style>
