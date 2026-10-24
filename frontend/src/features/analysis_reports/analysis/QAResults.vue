<script setup>
import EvidenceLinks from './EvidenceLinks.vue'
defineProps({ result: Object, source: Object })
const dimensions = ['relevance', 'accuracy', 'completeness', 'clarity']
</script>

<template>
  <div class="analysis-results">
    <section class="panel">
      <h2>Interview findings</h2>
      <p>{{ result.summary }}</p>
      <p v-if="result.conversation_status && result.conversation_status !== 'interview'" class="notice">{{ result.conversation_status === 'no_interview' ? 'No interview conversation detected' : 'Insufficient evidence to confirm an interview' }}. {{ result.conversation_reason }}</p>
      <p v-for="warning in result.warnings || []" :key="warning" class="muted">{{ warning }}</p>
      <p class="muted">AI judgments need human review. Technical accuracy is not independently verified.</p>
    </section>
    <details class="panel analysis-disclosure">
      <summary><strong>Job requirement coverage</strong><span class="muted">{{ result.coverage.filter(item => item.status === 'explored').length }} explored · {{ result.coverage.filter(item => item.status !== 'explored').length }} unexplored</span></summary>
      <div class="coverage-grid">
        <article v-for="(item, index) in result.coverage" :key="index" class="coverage-item" :class="item.status">
          <span class="pill">{{ item.status === 'explored' ? 'Explored' : 'Unexplored' }}</span>
          <p>{{ item.requirement }}</p>
          <EvidenceLinks :evidence="item.evidence" :turns="source.turns" />
        </article>
      </div>
    </details>
    <details v-for="(pair, index) in result.pairs" :key="index" class="panel qa-card analysis-disclosure">
      <summary>
        <div><span class="analysis-eyebrow">Question {{ index + 1 }}</span><strong class="analysis-question">{{ pair.question || 'Question not captured' }}</strong></div>
        <div class="analysis-score-chips"><span v-for="dimension in dimensions" :key="dimension" class="pill">{{ dimension }}: {{ pair[dimension].score === null ? 'Not assessed' : pair[dimension].score }}</span></div>
      </summary>
      <EvidenceLinks :evidence="pair.question_evidence" :turns="source.turns" />
      <div class="answer-block">
        <strong>Candidate answer</strong>
        <p>{{ pair.answer || 'No answer captured' }}</p>
        <EvidenceLinks :evidence="pair.answer_evidence" :turns="source.turns" />
      </div>
      <details v-if="pair.follow_ups.length">
        <summary>{{ pair.follow_ups.length }} follow-up question(s)</summary>
        <article v-for="(follow, number) in pair.follow_ups" :key="number" class="follow-up">
          <strong>{{ follow.question }}</strong
          ><EvidenceLinks :evidence="follow.question_evidence" :turns="source.turns" />
          <p>{{ follow.answer || 'No answer captured' }}</p>
          <EvidenceLinks :evidence="follow.answer_evidence" :turns="source.turns" />
        </article>
      </details>
      <div class="rating-grid">
        <section v-for="dimension in dimensions" :key="dimension" class="rating-item">
          <div class="analysis-row">
            <h3>{{ dimension }}</h3>
            <strong>{{ pair[dimension].score === null ? 'Not assessed' : pair[dimension].score + '/100' }}</strong>
          </div>
          <progress
            v-if="pair[dimension].score !== null"
            :value="pair[dimension].score"
            max="100"
            :aria-label="dimension + ' score'"
          ></progress>
          <details><summary>Reason and evidence</summary><p>{{ pair[dimension].reason }}</p><EvidenceLinks :evidence="pair[dimension].evidence" :turns="source.turns" /></details>
        </section>
      </div>
    </details>
  </div>
</template>
