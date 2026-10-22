<script setup>
defineProps({ steps: { type: Array, required: true } })
</script>
<template>
  <ol class="workflow-progress" aria-label="Workflow progress">
    <li v-for="(step, index) in steps" :key="step.id" :class="{ complete: step.total > 0 && step.done === step.total, running: step.running }" :aria-current="step.running ? 'step' : undefined">
      <div class="workflow-step-title"><span>{{ index + 1 }}</span><strong>{{ step.label }}</strong></div>
      <progress :value="step.done" :max="Math.max(1, step.total)" :aria-label="step.label + ' completion'"></progress>
      <p><strong>{{ step.done }}</strong> / {{ step.total }} completed</p>
      <small v-if="step.caption">{{ step.caption }}</small>
    </li>
  </ol>
</template>
<style scoped>
.workflow-progress { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; list-style: none; margin: 16px 0; padding: 0; }
.workflow-progress li { min-width: 0; padding: 14px; border: 1px solid #dce2eb; border-radius: 10px; background: #fff; }
.workflow-step-title { display: flex; align-items: center; gap: 8px; font-size: 13px; min-height: 38px; }
.workflow-step-title span { flex-shrink: 0; display: grid; place-items: center; width: 25px; height: 25px; border-radius: 50%; background: #edf2f8; color: #526176; }
.complete .workflow-step-title span { background: #dcfce7; color: #166534; }
.running { border-color: #7aa2e2 !important; }
.workflow-progress progress { width: 100%; height: 5px; accent-color: #2456a6; margin-top: 12px; }
.workflow-progress p { margin: 6px 0 2px; font-size: 12px; color: #526176; }
.workflow-progress small { display: block; font-size: 11px; color: #64748b; }
@media (max-width: 1000px) { .workflow-progress { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 480px) { .workflow-progress { gap: 8px; }.workflow-progress li { padding: 10px; } }
</style>
