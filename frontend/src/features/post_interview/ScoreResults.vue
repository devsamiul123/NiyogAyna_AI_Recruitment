<script setup>
import EvidenceLinks from './EvidenceLinks.vue'
defineProps({ result: Object, source: Object })
const dimensions = {
  technical_skill: 'Technical skill',
  communication: 'Communication',
  problem_solving: 'Problem solving',
  response_relevance: 'Response relevance',
  demonstrated_experience: 'Demonstrated experience',
  job_alignment: 'Job alignment'
}
</script>

<template>
  <section class="panel interview-score-summary">
    <div
      class="score-orbit"
      :style="{ background: 'conic-gradient(#0d9488 ' + (result.overall_score || 0) + '%, #e2e8f0 0)' }"
    >
      <div>
        <strong>{{ result.overall_score === null ? '—' : result.overall_score }}</strong
        ><small>{{ result.overall_score === null ? 'Not assessed' : 'out of 100' }}</small>
      </div>
    </div>
    <div>
      <span class="analysis-eyebrow">Interview performance</span>
      <h2>{{ result.assessed_dimensions }}/6 dimensions assessed</h2>
      <p>{{ result.summary }}</p>
      <p class="muted">
        The overall score is the equal-weight mean of all six dimensions. It is shown only when every dimension is
        assessable. Missing evidence remains unscored.
      </p>
      <p class="muted">
        Review all evidence before using these AI judgments. Communication is assessed from the transcript’s
        explanations.
      </p>
    </div>
  </section>
  <div class="rating-grid">
    <article v-for="(label, key) in dimensions" :key="key" class="panel rating-item">
      <div class="analysis-row">
        <h2>{{ label }}</h2>
        <strong>{{ result[key].score === null ? 'Not assessed' : result[key].score + '/100' }}</strong>
      </div>
      <progress
        v-if="result[key].score !== null"
        :value="result[key].score"
        max="100"
        :aria-label="label + ' score'"
      ></progress>
      <details><summary>Reason and evidence</summary><p>{{ result[key].reason }}</p><EvidenceLinks :evidence="result[key].evidence" :turns="source.turns" /></details>
    </article>
  </div>
</template>
