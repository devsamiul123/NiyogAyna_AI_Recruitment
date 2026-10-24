<script setup>
import { computed, onMounted, ref } from 'vue'
import { request } from '../../../shared/services/api.js'
const days = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const form = ref(null),
  version = ref(0),
  busy = ref(false),
  error = ref(''),
  notice = ref('')
const commonDefaults = () => ({
  closed: false,
  start: '09:00',
  end: '18:00',
  breaks: [{ start: '13:00', end: '14:00', label: 'Lunch' }],
})
const minute = (value) => value?.slice(0, 5) || ''
function signature(hours) {
  return JSON.stringify([minute(hours.start), minute(hours.end), hours.breaks || []])
}
function prepare(value) {
  const week = value.week || []
  const open = week.filter((day) => !day.closed)
  const common =
    value.common ||
    [...open].sort(
      (a, b) =>
        open.filter((day) => signature(day) === signature(b)).length -
        open.filter((day) => signature(day) === signature(a)).length,
    )[0] ||
    commonDefaults()
  return {
    enabled: value.enabled,
    timezone: value.timezone,
    range_start: value.range_start,
    range_end: value.range_end,
    common: { closed: false, start: common.start, end: common.end, breaks: common.breaks || [] },
    weekly_holidays: value.common
      ? value.weekly_holidays || []
      : week.length
        ? week.filter((day) => day.closed).map((day) => day.weekday)
        : [4, 5],
    weekday_overrides: value.common
      ? value.weekday_overrides || []
      : open.filter((day) => signature(day) !== signature(common)),
    date_overrides: value.date_overrides || [],
    holidays: value.holidays || [],
  }
}
async function load() {
  error.value = ''
  try {
    const value = await request('/office-calendar/calendar')
    form.value = prepare(value.settings)
    version.value = value.version
  } catch (exception) {
    error.value = exception.message
  }
}
function breakMode(hours) {
  return hours.breaks === null ? 'common' : hours.breaks.length ? 'custom' : 'none'
}
function changeBreakMode(hours, mode) {
  hours.breaks =
    mode === 'common'
      ? null
      : mode === 'none'
        ? []
        : form.value.common.breaks
            .filter(
              (pause) => minute(hours.start) <= minute(pause.start) && minute(pause.end) <= minute(hours.end),
            )
            .map((pause) => ({ ...pause }))
}
function addOverride(type) {
  const common = form.value.common
  const hours = { start: common.start, end: common.end, closed: false, breaks: null }
  if (type === 'weekday') {
    const weekday = days.findIndex(
      (_, day) => !form.value.weekday_overrides.some((row) => row.weekday === day),
    )
    if (weekday >= 0) form.value.weekday_overrides.push({ ...hours, weekday })
  } else form.value.date_overrides.push({ ...hours, date: '' })
}
function hoursError(hours, label) {
  if (hours.closed) return ''
  const start = minute(hours.start),
    end = minute(hours.end)
  if (!start || !end || start >= end) return `${label}: closing time must follow opening time.`
  let previous = start
  for (const pause of [...(hours.breaks || [])].sort((a, b) => a.start.localeCompare(b.start))) {
    if (
      !pause.label.trim() ||
      !minute(pause.start) ||
      !minute(pause.end) ||
      previous > minute(pause.start) ||
      minute(pause.start) >= minute(pause.end) ||
      minute(pause.end) > end
    )
      return `${label}: lunch/breaks must fit office hours and cannot overlap. Use common lunch when it fits, customize it, or select no lunch.`
    previous = minute(pause.end)
  }
  return ''
}
const validation = computed(() => {
  if (!form.value?.enabled) return ''
  return (
    hoursError(form.value.common, 'Common office hours') ||
    form.value.weekday_overrides.map((row) => hoursError(row, days[row.weekday])).find(Boolean) ||
    form.value.date_overrides.map((row) => hoursError(row, row.date || 'Date override')).find(Boolean) ||
    ''
  )
})
async function save() {
  if (busy.value || validation.value) return
  busy.value = true
  error.value = notice.value = ''
  try {
    const value = await request('/office-calendar/calendar', {
      method: 'PUT',
      body: JSON.stringify({ version: version.value, settings: form.value }),
    })
    form.value = prepare(value.settings)
    version.value = value.version
    notice.value = 'Office calendar saved. New schedules use these rules.'
  } catch (exception) {
    error.value = exception.message
  } finally {
    busy.value = false
  }
}
onMounted(load)
</script>

