<script setup>
import { computed } from 'vue'
const props = defineProps({ score: { type: Number, required: true }, label: { type: String, default: 'CV score' } })
const value = computed(() => Math.min(100, Math.max(0, Number.isFinite(props.score) ? props.score : 0)))
</script>
<template>
  <div class="score-ring" role="meter" :aria-label="label" aria-valuemin="0" aria-valuemax="100" :aria-valuenow="value" :aria-valuetext="value.toFixed(1) + ' out of 100'">
    <svg viewBox="0 0 48 48" aria-hidden="true">
      <circle class="score-ring-track" cx="24" cy="24" r="20" />
      <circle class="score-ring-value" cx="24" cy="24" r="20" pathLength="100" :stroke-dasharray="value + ' 100'" />
    </svg>
    <strong aria-hidden="true">{{ value.toFixed(1) }}</strong>
  </div>
</template>
<style scoped>
.score-ring { position: relative; display: inline-grid; place-items: center; width: 46px; height: 46px; flex: 0 0 46px; color: #2456a6; }
.score-ring svg { position: absolute; inset: 0; width: 100%; height: 100%; transform: rotate(-90deg); }
.score-ring circle { fill: none; stroke-width: 3.5; }
.score-ring-track { stroke: #e5edf6; }
.score-ring-value { stroke: currentColor; stroke-linecap: round; }
.score-ring strong { font-size: 11px; font-variant-numeric: tabular-nums; }
</style>
