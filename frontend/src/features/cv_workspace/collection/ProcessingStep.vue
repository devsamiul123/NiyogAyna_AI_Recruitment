<script setup>
import { computed } from 'vue'
import '../../../shared/components/workflow-stepper.css'
const props = defineProps({
  number: { type: String, required: true },
  title: { type: String, required: true },
  caption: { type: String, required: true },
  count: { type: Number, default: 0 },
  readyLabel: { type: String, required: true },
  action: { type: String, required: true },
  retryCount: { type: Number, default: 0 },
  disabled: Boolean,
  retryDisabled: Boolean,
  completed: { type: Number, default: 0 },
  total: { type: Number, default: 0 },
  passed: { type: Number, default: 0 },
  running: Boolean,
})
const emit = defineEmits(['run', 'retry'])
const complete = computed(() => props.total > 0 && props.completed >= props.total && !props.running)
const current = computed(() => !complete.value && (props.running || (!props.retryCount && props.count > 0)))
const attention = computed(() => !complete.value && !props.running && props.retryCount > 0)
const status = computed(() => props.running ? 'In progress' : complete.value ? 'Complete' : attention.value ? 'Needs attention' : current.value ? 'Ready' : props.completed > 0 ? 'Partially complete' : 'Pending')
</script>
<template>
  <section class="cv-processing-step horizontal-step" :class="{ 'is-complete': complete, 'is-current': current, 'is-attention': attention }" role="listitem" :aria-current="running ? 'step' : undefined">
    <div class="step-track">
      <span class="step-marker" role="img" :aria-label="'Step ' + number + ': ' + status">
        <svg v-if="complete" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" aria-hidden="true"><path d="m5 12 4 4L19 6" /></svg>
        <span v-else aria-hidden="true">{{ attention ? '!' : Number(number) }}</span>
      </span>
    </div>
    <div class="cv-section-heading">
      <div>
        <h2>{{ title }}</h2>
        <span class="step-status">{{ status }}</span>
        <p class="cv-caption">{{ caption }}</p>
      </div>
    </div>
    <div class="cv-step-ready">
      <div class="cv-step-completion"><progress class="step-sr-only" :value="completed" :max="Math.max(1, total)" :aria-label="title + ' completion'"></progress><small>{{ completed }} / {{ total }} complete · {{ passed }} passed forward</small></div>
      <strong>{{ count }}</strong><span>{{ readyLabel }}</span>
    </div>
    <button :disabled="disabled" @click="emit('run')">{{ action }}</button>
    <button class="secondary" :disabled="retryDisabled || !retryCount" @click="emit('retry')">
      Retry failed CVs ({{ Math.min(retryCount, 100) }})
    </button>
    <p class="cv-caption cv-step-help"><slot /></p>
  </section>
</template>
<style scoped>
.cv-step-ready { flex-wrap: wrap; justify-content: center; }.cv-step-completion { flex-basis: 100%; }.cv-step-completion small { display: block; color: #64748b; font-size: 11px; margin: 0 0 4px; }
</style>
