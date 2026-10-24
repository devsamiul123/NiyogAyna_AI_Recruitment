<script setup>
import { computed, ref, watch } from 'vue'
const props = defineProps({ modelValue: String, settings: Object, disabled: Boolean })
const emit = defineEmits(['update:modelValue'])
const month = ref('')
const timeDraft = ref('09:00')
const selected = computed(() => props.modelValue?.slice(0, 10) || '')
const clock = computed(() => props.modelValue?.slice(11, 16) || timeDraft.value)
const iso = (date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
watch(
  () => props.settings.range_start,
  (value) => {
    month.value = (selected.value || value || iso(new Date())).slice(0, 7)
  },
  { immediate: true },
)
function dayInfo(value) {
  const date = new Date(value + 'T12:00:00')
  const specific = props.settings.date_overrides?.find((row) => row.date === value)
  const office = specific
    ? {
        ...specific,
        breaks:
          specific.breaks ??
          (props.settings.common?.breaks || []).filter(
            (pause) =>
              specific.start.slice(0, 5) <= pause.start.slice(0, 5) &&
              pause.end.slice(0, 5) <= specific.end.slice(0, 5),
          ),
      }
    : props.settings.week.find((row) => row.weekday === (date.getDay() + 6) % 7)
  const holiday = props.settings.holidays.find((row) => row.date === value)
  const outside = value < props.settings.range_start || value > props.settings.range_end
  return {
    office,
    holiday,
    blocked: outside || office?.closed || Boolean(holiday),
    label: outside
      ? 'Outside maintained range'
      : holiday?.label ||
        (office?.closed ? 'Office closed' : `${office?.start.slice(0, 5)}–${office?.end.slice(0, 5)}`),
  }
}
const dates = computed(() => {
  if (!month.value) return []
  const first = new Date(month.value + '-01T12:00:00')
  const count = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate()
  return [
    ...Array((first.getDay() + 6) % 7).fill(null),
    ...Array.from({ length: count }, (_, index) => {
      const value = `${month.value}-${String(index + 1).padStart(2, '0')}`
      return { value, number: index + 1, ...dayInfo(value) }
    }),
  ]
})
const info = computed(() => (selected.value ? dayInfo(selected.value) : null))
function choose(value) {
  emit('update:modelValue', value ? `${value}T${clock.value}` : '')
}
function chooseTime(value) {
  timeDraft.value = value
  if (selected.value) emit('update:modelValue', `${selected.value}T${value}`)
}
function move(delta) {
  const value = new Date(month.value + '-01T12:00:00')
  value.setMonth(value.getMonth() + delta)
  month.value = iso(value).slice(0, 7)
}
</script>

<template>
  <div class="office-picker">
    <div class="office-month">
      <button
        type="button"
        class="text-button"
        :disabled="disabled || month <= settings.range_start.slice(0, 7)"
        @click="move(-1)"
      >
        Previous</button
      ><strong>{{ month }}</strong
      ><button
        type="button"
        class="text-button"
        :disabled="disabled || month >= settings.range_end.slice(0, 7)"
        @click="move(1)"
      >
        Next
      </button>
    </div>
    <div class="office-grid">
      <span v-for="day in ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']" :key="day">{{ day }}</span
      ><template v-for="(day, index) in dates" :key="index"
        ><button
          v-if="day"
          type="button"
          class="office-date"
          :class="{ selected: selected === day.value, holiday: day.holiday }"
          :disabled="disabled || day.blocked"
          :title="day.label"
          :aria-pressed="selected === day.value"
          :aria-label="day.value + ': ' + day.label"
          @click="choose(day.value)"
        >
          {{ day.number }}<span v-if="day.holiday" class="office-holiday-dot" aria-hidden="true"></span></button
        ><span v-else></span
      ></template>
    </div>
    <div class="office-inputs">
      <label
        >Start date<input
          :value="selected"
          type="date"
          :min="settings.range_start"
          :max="settings.range_end"
          required
          :disabled="disabled"
          @input="choose($event.target.value)" /></label
      ><label
        >Start time ({{ settings.timezone }})<input
          :value="clock"
          type="time"
          required
          :disabled="disabled"
          @input="chooseTime($event.target.value)"
      /></label>
    </div>
    <p v-if="info" class="office-day-info">
      {{ info.label
      }}<template v-if="!info.blocked"
        ><span v-for="pause in info.office.breaks" :key="pause.start">
          · {{ pause.label }} {{ pause.start.slice(0, 5) }}–{{ pause.end.slice(0, 5) }}</span
        ></template
      >
    </p>
  </div>
</template>

<style scoped>
.office-picker {
  grid-column: 1 / -1;
  border: 1px solid #d8e2ef;
  border-radius: 10px;
  padding: 8px;
  max-width: 390px;
  width: 100%;
  min-width: 0;
}
.office-month {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
}
.office-inputs {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  margin-top: 8px;
}
.office-inputs label {
  min-width: 0;
  font-size: 11px;
}
.office-inputs input { display: block; width: 100%; margin-top: 4px; padding: 6px; font-size: 12px; }
.office-grid {
  display: grid;
  grid-template-columns: repeat(7, minmax(0, 1fr));
  gap: 4px;
  text-align: center;
}
.office-grid > span {
  padding: 4px 0;
  font-size: 10px;
}
.office-date {
  position: relative;
  min-width: 0;
  width: 100%;
  height: 32px;
  min-height: 0;
  padding: 3px;
  background: #f1f5f9;
  color: #334155;
  border: 1px solid transparent;
  font-size: 12px;
}
.office-date.selected {
  background: #e0f2fe;
  border-color: #0284c7;
}
.office-date:disabled {
  color: #94a3b8;
  background: #f8fafc;
}
.office-date.holiday {
  background: #fff7ed;
}
.office-holiday-dot { position: absolute; bottom: 3px; left: calc(50% - 2px); width: 4px; height: 4px; border-radius: 50%; background: #b45309; }
.office-day-info { margin: 8px 0 0; font-size: 11px; color: #64748b; }
.office-month button { padding: 5px; font-size: 11px; }
</style>
