<script setup>
const links = [
  { to: '/', label: 'Overview' },
  { to: '/jobs', label: 'Jobs' },
  { to: '/candidates', label: 'Candidates' },
  { to: '/interviews', label: 'Interviews' },
]
</script>

<template>
  <div class="layout">
    <aside class="sidebar">
      <RouterLink to="/" class="brand"><span class="brand-mark">N</span><span>NiyogAyna</span></RouterLink>
      <p class="tagline">From CV to hiring decision</p>
      <nav aria-label="Main navigation">
        <RouterLink v-for="link in links" :key="link.to" :to="link.to" class="nav-link" exact-active-class="active">{{ link.label }}</RouterLink>
      </nav>
      <div class="sidebar-note"><span class="status-dot"></span> Application foundation</div>
    </aside>
    <main><RouterView /></main>
  </div>
</template>
