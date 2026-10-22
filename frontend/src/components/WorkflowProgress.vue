<script setup>
import './workflow-stepper.css'
defineProps({ steps: { type: Array, required: true }, label: { type: String, default: 'Interview analysis steps' }, embedded: Boolean })
const complete = step => step.total > 0 && step.done >= step.total && !step.running && !step.failed
const status = step => step.running ? 'In progress' : step.failed ? 'Needs attention' : complete(step) ? 'Complete' : step.done > 0 ? 'Partially complete' : 'Pending'
</script>
<template>
  <div class="workflow-stepper-panel horizontal-stepper-scroll" :class="{ embedded }" tabindex="0" role="region" :aria-label="label">
    <ol class="workflow-progress horizontal-stepper" :style="{ '--step-count': steps.length, minWidth: steps.length * 170 + 'px' }" aria-label="Workflow progress">
      <li v-for="(step, index) in steps" :key="step.id" class="horizontal-step" :class="{ 'is-complete': complete(step), 'is-current': step.running, 'is-attention': step.failed && !step.running }" :aria-current="step.running ? 'step' : undefined">
        <div class="step-track">
          <span class="step-marker" role="img" :aria-label="'Step ' + (index + 1) + ': ' + status(step)">
            <svg v-if="complete(step)" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" aria-hidden="true"><path d="m5 12 4 4L19 6" /></svg>
            <span v-else aria-hidden="true">{{ step.failed && !step.running ? '!' : index + 1 }}</span>
          </span>
        </div>
        <div class="workflow-step-content">
          <strong class="workflow-step-title">{{ step.label }}</strong>
          <span class="step-status">{{ status(step) }}</span>
          <progress class="step-sr-only" :value="step.done" :max="Math.max(1, step.total)" :aria-label="step.label + ' completion'"></progress>
          <p><strong>{{ step.done }}</strong> / {{ step.total }} completed</p>
          <small v-if="step.passed !== undefined">{{ step.passed }} passed forward</small>
          <small v-if="step.failed">{{ step.failed }} need attention</small>
          <small v-if="step.caption">{{ step.caption }}</small>
        </div>
      </li>
    </ol>
  </div>
</template>
<style scoped>
.workflow-stepper-panel { margin: 16px 0; padding: 18px 8px; border: 1px solid #dce2eb; border-radius: 12px; background: #fff; }
.workflow-stepper-panel.embedded { margin: 0; padding: 12px 0; border: 0; }
.workflow-progress { min-width: 680px; }
.workflow-step-content { padding: 10px 14px 0; }
.workflow-step-title { display: block; font-size: 13px; min-height: 38px; line-height: 1.45; color: #172d50; }
.workflow-progress p { margin: 12px 0 4px; font-size: 12px; color: #526176; }
.workflow-progress small { display: block; font-size: 11px; line-height: 1.5; color: #64748b; }
</style>
