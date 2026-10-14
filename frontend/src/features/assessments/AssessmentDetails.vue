<script setup>
import EvidenceLinks from '../post_interview/EvidenceLinks.vue'
import ClaimResults from '../post_interview/ClaimResults.vue'
import QualityResults from '../post_interview/QualityResults.vue'
import QAResults from '../post_interview/QAResults.vue'
defineProps({ result: { type: Object, required: true } })
const label = (value) => value.replaceAll('_', ' ')
</script>

<template>
  <article class="assessment-details">
    <header class="assessment-heading"><div><p class="eyebrow">CONSOLIDATED ASSESSMENT <span v-if="result.interview.synthetic">/ DUMMY DATA</span></p><h2>{{ result.candidate.name }}</h2><p class="muted">{{ result.job.title }} · Job version {{ result.job.version }} · {{ new Date(result.interview.scheduled_at).toLocaleString() }}</p></div><span class="pill">{{ result.position }}</span></header>
    <p>{{ result.position_reason }}</p>
    <div class="assessment-metrics">
      <section class="panel"><h3>CV evidence</h3><strong class="assessment-number">{{ result.cv_score.total_score }}<small>/100</small></strong><p class="muted">{{ result.cv_model.provider }} / {{ result.cv_model.model }}</p><p><a :href="'/api/v1/cvs/jobs/' + result.job.id + '/files/' + result.cv.id + '/download'">{{ result.cv.filename }}</a></p><div v-for="(value, key) in result.cv_score.dimensions" :key="key" class="assessment-rating"><span>{{ label(key) }}</span><strong>{{ value.score }} <small>({{ value.weight }}% weight)</small></strong></div></section>
      <section class="panel"><h3>Interview answers</h3><p>{{ result.qa_summary }}</p><div v-for="(value, key) in result.qa_dimensions" :key="key" class="assessment-rating"><span>{{ label(key) }}</span><strong>{{ value ?? 'Not assessed' }}</strong></div><p class="muted">Means of assessable answer ratings; separate from CV scoring.</p></section>
    </div>
    <div class="assessment-findings">
      <section v-for="group in [{ name: 'Strengths', items: result.strengths }, { name: 'Gaps and verification', items: result.gaps }]" :key="group.name" class="panel">
        <h3>{{ group.name }} <span class="pill">{{ group.items.length }}</span></h3><p v-if="!group.items.length" class="muted">No findings in this category.</p>
        <details v-for="(item, index) in group.items" :key="index" class="assessment-finding"><summary>{{ item.title }}<span v-if="item.score !== null"> · {{ item.score }}/100</span></summary><p>{{ item.reason }}</p>
          <template v-for="(evidence, ei) in item.evidence" :key="ei"><EvidenceLinks v-if="evidence.type === 'transcript'" :evidence="[evidence]" :turns="evidence.turn ? [evidence.turn] : []" /><div v-else class="assessment-citation"><small>{{ evidence.type === 'cv' ? 'CV · ' + evidence.location : 'Job requirement' }}</small><blockquote>{{ evidence.quote }}</blockquote><RouterLink :to="evidence.type === 'cv' ? '/cv-library/' + result.job.id : '/jobs/' + result.job.id">Open source workspace</RouterLink></div></template>
        </details>
      </section>
    </div>
    <section class="panel"><h3>Requirement coverage</h3><div v-for="(item, index) in result.coverage" :key="index" class="assessment-coverage"><span class="pill">{{ item.status }}</span><span>{{ item.requirement }}</span><EvidenceLinks :evidence="item.evidence" :turns="result.analyses.qa.source.turns" /></div></section>
    <section v-if="result.interview_scores" class="panel"><h3>Interview performance</h3><details v-for="(item, key) in result.interview_scores" :key="key" class="assessment-finding"><summary>{{ label(key) }} · {{ item.score ?? 'Not assessed' }}</summary><p>{{ item.reason }}</p><EvidenceLinks :evidence="item.evidence" :turns="result.analyses.scores.source.turns" /></details></section>
    <details class="panel"><summary>Full question and answer findings</summary><QAResults :result="result.analyses.qa.result" :source="result.analyses.qa.source" /></details>
    <details v-if="result.analyses.claims" class="panel"><summary>CV claim verification</summary><ClaimResults :result="result.analyses.claims.result" :source="result.analyses.claims.source" /></details>
    <details v-if="result.analyses.quality" class="panel"><summary>Interview quality and recommendations</summary><QualityResults :result="result.analyses.quality.result" :source="result.analyses.quality.source" /></details>
    <section class="panel"><h3>Source readiness</h3><div v-for="(source, kind) in result.provenance" :key="kind" class="assessment-rating"><span>{{ label(kind) }}</span><span>{{ source.status }}<small v-if="source.model"> · {{ source.provider }} / {{ source.model }}</small></span></div><p v-for="warning in result.warnings" :key="warning" class="muted">{{ warning }}</p><p class="muted">{{ result.method }}. AI findings support human review and do not determine hiring.</p></section>
  </article>
</template>
