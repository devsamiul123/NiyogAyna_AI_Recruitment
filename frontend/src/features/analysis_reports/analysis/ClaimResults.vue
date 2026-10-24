<script setup>
import { computed, ref } from 'vue'
import EvidenceLinks from './EvidenceLinks.vue'
const props = defineProps({ result: Object, source: Object })
const filter = ref('all')
const labels = {
  all: 'All claims',
  supported: 'Supported',
  contradiction: 'Contradiction',
  unsupported: 'Unsupported',
  undiscussed: 'Undiscussed'
}
const visible = computed(() =>
  props.result.claims.filter((row) => filter.value === 'all' || row.status === filter.value)
)
const location = (item) =>
  props.source.cv.sections.find((row) => row.id === item.cv_evidence.section_id)?.location || 'CV excerpt'
</script>

<template>
  <section class="panel">
    <h2>CV claim review</h2>
    <p>{{ result.summary }}</p>
    <p class="notice">
      These findings are prompts for human follow-up. A contradiction is not a finding of dishonesty, and an undiscussed
      claim is not a negative result.
    </p>
    <nav class="analysis-tabs" aria-label="Claim categories">
      <button
        v-for="(label, key) in labels"
        :key="key"
        :aria-pressed="filter === key"
        :class="{ selected: filter === key }"
        @click="filter = key"
      >
        {{ label }} ·
        {{ key === 'all' ? result.claims.length : result.claims.filter((row) => row.status === key).length }}
      </button>
    </nav>
  </section>
  <details v-for="(item, index) in visible" :key="index" class="panel claim-card analysis-disclosure">
    <summary>
      <strong>{{ item.claim }}</strong>
      <span class="pill" :class="'claim-' + item.status">{{ labels[item.status] }}</span>
    </summary>
    <p>{{ item.reason }}</p>
    <div class="answer-block">
      <strong>CV source · {{ location(item) }}</strong>
      <blockquote>{{ item.cv_evidence.quote }}</blockquote>
    </div>
    <strong>Interview evidence</strong><EvidenceLinks :evidence="item.transcript_evidence" :turns="source.turns" />
    <p v-if="!item.transcript_evidence.length" class="muted">No discussion captured for this claim.</p>
    <div v-if="item.follow_up" class="follow-up">
      <strong>Suggested follow-up</strong>
      <p>{{ item.follow_up }}</p>
    </div>
  </details>
  <p v-if="!visible.length" class="panel muted">No claims in this category.</p>
</template>