<template>
  <header class="page-header">
    <h1>Office calendar</h1>
    <p class="muted">Set common hours once, choose weekly holidays, then add only the exceptions.</p>
  </header>
  <p v-if="error" class="notice error" role="alert">
    {{ error }} <button class="text-button" @click="load">Reload calendar</button>
  </p>
  <p v-if="notice" class="notice" role="status">{{ notice }}</p>
  <form v-if="form" class="calendar-editor" @submit.prevent="save">
    <fieldset :disabled="busy" class="calendar-fields">
      <section class="panel">
        <label class="calendar-check"
          ><input v-model="form.enabled" type="checkbox" /> Enable office scheduling rules</label
        >
        <p class="muted">Disabled rules allow any future interview time.</p>
        <div v-if="form.enabled" class="calendar-row">
          <label>Maintained from<input v-model="form.range_start" type="date" required /></label
          ><label
            >Maintained through<input
              v-model="form.range_end"
              type="date"
              :min="form.range_start"
              required /></label
          ><label
            >Office timezone<select v-model="form.timezone">
              <option>Asia/Dhaka</option>
              <option>UTC</option>
            </select></label
          >
        </div>
      </section>
      <template v-if="form.enabled">
        <section class="panel">
          <h2>Common office hours</h2>
          <div class="calendar-row">
            <label>Office opens<input v-model="form.common.start" type="time" required /></label
            ><label>Office closes<input v-model="form.common.end" type="time" required /></label>
          </div>
          <div class="calendar-heading">
            <strong>Common lunch &amp; breaks</strong
            ><button
              type="button"
              class="text-button"
              @click="form.common.breaks.push({ label: 'Lunch', start: '13:00', end: '14:00' })"
            >
              Add lunch / break
            </button>
          </div>
          <div v-for="(pause, index) in form.common.breaks" :key="index" class="calendar-row calendar-pause">
            <label>Name<input v-model="pause.label" required maxlength="80" /></label
            ><label>Starts<input v-model="pause.start" type="time" required /></label
            ><label>Ends<input v-model="pause.end" type="time" required /></label
            ><button type="button" class="text-button" @click="form.common.breaks.splice(index, 1)">
              Remove
            </button>
          </div>
          <p v-if="!form.common.breaks.length" class="muted">No common lunch or breaks.</p>
          <h2>Weekly holidays</h2>
          <div class="weekday-chips">
            <label v-for="(day, index) in days" :key="day" class="calendar-check"
              ><input v-model="form.weekly_holidays" type="checkbox" :value="index" /> {{ day }}</label
            >
          </div>
        </section>
        <section class="panel">
          <div class="calendar-heading">
            <div>
              <h2>Different hours</h2>
              <p class="muted">
                Override a weekday or a particular date. Common lunch is inherited only when it fits that
                day's hours.
              </p>
            </div>
            <div class="actions">
              <button
                type="button"
                class="secondary"
                :disabled="form.weekday_overrides.length >= 7"
                @click="addOverride('weekday')"
              >
                Add weekday exception</button
              ><button type="button" class="secondary" @click="addOverride('date')">
                Add date exception
              </button>
            </div>
          </div>
          <div v-for="type in ['weekday', 'date']" :key="type">
            <article
              v-for="(hours, index) in form[type + '_overrides']"
              :key="index"
              class="calendar-exception"
            >
              <div class="calendar-row">
                <label v-if="type === 'weekday'"
                  >Weekday<select v-model.number="hours.weekday">
                    <option v-for="(day, weekday) in days" :key="day" :value="weekday">{{ day }}</option>
                  </select></label
                ><label v-else
                  >Date<input
                    v-model="hours.date"
                    type="date"
                    :min="form.range_start"
                    :max="form.range_end"
                    required /></label
                ><label class="calendar-check"><input v-model="hours.closed" type="checkbox" /> Closed</label
                ><label v-if="!hours.closed">Opens<input v-model="hours.start" type="time" required /></label
                ><label v-if="!hours.closed">Closes<input v-model="hours.end" type="time" required /></label
                ><button
                  type="button"
                  class="text-button"
                  @click="form[type + '_overrides'].splice(index, 1)"
                >
                  Remove exception
                </button>
              </div>
              <template v-if="!hours.closed"
                ><label
                  >Lunch &amp; breaks<select
                    :value="breakMode(hours)"
                    @change="changeBreakMode(hours, $event.target.value)"
                  >
                    <option value="common">Use common lunch when it fits</option>
                    <option value="custom">Custom lunch / breaks</option>
                    <option value="none">No lunch / breaks</option>
                  </select></label
                >
                <div
                  v-if="hours.breaks?.length"
                  v-for="(pause, pauseIndex) in hours.breaks || []"
                  :key="pauseIndex"
                  class="calendar-row"
                >
                  <input v-model="pause.label" aria-label="Break name" required /><input
                    v-model="pause.start"
                    type="time"
                    aria-label="Break starts"
                    required
                  /><input v-model="pause.end" type="time" aria-label="Break ends" required /><button
                    type="button"
                    class="text-button"
                    @click="hours.breaks.splice(pauseIndex, 1)"
                  >
                    Remove break
                  </button>
                </div>
                <button
                  v-if="hours.breaks !== null"
                  type="button"
                  class="text-button"
                  @click="hours.breaks.push({ label: 'Lunch', start: hours.start, end: hours.end })"
                >
                  Add custom break
                </button></template
              >
            </article>
          </div>
          <p v-if="!form.weekday_overrides.length && !form.date_overrides.length" class="muted">
            No exceptions. All working days use common hours.
          </p>
        </section>
        <section class="panel">
          <div class="calendar-heading">
            <h2>Dated holidays</h2>
            <button type="button" class="secondary" @click="form.holidays.push({ date: '', label: '' })">
              Add holiday
            </button>
          </div>
          <p class="muted">
            These dates are closed, including when other overrides exist. Extend the maintained range as
            holidays become known.
          </p>
          <div v-for="(holiday, index) in form.holidays" :key="index" class="calendar-row">
            <input
              v-model="holiday.date"
              type="date"
              aria-label="Holiday date"
              :min="form.range_start"
              :max="form.range_end"
              required
            /><input
              v-model="holiday.label"
              aria-label="Holiday name"
              placeholder="Holiday name"
              maxlength="100"
              required
            /><button type="button" class="text-button" @click="form.holidays.splice(index, 1)">
              Remove
            </button>
          </div>
        </section>
      </template>
    </fieldset>
    <p v-if="validation" class="notice error" role="alert">{{ validation }}</p>
    <button :disabled="busy || Boolean(validation)">{{ busy ? 'Saving...' : 'Save office calendar' }}</button>
  </form>
</template>
<style scoped>
.calendar-editor,
.calendar-fields {
  display: grid;
  gap: 16px;
}
.calendar-fields {
  border: 0;
  padding: 0;
  margin: 0;
  min-width: 0;
}
.calendar-fields .panel {
  margin: 0;
}
.calendar-row,
.calendar-heading,
.weekday-chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}
.calendar-row {
  margin: 10px 0;
}
.calendar-row > label {
  flex: 1;
  min-width: 130px;
}
.calendar-row > input {
  flex: 1;
  min-width: 100px;
  width: 130px;
}
.calendar-heading {
  justify-content: space-between;
  margin-top: 12px;
}
.calendar-check {
  display: flex;
  align-items: center;
  gap: 8px;
}
.calendar-check input {
  width: auto;
}
.weekday-chips label {
  padding: 7px 10px;
  border: 1px solid #d8e2ef;
  border-radius: 8px;
}
.calendar-exception {
  padding: 12px;
  margin-top: 12px;
  border: 1px solid #d8e2ef;
  border-radius: 8px;
}
.calendar-pause {
  border-bottom: 1px solid #e2e8f0;
  padding-bottom: 8px;
}
</style>
