<script setup>
import { onMounted, reactive } from 'vue'
import RequestState from '../../components/RequestState.vue'
import { useFoundation } from '../../composables/useFoundation'

const { jobs, loading, saving, error, load, save } = useFoundation()
const form = reactive({ title: '', description: '' })

async function submit() {
  if (await save('jobs', { ...form })) Object.assign(form, { title: '', description: '' })
}

onMounted(load)
</script>

<template>
  <header class="page-header"><p class="eyebrow">JOBS</p><h1>Job records</h1><p class="muted">Start with a title and a short description.</p></header>
  <RequestState :loading="loading" :error="error" @retry="load" />
  <div class="workspace-grid">
    <section class="panel"><h2>Add a job</h2><form @submit.prevent="submit"><fieldset :disabled="saving || loading">
      <label for="job-title">Job title</label><input id="job-title" v-model="form.title" required maxlength="200" placeholder="Frontend developer" />
      <label for="job-description">Description</label><textarea id="job-description" v-model="form.description" required maxlength="10000" rows="5" placeholder="Briefly describe the role"></textarea>
      <button type="submit">{{ saving ? 'Saving…' : 'Save job' }}</button>
    </fieldset></form></section>
    <section class="panel"><h2>All jobs <span class="count">{{ jobs.length }}</span></h2>
      <p v-if="!loading && !jobs.length" class="empty">No jobs yet. Add one to get started.</p>
      <article v-for="job in jobs" :key="job.id" class="record"><h3>{{ job.title }}</h3><p class="record-description">{{ job.description }}</p></article>
    </section>
  </div>
</template>
