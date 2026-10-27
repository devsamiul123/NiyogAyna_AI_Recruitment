<script setup>
import { onUnmounted, ref, watch } from 'vue'
import { listRecords } from '../../../shared/services/api.js'
import CandidateComparison from './CandidateComparison.vue'
import './assessments.css'
const props = defineProps({ jobId: String, refreshKey: Number })
const emit = defineEmits(['view'])
const interviews = ref([]), error = ref('')
let version = 0, selectedJob = ''
watch(() => [props.jobId, props.refreshKey], async () => {
  const current = ++version, job = props.jobId
  if (job !== selectedJob) { interviews.value = []; selectedJob = job }
  if (!job) { interviews.value = []; return }
  try {
    const rows = await listRecords('analysis-reports/assessments/jobs/' + job + '/interviews')
    if (current === version) { interviews.value = rows; error.value = '' }
  } catch (exception) { if (current === version) error.value = exception.message }
}, { immediate: true })
onUnmounted(() => { version++ })
</script>
<template>
  <p v-if="error" class="notice error" role="alert">{{ error }}</p>
  <CandidateComparison :job-id="jobId" :interviews="interviews" @view="emit('view', $event)" />
</template>
