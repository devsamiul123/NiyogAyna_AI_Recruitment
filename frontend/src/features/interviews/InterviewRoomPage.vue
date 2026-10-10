<script setup>
import { onUnmounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useInterviewSession } from '../../composables/useInterviewSession.js'
const route = useRoute()
const room = useInterviewSession()
const { session, error, busy, loading } = room
watch(() => route.params.sessionId, (id) => room.load(id), { immediate: true })
onUnmounted(room.stop)
</script>

<template>
  <header class="page-header"><h1>Interview room</h1></header>
  <p v-if="loading" role="status">Loading session…</p>
  <p v-if="error" class="notice error" role="alert">{{ error }}</p>
  <section v-if="session" class="panel">
    <h2>{{ session.job_title }} · {{ session.candidate_name }}</h2>
    <p>{{ session.status.replace('_', ' ') }} · {{ new Date(session.scheduled_at).toLocaleString() }}</p>
    <p>Interviewer: {{ session.interviewer_joined_at ? 'Joined' : 'Waiting' }} · Candidate: {{ session.candidate_joined_at ? 'Joined' : 'Waiting' }}</p>
    <p v-if="!session.candidate_account_linked" class="notice">A candidate account must be explicitly linked before both participants can join.</p>
    <div class="actions" v-if="session.status !== 'completed'">
      <button :disabled="busy" @click="room.act('join')">Join session</button>
      <button v-if="session.role === 'interviewer' && session.status === 'scheduled'" :disabled="busy || !session.interviewer_joined_at || !session.candidate_joined_at" @click="room.act('start')">Start interview</button>
      <button v-if="session.role === 'interviewer'" class="secondary" :disabled="busy" @click="room.act('end')">End interview</button>
    </div>
    <dl><dt>Started</dt><dd>{{ session.started_at ? new Date(session.started_at).toLocaleString() : 'Not started' }}</dd><dt>Ended</dt><dd>{{ session.ended_at ? new Date(session.ended_at).toLocaleString() : 'Not ended' }}</dd></dl>
    <RouterLink :to="session.role === 'candidate' ? '/candidate/interviews' : '/interviews'">Back to sessions</RouterLink>
  </section>
</template>
