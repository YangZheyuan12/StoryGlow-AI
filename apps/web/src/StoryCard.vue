<script setup>
defineProps({
  card: Object,
  editable: Boolean,
})
</script>

<template>
  <template v-if="card && editable">
    <label>故事标题 <input v-model="card.title" required></label>
    <label>什么时候 <textarea v-model="card.time" rows="1" /></label>
    <label>在哪里 <textarea v-model="card.place" rows="1" /></label>
    <label>有哪些人 <textarea v-model="card.people" rows="1" /></label>
    <label>发生了什么 <textarea v-model="card.event" rows="2" required /></label>
    <label>事情的经过 <textarea v-model="card.action" rows="3" /></label>
    <label>后来怎么样 <textarea v-model="card.result" rows="2" /></label>
    <label>感受和想法 <textarea v-model="card.feeling" rows="2" /></label>
  </template>
  <dl v-else-if="card" class="facts">
    <template v-for="[label, value] in [
      ['故事标题', card.title],
      ['什么时候', card.time],
      ['在哪里', card.place],
      ['有哪些人', card.people],
      ['发生了什么', card.event],
      ['事情的经过', card.action],
      ['后来怎么样', card.result],
      ['感受和想法', card.feeling],
    ]" :key="label">
      <dt v-if="value">{{ label }}</dt>
      <dd v-if="value">{{ value }}</dd>
    </template>
  </dl>
  <p v-else class="muted">还没有整理出故事要点。您可以先说一件想分享的事。</p>
</template>
