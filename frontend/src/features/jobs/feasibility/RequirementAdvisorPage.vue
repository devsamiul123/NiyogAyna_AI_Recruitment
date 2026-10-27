<script setup>
import { computed, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAISelection } from '../../../shared/ai/useAISelection.js'
import WorkflowProgress from '../../../shared/components/WorkflowProgress.vue'
import RequirementEvidenceDrawer from './RequirementEvidenceDrawer.vue'
import { useRequirementAdvisor } from './useRequirementAdvisor.js'
import { storeRequirementReview } from './reviewDrafts.js'
import { appendScenarioChange } from './scenarioChanges.js'
import './feasibility.css'

const route = useRoute(), router = useRouter(), ai = useAISelection(), advisor = useRequirementAdvisor()
const { workspace, loading, busy, error, connectionError, evidence } = advisor
const criteria = ref([]), drawerOpen = ref(false), inspected = ref(null), changes = ref([])
const draftNotice = ref(''), draftWarnings = ref([])
const draft = reactive({ criterion_id: '', action: 'make_desirable', minimum_years: 0 })
let criteriaKey = ''
watch(() => route.params.jobId, id => {
  drawerOpen.value = false; inspected.value = null; changes.value = []
  draftNotice.value = ''; draftWarnings.value = []
  advisor.load(id)
}, { immediate: true })
watch(() => workspace.value, data => {
  if (!data) return
  const key = data.job.id + ':' + (data.configuration?.revision || 0)
  if (key !== criteriaKey) {
    criteria.value = JSON.parse(JSON.stringify(data.configuration?.criteria || []))
    criteriaKey = key
    changes.value = []
  }
})
onUnmounted(advisor.stop)
const dirty = computed(() => JSON.stringify(criteria.value) !== JSON.stringify(workspace.value?.configuration?.criteria || []))
const confirmed = computed(() => Boolean(workspace.value?.configuration && !workspace.value.configuration.stale && !dirty.value))
const ready = computed(() => workspace.value?.readiness || {})
const currentRun = computed(() => workspace.value?.history.find(row => row.status === 'succeeded' && !row.stale))
const report = computed(() => currentRun.value?.result)
const editable = computed(() => criteria.value.filter(row => row.required && !row.locked))
const availableCriteria = computed(() => editable.value.filter(row => !changes.value.some(change => change.criterion_id === row.id)))
const selectedCriterion = computed(() => editable.value.find(row => row.id === draft.criterion_id))
watch(selectedCriterion, () => { draft.action = 'make_desirable'; draft.minimum_years = 0 })
const canAnalyze = computed(() => confirmed.value && ready.value.evidence_ready > 0 && !ready.value.active && !busy.value)
const steps = computed(() => [
  { id: 'requirements', label: 'Confirm requirements', total: criteria.value.length || 1, done: confirmed.value ? criteria.value.length : 0 },
  { id: 'evidence', label: 'Build CV evidence', total: ready.value.total || 0, done: ready.value.evidence_ready || 0, failed: ready.value.failed || 0, running: Boolean(ready.value.active) },
  { id: 'analysis', label: 'Analyze applicant pool', total: 1, done: report.value ? 1 : 0, running: busy.value === 'analyze' },
])
function addCriterion() {
  criteria.value.push({ id: 'r-' + crypto.randomUUID(), label: '', source_text: '', kind: 'skill', required: true, locked: false, minimum_years: null })
}
async function draftFromJob() {
  draftNotice.value = ''; draftWarnings.value = []
  const result = await advisor.draftRequirements(ai.selection())
  if (!result) return
  draftWarnings.value = result.warnings || []
  if (result.criteria.length) {
    criteria.value = result.criteria
    changes.value = []
    draftNotice.value = 'AI draft ready. Review the qualifications and mandatory settings, then save requirements.'
  }
}
function changeKind(row) { row.minimum_years = row.kind === 'experience' ? 1 : null }
function addChange() {
  try {
    changes.value = appendScenarioChange(criteria.value, changes.value, draft.criterion_id, draft.action, draft.minimum_years)
    draft.criterion_id = ''
    error.value = ''
  } catch (exception) {
    error.value = exception.message
  }
}
async function inspect(id, offset = 0) {
  inspected.value = criteria.value.find(row => row.id === id)
  drawerOpen.value = true
  await advisor.inspect(id, offset)
}
async function review(cvId, payload) {
  if (await advisor.review(cvId, payload)) await inspect(payload.criterion_id)
}
function reviewJob(scenario) {
  storeRequirementReview(workspace.value.job, scenario)
  router.push('/jobs/' + workspace.value.job.id + '/edit')
}
function label(id) { return criteria.value.find(row => row.id === id)?.label || id }
</script>

