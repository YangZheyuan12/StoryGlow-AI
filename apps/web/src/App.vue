<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import StoryCard from './StoryCard.vue'
import ProfileForm from './ProfileForm.vue'
import { createConversation, getConversation, interact, usingMock } from './api.js'

const state = ref(null)
const history = ref([])
const input = ref('')
const reviewCard = ref(null)
const draft = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')
const cardDialog = ref(null)
const cardButton = ref(null)
const title = ref(null)
const composer = ref(null)
const transcript = ref(null)
const clientId = crypto.randomUUID()
const retryRequest = ref(null)
const profileKey = 'story-ai.profile.v1'
const profile = ref(readProfile())
const remembered = ref(Boolean(profile.value))
const editingProfile = ref(!profile.value)

function readProfile() {
  try {
    const record = JSON.parse(localStorage.getItem(profileKey))
    if (typeof record?.ageRange === 'string' && record.ageRange
      && typeof record.gender === 'string' && record.gender && Array.isArray(record.hobbies)
      && record.hobbies.every(hobby => typeof hobby === 'string')) return record
  } catch {
    // This browser may block local storage.
  }
  return null
}

async function saveProfile(value, remember) {
  profile.value = value
  remembered.value = remember
  let storageError = ''
  try {
    if (remember) localStorage.setItem(profileKey, JSON.stringify(value))
    else localStorage.removeItem(profileKey)
  } catch {
    remembered.value = Boolean(readProfile())
    storageError = '当前浏览器无法更新本机保存的资料。'
  }
  editingProfile.value = false
  if (!state.value) await start()
  if (storageError) notice.value = storageError
  await nextTick()
  title.value?.focus()
}

const phase = computed(() => state.value?.ui_state)
const actions = computed(() => state.value?.actions ?? [])
const can = type => actions.value.some(action => action.type === type)

function apply(response) {
  state.value = response
  if (response.ui_state === 'review' && response.story_card) {
    const { event, details, result, feelings } = response.story_card
    reviewCard.value = { event: event ?? '', details: details?.join('\n') ?? '', result: result ?? '', feelings: feelings?.join('\n') ?? '' }
  }
  if (response.ui_state === 'draft') draft.value = response.draft ?? ''
}

async function start() {
  busy.value = true
  error.value = notice.value = ''
  try {
    const response = await createConversation(clientId, profile.value)
    input.value = draft.value = ''
    retryRequest.value = null
    reviewCard.value = null
    history.value = [{ role: 'guide', text: response.question || response.message }]
    apply(response)
  } catch (failure) {
    error.value = failure.message
  } finally {
    busy.value = false
  }
}

async function submit({ content = null, command = null, payload = null, request = null } = {}) {
  if (busy.value || !state.value) return false
  const sessionId = state.value.conversation_id
  const before = phase.value
  const body = request || {
    request_id: crypto.randomUUID(), version: state.value.version,
    input_type: command ? 'command' : 'text', content, command, payload,
  }
  busy.value = true
  error.value = notice.value = ''
  retryRequest.value = null
  try {
    const response = await interact(sessionId, body)
    if (body.input_type === 'text' && response.ui_state !== 'error') {
      history.value.push({ role: 'user', text: body.content })
      if (input.value.trim() === body.content) input.value = ''
    }
    if (response.ui_state === 'question' && (response.question || response.message)) {
      history.value.push({ role: 'guide', text: response.question || response.message })
    }
    if (response.ui_state === 'error') {
      error.value = response.message || '暂时没能完成，请重试。'
      retryRequest.value = body
      return false
    }
    apply(response)
    await nextTick()
    if (before !== phase.value) title.value?.focus()
    if (phase.value === 'question' && transcript.value) {
      transcript.value.scrollTop = transcript.value.scrollHeight
    }
    return true
  } catch (failure) {
    error.value = failure.status === 404 ? '这段对话已失效，请重新开始。' : failure.message
    if ([409, 422].includes(failure.status)) {
      try {
        const current = await getConversation(sessionId)
        const currentQuestion = current.question || current.message
        if (current.ui_state === 'question' && currentQuestion && history.value.at(-1)?.text !== currentQuestion) {
          history.value.push({ role: 'guide', text: currentQuestion })
        }
        apply(current)
      } catch {
        error.value = '暂时无法恢复对话。您可以保留当前输入，稍后再试。'
      }
    } else if (!failure.status || [429, 502].includes(failure.status)) {
      retryRequest.value = body
    }
    if (failure.status === 404) retryRequest.value = 'start'
    return false
  } finally {
    busy.value = false
  }
}

function send() {
  const content = input.value.trim()
  if (content) return submit({ content })
}

function runAction(command) {
  return submit({ command })
}

function sameCard(a, b) {
  return a.event === b.event && a.result === b.result
    && a.details.join('\n') === (b.details ?? []).join('\n')
    && a.feelings.join('\n') === (b.feelings ?? []).join('\n')
}

async function confirm() {
  if (!reviewCard.value || busy.value) return
  const { event, details, result, feelings } = reviewCard.value
  if (!event.trim()) {
    error.value = '请在「发生的事」里留下一句经历。'
    return
  }
  const lines = value => value.split('\n').map(line => line.trim()).filter(Boolean)
  const card = { event: event.trim(), details: lines(details), result: result.trim(), feelings: lines(feelings) }
  if (!sameCard(card, state.value.story_card)) {
    if (!await submit({ command: 'edit_card', payload: { story_card: card } })) return
  }
  if (phase.value === 'review' && can('confirm_card')) await runAction('confirm_card')
}

