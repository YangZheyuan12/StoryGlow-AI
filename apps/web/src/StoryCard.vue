<script setup>
defineProps({
  card: Object,
  editable: Boolean,
})
</script>

<template>
  <template v-if="card && editable">
    <label>故事标题 <input v-model="card.title" required></label>
    <label>发生的事 <textarea v-model="card.event" rows="2" required /></label>
    <label>经过和细节 <textarea v-model="card.action" rows="3" /></label>
    <label>后来怎么样 <textarea v-model="card.result" rows="2" /></label>
    <label>当时的感受 <textarea v-model="card.feeling" rows="2" /></label>
  </template>
  <dl v-else-if="card" class="facts">
    <template v-for="[label, value] in [
      ['故事标题', card.title],
      ['发生的事', card.event],
      ['经过和细节', card.action],
      ['后来怎么样', card.result],
      ['当时的感受', card.feeling],
    ]" :key="label">
      <dt v-if="value">{{ label }}</dt>
      <dd v-if="value">{{ value }}</dd>
    </template>
  </dl>
  <p v-else class="muted">还没有整理出故事要点。您可以先说一件想分享的事。</p>
</template>
