<script setup>
import { computed, ref, watch } from 'vue'
import { useCandidateComparison } from '../../composables/useCandidateComparison.js'
import AssessmentDetails from './AssessmentDetails.vue'

const props = defineProps({ jobId: String, interviews: { type: Array, default: () => [] } })
const selected = ref([])
const opened = ref('')
const { result, busy, error, clear, compare } = useCandidateComparison()
const eligible = computed(() => props.interviews.filter(row => row.assessment_id))
const selectedCandidates = computed(() => new Set(props.interviews.filter(row => selected.value.includes(row.interview_id)).map(row => row.candidate_id)))
watch(() => props.jobId, () => { selected.value = []; opened.value = ''; clear() })
watch(selected, () => { opened.value = ''; clear() })
const label = value => value.replaceAll('_', ' ')
</script>

<template>
  <section v-if="jobId" class="panel assessment-comparison">
    <details><summary><strong>Compare candidates</strong> <span class="muted">Choose 2-4 saved assessments from this job</span></summary>
      <p v-if="!eligible.length" class="muted">Save candidate assessments first, then refresh the round list.</p>
      <div class="assessment-choice-list"><label v-for="row in eligible" :key="row.interview_id"><input v-model="selected" type="checkbox" :value="row.interview_id" :disabled="!selected.includes(row.interview_id) && (selected.length >= 4 || selectedCandidates.has(row.candidate_id))"><span>{{ row.name }} · {{ new Date(row.scheduled_at).toLocaleString() }}{{ row.synthetic ? ' · Dummy' : '' }}</span></label></div>
      <div class="actions"><button type="button" :disabled="selected.length < 2 || busy" @click="compare(jobId, selected)">{{ busy ? 'Comparing…' : 'Compare selected' }}</button><button type="button" class="secondary" @click="selected = []">Clear</button></div>
    </details>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <template v-if="result"><p class="muted">{{ result.note }}</p><p v-if="result.model_warning" class="notice">{{ result.model_warning }}</p>
      <div class="assessment-table-scroll" tabindex="0" role="region" aria-label="Candidate comparison"><table class="assessment-table"><thead><tr><th scope="col">Evidence component</th><th v-for="row in result.candidates" :key="row.id" scope="col">{{ row.result.candidate.name }}<small>{{ row.result.interview.synthetic ? 'Dummy interview' : 'Interview round' }} · {{ new Date(row.result.interview.scheduled_at).toLocaleDateString() }}</small></th></tr></thead><tbody>
        <tr><th scope="row">Suitability position</th><td v-for="row in result.candidates" :key="row.id">{{ row.result.position }}</td></tr>
        <tr><th scope="row">Weighted CV score</th><td v-for="row in result.candidates" :key="row.id"><strong>{{ row.result.cv_score.total_score }}/100</strong><small>{{ row.result.cv_model.provider }} / {{ row.result.cv_model.model }}</small></td></tr>
        <tr v-for="key in ['technical_skills', 'relevant_experience', 'qualifications']" :key="key"><th scope="row">CV {{ label(key) }}</th><td v-for="row in result.candidates" :key="row.id">{{ row.result.cv_score.dimensions[key]?.score ?? 'Not assessed' }}</td></tr>
        <tr v-for="key in ['relevance', 'accuracy', 'completeness', 'clarity']" :key="key"><th scope="row">Answer {{ key }}</th><td v-for="row in result.candidates" :key="row.id">{{ row.result.qa_dimensions[key] ?? 'Not assessed' }}</td></tr>
        <tr><th scope="row">Strengths</th><td v-for="row in result.candidates" :key="row.id"><p v-for="(item, index) in row.result.strengths" :key="index">{{ item.title }}: {{ item.reason }}</p></td></tr>
        <tr><th scope="row">Requirement coverage</th><td v-for="row in result.candidates" :key="row.id"><p v-for="(item, index) in row.result.coverage" :key="index">{{ item.status }}: {{ item.requirement }}</p></td></tr>
        <tr><th scope="row">Verification gaps</th><td v-for="row in result.candidates" :key="row.id"><p v-for="(item, index) in row.result.gaps" :key="index">{{ item.title }}: {{ item.reason }}</p><p v-for="warning in row.result.warnings" :key="warning">{{ warning }}</p></td></tr>
        <tr><th scope="row">Source evidence</th><td v-for="row in result.candidates" :key="row.id"><button type="button" class="secondary" @click="opened = opened === row.id ? '' : row.id">{{ opened === row.id ? 'Close evidence' : 'Inspect full assessment' }}</button></td></tr>
      </tbody></table></div>
      <template v-for="row in result.candidates" :key="row.id"><AssessmentDetails v-if="opened === row.id" :result="row.result" /></template>
    </template>
  </section>
</template>
