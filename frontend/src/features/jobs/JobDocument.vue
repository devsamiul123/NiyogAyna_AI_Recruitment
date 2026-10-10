<script setup>
import { computed } from 'vue'
import { documentBlocks, inlineText } from './document.js'

const props = defineProps({ text: { type: String, default: '' } })
const blocks = computed(() => documentBlocks(props.text))
</script>

<template>
  <article class="jd-document">
    <template v-for="(block, index) in blocks" :key="index">
      <component :is="'h' + block.level" v-if="block.type === 'heading'">
        <template v-for="(part, partIndex) in inlineText(block.text)" :key="partIndex">
          <strong v-if="part.bold">{{ part.text }}</strong>
          <template v-else>{{ part.text }}</template>
        </template>
      </component>
      <ul v-else-if="block.type === 'list'">
        <li v-for="(item, itemIndex) in block.items" :key="itemIndex">
          <template v-for="(part, partIndex) in inlineText(item)" :key="partIndex">
            <strong v-if="part.bold">{{ part.text }}</strong>
            <template v-else>{{ part.text }}</template>
          </template>
        </li>
      </ul>
      <p v-else>
        <template v-for="(part, partIndex) in inlineText(block.text)" :key="partIndex">
          <strong v-if="part.bold">{{ part.text }}</strong>
          <template v-else>{{ part.text }}</template>
        </template>
      </p>
    </template>
  </article>
</template>
