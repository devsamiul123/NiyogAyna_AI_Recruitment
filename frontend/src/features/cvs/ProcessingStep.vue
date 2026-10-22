<script setup>
defineProps({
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
})
const emit = defineEmits(['run', 'retry'])
</script>
<template>
  <section class="cv-processing-step">
    <div class="cv-section-heading">
      <span class="cv-section-number">{{ number }}</span>
      <div>
        <h2>{{ title }}</h2>
        <p class="cv-caption">{{ caption }}</p>
      </div>
    </div>
    <div class="cv-step-ready">
      <div class="cv-step-completion"><progress :value="completed" :max="Math.max(1, total)" :aria-label="title + ' completion'"></progress><small>{{ completed }} / {{ total }} complete · {{ passed }} passed forward</small></div>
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
.cv-step-ready { flex-wrap: wrap; }.cv-step-completion { flex-basis: 100%; }.cv-step-completion progress { width: 100%; height: 5px; }.cv-step-completion small { display: block; color: #64748b; font-size: 11px; margin-top: 5px; }
</style>
