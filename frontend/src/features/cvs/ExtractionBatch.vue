<script setup>
import { computed } from 'vue'
import { dateLabel, stageLabel, statusLabel } from './status.js'
const props = defineProps({
  batch: { type: Object, required: true },
  position: { type: Number, default: 0 },
  history: Boolean,
  busy: Boolean,
})
const emit = defineEmits(['cancel', 'retry'])
const active = computed(() => props.batch.items?.find((item) => item.status === 'running'))
const semantic = computed(() => props.batch.operation === 'semantic')
const completedCount = computed(() => (semantic.value
  ? props.batch.counts.matching + props.batch.counts.close + props.batch.counts.unmatched
  : props.batch.counts.ready) + props.batch.counts.failed + (props.batch.counts.cancelled || 0))
const finished = computed(() => !['queued', 'running'].includes(props.batch.status))
const step = computed(() => {
  if (finished.value) return 4
  if (props.batch.status === 'queued') return 0
  if (semantic.value) return props.batch.stage === 'embedding_requirements' ? 1 : 2
  if (active.value?.stage === 'saving') return 3
  return ['profile', 'ocr', 'retry_wait'].includes(active.value?.stage) ? 2 : 1
})
const steps = computed(() => {
  if (semantic.value) return ['Queued', 'Job vectors', 'Match CVs', 'Save']
  if (props.batch.operation === 'analysis') return ['Queued', 'Saved text', 'AI analysis', 'Save']
  return ['Queued', 'Read file', 'Text / OCR', 'Save']
})
function itemLabel(item) {
  return item.status === 'ready' ? (props.batch.operation === 'analysis' ? 'Analyzed' : 'Text saved') : statusLabel(item.status)
}
</script>
<template>
  <article class="cv-batch" :class="{ 'cv-batch-active': batch.status === 'running' }">
    <div class="cv-batch-title">
      <div>
        <span v-if="batch.status === 'running'" class="cv-live-dot" aria-hidden="true"></span>
        <strong>Batch {{ batch.sequence }}</strong>
      </div>
      <span class="cv-badge" :class="'cv-state-' + batch.status">{{ statusLabel(batch.status) }}</span>
    </div>
    <p class="cv-batch-operation">
      {{
        semantic ? 'Semantic matching' : batch.operation === 'analysis' ? 'AI analysis' : batch.operation === 'legacy' ? 'Earlier combined extraction' : 'Text extraction'
      }}
    </p>
    <p class="cv-caption">{{ batch.total }} CVs · {{ dateLabel(batch.created_at) }}</p>
    <template v-if="!history">
      <p v-if="batch.status === 'queued'" class="cv-queue-wait">
        {{ position ? 'Starts after the batches ahead finish.' : 'Waiting for the background worker.' }}
      </p>
      <ol class="cv-stepper" aria-label="Processing stages">
        <li
          v-for="(label, index) in steps"
          :key="label"
          :class="{ done: index < step, current: index === step }"
          :aria-current="index === step ? 'step' : undefined"
        >
          <span>{{ index < step ? '✓' : index + 1 }}</span>
          <small>{{ label }}</small>
        </li>
      </ol>
    </template>
    <div class="cv-progress-heading">
      <span>{{ completedCount }} of {{ batch.total }} finished</span>
      <strong>{{ batch.progress }}%</strong>
    </div>
    <progress class="cv-progress" :value="batch.progress" max="100" :aria-label="'Batch ' + batch.sequence + ' progress'"></progress>
    <p v-if="active" class="cv-current-file" role="status">
      <strong>{{ stageLabel(active.stage) }}</strong>
      <span>{{ active.filename }}</span>
      <small>Attempt {{ active.attempts }} of {{ batch.max_attempts }} · {{ batch.timeout_seconds }}s limit per attempt</small>
    </p>
    <p v-if="batch.counts.failed" class="cv-batch-error">{{ batch.counts.failed }} CVs need attention. Successful results are saved.</p>
    <p v-if="semantic && batch.status === 'running'" class="cv-current-file" role="status">
      <strong>{{ stageLabel(batch.stage) }}</strong>
      <span>Comparing saved CV text with this job description.</span>
    </p>
    <div class="actions cv-batch-actions">
      <button v-if="!finished" class="secondary" :disabled="busy" @click="emit('cancel', batch.id)">Cancel batch</button>
      <button
        v-if="history && batch.retryable_count && batch.operation !== 'legacy'"
        class="secondary"
        :disabled="busy"
        @click="emit('retry', batch)"
      >
        Retry failed CVs
      </button>
    </div>
    <details v-if="!semantic" class="cv-batch-files">
      <summary>View {{ batch.total }} files</summary>
      <ul>
        <li v-for="item in batch.items" :key="item.id">
          <div>
            <strong>{{ item.filename }}</strong>
            <span>{{ itemLabel(item) }} · {{ item.progress }}%</span>
          </div>
          <p v-if="item.error_message" class="cv-text-error">{{ item.error_message }}</p>
          <button
            v-if="['queued', 'running'].includes(item.status)"
            class="secondary"
            :disabled="busy"
            :aria-label="'Cancel ' + item.filename"
            @click="emit('cancel', batch.id, item.id)"
          >
            Cancel CV
          </button>
        </li>
      </ul>
    </details>
    <details v-else class="cv-batch-files">
      <summary>View batch outcomes</summary>
      <ul>
        <li v-for="(label, key) in { matching: 'Matched', close: 'Close match', unmatched: 'Unmatched', cancelled: 'Cancelled' }" :key="key">
          <div><strong>{{ label }}</strong><span>{{ batch.counts[key] || 0 }} CVs</span></div>
        </li>
      </ul>
    </details>
    <p class="cv-caption cv-model-caption">
      {{ semantic ? 'Embeddings · ' + batch.embedding_model : batch.operation === 'analysis' ? batch.provider + ' · ' + batch.model : 'Native text + OCR · no model call' }}
    </p>
  </article>
</template>
