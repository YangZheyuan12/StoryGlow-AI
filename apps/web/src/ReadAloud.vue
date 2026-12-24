<script>
let activeReader = null
</script>

<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import { createReader } from './speech.js'

const props = defineProps({ text: String, label: { type: String, default: '听一听' } })
const status = ref('idle')
const message = ref('')
const reader = window.speechSynthesis && window.SpeechSynthesisUtterance
  ? createReader(window.speechSynthesis, window.SpeechSynthesisUtterance, (state, error) => {
    status.value = state
    message.value = error
    if (state === 'idle' && activeReader === reader) activeReader = null
  }) : null

function toggle() {
  if (!reader) {
    message.value = '这个浏览器暂时不能朗读，您可以换个浏览器试试。'
    return
  }
  if (status.value === 'reading') return reader.pause()
  if (status.value === 'paused') return reader.resume()
  activeReader?.stop()
  reader.start(props.text)
  if (status.value === 'reading') activeReader = reader
}

function stop() { reader?.stop() }
function hide() { if (document.hidden) stop() }
watch(() => props.text, stop)
function trackPlayback(state) {
  const method = state === 'idle' ? 'removeEventListener' : 'addEventListener'
  document[method]('visibilitychange', hide)
  window[method]('pagehide', stop)
  window[method]('storyglow-stop-reading', stop)
}
watch(status, trackPlayback)
onBeforeUnmount(() => {
  trackPlayback('idle')
  stop()
})
</script>

<template>
  <div class="read-controls">
    <button type="button" class="listen" @click="toggle">
      <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path v-if="status === 'reading'" d="M8 5v14M16 5v14" stroke-width="3"/>
        <path v-else d="M3 9h4l5-4v14l-5-4H3z M16 9q3 3 0 6 M19 6q6 6 0 12"/>
      </svg>
      {{ status === 'reading' ? '暂停' : status === 'paused' ? '继续朗读' : label }}
    </button>
    <button v-if="status !== 'idle'" type="button" @click="stop">停止</button>
    <span v-if="message" role="status">{{ message }}</span>
  </div>
</template>

<style scoped>
.read-controls { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin: 6px 0; font-size: var(--helper); }
.read-controls button { display: inline-flex; align-items: center; gap: 5px; background: var(--surface); color: var(--ink); border: 1px solid var(--line); border-radius: 12px; min-height: 46px; padding: 6px 10px; }
.listen svg { color: var(--primary); }
.done-box .read-controls { justify-content: center; }
</style>
