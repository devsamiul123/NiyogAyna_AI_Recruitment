<script setup>
import EvidenceLinks from './EvidenceLinks.vue'
defineProps({ result: Object, source: Object })
const seconds = (value) => Math.round(value / 1000) + 's'
</script>

<template>
  <div class="analysis-summary-grid">
    <section class="panel">
      <h2>Interview process</h2>
      <p v-if="result.assessment_status === 'insufficient_evidence'" class="notice">Low interview evidence · Processed</p>
      <p>{{ result.summary }}</p>
      <p class="muted">{{ result.process_consistency }}</p>
    </section>
    <section class="panel">
      <h2>Speaking balance</h2>
      <p class="muted">
        Approximate transcript word share, based on the confirmed speaker labels. Word share is not the percentage of
        speaking time.
      </p>
      <div class="balance-bar" aria-hidden="true">
        <span :style="{ width: (result.speaking_balance.word_share.interviewer || 0) + '%' }"></span>
      </div>
      <div class="analysis-row">
        <p>
          <strong>Interviewer {{ result.speaking_balance.word_share.interviewer }}%</strong><br />{{
            result.speaking_balance.word_count.interviewer
          }}
          transcript words
        </p>
        <p>
          <strong>Candidate {{ result.speaking_balance.word_share.candidate }}%</strong><br />{{
            result.speaking_balance.word_count.candidate
          }}
          transcript words
        </p>
      </div>
      <p v-if="result.speaking_balance.estimated_duration_ms" class="muted">
        Timestamp estimates: interviewer {{ seconds(result.speaking_balance.estimated_duration_ms.interviewer) }} ·
        candidate {{ seconds(result.speaking_balance.estimated_duration_ms.candidate) }}
      </p>
      <p class="muted">{{ result.speaking_balance.timing_note }}</p>
    </section>
  </div>
  <details class="panel analysis-disclosure">
    <summary><strong>Question value</strong><span class="muted">{{ result.questions.length }} questions</span></summary>
    <article v-for="(item, index) in result.questions" :key="index" class="follow-up">
      <div class="analysis-row">
        <strong>{{ item.question }}</strong
        ><span class="pill">{{ item.value }} signal</span>
      </div>
      <p>{{ item.reason }}</p>
      <EvidenceLinks :evidence="item.evidence" :turns="source.turns" />
    </article>
  </details>
  <details class="panel analysis-disclosure">
    <summary><strong>Competency coverage</strong><span class="muted">{{ result.coverage.length }} requirements</span></summary>
    <div class="coverage-grid">
      <article v-for="(item, index) in result.coverage" :key="index" class="coverage-item" :class="item.status">
        <span class="pill">{{ item.status }}</span>
        <p>{{ item.requirement }}</p>
        <EvidenceLinks :evidence="item.evidence" :turns="source.turns" />
      </article>
    </div>
  </details>
  <details v-if="result.interaction.length" class="panel analysis-disclosure">
    <summary><strong>Interaction findings</strong><span class="muted">{{ result.interaction.length }} findings</span></summary>
    <article v-for="(item, index) in result.interaction" :key="index" class="follow-up">
      <p>{{ item.finding }}</p>
      <EvidenceLinks :evidence="item.evidence" :turns="source.turns" />
    </article>
  </details>
  <details class="panel analysis-disclosure">
    <summary><strong>Improve the next interview</strong><span class="muted">{{ result.improvements.length }} suggestions</span></summary>
    <article v-for="(item, index) in result.improvements" :key="index" class="follow-up">
      <strong>{{ index + 1 }}. {{ item.recommendation }}</strong>
      <p>{{ item.reason }}</p>
      <p v-if="item.job_requirement" class="muted">Job need: {{ item.job_requirement }}</p>
      <EvidenceLinks :evidence="item.evidence" :turns="source.turns" />
    </article>
  </details>
</template>
