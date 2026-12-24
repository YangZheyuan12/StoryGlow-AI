<script setup>
import { ref } from 'vue'
import { photoEnabled } from './api.js'

const props = defineProps({ begin: Function })
const dialog = ref(null)
const picker = ref(null)
const preview = ref('')
const error = ref('')
const enabled = ref(false)
const busy = ref(false)
const preparing = ref(false)
let version = 0

function open() {
  const id = ++version
  enabled.value = false
  dialog.value.showModal()
  photoEnabled().then(value => {
    if (version === id) enabled.value = value
  }).catch(() => {})
}
defineExpose({ open })

function reset() {
  version++
  preview.value = error.value = picker.value.value = ''
}

async function choose() {
  const file = picker.value.files[0]
  if (!file) return
  picker.value.value = preview.value = error.value = ''
  if (file.size > 15 * 1024 * 1024 || !['image/jpeg','image/png','image/webp'].includes(file.type)) {
    error.value = '请选择不超过 15 MB 的 JPG、PNG 或 WebP 照片。'
    return
  }
  preparing.value = true
  const url = URL.createObjectURL(file)
  try {
    const image = new Image()
    image.src = url
    await image.decode()
    const canvas = document.createElement('canvas')
    const ratio = Math.min(1, 1280 / Math.max(image.width, image.height))
    canvas.width = Math.max(1, Math.round(image.width * ratio))
    canvas.height = Math.max(1, Math.round(image.height * ratio))
    const ctx = canvas.getContext('2d')
    ctx.fillStyle = '#fff'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height)
    for (const quality of [0.83, 0.65, 0.45]) {
      const data = canvas.toDataURL('image/jpeg', quality)
      if (data.startsWith('data:image/jpeg;base64,') && data.length <= 1200023) {
        preview.value = data
        return
      }
    }
    error.value = '照片过大，请换一张小一些的照片。'
  } catch {
    error.value = '这张照片打不开，请换一张试试。'
  } finally {
    URL.revokeObjectURL(url)
    preparing.value = false
  }
}

async function begin(upload) {
  if (busy.value || !preview.value) return
  busy.value = true
  error.value = ''
  try {
    await props.begin({ preview: preview.value, jpeg: upload ? preview.value.split(',')[1] : null })
    dialog.value.close()
  } catch (e) {
    error.value = e.status ? e.message : '连接超时或网络不可用，请重试。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <dialog ref="dialog" class="card-dialog photo-start" aria-labelledby="photo-title" @close="reset"
    @cancel="(busy || preparing) && $event.preventDefault()">
    <section class="dialog-content">
      <h2 id="photo-title">从照片开始</h2>
      <p v-if="!preview">选一张让您想起往事的照片。选好后可以先看看，也可以更换。</p>
      <img v-else :src="preview" alt="您选中的照片">
      <input hidden ref="picker" type="file" accept="image/jpeg,image/png,image/webp" @change="choose">
      <button class="btn btn-ghost" type="button" :disabled="busy || preparing" @click="picker.click()">{{ preview ? '换一张' : '选择照片' }}</button>
      <p v-if="preview && enabled">点「请助手看照片」会把压缩图发给视觉模型，用来提一个问题。拾光不保存照片。</p>
      <p v-else-if="preview">当前未启用照片识别。您可以看着照片回忆，助手会先问一个通用问题，照片不会上传。</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <p v-if="busy || preparing" role="status">{{ preparing ? '正在准备照片…' : '正在准备第一个问题…' }}</p>
      <div class="action-row">
        <button type="button" class="btn btn-ghost" :disabled="busy || preparing" @click="dialog.close()">返回</button>
        <button v-if="preview" type="button" class="btn" :class="enabled ? 'btn-ghost' : 'btn-primary'" :disabled="busy" @click="begin(false)">看图讲述（不上传）</button>
        <button v-if="preview && enabled" type="button" class="btn btn-primary" :disabled="busy" @click="begin(true)">请助手看照片</button>
      </div>
    </section>
  </dialog>
</template>

<style scoped>
.photo-start img { width: 100%; max-height: 34vh; object-fit: contain; border-radius: 12px; }
.photo-start .btn { min-height: 48px; font-size: 17px; }
.photo-start p { font-size: 17px; line-height: 1.65; }
.photo-start input[hidden] { display: none; }
</style>
