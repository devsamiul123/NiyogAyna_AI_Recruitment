<script setup>
import { nextTick, onUnmounted, ref, watch } from 'vue'

const props = defineProps({
  open: Boolean,
  title: { type: String, default: 'Details' },
  closeLabel: { type: String, default: 'Close interview details' },
})
const emit = defineEmits(['close'])
const panel = ref(null)
let previousFocus,
  previousOverflow,
  locked = false
function release() {
  if (locked && document.body) document.body.style.overflow = previousOverflow
  locked = false
  document.removeEventListener?.('keydown', keydown)
  if (previousFocus?.isConnected) previousFocus.focus?.()
}
function keydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault()
    emit('close')
    return
  }
  if (event.key !== 'Tab') return
  const controls = [
    ...(panel.value?.querySelectorAll?.(
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), summary, [tabindex="0"]',
    ) || []),
  ].filter((node) => node.getClientRects().length)
  const first = controls[0],
    last = controls.at(-1)
  if (!first) {
    event.preventDefault()
    panel.value?.focus?.()
  } else if (event.shiftKey && (document.activeElement === first || document.activeElement === panel.value)) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === panel.value)) {
    event.preventDefault()
    first.focus()
  }
}
watch(
  () => props.open,
  async (open) => {
    if (!open) {
      release()
      return
    }
    previousFocus = document.activeElement
    if (document.body) {
      previousOverflow = document.body.style.overflow
      document.body.style.overflow = 'hidden'
      locked = true
    }
    document.addEventListener?.('keydown', keydown)
    await nextTick()
    if (props.open) panel.value?.focus?.()
  },
  { immediate: true, flush: 'post' },
)
onUnmounted(release)
</script>

<template>
  <Transition name="details-drawer">
    <div v-if="open" class="details-drawer-layer">
      <div class="details-drawer-backdrop" aria-hidden="true" @click="emit('close')"></div>
      <section
        ref="panel"
        class="details-drawer-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="details-drawer-title"
        tabindex="-1"
      >
        <header class="details-drawer-heading">
          <h2 id="details-drawer-title">{{ title }}</h2>
          <button type="button" class="secondary" :aria-label="closeLabel" @click="emit('close')">
            Close ✕
          </button>
        </header>
        <div class="details-drawer-content"><slot /></div>
      </section>
    </div>
  </Transition>
</template>

<style scoped>
.details-drawer-layer {
  position: fixed;
  inset: 0;
  z-index: 1200;
}
.details-drawer-backdrop {
  position: absolute;
  inset: 0;
  background: rgb(15 23 42 / 40%);
}
.details-drawer-panel {
  position: absolute;
  inset: 0 0 0 auto;
  width: 70vw;
  height: 100dvh;
  background: #f8fafc;
  box-shadow: -8px 0 30px rgb(15 23 42 / 18%);
  display: flex;
  flex-direction: column;
  outline: none;
}
.details-drawer-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 24px;
  border-bottom: 1px solid #e2e8f0;
  background: white;
}
.details-drawer-heading h2 {
  font-size: 18px;
  margin: 0;
}
.details-drawer-content {
  overflow: auto;
  padding: 20px 24px;
  flex: 1;
  min-height: 0;
}
.details-drawer-enter-active,
.details-drawer-leave-active {
  transition: opacity 180ms ease;
}
.details-drawer-enter-active .details-drawer-panel,
.details-drawer-leave-active .details-drawer-panel {
  transition: transform 180ms ease;
}
.details-drawer-enter-from,
.details-drawer-leave-to {
  opacity: 0;
}
.details-drawer-enter-from .details-drawer-panel,
.details-drawer-leave-to .details-drawer-panel {
  transform: translateX(100%);
}
@media (max-width: 800px) {
  .details-drawer-panel {
    width: 100vw;
  }
  .details-drawer-heading,
  .details-drawer-content {
    padding: 16px;
  }
}
@media (prefers-reduced-motion: reduce) {
  .details-drawer-enter-active,
  .details-drawer-leave-active,
  .details-drawer-enter-active .details-drawer-panel,
  .details-drawer-leave-active .details-drawer-panel {
    transition: none;
  }
}
</style>
