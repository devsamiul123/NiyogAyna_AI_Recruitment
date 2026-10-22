<script setup>
import { computed } from 'vue'
import QAResults from './QAResults.vue'
import ClaimResults from './ClaimResults.vue'
import ScoreResults from './ScoreResults.vue'
import QualityResults from './QualityResults.vue'

const props = defineProps({ workspace: { type: Object, required: true } })
const rows = computed(() => Object.fromEntries(props.workspace.analyses.map(row => [row.kind, row])))
const labels = { qa: 'Question and answer analysis', claims: 'CV claim verification', scores: 'Interview scoring', quality: 'Interview quality' }
const components = { qa: QAResults, claims: ClaimResults, scores: ScoreResults, quality: QualityResults }
const dimensions = { technical_skill: 'Technical skill', communication: 'Communication', problem_solving: 'Problem solving', response_relevance: 'Relevance', demonstrated_experience: 'Experience', job_alignment: 'Job alignment' }
const score = value => value === null || value === undefined ? 'Not assessed' : value + '/100'
const claims = computed(() => rows.value.claims?.result?.claims || [])
</script>
<template>
  <div class="interview-summary-grid">
    <section v-for="(label, kind) in labels" :key="kind" class="interview-summary-card">
      <header><h3>{{ label }}</h3><span class="pill">{{ rows[kind]?.stale ? 'Outdated' : rows[kind]?.status || 'Not started' }}</span></header>
      <template v-if="rows[kind]?.result">
        <p>{{ rows[kind].result.summary || 'Saved findings are available below.' }}</p>
        <div v-if="kind === 'qa'" class="summary-metrics">
          <span><strong>{{ rows.qa.result.pairs?.length || 0 }}</strong> questions</span>
          <span><strong>{{ rows.qa.result.coverage?.filter(item => item.status === 'explored').length || 0 }}</strong> requirements explored</span>
          <span><strong>{{ rows.qa.result.coverage?.filter(item => item.status !== 'explored').length || 0 }}</strong> gaps</span>
        </div>
        <p v-if="kind === 'qa' && rows.qa.result.conversation_status && rows.qa.result.conversation_status !== 'interview'" class="notice">{{ rows.qa.result.conversation_reason || 'Insufficient interview evidence.' }}</p>
        <div v-if="kind === 'claims'" class="summary-metrics"><span v-for="status in ['supported', 'contradiction', 'unsupported', 'undiscussed']" :key="status"><strong>{{ claims.filter(item => item.status === status).length }}</strong> {{ status }}</span></div>
        <template v-if="kind === 'scores'">
          <strong class="summary-overall-score">{{ score(rows.scores.result.overall_score) }}</strong>
          <div class="summary-score-list"><div v-for="(name, key) in dimensions" :key="key"><span>{{ name }}</span><progress :value="rows.scores.result[key]?.score || 0" max="100" :aria-label="name + ' score'"></progress><strong>{{ score(rows.scores.result[key]?.score) }}</strong></div></div>
        </template>
        <div v-if="kind === 'quality'" class="summary-metrics"><span><strong>{{ rows.quality.result.coverage?.filter(item => item.status === 'explored').length || 0 }}</strong> areas explored</span><span><strong>{{ rows.quality.result.speaking_balance?.word_share?.candidate ?? '—' }}%</strong> candidate word share</span><span><strong>{{ rows.quality.result.improvements?.length || 0 }}</strong> suggested improvements</span></div>
      </template>
      <p v-else class="muted">{{ rows[kind]?.error_message || (rows[kind] ? 'This step is ' + rows[kind].status + '.' : 'No saved findings yet. Run interview analysis from the list.') }}</p>
      <p v-if="rows[kind]?.stale" class="notice">Sources changed. Resume this interview to refresh its findings.</p>
      <progress v-if="rows[kind] && ['queued', 'running', 'retry_wait'].includes(rows[kind].status)" :value="rows[kind].progress" max="100" :aria-label="label + ' progress'"></progress>
      <details v-if="rows[kind]?.result && rows[kind]?.source" class="interview-evidence-detail"><summary>Detailed findings &amp; evidence</summary><component :is="components[kind]" :result="rows[kind].result" :source="rows[kind].source" /></details>
    </section>
  </div>
  <p class="muted summary-review-note">AI findings support review. Missing evidence remains unassessed; scores are not an automatic hiring decision.</p>
</template>
<style scoped>
.interview-summary-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-top: 16px; align-items: start; }
.interview-summary-card { border: 1px solid #e2e8f0; border-radius: 10px; padding: 16px; background: #fff; min-width: 0; }
.interview-summary-card header { display: flex; align-items: start; justify-content: space-between; gap: 10px; }.interview-summary-card h3 { font-size: 14px; margin: 0; }
.interview-summary-card > p { font-size: 12px; line-height: 1.55; }.summary-metrics { display: flex; gap: 8px; flex-wrap: wrap; }.summary-metrics span { padding: 6px 8px; border-radius: 6px; background: #f1f5f9; font-size: 11px; }
.summary-metrics strong { color: #172d50; }.summary-overall-score { display: block; font-size: 24px; color: #0f766e; margin: 10px 0; }
.summary-score-list { display: grid; gap: 8px; }.summary-score-list > div { display: grid; grid-template-columns: 105px minmax(25px, 1fr) 80px; align-items: center; gap: 8px; font-size: 11px; }.summary-score-list progress { width: 100%; height: 5px; }.summary-score-list strong { text-align: right; }
.interview-evidence-detail { margin-top: 14px; border-top: 1px solid #edf2f8; padding-top: 10px; }.interview-evidence-detail > summary { font-size: 12px; cursor: pointer; color: #2456a6; }.summary-review-note { font-size: 12px; margin-top: 14px; }
@media (max-width: 1000px) { .interview-summary-grid { grid-template-columns: 1fr; } }
</style>
