<script setup>
import { onBeforeUnmount, ref } from 'vue'

const props = defineProps({ disabled: Boolean, remaining: Number })
const emit = defineEmits(['append'])
const dialog = ref(null)
const status = ref('')
const transcript = ref('')
const active = ref(false)
const stopping = ref(false)
let session
let timer

function finish(message) {
  clearTimeout(timer)
  const previous = session
  session = null
  active.value = stopping.value = false
  status.value = message
  try { previous?.abort() } catch { /* Already closed. */ }
}

function cancel() {
  finish('')
  dialog.value?.close()
}

function hide() {
  if (document.hidden && active.value) finish('已暂停收音，请检查已识别的文字。')
}

function start() {
  transcript.value = ''
  if (!dialog.value.open) dialog.value.showModal()
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition
  if (!Recognition || !window.isSecureContext) {
    status.value = '当前页面无法使用语音识别。您可以用输入法的麦克风，或直接打字。'
    return
  }
  window.dispatchEvent(new Event('storyglow-stop-reading'))
  status.value = '正在打开麦克风，如有提示，请允许使用。'
  active.value = true
  try {
    const mic = session = new Recognition()
    mic.lang = 'zh-CN'
    mic.continuous = true
    mic.interimResults = true
    mic.onstart = () => {
      if (session === mic && !stopping.value) status.value = '正在听，请慢慢说。'
    }
    mic.onresult = event => {
      if (session !== mic) return
      transcript.value = Array.from(event.results, r => r[0].transcript).join('').trim()
    }
    mic.onerror = event => {
      if (session !== mic) return
      const errors = {
        'not-allowed': '请在浏览器的网站设置里允许使用麦克风，再试一次。',
        'service-not-allowed': '浏览器无法使用语音服务，您可以用输入法的麦克风。',
        'audio-capture': '无法打开麦克风，请检查设备是否连接或被占用。',
        'network': '语音服务连接失败，请稍后再试，或用输入法的麦克风。',
        'no-speech': '没有听清，请靠近麦克风再说一次。'
      }
      finish(errors[event.error] || '语音识别中断了，您可以再试一次。')
    }
    mic.onend = () => {
      if (session === mic) finish(transcript.value ? '请核对文字，放入输入框后还可以修改。' : '未识别到文字，请再试一次。')
    }
    mic.start()
  } catch {
    finish('暂时无法打开麦克风，您可以用输入法的麦克风或打字。')
  }
}

function stop() {
  stopping.value = true
  status.value = '正在整理文字…'
  timer = setTimeout(() => finish('识别超时，请核对已显示的文字。'), 5000)
  try { session.stop() } catch { finish('已停止，请检查文字。') }
}

function accept() {
  if (active.value || !transcript.value || transcript.value.length > props.remaining) return
  cancel()
  emit('append', transcript.value)
}

document.addEventListener('visibilitychange', hide)
window.addEventListener('pagehide', cancel)
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', hide)
  window.removeEventListener('pagehide', cancel)
  cancel()
})
</script>

<template>
  <button type="button" class="btn btn-ghost voice-input" :disabled="disabled || !remaining" @click="start" aria-haspopup="dialog">
    <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v4M9 22h6"/></svg>
    语音输入
  </button>
  <dialog ref="dialog" class="card-dialog voice-dialog" aria-labelledby="voice-title" @cancel.prevent="cancel">
    <section class="dialog-content">
      <h2 id="voice-title">语音输入</h2>
      <p role="status">{{ status }}</p>
      <p v-if="transcript" class="voice-text">{{ transcript }}</p>
      <p v-if="transcript.length > remaining" role="alert">输入框还可放 {{ remaining }} 个字，请分段说，或先发送已有文字。</p>
      <p class="hint-text">浏览器可能联网识别语音。拾光不保存录音，文字由您确认后发送。</p>
      <div class="action-row">
        <button type="button" class="btn btn-ghost" @click="cancel">取消</button>
        <button v-if="active" type="button" class="btn btn-primary push" :disabled="stopping" @click="stop">说完了</button>
        <template v-else>
          <button v-if="transcript" type="button" class="btn btn-ghost" @click="start">重新说</button>
          <button v-if="transcript" type="button" class="btn btn-primary" :disabled="transcript.length > remaining" @click="accept">放入输入框</button>
          <button v-else type="button" class="btn btn-primary" @click="start">再试一次</button>
        </template>
      </div>
    </section>
  </dialog>
</template>