function retry() {
  if (retryRequest.value === 'start' || !state.value) return start()
  if (retryRequest.value) return submit({ request: retryRequest.value })
}

async function copy() {
  const text = draft.value.trim()
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    notice.value = '已复制，可以粘贴到朋友圈。'
  } catch {
    composer.value?.focus()
    composer.value?.select()
    notice.value = '已选中短文，您可以手动复制。'
  }
}

onMounted(() => {
  if (profile.value) start()
})
</script>

<template>
  <header class="site-header">
    <div class="header-inner">
      <div class="brand">
        <svg class="brand-mark" viewBox="0 0 32 32" aria-hidden="true"><path d="M16 25c-3-4-7-5-12-4V8c5-1 9 0 12 4 3-4 7-5 12-4v13c-5-1-9 0-12 4Zm0 0V12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
        <span>拾光故事</span>
      </div>
      <div v-if="!editingProfile" class="header-actions">
        <button class="quiet" type="button" :disabled="busy" @click="editingProfile = true">修改基本信息</button>
        <button v-if="phase" ref="cardButton" class="outline" type="button" @click="cardDialog.showModal()">
          查看故事卡
        </button>
      </div>
    </div>
  </header>

  <main v-if="editingProfile" class="workspace">
    <ProfileForm :profile="profile" :remembered="remembered" @save="saveProfile" @cancel="editingProfile = false" />
  </main>
  <main v-else class="workspace">
    <div class="heading">
      <h1 ref="title" tabindex="-1">{{ { question: '今天，想讲哪一件事？', review: '核对您的故事', draft: '您的故事短文', end: '这次讲完了' }[phase] || '拾光故事' }}</h1>
      <template v-if="phase === 'question' && history.length === 1">
        <p>拾光故事帮您把自己的经历整理成一篇短文。</p>
        <p>与AI助手倾诉并核对您的想法吧。</p>
      </template>
      <p v-else>{{ { question: '慢慢来，一次说一点就好。', review: '请看看这些要点，有需要的话可以直接修改。', draft: '您可以改成自己喜欢的说法，再复制分享。' }[phase] }}</p>
    </div>

    <dialog ref="cardDialog" class="card-dialog" aria-labelledby="card-title" @close="cardButton?.focus()" @click.self="cardDialog.close()">
      <section class="dialog-content">
        <div class="dialog-head">
          <h2 id="card-title">我的故事卡</h2>
          <button type="button" class="outline" autofocus @click="cardDialog.close()">关闭</button>
        </div>
        <p v-if="state?.story_card" class="card-status">{{ phase === 'draft' || state?.draft ? '已核对' : '待核对' }}</p>
        <StoryCard :card="state?.story_card" />
      </section>
    </dialog>

    <div class="panel" :aria-busy="busy">
      <section v-if="phase === 'question'" class="conversation">
        <ol ref="transcript" class="transcript" aria-label="对话记录" aria-live="polite">
          <li v-for="(entry, index) in history" :key="index" :class="entry.role">
            <div class="speaker">{{ entry.role === 'guide' ? '故事助手' : '您' }}</div>
            <p>{{ entry.text }}</p>
          </li>
        </ol>
        <form class="composer" @submit.prevent="send">
          <label for="answer">您想说的话</label>
          <textarea id="answer" v-model="input" rows="3" placeholder="在这里打字……" />
          <div class="buttons">
            <button v-if="can('skip')" type="button" class="quiet" :disabled="busy" @click="runAction('skip')">跳过</button>
            <button v-if="can('organize')" type="button" class="outline" :disabled="busy" @click="runAction('organize')">先整理</button>
            <button class="primary push" type="submit" :disabled="busy || !input.trim()">发送</button>
          </div>
        </form>
      </section>

      <form v-else-if="phase === 'review'" class="form-panel" @submit.prevent="confirm">
        <StoryCard :card="reviewCard" :editable="can('edit_card')" />
        <div class="buttons">
          <button v-if="can('add_more')" class="outline" type="button" :disabled="busy" @click="runAction('add_more')">返回补充</button>
          <button v-if="can('confirm_card')" class="primary push" type="submit" :disabled="busy">确认并生成</button>
        </div>
      </form>

      <section v-else-if="phase === 'draft'" class="form-panel">
        <label for="draft">短文</label>
        <textarea id="draft" ref="composer" v-model="draft" rows="9" />
        <p class="muted">分享前，请留意姓名、电话、住址等个人信息。</p>
        <div class="buttons">
          <button v-if="can('regenerate')" class="outline" type="button" :disabled="busy" @click="runAction('regenerate')">重新生成</button>
          <button v-if="can('finish')" class="outline" type="button" :disabled="busy" @click="runAction('finish')">完成</button>
          <button class="primary push" type="button" :disabled="busy || !draft.trim()" @click="copy">复制短文</button>
        </div>
      </section>

      <section v-else-if="phase === 'end'" class="form-panel">
        <p>{{ state.message }}</p>
        <button class="primary" type="button" :disabled="busy" @click="start">讲一个新故事</button>
      </section>

      <div v-if="error" class="feedback" role="alert">
        <p>{{ error }}</p>
        <button v-if="retryRequest || !state" class="outline" type="button" :disabled="busy" @click="retry">
          {{ retryRequest === 'start' ? '重新开始' : '重试' }}
        </button>
      </div>
      <p v-if="busy || notice" role="status" class="status">{{ busy ? '请稍等，正在处理…' : notice }}</p>
    </div>
    <p v-if="usingMock" class="mode">本地演示 · 请使用虚构或脱敏的故事</p>
  </main>
</template>
