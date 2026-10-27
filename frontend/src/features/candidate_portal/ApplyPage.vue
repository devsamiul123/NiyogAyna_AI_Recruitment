<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useAuth } from '../../shared/auth/useAuth'
import { request } from '../../shared/services/api'
const route = useRoute()
const { user } = useAuth()
const available = ref(false)
const loading = ref(true)
const error = ref('')
const destination = computed(() => '/candidate/jobs' + (typeof route.query.job === 'string' ? '?job=' + encodeURIComponent(route.query.job) : ''))
onMounted(async () => {
  try {
    if (typeof route.query.job !== 'string' || !/^[0-9a-f-]{36}$/i.test(route.query.job)) throw Error('This application link is invalid.')
    const result = await request('/application-links/' + route.query.job)
    available.value = result.available
  } catch (exception) { error.value = exception.message }
  finally { loading.value = false }
})
</script>
<template>
  <section class="panel login-panel">
    <p class="eyebrow">NIYOGAYNA CAREERS</p><h1>Find your next opportunity</h1>
    <p v-if="loading" class="muted" role="status">Checking this application link…</p>
    <p v-else-if="error || !available" class="notice" role="status">{{ error || 'This job is closed. Sign in to browse other open jobs.' }}</p>
    <p v-else class="muted">Sign in with a candidate account, choose a job and attach your CV to apply.</p>
    <div v-if="!loading && !user" class="actions"><RouterLink :to="{ path: '/login', query: { next: destination } }" class="button">Candidate sign in</RouterLink><RouterLink :to="{ path: '/register', query: { next: destination } }" class="button secondary">Create account</RouterLink></div>
    <RouterLink v-else-if="user?.role === 'candidate'" :to="destination" class="button">Browse open jobs</RouterLink>
    <p v-else-if="user" class="notice">You are signed in as {{ user.role }}. Sign out using the account menu and sign in with a candidate account to apply.</p>
  </section>
</template>
