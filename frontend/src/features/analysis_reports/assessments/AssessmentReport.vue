<script setup>
import { onUnmounted, watch } from 'vue'
import { useAssessments } from './useAssessments.js'
import AssessmentDetails from './AssessmentDetails.vue'
import './assessments.css'
const props = defineProps({ interviewId: String, refreshKey: Number })
const { workspace, loading, error, load } = useAssessments()
watch(() => props.interviewId, () => load(props.interviewId), { immediate: true })
watch(() => props.refreshKey, () => load(props.interviewId, true))
onUnmounted(() => load(''))
</script>
<template>
  <section class="panel assessment-report-summary">
    <div class="assessment-heading">
      <div><h3>Assessment &amp; report</h3><p class="muted">The final step combines current CV and interview evidence.</p></div>
      <span v-if="workspace?.saved" class="pill">{{ workspace.saved.stale ? 'Outdated' : 'Report ready' }}</span>
    </div>
    <p v-if="loading" class="muted" role="status">Loading assessment...</p>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="workspace?.error" class="notice">{{ workspace.error }}</p>
    <template v-if="workspace?.saved">
      <p><strong>{{ workspace.saved.result.position }}</strong></p>
      <div class="assessment-report-counts"><span>{{ workspace.saved.result.strengths.length }} strengths</span><span>{{ workspace.saved.result.gaps.length }} gaps to review</span><span>CV score {{ workspace.saved.result.cv_score.total_score }}/100</span></div>
      <p v-if="workspace.saved.stale" class="notice">Sources changed. Resume analysis to refresh the saved report.</p>
      <div v-else class="actions">
        <a class="button secondary" :href="'/api/v1/analysis-reports/assessments/interviews/' + interviewId + '/report'" target="_blank" rel="noopener">Open printable report</a>
        <a class="button secondary" :href="'/api/v1/analysis-reports/assessments/interviews/' + interviewId + '/report?download=true'">Download HTML</a>
      </div>
      <details><summary>Full assessment &amp; evidence</summary><AssessmentDetails :result="workspace.saved.result" /></details>
    </template>
    <p v-else-if="!loading && !workspace?.error" class="muted">Run analysis to save the assessment and report when prerequisites are ready.</p>
  </section>
</template>
<style scoped>
.assessment-report-summary { margin-top: 16px; }.assessment-report-summary h3 { margin: 0; font-size: 15px; }
.assessment-report-counts { display: flex; flex-wrap: wrap; gap: 10px; font-size: 12px; margin-bottom: 14px; }.assessment-report-counts span { background: #f1f5f9; border-radius: 6px; padding: 6px 10px; }
.assessment-report-summary details { margin-top: 14px; }.assessment-report-summary summary { cursor: pointer; font-size: 12px; color: #2456a6; }
</style>
