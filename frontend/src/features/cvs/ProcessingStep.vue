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
      <strong>{{ count }}</strong>
      <span>{{ readyLabel }}</span>
    </div>
    <button :disabled="disabled" @click="emit('run')">{{ action }}</button>
    <button class="secondary" :disabled="retryDisabled || !retryCount" @click="emit('retry')">
      Retry failed CVs ({{ Math.min(retryCount, 100) }})
    </button>
    <p class="cv-caption cv-step-help"><slot /></p>
  </section>
</template>
