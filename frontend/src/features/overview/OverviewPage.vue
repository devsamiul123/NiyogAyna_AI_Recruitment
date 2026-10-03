<script setup>
import { onMounted } from 'vue'
import RequestState from '../../components/RequestState.vue'
import { useFoundation } from '../../composables/useFoundation'

const { jobs, candidates, interviews, loading, error, load } = useFoundation()
onMounted(load)
</script>

<template>
  <header class="page-header"><p class="eyebrow">WORKSPACE</p><h1>Your hiring workspace</h1><p class="muted">Keep jobs, candidates, and interview records connected.</p></header>
  <RequestState :loading="loading" :error="error" @retry="load" />
  <div v-if="!loading && !error" class="stats">
    <RouterLink to="/jobs" class="stat"><span>Jobs</span><strong>{{ jobs.length }}</strong><small>View job records →</small></RouterLink>
    <RouterLink to="/candidates" class="stat"><span>Candidates</span><strong>{{ candidates.length }}</strong><small>View candidate records →</small></RouterLink>
    <RouterLink to="/interviews" class="stat"><span>Interviews</span><strong>{{ interviews.length }}</strong><small>View interview records →</small></RouterLink>
  </div>
  <section class="panel getting-started"><h2>Get started</h2><p>Create a job, add a sample candidate, then add an interview record.</p><RouterLink to="/jobs" class="button">Create your first job</RouterLink></section>
</template>
