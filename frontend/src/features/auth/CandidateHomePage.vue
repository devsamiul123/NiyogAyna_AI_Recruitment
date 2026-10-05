<script setup>
import { useAuth } from '../../composables/useAuth'
const { user } = useAuth()
</script>
<template>
  <header class="page-header"><p class="eyebrow">CANDIDATE</p><h1>Welcome, {{ user?.full_name }}</h1><p class="muted">You are signed in with your candidate account.</p></header>
  <section class="panel"><h2>Your account</h2><p>{{ user?.email }}</p><span class="pill">Candidate</span><p class="candidate-note">Contact your interviewer for interview details.</p></section>
</template>
