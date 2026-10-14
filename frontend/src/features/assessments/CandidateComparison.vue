<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useCandidateComparison } from '../../composables/useCandidateComparison.js'
import AssessmentDetails from './AssessmentDetails.vue'

const props = defineProps({ jobId: String, interviews: { type: Array, default: () => [] } })
const selected = ref([]),
  opened = ref(''),
  search = ref('')
const { result, busy, error, clear, compare } = useCandidateComparison()
const eligible = computed(() => props.interviews.filter((row) => row.assessment_id))
const visible = computed(() =>
  eligible.value.filter((row) => row.name.toLowerCase().includes(search.value.trim().toLowerCase())),
)
const selectedCandidates = computed(
  () =>
    new Set(
      eligible.value
        .filter((row) => selected.value.includes(row.interview_id))
        .map((row) => row.candidate_id),
    ),
)
const latest = computed(() => {
  const candidates = new Set()
  return [...eligible.value]
    .sort((a, b) => Date.parse(b.scheduled_at) - Date.parse(a.scheduled_at))
    .filter((row) => {
      if (candidates.has(row.candidate_id)) return false
      candidates.add(row.candidate_id)
      return true
    })
    .map((row) => row.interview_id)
})
watch(
  () => props.jobId,
  () => {
    selected.value = []
    opened.value = ''
    search.value = ''
    clear()
  },
)
watch(
  () => eligible.value.map((row) => `${row.interview_id}:${row.assessment_id}`).join('|'),
  () => {
    selected.value = selected.value.filter((id) => eligible.value.some((row) => row.interview_id === id))
    clear()
  },
)
watch(selected, () => {
  opened.value = ''
  clear()
})
async function compareAll() {
  selected.value = [...latest.value]
  await nextTick()
  await compare(props.jobId, selected.value)
}
const label = (value) => value.replaceAll('_', ' ')
const coverage = (value) =>
  `${value.filter((row) => row.status === 'explored').length}/${value.length} explored`
</script>

<template>
  <section v-if="jobId" class="panel assessment-comparison">
    <div class="assessment-heading">
      <div>
        <h2>Compare candidates</h2>
        <p class="muted">
          Compare all saved candidates or choose a selection. One current completed round per candidate; dummy
          and real rounds can be combined.
        </p>
      </div>
      <button type="button" :disabled="latest.length < 2 || busy" @click="compareAll">
        {{ busy ? 'Comparing...' : 'Compare all candidates (' + latest.length + ')' }}
      </button>
    </div>
    <details>
      <summary>Choose rounds · {{ selected.length }} selected</summary>
      <p v-if="!eligible.length" class="muted">Save current candidate assessments first.</p>
      <div class="actions comparison-selection">
        <label
          >Find candidate<input v-model="search" type="search" placeholder="Search saved candidates"
        /></label>
        <button
          type="button"
          class="secondary"
          :disabled="busy || !latest.length"
          @click="selected = [...latest]"
        >
          Select all candidates
        </button>
        <button type="button" class="secondary" :disabled="busy" @click="selected = []">Clear</button>
      </div>
      <p class="muted">
        Select all uses the latest saved round for each candidate. Choose a different round here if needed;
        update outdated assessments before comparing.
      </p>
      <div class="assessment-choice-list">
        <label v-for="row in visible" :key="row.interview_id">
          <input
            v-model="selected"
            type="checkbox"
            :value="row.interview_id"
            :disabled="
              busy || (!selected.includes(row.interview_id) && selectedCandidates.has(row.candidate_id))
            "
          />
          <span
            >{{ row.name }} · {{ new Date(row.scheduled_at).toLocaleString()
            }}{{ row.synthetic ? ' · Dummy' : '' }}</span
          >
        </label>
      </div>
      <button type="button" :disabled="selected.length < 2 || busy" @click="compare(jobId, selected)">
        Compare selected ({{ selected.length }})
      </button>
    </details>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <template v-if="result">
      <p class="muted">{{ result.note }}</p>
      <p v-if="result.model_warning" class="notice">{{ result.model_warning }}</p>
      <p v-if="result.synthetic_warning" class="notice">{{ result.synthetic_warning }}</p>
      <div class="assessment-table-scroll" tabindex="0" role="region" aria-label="Candidate comparison">
        <table class="assessment-table comparison-candidates">
          <thead>
            <tr>
              <th scope="col">Candidate</th>
              <th scope="col">CV score</th>
              <th v-for="key in ['relevance', 'accuracy', 'completeness', 'clarity']" :key="key" scope="col">
                {{ label(key) }}
              </th>
              <th scope="col">Strengths &amp; gaps</th>
              <th scope="col">Coverage</th>
              <th scope="col">Evidence</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in result.candidates" :key="row.id">
              <th scope="row">
                {{ row.result.candidate.name
                }}<small
                  >{{ row.result.interview.synthetic ? 'Dummy interview' : 'Real interview' }} ·
                  {{ new Date(row.result.interview.scheduled_at).toLocaleDateString() }}</small
                ><small>{{ row.result.position }}</small>
              </th>
              <td>
                <strong>{{ row.result.cv_score.total_score }}/100</strong
                ><small>{{ row.result.cv_model.provider }} / {{ row.result.cv_model.model }}</small>
                <details>
                  <summary>Dimensions</summary>
                  <small
                    v-for="key in ['technical_skills', 'relevant_experience', 'qualifications']"
                    :key="key"
                    >{{ label(key) }}:
                    {{ row.result.cv_score.dimensions[key]?.score ?? 'Not assessed' }}</small
                  >
                </details>
              </td>
              <td v-for="key in ['relevance', 'accuracy', 'completeness', 'clarity']" :key="key">
                {{ row.result.qa_dimensions[key] ?? 'Not assessed' }}
              </td>
              <td>
                <p v-for="(item, index) in row.result.strengths.slice(0, 2)" :key="'strength-' + index">
                  {{ item.title }}
                </p>
                <small v-for="(item, index) in row.result.gaps.slice(0, 2)" :key="'gap-' + index">{{
                  item.title
                }}</small
                ><small
                  >{{ row.result.strengths.length }} strengths · {{ row.result.gaps.length }} gaps</small
                >
              </td>
              <td>{{ coverage(row.result.coverage) }}</td>
              <td>
                <button type="button" class="secondary" @click="opened = opened === row.id ? '' : row.id">
                  {{ opened === row.id ? 'Close evidence' : 'Inspect assessment' }}
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <template v-for="row in result.candidates" :key="row.id"
        ><AssessmentDetails v-if="opened === row.id" :result="row.result"
      /></template>
    </template>
  </section>
</template>

<style scoped>
.comparison-selection {
  margin: 12px 0;
}
.assessment-heading h2,
.assessment-heading p {
  margin: 0 0 6px;
}
.comparison-candidates td,
.comparison-candidates th {
  min-width: 90px;
}
.comparison-candidates th:first-child {
  min-width: 180px;
}
.comparison-candidates td p {
  margin: 0 0 5px;
}
.comparison-candidates tbody th {
  position: sticky;
  left: 0;
}
.comparison-candidates thead th {
  z-index: 1;
}
.comparison-candidates thead th:first-child {
  left: 0;
  z-index: 2;
}
</style>