<template>
  <div class="requirement-advisor">
    <header class="page-header"><div><RouterLink :to="'/jobs/' + route.params.jobId" class="jobs-back">← Back to job description</RouterLink><p class="eyebrow">APPLICANT POOL INSIGHTS</p><h1>Job Requirement Feasibility Advisor</h1><p class="muted">Find requirement bottlenecks in your saved applicants and review small changes with their supporting evidence.</p></div></header>
    <p v-if="loading" class="notice" role="status">Loading requirement workspace…</p>
    <p v-if="error || connectionError" class="notice error" role="alert">{{ error || connectionError }}</p>
    <button v-if="!workspace && !loading && connectionError" class="secondary" @click="advisor.refresh">Retry loading workspace</button>
    <template v-if="workspace">
      <section class="panel advisor-context"><div><h2>{{ workspace.job.title }}</h2><small>Saved JD version {{ workspace.job.current_version }}</small></div><button class="secondary" :disabled="Boolean(busy)" @click="advisor.refresh">Refresh</button></section>
      <WorkflowProgress :steps="steps" label="Requirement advisor steps" />
      <section class="panel advisor-requirements">
        <div class="advisor-heading"><div><h2>1. Confirm the requirements</h2><p class="muted">Draft candidate qualifications with AI or add them manually. Review before saving.</p></div><button class="secondary" :disabled="Boolean(busy) || !ai.ready.value" :aria-busy="busy === 'draft'" @click="draftFromJob">{{ busy === 'draft' ? 'Drafting with AI…' : 'Draft from JD' }}</button></div>
        <p v-if="draftNotice" class="notice" role="status">{{ draftNotice }}</p>
        <p v-for="warning in draftWarnings" :key="warning" class="notice" role="status">{{ warning }}</p>
        <p v-if="workspace.configuration?.stale" class="notice">The JD changed. Review the excerpts and confirm requirements for this version.</p>
        <details :open="!confirmed" class="advisor-definitions"><summary>{{ confirmed ? criteria.length + ' confirmed requirements · Review or edit' : 'Review requirement definitions' }}</summary>
        <details class="advisor-jd-source"><summary>Read saved job description</summary><pre>{{ workspace.job.description }}</pre></details>
        <form @submit.prevent="advisor.save(criteria)">
          <fieldset :disabled="Boolean(busy)">
            <article v-for="(row, index) in criteria" :key="row.id" class="advisor-criterion">
              <div class="advisor-criterion-heading"><strong>Requirement {{ index + 1 }}</strong><button type="button" class="text-button" @click="criteria.splice(index, 1)">Remove</button></div>
              <div class="advisor-form-grid"><label :for="'requirement-label-' + index">Requirement<input :id="'requirement-label-' + index" v-model="row.label" required minlength="3" maxlength="200" /></label><label :for="'requirement-kind-' + index">Type<select :id="'requirement-kind-' + index" v-model="row.kind" @change="changeKind(row)"><option value="skill">Skill</option><option value="experience">Experience</option><option value="qualification">Qualification</option></select></label><label v-if="row.kind === 'experience'" :for="'requirement-years-' + index">Minimum years<input :id="'requirement-years-' + index" v-model.number="row.minimum_years" required type="number" min="0" max="60" step="0.5" /></label></div>
              <label :for="'requirement-source-' + index">Exact JD excerpt<textarea :id="'requirement-source-' + index" v-model="row.source_text" required minlength="3" maxlength="1000" rows="2"></textarea></label>
              <div class="advisor-flags"><label><input v-model="row.required" type="checkbox" @change="!row.required && (row.locked = false)" /> Mandatory</label><label><input v-model="row.locked" type="checkbox" @change="row.locked && (row.required = true)" /> Locked essential</label></div>
            </article>
            <div class="actions"><button type="button" class="secondary" :disabled="criteria.length >= 10" @click="addCriterion">Add requirement</button><button :disabled="!criteria.length || !criteria.some(row => row.required) || (!dirty && !workspace.configuration?.stale)">{{ busy === 'save' ? 'Saving…' : 'Save requirements' }}</button><span v-if="dirty" class="muted">Unsaved requirement changes</span></div>
          </fieldset>
        </form>
        </details>
      </section>
      <section class="panel"><div class="advisor-heading"><div><h2>2. Build the evidence</h2><p class="muted">Only CVs with extracted text are included. Current evidence is reused; missing statements remain unknown.</p></div><RouterLink :to="'/cv-workspace/' + workspace.job.id" class="button secondary">Open CV collection</RouterLink></div>
        <div class="advisor-stats"><div><strong>{{ ready.total || 0 }}</strong><span>CVs in pool</span></div><div><strong>{{ ready.text_ready || 0 }}</strong><span>Text ready</span></div><div><strong>{{ ready.evidence_ready || 0 }}</strong><span>Current evidence</span></div><div><strong>{{ ready.active || 0 }}</strong><span>Processing</span></div><div><strong>{{ (ready.failed || 0) + (ready.outdated || 0) }}</strong><span>Needs review</span></div></div>
        <p v-if="!ready.total" class="muted">No extracted CVs available. Extract CV text in Applied Jobs to include applicants here.</p>
        <p v-if="confirmed && !ai.ready.value" class="muted">Choose an available text model in the sidebar to build evidence.</p>
        <div class="actions"><button :disabled="Boolean(busy) || !confirmed || !ai.ready.value || !ready.text_ready || Boolean(ready.active)" @click="advisor.build(ai.selection())">{{ busy === 'evidence' ? 'Queuing…' : 'Build evidence' }}</button><button v-if="ready.failed" class="secondary" :disabled="Boolean(busy) || !confirmed || !ai.ready.value" @click="advisor.build(ai.selection(), true)">Retry failed evidence</button><button v-if="ready.active" class="secondary" :disabled="Boolean(busy)" @click="advisor.cancelEvidence">Cancel pending evidence</button></div>
      </section>
      <section class="panel"><div class="advisor-heading"><div><h2>3. Review the applicant pool</h2><p class="muted">Counts describe documented evidence under the confirmed requirements. They do not establish ability or predict the wider labour market.</p></div><button :disabled="!canAnalyze" @click="advisor.analyze()">{{ busy === 'analyze' ? 'Analyzing…' : 'Analyze pool' }}</button></div>
        <p v-if="workspace.history.some(row => row.stale) && !report" class="notice">Saved analysis is outdated. Analyze again after confirming current requirements and evidence.</p>
        <p v-if="!report" class="muted">Confirm requirements, build evidence, then analyze to reveal requirement coverage.</p>
        <template v-if="report">
          <div class="advisor-stats advisor-baseline"><div><strong>{{ report.pool.baseline.evidence_supported }}</strong><span>All mandatory criteria supported</span></div><div><strong>{{ report.pool.baseline.explicit_gap }}</strong><span>Explicit evidence of a gap</span></div><div><strong>{{ report.pool.baseline.unresolved }}</strong><span>Unresolved evidence</span></div></div>
          <p v-for="warning in report.pool.warnings.slice(1)" :key="warning" class="notice">{{ warning }}</p>
          <div class="advisor-coverage"><h3>Requirement coverage</h3><div class="table-scroll"><table class="data-table"><thead><tr><th>Requirement</th><th>Supported</th><th>Gap</th><th>Unknown</th><th>Source</th></tr></thead><tbody><tr v-for="row in report.findings.coverage" :key="row.criterion_id"><td>{{ row.label }} <span v-if="row.locked" class="pill">Essential</span><small v-if="!row.required">Desirable</small></td><td>{{ row.supported }}</td><td>{{ row.not_supported }}</td><td>{{ row.unknown }}</td><td><button class="secondary" :disabled="Boolean(busy) || dirty" @click="inspect(row.criterion_id)">Evidence</button></td></tr></tbody></table></div></div>
          <details class="advisor-calculation"><summary>Calculation details</summary><p>JD version {{ report.pool.job_version }} · requirement revision {{ report.pool.requirement_revision }} · snapshot {{ report.pool.snapshot_hash.slice(0, 12) }}</p><ul><li v-for="(entry, index) in currentRun.trace" :key="index">{{ entry.tool || 'MCP tool discovery' }} · {{ entry.success ? 'Completed' : 'Failed' }}<template v-if="entry.duration_ms != null"> · {{ entry.duration_ms }} ms</template></li></ul></details>
        </template>
      </section>
      <section v-if="confirmed" class="panel"><h2>Explore your own change</h2><p class="muted">Make any unlocked requirements desirable, keeping at least one mandatory. Saved requirements and scores stay unchanged.</p>
        <div class="advisor-form-grid">
          <label for="scenario-requirement">Requirement<select id="scenario-requirement" v-model="draft.criterion_id" :disabled="Boolean(busy) || !availableCriteria.length"><option value="">Select an unlocked criterion</option><option v-for="row in availableCriteria" :key="row.id" :value="row.id">{{ row.label }}</option></select></label>
          <label v-if="selectedCriterion?.kind === 'experience'" class="advisor-experience-option"><input type="checkbox" :checked="draft.action === 'lower_experience'" :disabled="Boolean(busy)" @change="draft.action = $event.target.checked ? 'lower_experience' : 'make_desirable'" /> Lower experience instead</label>
          <label v-if="selectedCriterion?.kind === 'experience' && draft.action === 'lower_experience'" for="scenario-years">Proposed years<input id="scenario-years" v-model.number="draft.minimum_years" type="number" min="0" :max="selectedCriterion.minimum_years" step="0.5" :disabled="Boolean(busy)" /></label>
          <button class="secondary" :disabled="Boolean(busy) || !selectedCriterion" @click="addChange">{{ draft.action === 'lower_experience' ? 'Add lower threshold' : 'Mark as desirable' }}</button>
        </div>
        <ul class="advisor-change-list"><li v-for="(change, index) in changes" :key="change.criterion_id">{{ label(change.criterion_id) }}: {{ change.action === 'make_desirable' ? 'make desirable' : 'minimum ' + change.minimum_years + ' years' }} <button class="text-button" :disabled="Boolean(busy)" @click="changes.splice(index, 1)">Remove</button></li></ul>
        <button :disabled="!canAnalyze || !changes.length" @click="advisor.analyze(changes)">Simulate changes</button>
        <article v-if="report?.simulation" class="advisor-scenario"><strong>{{ report.simulation.description }}</strong><p>{{ report.simulation.counts.evidence_supported }} evidence-supported CVs ({{ report.simulation.additional_supported >= 0 ? '+' : '' }}{{ report.simulation.additional_supported }}) · {{ report.simulation.counts.unresolved }} unresolved</p><button class="secondary" :disabled="Boolean(busy) || dirty" @click="reviewJob(report.simulation)">Review JD change</button></article>
      </section>
      <details v-if="workspace.history.length" class="panel"><summary>Analysis history ({{ workspace.history.length }})</summary><article v-for="run in workspace.history" :key="run.id" class="advisor-history"><strong>{{ run.status }} <span v-if="run.stale" class="pill">Outdated</span></strong><small>{{ new Date(run.created_at).toLocaleString() }}</small><p v-if="run.error_message" class="text-error">{{ run.error_message }}</p></article></details>
    </template>
    <RequirementEvidenceDrawer :open="drawerOpen" :page="evidence" :criterion="inspected" :job-id="route.params.jobId" :loading="busy === 'inspect'" :busy="Boolean(busy)" :error="error" @close="drawerOpen = false" @page="offset => inspect(inspected.id, offset)" @review="review" />
  </div>
</template>
