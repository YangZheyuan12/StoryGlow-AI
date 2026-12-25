<script setup>
import { computed, ref } from 'vue'
import { getConversation, listMyConversations } from './api.js'
import { downloadStories, storyText } from './storyExport.js'

const props = defineProps({ items: Array, current: Object, busy: Boolean })
const emit = defineEmits(['notify'])
const dialog = ref(null)
const mode = ref('')
const ready = computed(() => (props.items || []).filter(s => s.ui_state === 'complete'))
const selected = ref([])
const title = ref('我的回忆录')
const author = ref('')
const accent = ref('374B7C')
const progress = ref('')
const error = ref('')
const memoir = computed(() => mode.value === 'memoir')

function open(kind, story) {
  mode.value = kind
  error.value = author.value = ''
  title.value = '我的回忆录'
  selected.value = story ? [story] : []
  dialog.value.showModal()
  dialog.value.scrollTop = 0
}
defineExpose({ open })

function move(index, delta) {
  const [story] = selected.value.splice(index, 1)
  selected.value.splice(index + delta, 0, story)
}

async function save(format) {
  if (progress.value || !selected.value.length) return
  error.value = ''
  progress.value = '正在准备故事…'
  try {
    const stories = []
    const summaries = props.current ? (await listMyConversations()).items : []
    for (const s of selected.value) {
      progress.value = '正在整理第 ' + (stories.length + 1) + ' 篇，共 ' + selected.value.length + ' 篇'
      const summary = summaries.find(row => row.conversation_id === s.conversation_id) || s
      stories.push(storyText(props.current || await getConversation(s.conversation_id), summary))
    }
    progress.value = '正在生成文件…'
    await downloadStories(stories, format, memoir.value ? {
      title: title.value.trim() || '我的回忆录', author: author.value.trim(), accent: accent.value,
    } : null)
    dialog.value.close()
    emit('notify', '已发起下载，请在浏览器的下载记录中查看。')
  } catch (e) {
    error.value = e.message || '导出失败，请重试。'
  } finally {
    progress.value = ''
  }
}
</script>

<template>
  <button v-if="current" type="button" class="btn btn-ghost" :disabled="busy" @click="open('single', current)">导出故事</button>
  <div v-else-if="ready.length" class="action-row export-tools">
    <button class="btn btn-primary" :disabled="busy" @click="open('memoir')">制作我的回忆录</button>
    <button class="btn btn-ghost" :disabled="busy" @click="open('batch')">批量导出</button>
  </div>
  <dialog ref="dialog" class="card-dialog export-dialog" aria-label="故事导出" @cancel="progress && $event.preventDefault()">
    <div class="dialog-content">
      <div class="card-head">
        <h2>{{ memoir ? '制作我的回忆录' : mode === 'batch' ? '批量导出' : '导出故事' }}</h2>
        <button type="button" class="btn btn-ghost" :disabled="!!progress" @click="dialog.close()">取消</button>
      </div>
      <fieldset :disabled="!!progress">
        <template v-if="memoir">
          <p class="hint-text">先给回忆录取个名字，再往下勾选故事、排好顺序。最后点「下载回忆录」，就能保存到您的设备上。</p>
          <label>书名<input v-model="title" maxlength="36" placeholder="我的回忆录"></label>
          <label>署名（选填）<input v-model="author" maxlength="24" placeholder="姓名或笔名"></label>
          <label>封面配色<select v-model="accent"><option value="374B7C">青蓝</option><option value="905031">暖棕</option><option value="266556">松绿</option></select></label>
          <div class="book-cover" :style="{ color: '#' + accent }">
            <small>回 忆 录</small><strong>{{ title.trim() || '我的回忆录' }}</strong><span>{{ author }}</span>
          </div>
        </template>
        <template v-if="mode !== 'single'">
          <div class="card-head">
            <b>已选 {{ selected.length }} / {{ ready.length }} 篇成稿</b>
            <button type="button" class="btn btn-ghost" @click="selected = selected.length === ready.length ? [] : [...ready]">{{ selected.length === ready.length ? '清空选择' : '全选' }}</button>
          </div>
          <label v-for="story in ready" :key="story.conversation_id" class="export-option">
            <input type="checkbox" v-model="selected" :value="story">
            <span>{{ story.title }}<small v-if="story.updated_at">{{ new Date(story.updated_at).toLocaleDateString('zh-CN') }}</small></span>
          </label>
          <h3 v-if="selected.length && memoir">目录与篇目顺序</h3>
          <div v-for="(story,i) in memoir ? selected : []" :key="story.conversation_id" class="export-option">
            <span>{{ i+1 }}　{{ story.title }}</span>
            <button type="button" class="btn btn-ghost" :disabled="i===0" @click="move(i,-1)">上移</button>
            <button type="button" class="btn btn-ghost" :disabled="i===selected.length-1" @click="move(i,1)">下移</button>
          </div>
        </template>
        <p v-else>《{{ current?.story_card?.title || selected[0]?.title || '未命名故事' }}》</p>
        <p class="hint-text">{{ memoir ? '含封面、可点击的目录，每篇另起一页。' : '只导出标题、更新日期和正文，不含聊天记录。' }}</p>
        <div class="action-row">
          <button v-if="!memoir" type="button" class="btn btn-ghost" :disabled="!selected.length" @click="save('txt')">纯文本 TXT</button>
          <button type="button" class="btn btn-primary" :disabled="!selected.length" @click="save('docx')">{{ memoir ? '下载回忆录（Word）' : 'Word 文档' }}</button>
        </div>
      </fieldset>
      <p v-if="progress" role="status">{{ progress }}</p>
      <p v-if="error" role="alert">{{ error }}</p>
    </div>
  </dialog>
</template>

<style scoped>
.export-dialog { width: min(94vw, 460px); font-size: var(--reading); overflow-wrap: anywhere; }
fieldset { min-width: 0; border: 0; padding: 0; margin: 0; display: grid; grid-template-columns: minmax(0,1fr); gap: 12px; }
.export-tools { margin: 14px 0; }
.export-option { display: flex; align-items: center; gap: 8px; min-height: 46px; border-bottom: 1px solid var(--line); }
.export-option span { flex: 1; min-width: 0; }
.export-option small { display:block; color: var(--muted); }
.export-option input { width: 23px; height: 23px; flex: none; accent-color: var(--primary); }
.export-dialog button { min-height: 44px; padding: 8px 12px; font-size: var(--helper); }
.book-cover { display: grid; place-items: center; gap: 12px; text-align:center; background:#fffaf0; border: 4px double currentColor; padding: 22px 10px; }
.book-cover strong { font-size: 24px; max-width: 100%; }
</style>
