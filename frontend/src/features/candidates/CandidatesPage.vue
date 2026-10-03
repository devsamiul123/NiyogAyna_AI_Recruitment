<script setup>
import { onMounted, reactive } from 'vue'
import RequestState from '../../components/RequestState.vue'
import { useFoundation } from '../../composables/useFoundation'

const { jobs, candidates, loading, saving, error, load, save, jobTitle } = useFoundation()
const form = reactive({ job_id: '', full_name: '', email: '' })

async function submit() {
  if (await save('candidates', { ...form })) Object.assign(form, { job_id: '', full_name: '', email: '' })
}

onMounted(load)
</script>

<template>
  <header class="page-header"><p class="eyebrow">CANDIDATES</p><h1>Candidate records</h1><p class="muted">Add sample candidates and associate them with a job.</p></header>
  <RequestState :loading="loading" :error="error" @retry="load" />
  <div class="workspace-grid">
    <section class="panel"><h2>Add a candidate</h2>
      <p v-if="!loading && !jobs.length" class="notice">Create a job first. <RouterLink to="/jobs">Go to jobs →</RouterLink></p>
      <form @submit.prevent="submit"><fieldset :disabled="saving || loading || !jobs.length">
        <label for="candidate-job">Job</label><select id="candidate-job" v-model="form.job_id" required><option disabled value="">Select a job</option><option v-for="job in jobs" :key="job.id" :value="job.id">{{ job.title }}</option></select>
        <label for="candidate-name">Full name</label><input id="candidate-name" v-model="form.full_name" required maxlength="200" placeholder="Sample Candidate" />
        <label for="candidate-email">Email</label><input id="candidate-email" v-model="form.email" type="email" required maxlength="254" placeholder="sample@example.com" />
        <button type="submit">{{ saving ? 'Saving…' : 'Save candidate' }}</button>
      </fieldset></form>
    </section>
    <section class="panel"><h2>All candidates <span class="count">{{ candidates.length }}</span></h2>
      <p v-if="!loading && !candidates.length" class="empty">No candidates yet.</p>
      <article v-for="candidate in candidates" :key="candidate.id" class="record"><h3>{{ candidate.full_name }}</h3><p>{{ candidate.email }}</p><span class="pill">{{ jobTitle(candidate.job_id) }}</span></article>
    </section>
  </div>
</template>
