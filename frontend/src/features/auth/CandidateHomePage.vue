<script setup>
import { useAuth } from '../../composables/useAuth'
import ProfileForm from '../../components/ProfileForm.vue'
const { user } = useAuth()
</script>
<template>
  <header class="page-header"><p class="eyebrow">CANDIDATE</p><h1>Welcome, {{ user?.full_name }}</h1><p class="muted">You are signed in with your candidate account.</p></header>
  <ProfileForm allow-delete />
</template>
