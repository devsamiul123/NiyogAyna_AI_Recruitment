<script setup>
import { computed, onMounted, reactive, watch } from 'vue'
import RequestState from '../../components/RequestState.vue'
import { useFoundation } from '../../composables/useFoundation'

const { jobs, candidates, interviews, loading, saving, error, load, save, jobTitle, candidateName } = useFoundation()
const form = reactive({ job_id: '', candidate_id: '', scheduled_at: '' })
const availableCandidates = computed(() => candidates.value.filter((candidate) => candidate.job_id === form.job_id))
watch(() => form.job_id, () => { form.candidate_id = '' })

async function submit() {
  if (await save('interviews', { ...form, scheduled_at: new Date(form.scheduled_at).toISOString() })) {
    Object.assign(form, { job_id: '', candidate_id: '', scheduled_at: '' })
  }
}

function formatDate(value) {
  return new Date(value).toLocaleString()
}

onMounted(load)
</script>

<template>
  <header class="page-header"><p class="eyebrow">INTERVIEWS</p><h1>Interview records</h1><p class="muted">Connect a candidate, a job, and a scheduled time.</p></header>
  <RequestState :loading="loading" :error="error" @retry="load" />
  <div class="workspace-grid">
    <section class="panel"><h2>Add an interview</h2>
      <p v-if="!loading && !candidates.length" class="notice">Add a candidate first. <RouterLink to="/candidates">Go to candidates →</RouterLink></p>
      <form @submit.prevent="submit"><fieldset :disabled="saving || loading || !candidates.length">
        <label for="interview-job">Job</label><select id="interview-job" v-model="form.job_id" required><option disabled value="">Select a job</option><option v-for="job in jobs" :key="job.id" :value="job.id">{{ job.title }}</option></select>
        <label for="interview-candidate">Candidate</label><select id="interview-candidate" v-model="form.candidate_id" :disabled="!form.job_id" required><option disabled value="">Select a candidate</option><option v-for="candidate in availableCandidates" :key="candidate.id" :value="candidate.id">{{ candidate.full_name }}</option></select>
        <p v-if="form.job_id && !availableCandidates.length" class="muted">This job has no candidates yet.</p>
        <label for="interview-date">Date and time (your local timezone)</label><input id="interview-date" v-model="form.scheduled_at" type="datetime-local" required />
        <button type="submit" :disabled="!availableCandidates.length">{{ saving ? 'Saving…' : 'Save interview' }}</button>
      </fieldset></form>
    </section>
    <section class="panel"><h2>All interviews <span class="count">{{ interviews.length }}</span></h2>
      <p v-if="!loading && !interviews.length" class="empty">No interview records yet.</p>
      <article v-for="interview in interviews" :key="interview.id" class="record"><h3>{{ candidateName(interview.candidate_id) }}</h3><p>{{ jobTitle(interview.job_id) }}</p><span class="pill">{{ formatDate(interview.scheduled_at) }}</span></article>
    </section>
  </div>
</template>
