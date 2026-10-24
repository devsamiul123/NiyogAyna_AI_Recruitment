<script setup>
import { ref } from 'vue'
const props = defineProps({ evidence: { type: Array, default: () => [] }, turns: { type: Array, default: () => [] } })
const selected = ref(null)
const time = (ms) => Math.floor(ms / 60000) + ':' + String(Math.floor(ms / 1000) % 60).padStart(2, '0')
function show(item) {
  const turn = props.turns.find((row) => row.id === item.turn_id)
  selected.value = turn ? { ...turn, quote: item.quote } : null
}
</script>

<template>
  <div v-if="evidence.length" class="evidence-links">
    <button
      v-for="(item, index) in evidence"
      :key="item.turn_id + index"
      type="button"
      class="text-button"
      @click="show(item)"
    >
      Evidence {{ index + 1
      }}<template v-if="turns.find((row) => row.id === item.turn_id)">
        · {{ time(turns.find((row) => row.id === item.turn_id).start_ms) }}</template
      >
    </button>
  </div>
  <div v-if="selected" class="evidence-detail" role="region" aria-label="Transcript evidence">
    <div class="analysis-row">
      <strong
        >{{ selected.speaker === 'candidate' ? 'Candidate' : 'Interviewer' }} · {{ time(selected.start_ms) }}–{{
          time(selected.end_ms)
        }}</strong
      ><button type="button" class="text-button" @click="selected = null">Close evidence</button>
    </div>
    <blockquote>{{ selected.quote }}</blockquote>
    <p class="muted">Full source turn</p>
    <p>{{ selected.text }}</p>
  </div>
</template>
