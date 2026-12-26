<script setup>
import StoryExport from './StoryExport.vue'
import { computed, nextTick, onMounted, ref } from 'vue'
import PhotoStart from './PhotoStart.vue'
import VoiceInput from './VoiceInput.vue'
import ReadAloud from './ReadAloud.vue'
import StoryCard from './StoryCard.vue'
import ProfileForm from './ProfileForm.vue'
import LibraryView from './LibraryView.vue'
import CommunityView from './CommunityView.vue'
import AuthView from './AuthView.vue'
import ModelSettings from './ModelSettings.vue'
import {
  apiContract,
  createModel,
  createConversation,
  deleteModel,
  getConversation,
  interact,
  deleteAccount,
  exportMyData,
  fetchMe,
  fetchMyOverview,
  fetchModelUsage,
  fetchQuota,
  listModels,
  logout,
  publishStory,
  selectConversationModel,
  setDefaultModel,
  testModel,
  updateMe,
  updateModel,
  guestDemo,
  usingMock,
} from './api.js'
import { createId } from './ids.js'
import { clearSession, readUser, saveUser } from './auth.js'

const state = ref(null)
const history = ref([])
const pendingText = ref('')
const visibleHistory = computed(() => pendingText.value
  ? [...history.value, { role: 'user', text: pendingText.value }]
  : history.value)
const input = ref('')
const reviewCard = ref(null)
const draft = ref('')
const editingDraft = ref(false)
async function editDraft() {
  editingDraft.value = true
  await nextTick()
  composer.value?.focus()
}
const check = computed(() => state.value?.draft?.verification)
const changed = computed(() => draft.value !== state.value?.draft?.content)
const approved = computed(() => !changed.value && (
  (check.value?.status === 'passed' && !check.value.ai_additions?.length) ||
  !!state.value?.draft?.confirmed_at
))
// Show only excerpts present in this draft, never the evaluator's internal notes.
const reminders = computed(() => {
  const text = state.value?.draft?.content || ''
  const excerpts = (check.value?.ai_additions || []).map(item => item.text)
  for (const issue of check.value?.issues || []) {
    for (const match of issue.matchAll(/[“「『"]([^”」』"]+)[”」』"]/gu)) {
      excerpts.push(match[1])
    }
  }
  return [...new Set(excerpts.filter(part => part.trim() && text.includes(part)))]
})
const largeText = ref(false)
try { largeText.value = localStorage.getItem('storyglow.largeText') === '1' } catch {}
function toggleTextSize() {
  largeText.value = !largeText.value
  try { localStorage.setItem('storyglow.largeText', largeText.value ? '1' : '0') } catch {}
}
const draftTitle = computed(() => state.value?.story_card?.title?.trim() || '')
const draftCharacterCount = computed(() => draft.value.replace(/\s/gu, '').length)
const spokenStory = computed(() => {
  const title = draftTitle.value
  return title && draft.value.split('\n')[0].trim() !== title ? [title, draft.value].join('\n') : draft.value
})
const busy = ref(false)
const busyMessage = ref('')
const error = ref('')
const notice = ref('')
const photoGuide = ref(null)
const photoPreview = ref('')
const guideDialog = ref(null)
const cardDialog = ref(null)
const cardButton = ref(null)
const title = ref(null)
const composer = ref(null)
const transcript = ref(null)
const screen = ref(null)
const clientId = createId()
const retryRequest = ref(null)
const account = ref(guestDemo ? null : readUser())
const signedIn = computed(() => guestDemo || usingMock || Boolean(account.value))
const accountName = computed(() => account.value?.display_name || account.value?.username || '我')
const avatarText = computed(() => (accountName.value || '我').slice(0, 1))
const profileSummary = computed(() => {
  const details = [profile.value?.occupation, profile.value?.city]
  if (profile.value?.hobbies?.length) details.push(profile.value.hobbies.join('、'))
  return details.filter(Boolean).join(' · ') || '还没有填写职业、城市和爱好'
})
const published = ref(false)
const quota = ref(null)
const modelConfigs = ref([])
const modelUsage = ref(null)
const accountModelUsage = ref(null)
const modelsLoading = ref(false)
const modelSaving = ref(false)
const modelFeedback = ref('')
const myOverview = ref({
  stats: { stories_written: 0, material_favorites: 0, likes_received: 0 },
  recent_stories: [],
  favorite_material_ids: [],
})

function applyOverview(value) {
  if (value?.stats && Array.isArray(value.recent_stories)) myOverview.value = value
}

async function refreshOverview() {
  if (guestDemo || !account.value) return
  try {
    applyOverview(await fetchMyOverview())
  } catch (failure) {
    notify(failure.message)
  }
}

const selectedModelName = computed(() => {
  if (!state.value?.model_config_id) return '系统模型（Dify）'
  return modelConfigs.value.find(
    item => item.model_config_id === state.value.model_config_id,
  )?.display_name || '已删除或不可用的模型'
})

function formatTokens(value) {
  return Number(value || 0).toLocaleString('zh-CN')
}

async function refreshModels() {
  if (usingMock || guestDemo || !account.value) return
  modelsLoading.value = true
  try {
    modelConfigs.value = (await listModels()).items || []
  } catch (failure) {
    modelFeedback.value = failure.message
  } finally {
    modelsLoading.value = false
  }
}

async function refreshModelUsage() {
  if (usingMock || guestDemo || !account.value) return
  try {
    const conversationId = state.value?.conversation_id || null
    const [conversationUsage, accountUsage] = await Promise.all([
      fetchModelUsage(conversationId),
      conversationId ? fetchModelUsage(null) : Promise.resolve(null),
    ])
    modelUsage.value = conversationUsage
    accountModelUsage.value = accountUsage
      ? { ...accountUsage, conversation: conversationUsage.conversation }
      : conversationUsage
  } catch (failure) {
    modelFeedback.value = failure.message
  }
}

async function refreshModelData() {
  await Promise.all([refreshModels(), refreshModelUsage()])
}

async function refreshQuota() {
  if (guestDemo || !account.value) return
  try {
    quota.value = await fetchQuota()
  } catch {
    quota.value = null
  }
}

async function saveModelConfig({ modelConfigId, payload }) {
  modelSaving.value = true
  modelFeedback.value = ''
  try {
    if (modelConfigId) await updateModel(modelConfigId, payload)
    else await createModel({ ...payload, api_key: payload.api_key })
    await refreshModels()
    modelFeedback.value = modelConfigId ? '模型配置已更新。' : '模型配置已保存。'
  } catch (failure) {
    modelFeedback.value = `保存失败：${failure.message}`
  } finally {
    modelSaving.value = false
  }
}

async function removeModelConfig(modelConfigId) {
  modelSaving.value = true
  modelFeedback.value = ''
  try {
    if (state.value?.model_config_id === modelConfigId && phase.value !== 'complete') {
      apply(await selectConversationModel(
        state.value.conversation_id,
        state.value.version,
        null,
      ))
    }
    await deleteModel(modelConfigId)
    await refreshModelData()
    modelFeedback.value = '模型配置已删除，故事内容未受影响。'
  } catch (failure) {
    modelFeedback.value = `删除失败：${failure.message}`
  } finally {
    modelSaving.value = false
  }
}

async function makeDefaultModel(modelConfigId) {
  modelSaving.value = true
  modelFeedback.value = ''
  try {
    await setDefaultModel(modelConfigId)
    await refreshModels()
    modelFeedback.value = '已设为新故事的默认模型。'
  } catch (failure) {
    modelFeedback.value = `设置失败：${failure.message}`
  } finally {
    modelSaving.value = false
  }
}

async function runModelTest(modelConfigId) {
  modelSaving.value = true
  modelFeedback.value = '正在测试模型连接…'
  try {
    const result = await testModel(modelConfigId)
    modelFeedback.value = `${result.message} 用量 ${formatTokens(result.total_tokens)} tokens，耗时 ${result.duration_ms} ms。`
  } catch (failure) {
    modelFeedback.value = `连接测试失败：${failure.message}`
  } finally {
    modelSaving.value = false
  }
}

async function changeConversationModel(event) {
  if (!state.value || busy.value) return
  const previous = state.value.model_config_id || ''
  const next = event.target.value || null
  busy.value = true
  busyMessage.value = '正在切换本故事使用的模型…'
  error.value = ''
  try {
    apply(await selectConversationModel(
      state.value.conversation_id,
      state.value.version,
      next,
    ))
    notify(`本故事已切换为${selectedModelName.value}`)
    await refreshModelUsage()
  } catch (failure) {
    event.target.value = previous
    error.value = failure.message
    if (failure.status === 409) {
      try { apply(await getConversation(state.value.conversation_id)) } catch { /* keep error */ }
    }
  } finally {
    busy.value = false
    busyMessage.value = ''
  }
}

const profileKey = 'story-ai.profile.v1'
const conversationKey = guestDemo ? 'story-ai.guest.v1' : 'story-ai.conversation.v1'
const profile = ref(guestDemo ? null : readProfile())
const remembered = ref(Boolean(profile.value))
const editingProfile = ref(!profile.value)
const profileSaving = ref(false)
const profileError = ref('')

const activeTab = ref('design')
const tabDirection = ref('forward')
const tabMotion = ref(false)
const theme = ref('light')
const toastText = ref('')
let toastTimer = null
let tabMotionTimer = null
let swipeStart = null

const preferenceKey = 'story-ai.preferences.v1'
const preferences = ref(readPreferences() ?? {
  style: '朴实真诚', length: '500 字左右', polish: true,
})
const cardFields = [
  { key: 'title', label: '标题' },
  { key: 'time', label: '什么时候' },
  { key: 'place', label: '在哪里' },
  { key: 'people', label: '有哪些人' },
  { key: 'event', label: '发生了什么' },
  { key: 'action', label: '事情的经过' },
  { key: 'result', label: '后来怎么样' },
  { key: 'feeling', label: '感受和想法' },
]
const answerBox = ref(null)
const cardOpen = ref(false)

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

function readPreferences() {
  let saved
  try { saved = JSON.parse(localStorage.getItem(preferenceKey)) } catch { return null }
  if (!saved || typeof saved !== 'object' || Array.isArray(saved)) return null
  return {
    style: ['温暖回忆', '轻松幽默'].includes(saved.style) ? saved.style : '朴实真诚',
    length: ['100 字以内', '150 字左右', '200 字以上', '300 字左右', '500 字左右', '800 字左右'].includes(saved.length) ? saved.length : '500 字左右',
    polish: saved.polish !== false,
  }
}

function requestPreferences() {
  const saved = readPreferences()
  if (!saved) return undefined
  saved.address = '您'
  return saved
}

const community = ref(null)
function showNotifications() {
  switchTab('community')
  community.value?.openNotifications()
}

function notify(message) {
  toastText.value = message
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { toastText.value = '' }, 2600)
}

async function onAuthenticated(session) {
  account.value = session.user
  refreshModelData()
  refreshQuota()
  refreshOverview()
  saveUser(session.user)
  if (session.user.profile) {
    profile.value = session.user.profile
    remembered.value = true
    editingProfile.value = false
    await restoreConversation()
  } else {
    // No profile yet: collect it first, then saveProfile starts the conversation.
    profile.value = null
    remembered.value = false
    editingProfile.value = true
    switchTab('profile')
  }
}

async function signOut() {
  photoPreview.value = ''
  await logout()
  clearSession()
  account.value = null
  profile.value = null
  remembered.value = false
  editingProfile.value = true
  state.value = null
  history.value = []
  published.value = false
  modelConfigs.value = []
  modelUsage.value = null
  accountModelUsage.value = null
  quota.value = null
  applyOverview({
    stats: { stories_written: 0, material_favorites: 0, likes_received: 0 },
    recent_stories: [],
    favorite_material_ids: [],
  })
  notify('已退出登录')
}

async function openConversation(conversationId) {
  if (!conversationId || busy.value) return
  switchTab('design')
  busy.value = true
  busyMessage.value = '正在打开这篇故事…'
  error.value = ''
  try {
    apply(await getConversation(conversationId))
    cardOpen.value = phase.value === 'review'
    refreshQuota()
    refreshModelUsage()
    if (!history.value.length && state.value?.ui_state === 'question') {
      history.value = [{ role: 'guide', text: questionText(state.value) }]
    }
  } catch (failure) {
    error.value = failure.message
  } finally {
    busy.value = false
    busyMessage.value = ''
  }
}

const deleting = ref(false)
const deletePassword = ref('')
const deleteError = ref('')

async function downloadMyData() {
  if (busy.value) return
  busy.value = true
  busyMessage.value = '正在整理您的数据…'
  try {
    const data = await exportMyData()
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const link = document.createElement('a')
    const stamp = new Date().toISOString().slice(0, 10)
    link.href = URL.createObjectURL(blob)
    link.download = `storyglow-export-${stamp}.json`
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 1000)
    notify('已导出，文件在浏览器的下载位置')
  } catch (failure) {
    notify(failure.message)
  } finally {
    busy.value = false
    busyMessage.value = ''
  }
}

function openDelete() {
  deleting.value = true
  deletePassword.value = ''
  deleteError.value = ''
}

async function confirmDelete() {
  if (!deletePassword.value || busy.value) return
  busy.value = true
  deleteError.value = ''
  try {
    await deleteAccount(deletePassword.value)
    deleting.value = false
    account.value = null
    profile.value = null
    remembered.value = false
    editingProfile.value = true
    state.value = null
    history.value = []
    published.value = false
    modelConfigs.value = []
    modelUsage.value = null
    accountModelUsage.value = null
    quota.value = null
    applyOverview({
      stats: { stories_written: 0, material_favorites: 0, likes_received: 0 },
      recent_stories: [],
      favorite_material_ids: [],
    })
    notify('账号和全部数据已永久删除')
  } catch (failure) {
    deleteError.value = failure.message
  } finally {
    busy.value = false
    deletePassword.value = ''
  }
}

async function publishCurrent() {
  if (!approved.value) return
  if (!state.value || busy.value) return
  busy.value = true
  busyMessage.value = '正在发布到社区…'
  try {
    await publishStory(state.value.conversation_id)
    published.value = true
    refreshOverview()
    notify('已发布到社区')
  } catch (failure) {
    error.value = failure.message
  } finally {
    busy.value = false
    busyMessage.value = ''
  }
}

function switchTab(tab) {
  if (tab === activeTab.value) {
    const behavior = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'
    nextTick(() => { if (screen.value) screen.value.scrollTo({ top: 0, behavior }) })
    return
  }
  const currentIndex = tabs.findIndex(item => item.id === activeTab.value)
  const nextIndex = tabs.findIndex(item => item.id === tab)
  tabDirection.value = nextIndex >= currentIndex ? 'forward' : 'backward'
  tabMotion.value = false
  activeTab.value = tab
  nextTick(() => {
    tabMotion.value = true
    window.clearTimeout(tabMotionTimer)
    tabMotionTimer = window.setTimeout(() => { tabMotion.value = false }, 420)
  })
  if (tab === 'profile') {
    refreshModelData()
    refreshOverview()
  }
  nextTick(() => { if (screen.value) screen.value.scrollTop = 0 })
}

function beginTabSwipe(event) {
  if (!signedIn.value || guestDemo || event.touches.length !== 1) return
  const blocked = event.target instanceof Element
    ? event.target.closest('input, textarea, select, [contenteditable="true"], dialog')
    : null
  const touch = event.touches[0]
  swipeStart = blocked ? null : { x: touch.clientX, y: touch.clientY }
}

function finishTabSwipe(event) {
  if (!swipeStart || !event.changedTouches.length) return
  const touch = event.changedTouches[0]
  const deltaX = touch.clientX - swipeStart.x
  const deltaY = touch.clientY - swipeStart.y
  swipeStart = null
  if (Math.abs(deltaX) < 70 || Math.abs(deltaX) < Math.abs(deltaY) * 1.35) return
  const currentIndex = tabs.findIndex(item => item.id === activeTab.value)
  const nextIndex = currentIndex + (deltaX < 0 ? 1 : -1)
  if (tabs[nextIndex]) switchTab(tabs[nextIndex].id)
}

function cancelTabSwipe() {
  swipeStart = null
}

function toggleTheme() {
  theme.value = theme.value === 'light' ? 'dark' : 'light'
  notify(theme.value === 'light' ? '已切换到「晨光」配色' : '已切换到「暮色」配色')
}

function savePreferences() {
  try {
    localStorage.setItem(preferenceKey, JSON.stringify(preferences.value))
    notify('偏好已更新')
  } catch {
    notify('当前浏览器无法保存偏好')
  }
}

function onStoryDeleted(id) {
  if (state.value?.conversation_id === id) {
    photoPreview.value = ''
    state.value = reviewCard.value = retryRequest.value = null
    history.value = []
    input.value = draft.value = error.value = notice.value = ''
    published.value = cardOpen.value = editingDraft.value = false
    try { sessionStorage.removeItem(conversationKey) } catch { /* storage disabled */ }
  }
  refreshModelUsage()
  refreshOverview()
}

async function saveProfile(value, remember, displayName) {
  const nickname = displayName.trim()
  if (!nickname) {
    profileError.value = '昵称不能为空。'
    return
  }
  profileSaving.value = true
  profileError.value = ''
  const needsConversation = !state.value
  try {
    if (!usingMock && account.value) {
      account.value = await updateMe({ display_name: nickname, profile: value })
    }
    profile.value = value
    remembered.value = remember
  } catch (failure) {
    profileError.value = failure.message || '资料暂时无法保存，请稍后再试。'
    profileSaving.value = false
    return
  }
  let storageError = ''
  try {
    if (remember) localStorage.setItem(profileKey, JSON.stringify(value))
    else localStorage.removeItem(profileKey)
  } catch {
    remembered.value = Boolean(readProfile())
    storageError = '当前浏览器无法更新本机保存的资料。'
  }
  editingProfile.value = false
  if (needsConversation) {
    switchTab('design')
  } else {
    notify('个人资料已更新')
  }
  if (storageError) notice.value = storageError
  profileSaving.value = false
  await nextTick()
  if (needsConversation) title.value?.focus()
}

const phase = computed(() => state.value?.ui_state)
const cardReady = computed(() => phase.value === 'question' && state.value?.messages?.at(-1)?.card_ready)
const updateHint = computed(() => cardReady.value && state.value.messages.at(-1).card_updates === 3)
const showCardHint = computed(() => cardReady.value &&
  (updateHint.value || !state.value.messages.slice(0, -1).some(message => message.card_ready)))
const atOpening = computed(() => !state.value)

async function beginTextStory() {
  if (!state.value) await start()
  await nextTick()
  answerBox.value?.focus()
}

const actions = computed(() => state.value?.actions ?? [])
const can = type => actions.value.some(action => action.type === type)
const tabs = [
  { id: 'design', label: '讲故事', icon: 'M6 18l-3 3V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4v7a4 4 0 0 1-4 4H6Z M8 9h8 M8 13h5' },
  { id: 'library', label: '我的故事', icon: 'M3 7V5a2 2 0 0 1 2-2h5l3 4h6a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z M3 9h18' },
  { id: 'community', label: '社区', icon: 'M13 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z M2 20a7 6 0 0 1 14 0 M16 5a4 4 0 0 1 0 7 M18 15q4 1 4 5' },
  { id: 'profile', label: '我的', icon: 'M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z M4 21a8 7 0 0 1 16 0Z' },
]
const activeTabIndex = computed(() => Math.max(0, tabs.findIndex(tab => tab.id === activeTab.value)))
function tabPageClass(tab) {
  return {
    'tab-page': true,
    'tab-page-active': activeTab.value === tab,
    'tab-page-enter-forward': activeTab.value === tab && tabMotion.value && tabDirection.value === 'forward',
    'tab-page-enter-backward': activeTab.value === tab && tabMotion.value && tabDirection.value === 'backward',
  }
}
function apply(response) {
  if (state.value?.conversation_id !== response.conversation_id) {
    photoPreview.value = ''
    published.value = false
    input.value = ''
  }
  cardOpen.value = false
  editingDraft.value = false
  state.value = response
  draft.value = response.draft?.content ?? ''
  if (Array.isArray(response.messages) && response.messages.length) {
    history.value = response.messages.map(message => ({ ...message }))
  }
  try {
    sessionStorage.setItem(conversationKey, response.conversation_id)
  } catch {
    // Session storage may be unavailable in privacy mode.
  }
  if (response.ui_state === 'review' && response.story_card) {
    const { title, time, place, people, event, action, result, feeling } = response.story_card
    reviewCard.value = {
      title: title ?? '',
      time: time ?? '', place: place ?? '', people: people ?? '',
      event: event ?? '',
      action: action ?? '',
      result: result ?? '',
      feeling: feeling ?? '',
    }
  }

}

const questionText = response => response.question?.text || response.message

async function start(photo = null) {
  if (busy.value) return
  const pending = input.value.trim()
  if (!photo && state.value && pending) {
    if (phase.value === 'review' && !await saveCard()) return
    if (!await submit({ content: pending })) return
  }
  busy.value = true
  busyMessage.value = '准备好了，咱们从一件小事聊起…'
  error.value = notice.value = ''
  try {
    const response = await createConversation(clientId, profile.value, null, photo)
    input.value = draft.value = ''
    history.value = []
    retryRequest.value = null
    reviewCard.value = null
    apply(response)
    refreshOverview()
    photoPreview.value = photo?.preview || ''
    refreshModelUsage()
    if (!history.value.length) {
      history.value = [{ role: 'guide', text: questionText(response) }]
    }
  } catch (failure) {
    if (photo) throw failure
    error.value = failure.message
  } finally {
    busy.value = false
    busyMessage.value = ''
  }
}

async function submit({ content = null, command = null, payload = null, request = null } = {}) {
  if (busy.value || !state.value) return false
  const sessionId = state.value.conversation_id

  const body = request || {
    request_id: createId(), version: state.value.version,
    user_preferences: requestPreferences(),
    input_type: command ? 'command' : 'text', content, command, payload,
  }
  busy.value = true
  busyMessage.value = {
    skip: '好，这个问题咱们先放一放…',
    organize: '正在把您说的细节整理到故事卡里…',
    continue_chat: '咱们接着聊，稍等一下…',
    continue_editing: '正在打开故事修改对话…',
    back_to_card: '正在返回故事卡…',
    confirm_story_card: '正在确认故事卡…',
    generate_draft: '正在把您的回忆写成故事，写好后再帮您核对一遍…',
    confirm_ai_additions: '正在保留您选的版本…',
    recheck_draft: '正在帮您看看改好的故事…',
    regenerate: '这次换个写法，看看您喜不喜欢…',
    finish: '正在帮您收好这篇故事…',
  }[body.command] || '请稍等，我在听…'
  error.value = notice.value = ''
  retryRequest.value = null
  try {
    if (body.input_type === 'text') {
      pendingText.value = body.content
      if (input.value.trim() === body.content) input.value = ''
      await nextTick()
      if (transcript.value) transcript.value.scrollTop = transcript.value.scrollHeight
    }
    const response = await interact(sessionId, body)
    pendingText.value = ''
    if (body.input_type === 'text') {
      history.value.push({ role: 'user', text: body.content })
    }
    if (response.ui_state === 'question' && questionText(response)) {
      const nextQuestion = questionText(response)
      if (history.value.at(-1)?.text !== nextQuestion) {
        history.value.push({ role: 'guide', text: nextQuestion })
      }
    }
    apply(response)
    if (response.draft) refreshQuota()
    refreshModelUsage()
    cardOpen.value = response.ui_state === 'review' && (response.messages?.at(-1)?.card_ready || ['organize', 'back_to_card', 'edit_story_card'].includes(body.command))
    await nextTick()
    if (['continue_chat', 'continue_editing'].includes(body.command)) answerBox.value?.focus()
    if (transcript.value) {
      transcript.value.scrollTop = transcript.value.scrollHeight
    }
    return true
  } catch (failure) {
    if (pendingText.value && !input.value) input.value = pendingText.value
    pendingText.value = ''
    error.value = failure.status === 404 ? '暂时找不到这段对话了，咱们重新开始吧。'
      : !failure.status || failure.status >= 500 ? '刚才没能办好，请稍等一下，再试一次。'
        : failure.message
    if (failure.status === 409) {
      try {
        const current = await getConversation(sessionId)
        const currentQuestion = questionText(current)
        if (current.ui_state === 'question' && currentQuestion && history.value.at(-1)?.text !== currentQuestion) {
          history.value.push({ role: 'guide', text: currentQuestion })
        }
        apply(current)
        error.value = ''
        notice.value = '已恢复到最新进度，请继续操作。'
      } catch {
        error.value = '暂时无法恢复对话。您可以保留当前输入，稍后再试。'
      }
    } else if (failure.retryable || !failure.status || [429, 502, 503, 504].includes(failure.status)) {
      retryRequest.value = body
    }
    if (failure.status === 404) retryRequest.value = 'start'
    return false
  } finally {
    busy.value = false
    busyMessage.value = ''
  }
}

function clearTextRetry() {
  if (retryRequest.value?.input_type === 'text') retryRequest.value = null
}

async function appendVoice(text) {
  input.value += text
  clearTextRetry()
  await nextTick()
  const box = answerBox.value
  if (box) {
    box.focus()
    box.setSelectionRange(input.value.length, input.value.length)
    box.scrollTop = box.scrollHeight
  }
}

async function send() {
  const content = input.value.trim()
  if (!content || busy.value) return
  if (phase.value === 'review' && !await saveCard()) return
  const previous = retryRequest.value
  if (previous?.input_type === 'text' && previous.content === content) {
    return submit({ request: previous })
  }
  await submit({ content })
}

async function openCard() {
  if (phase.value === 'question') return runAction('organize')
  cardOpen.value = true
}

async function continueChat() {
  if (!await saveCard()) return
  if (!await runAction('continue_chat')) return
  answerBox.value?.focus()
  answerBox.value?.scrollIntoView({ block: 'center', behavior: 'smooth' })
}

function runAction(command) {
  return submit({ command })
}

function skipQuestion() {
  if (apiContract === 'legacy' && !usingMock) return runAction('skip')
  if (can('skip')) return runAction('skip')
  input.value = '这一题我先跳过，接着说下一件记得的事。'
}

function sameCard(a, b) {
  return cardFields.map(field => field.key)
    .every(key => (a[key] || '') === (b[key] || ''))
}

async function saveCard() {
  if (!reviewCard.value || busy.value) return
  const { title: cardTitle, time, place, people, event, action, result, feeling } = reviewCard.value
  if (!cardTitle.trim()) {
    error.value = '请给故事留一个简短标题。'
    return
  }
  if (!event.trim()) {
    error.value = '请在「发生了什么」里留下一句经历。'
    return
  }
  const optional = value => value.trim() || null
  const card = {
    title: cardTitle.trim(),
    time: optional(time), place: optional(place), people: optional(people),
    event: event.trim(),
    action: optional(action),
    result: optional(result),
    feeling: optional(feeling),
  }
  if (!sameCard(card, state.value.story_card)) {
    if (!await submit({ command: 'edit_story_card', payload: { story_card: card } })) return
  }
  return true
}

async function confirm() {
  if (!await saveCard()) return
  if (phase.value === 'review' && can('confirm_story_card')) {
    if (!await runAction('confirm_story_card')) return
  }
  if (phase.value === 'draft' && can('generate_draft')) await runAction('generate_draft')
}

function retry() {
  if (retryRequest.value === 'start' || !state.value) return start()
  if (retryRequest.value) return submit({ request: retryRequest.value })
}

async function copy() {
  if (!approved.value) return
  const body = draft.value.trim()
  if (!body) return
  const title = draftTitle.value
  const text = title && body.split(/\r?\n/, 1)[0].trim() !== title
    ? [title, body].join('\n\n')
    : body
  try {
    await navigator.clipboard.writeText(text)
    notice.value = '已复制，可以粘贴到朋友圈。'
  } catch {
    if (composer.value) {
      composer.value.focus()
      composer.value.select()
      notice.value = '已选中正文，您可以手动复制。'
    } else {
      notice.value = '这次没能复制。您可以长按故事文字，选中后复制。'
    }
  }
}

function goWrite() {
  photoPreview.value = ''
  if (busy.value) return
  state.value = reviewCard.value = retryRequest.value = null
  history.value = []
  input.value = draft.value = error.value = notice.value = ''
  published.value = cardOpen.value = editingDraft.value = false
  try { sessionStorage.removeItem(conversationKey) } catch { /* storage disabled */ }
  switchTab('design')
}

async function restoreConversation() {
  let conversationId = ''
  try {
    conversationId = sessionStorage.getItem(conversationKey) || ''
  } catch {
    // Fall back to a new conversation when storage is blocked.
  }
  if (!conversationId) return

  busy.value = true
  busyMessage.value = '正在翻开您上次讲的故事…'
  try {
    const response = await getConversation(conversationId)
    apply(response)
    if (!history.value.length && response.ui_state === 'question') {
      history.value = [{ role: 'guide', text: questionText(response) }]
    }
  } catch {
    try { sessionStorage.removeItem(conversationKey) } catch { /* ignore */ }
  } finally {
    busy.value = false
    busyMessage.value = ''
  }
}

onMounted(async () => {
  if (!usingMock && account.value) {
    // Verify the stored token; an expired one clears the session and returns to the login page.
    try {
      account.value = await fetchMe()
    } catch {
      account.value = readUser()
    }
    // The signed-in account is canonical. Never show another account's profile
    // just because it was previously remembered in this browser.
    profile.value = account.value?.profile ?? null
    remembered.value = Boolean(profile.value)
    editingProfile.value = !profile.value
  } else if (!profile.value && account.value?.profile) {
    profile.value = account.value.profile
    remembered.value = true
    editingProfile.value = false
  }
  if (signedIn.value) {
    refreshModelData()
    refreshQuota()
    refreshOverview()
  }
  if (guestDemo || (profile.value && signedIn.value)) restoreConversation()
})
</script>

<template>
  <div class="app-shell" :class="{ enlarged: largeText }" :data-theme="theme">
    <div class="phone">
      <header class="topbar">
        <div class="story-brand">
          <svg width="34" height="34" viewBox="0 0 40 40" fill="none" aria-hidden="true">
            <path d="M20 3v4M8 8l3 3m21-3-3 3" stroke="#ED982D" stroke-width="2.6" stroke-linecap="round"/>
            <circle cx="20" cy="17" r="7" fill="#FFBA4A"/>
            <path d="M2 19Q12 19 20 26Q28 19 38 19V33Q28 32 20 37Q12 32 2 33Z" fill="#4745CA"/>
            <path d="M5 15Q13 15 20 21V34Q13 29 5 29Z" fill="#7888FF"/>
            <path d="M35 15Q27 15 20 21V34Q27 29 35 29Z" fill="#6055E6"/>
            <path d="M5 15Q13 15 20 21Q27 15 35 15M20 21V33" stroke="var(--surface)" stroke-width="1.8" stroke-linecap="round"/>
          </svg>
          拾光故事
        </div>
        <div class="top-actions">
          <button class="size-switch" type="button" aria-label="大字模式" :aria-pressed="largeText" @click="toggleTextSize">{{ largeText ? '标准字' : '大字' }}</button>
          <button v-if="signedIn && !guestDemo" class="header-tool" type="button" @click="showNotifications">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 10a7 7 0 0 1 14 0c0 5 2 5 2 7H3c0-2 2-2 2-7M10 20q2 3 4 0"/></svg>通知<span v-if="community?.unread" class="header-count">{{ community.unread > 99 ? '99+' : community.unread }}</span>
          </button>
          <button class="header-tool" type="button" @click="toggleTheme" :aria-label="theme === 'light' ? '切换到深色模式' : '切换到浅色模式'">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path v-if="theme === 'light'" d="M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11Z"/>
              <g v-else><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1"/></g>
            </svg>{{ theme === 'light' ? '深色' : '浅色' }}
          </button>
          <button v-if="!guestDemo" class="avatar-btn" type="button" @click="switchTab('profile')">{{ avatarText }}</button>
        </div>
      </header>

      <main
        ref="screen"
        class="screen"
        @touchstart.passive="beginTabSwipe"
        @touchend.passive="finishTabSwipe"
        @touchcancel="cancelTabSwipe"
      >
        <section v-if="!signedIn" class="page-inner">
          <AuthView @authenticated="onAuthenticated" @notify="notify" />
        </section>

        <section v-show="signedIn && activeTab === 'design'" :class="tabPageClass('design')">
          <div v-if="phase !== 'draft' && phase !== 'complete'" class="page-head">
            <div class="story-intro">
              <h1>{{ atOpening ? '今天想讲点什么？' : '说说您的故事……' }}</h1>
              <p v-if="atOpening">和拾光聊聊您的经历，我们会帮您把珍贵的回忆写成属于您的故事。</p>
            </div>
            <div v-if="state" class="story-actions">
              <button class="btn btn-ghost" type="button" aria-haspopup="dialog" @click="guideDialog.showModal()">如何使用</button>
              <button class="btn btn-primary" type="button" :disabled="busy" @click="goWrite">{{ history.length <= 1 ? '返回选择' : '讲个新故事' }}</button>
            </div>
          </div>

          <div v-if="atOpening" class="story-choices">
            <button type="button" class="story-choice" :disabled="busy" @click="beginTextStory">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-5 4v-4a2 2 0 0 1-1-2V6a2 2 0 0 1 2-2Z M8 9h8 M8 13h5"/></svg>
              <span><strong>直接聊聊</strong>想到什么就说什么，我们陪您慢慢回忆。</span>
              <span aria-hidden="true">›</span>
            </button>
            <button type="button" class="story-choice photo-choice" aria-haspopup="dialog" @click="photoGuide.open()">
              <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="9" cy="9" r="2"/><path d="m3 17 5-4 3 3 5-6 5 6"/></svg>
              <span><strong>从照片开始</strong>选一张有纪念意义的照片，聊聊照片背后的故事。</span>
              <span aria-hidden="true">›</span>
            </button>
          </div>

          <p v-if="state && quota && !quota.unlimited" class="mode" data-testid="quota">
            免费写故事还剩 {{ quota.remaining }} / {{ quota.limit }} 次（每篇只计一次，换写法不另计）
          </p>

          <div v-if="!usingMock && !guestDemo && state && phase !== 'complete'" class="model-toolbar" data-testid="story-model-picker">
            <label>本故事使用模型
              <select :value="state.model_config_id || ''" :disabled="busy || phase === 'complete'" @change="changeConversationModel">
                <option value="">系统模型（Dify）</option>
                <option v-for="model in modelConfigs.filter(item => item.enabled)" :key="model.model_config_id" :value="model.model_config_id">{{ model.display_name }} · {{ model.model_name }}</option>
              </select>
            </label>
            <div class="story-usage" aria-label="当前模型用量">
              <span><b>{{ formatTokens(modelUsage?.items?.[0]?.total_tokens) }}</b> 最近调用</span>
              <span><b>{{ formatTokens(modelUsage?.conversation?.total_tokens) }}</b> 本故事</span>
              <span><b>{{ formatTokens(modelUsage?.account?.total_tokens) }}</b> 账号累计</span>
            </div>
          </div>

          <div v-if="state && phase !== 'complete'" class="card">
            <div class="card-head">
              <h2>和拾光聊一聊</h2>
              <button v-if="phase === 'question' && !showCardHint && can('organize')" class="btn btn-outline btn-sm"
                type="button" :disabled="busy || !!input.trim()" @click="runAction('organize')">{{ cardReady ? '查看故事卡' : '整理故事' }}</button>
            </div>
            <ul v-show="phase !== 'draft'" ref="transcript"  class="transcript">
              <li v-if="photoPreview" style="list-style:none">
                <img :src="photoPreview" alt="本次讲述的照片" style="width:100%;max-height:180px;object-fit:contain">
              </li>
              <li v-for="(entry, index) in visibleHistory" :key="index" class="bubble-row" :class="{ mine: entry.role === 'user' }">
                <details v-if="entry.role === 'draft'" class="past-story"><summary>上一版短文 · 展开对照</summary>{{ entry.text }}</details>
                <small v-else-if="entry.role === 'edit'">您修改了故事卡</small>
                <template v-else>
                <div class="bubble-avatar">{{ entry.role === 'guide' ? '✧' : '您' }}</div>
                <div class="bubble"><small>{{ entry.role === 'guide' ? '故事助手' : '您' }}</small>{{ entry.text }}
                  <ReadAloud v-if="entry.role === 'guide' && phase !== 'draft' && activeTab === 'design' && signedIn && !busy" :text="entry.text" />
                </div>
                </template>
              </li>
              <li v-if="pendingText" class="hint-text" role="status">拾光正在听您讲…</li>
            </ul>
            <div v-if="showCardHint && !busy" class="card-prompt" role="status">
              <span v-if="updateHint">刚才补充的内容已经整理进故事卡了。可以看看，也可以接着聊。</span>
              <span v-else>这些经历已经够写一篇小故事了。想接着聊，直接输入就好。</span>
              <button type="button" class="btn btn-primary" :disabled="!!input.trim()" @click="openCard">{{ updateHint ? '查看更新后的故事卡' : '查看故事卡' }}</button>
            </div>
            <div v-if="phase === 'review' && !cardOpen" class="card-prompt">
              <span>故事卡整理好了，您也可以接着讲。</span>
              <button type="button" class="btn btn-primary" :disabled="busy || !!input.trim()" @click="openCard">查看故事卡</button>
              <button type="button" class="btn btn-ghost" :disabled="busy || !!input.trim()" @click="continueChat">继续聊聊</button>
            </div>
            <Transition name="scroll-reveal">
              <form v-if="phase === 'review' && cardOpen" class="story-inline form-panel" @submit.prevent="confirm">
                <div class="card-head"><h2>故事卡</h2><button class="btn btn-ghost btn-sm" type="button" :disabled="busy" @click="cardOpen = false">收起故事卡</button></div>
                <p class="hint-text">看看有没有要补充的地方。想再说几句，就点“继续聊聊”。</p>
                <div class="story-fields">
                  <div v-for="(field, index) in cardFields.filter(f => ['title', 'event'].includes(f.key) || state.story_card[f.key])" :key="field.key" class="story-field">
                    <label><span class="num">{{ index + 1 }}</span>{{ field.label }}</label>
                    <input v-if="field.key === 'title'" v-model="reviewCard[field.key]" :disabled="busy" :maxlength="index ? 1000 : 100" :required="['title', 'event'].includes(field.key)">
                    <textarea v-else v-model="reviewCard[field.key]" :disabled="busy" :maxlength="index ? 1000 : 100" :rows="['time', 'place', 'people'].includes(field.key) ? 1 : 2" :required="['title', 'event'].includes(field.key)"></textarea>
                  </div>
                </div>
                <div class="action-row">
                  <button class="btn btn-ghost" type="button" :disabled="busy" @click="continueChat">继续聊聊</button>
                  <button class="btn btn-primary push" type="submit" :disabled="busy || !!input.trim()">写故事</button>
                </div>
              </form>
            </Transition>

            <div v-if="phase === 'draft'" class="story-inline form-panel">
              <div class="card-head"><h2>您的故事短文</h2></div>
              <template v-if="state?.draft">
                <h3 v-if="draftTitle" class="draft-title">{{ draftTitle }}</h3>
                <section v-if="!approved && !editingDraft" class="check-panel" aria-live="polite">
                  <strong>有个小提醒</strong>
                  <p v-if="reminders.length"><template v-for="(part, index) in reminders" :key="index">{{ index ? '、' : '' }}<mark>“{{ part }}”</mark></template>和您之前讲的似乎有些不同。</p>
                  <p v-else>故事里有些细节，和您之前讲的似乎有些不同。</p>
                  <p>您看看，想保留这版，还是再改一改？</p>
                </section>
                <p v-else-if="approved && !editingDraft" class="hint-text" role="status">{{ state.draft.confirmed_at ? '已按您的选择保留这一版。' : '故事已经核对好了。' }}</p>
                <template v-if="!editingDraft">
                  <ReadAloud v-if="activeTab === 'design' && signedIn && !busy" :text="spokenStory" label="听听我的故事" />
                  <div class="story-reading">{{ draft }}</div>
                  <div class="draft-choices">
                    <button v-if="approved && can('finish')" class="btn btn-primary" type="button" :disabled="busy || !!input.trim()" @click="runAction('finish')">满意，保存故事</button>
                    <button v-else-if="!approved" class="btn btn-primary" type="button" :disabled="busy" @click="runAction('confirm_ai_additions')">保留这一版</button>
                    <button class="btn btn-ghost" type="button" :disabled="busy" @click="editDraft">我还想改一改</button>
                  </div>
                  <details v-if="approved" class="story-share">
                    <summary>复制与分享</summary>
                    <div class="notice-line">分享前，看看有没有想留给自己的内容，比如姓名、电话或住址。</div>
                    <div class="action-row">
                      <button class="btn btn-ghost" type="button" :disabled="busy" @click="copy">复制短文</button>
                      <button v-if="!guestDemo && !usingMock && !published" class="btn btn-ghost" type="button" :disabled="busy || !!input.trim()" @click="publishCurrent">发布到社区</button>
                    </div>
                  </details>
                </template>
                <template v-else>
                  <p class="hint-text">您可以直接改下面的文字。想补充一段回忆，也可以回到故事卡接着聊。</p>
                  <div class="draft-wrap">
                    <textarea ref="composer" aria-label="故事正文" maxlength="5000" v-model="draft" :disabled="busy" rows="8"></textarea>
                    <span class="char-count">{{ draftCharacterCount }} 字</span>
                  </div>
                  <div v-if="changed" class="draft-choices">
                    <button class="btn btn-primary" type="button" :disabled="busy || !draft.trim()" @click="submit({ command: 'recheck_draft', payload: { content: draft } })">改好了，帮我再看看</button>
                    <button class="btn btn-ghost" type="button" :disabled="busy" @click="draft = state.draft.content">撤销修改</button>
                  </div>
                  <div v-else class="draft-choices">
                    <button class="btn btn-primary" type="button" :disabled="busy" @click="editingDraft = false">返回看故事</button>
                    <button class="btn btn-ghost" type="button" :disabled="busy" @click="runAction('back_to_card')">回到故事卡补充细节</button>
                    <button v-if="can('regenerate')" class="btn btn-ghost" type="button" :disabled="busy || !!input.trim()" @click="runAction('regenerate')">换一种写法</button>
                  </div>
                </template>
              </template>
              <template v-else>
                <button class="btn btn-ghost" type="button" :disabled="busy" @click="runAction('back_to_card')">回到故事卡补充细节</button>
                <button v-if="can('generate_draft')" class="btn btn-primary" type="button" :disabled="busy || !!input.trim()" @click="runAction('generate_draft')">帮我写成故事</button>
              </template>
            </div>

            <div v-if="phase !== 'draft' && !cardOpen" class="composer-box">
              <p v-if="input.trim() && phase !== 'question'" class="hint-text">请先发送，再整理或查看故事卡。</p>
              <div class="composer-heading">
                <label for="answerInput">{{ history.length <= 1 ? '写下您想记录的事' : '您的补充' }}</label>
                <VoiceInput v-if="activeTab === 'design'" :key="state.conversation_id"
                  :disabled="busy" :remaining="5000 - input.length" @append="appendVoice" />
              </div>
              <textarea ref="answerBox" id="answerInput" :readonly="!!pendingText" @input="clearTextRetry" maxlength="5000" v-model="input" rows="3" :placeholder="history.length <= 1 ? '比如，我一直记得那一天……' : '补充细节、纠正内容，或告诉我想怎么写……'"></textarea>
              <div class="action-row">
                <button v-if="phase === 'question' && state.question && can('skip')" class="btn btn-ghost" type="button" :disabled="busy" @click="skipQuestion">换个问题</button>
                <button class="btn btn-primary push" type="button" :disabled="busy || !input.trim()" @click="send">发送</button>
              </div>
            </div>
          </div>

          <div v-else-if="phase === 'complete'" class="card done-box">
            <p v-if="!guestDemo && !usingMock" class="saved-note">已保存，随时可以在「我的故事」中查看。</p>
            <p v-else-if="usingMock" class="saved-note">演示故事仅保留到刷新页面前。</p>
            <h2 class="draft-title">{{ draftTitle || '您的故事短文' }}</h2>
            <ReadAloud v-if="activeTab === 'design' && signedIn && !busy && draft" :text="spokenStory" label="听听我的故事" />
            <article class="saved-body">{{ draft || '暂时无法读取正文，请刷新后重试。' }}</article>
            <div class="action-row center">
              <button v-if="!guestDemo" class="btn btn-ghost" type="button" @click="switchTab('library')">返回我的故事</button>
              <button class="btn btn-primary" type="button" @click="goWrite">讲一个新故事</button>
              <button v-if="can('continue_editing')" class="btn btn-ghost" type="button" :disabled="busy" @click="runAction('continue_editing')">继续修改</button>
              <button v-if="!guestDemo" class="btn btn-ghost" type="button" @click="switchTab('community')">去社区看看</button>
              <button class="btn btn-ghost" type="button" v-if="approved" @click="copy">复制故事</button>
              <StoryExport v-if="draft && !guestDemo" :current="state" :busy="busy" @notify="notify" />
              <button
                v-if="approved && !guestDemo && !usingMock && !published"
                class="btn btn-ghost"
                type="button"
                :disabled="busy"
                @click="publishCurrent"
              >发布到社区</button>
            </div>
          </div>


          <div v-if="error" class="feedback" role="alert">
            <p>{{ error }}</p>
            <button v-if="retryRequest || !state" class="btn btn-ghost btn-sm" type="button" :disabled="busy" @click="retry">{{ retryRequest === 'start' ? '重新开始' : '再试一次' }}</button>
          </div>
          <p v-if="!pendingText && (busy || notice)" class="status" role="status">{{ busy ? busyMessage : notice }}</p>

          <p v-if="usingMock" class="mode">本地演示 · 请使用虚构或脱敏的故事</p>
        </section>

        <section v-show="signedIn && activeTab === 'library'" :class="tabPageClass('library')">
          <LibraryView v-if="signedIn && !guestDemo" :active="activeTab === 'library'" @notify="notify" :busy="busy" @deleted="onStoryDeleted" @open="openConversation" />
        </section>

        <section v-show="signedIn && activeTab === 'community'" :class="tabPageClass('community')">
          <CommunityView ref="community" v-if="signedIn && !guestDemo" :active="activeTab === 'community'" @write="goWrite" @notify="notify" />
        </section>

        <section v-if="signedIn && activeTab === 'profile'" :class="tabPageClass('profile')">
          <template v-if="editingProfile">
            <div class="page-head"><div><h1>基本信息</h1><p>请提供您的基本信息便于我们更准确地梳理。</p></div></div>
            <ProfileForm
              :display-name="accountName"
              :profile="profile"
              :remembered="remembered"
              :saving="profileSaving"
              @save="saveProfile"
              @cancel="editingProfile = false"
            />
            <p v-if="profileError" class="feedback" role="alert">{{ profileError }}</p>
          </template>
          <template v-else>
            <div class="page-head">
              <div><h1>您好，{{ accountName }}</h1><p>这里保存您的故事偏好与个人资料，让每一次讲述都更像您。</p></div>
            </div>

            <div class="card profile-card">
              <div class="profile-top"><span class="profile-avatar">{{ avatarText }}</span><div><b>{{ accountName }}</b><small>{{ profileSummary }}</small></div></div>
              <div class="profile-stats">
                <div><b>{{ myOverview.stats.stories_written }}</b><span>已写故事</span></div>
                <div><b>{{ myOverview.stats.material_favorites }}</b><span>素材收藏</span></div>
                <div><b>{{ myOverview.stats.likes_received }}</b><span>获得点赞</span></div>
              </div>
              <div class="action-row">
                <button class="btn btn-ghost" type="button" @click="switchTab('library')">查看我的故事</button>
                <button class="btn btn-ghost" type="button" @click="editingProfile = true">编辑资料</button>
                <button v-if="!usingMock" class="btn btn-ghost" type="button" @click="signOut">退出登录</button>
                <button class="btn btn-ghost" type="button" @click="notify('个人主页分享将在社区上线后开放')">分享我的故事名片</button>
              </div>
            </div>

            <form class="card form-panel" @submit.prevent="savePreferences">
              <div class="card-head"><h2>故事偏好</h2><span class="badge badge-soft">本机保存</span></div>
              <p class="hint-text">保存后，下次聊天或写故事时会将偏好发给助手。</p>
              <label>喜欢的文风
                <select v-model="preferences.style"><option>朴实真诚</option><option>温暖回忆</option><option>轻松幽默</option></select>
              </label>
              <label>短文篇幅
                <select v-model="preferences.length"><option>100 字以内</option><option>150 字左右</option><option>200 字以上</option><option>300 字左右</option><option>500 字左右</option><option>800 字左右</option></select>
              </label>
              <label class="check-row"><input v-model="preferences.polish" type="checkbox"><span><b>写好后自动润色措辞</b></span></label>
              <button class="btn btn-primary" type="submit">保存偏好</button>
            </form>

            <ModelSettings
              v-if="!usingMock && !guestDemo"
              :models="modelConfigs"
              :usage="accountModelUsage"
              :loading="modelsLoading"
              :saving="modelSaving"
              :feedback="modelFeedback"
              @save="saveModelConfig"
              @remove="removeModelConfig"
              @set-default="makeDefaultModel"
              @test="runModelTest"
              @refresh="refreshModelData"
            />

            <div class="card side-card">
              <div class="card-head"><h2>隐私与安全</h2></div>
              <ul class="rule-list">
                <li><b>资料保存方式</b><small>{{ usingMock ? '当前仅保存在本机浏览器' : '已加密传输并保存在账号中' }}</small></li>
                <li><b>敏感信息提醒</b><small>复制前提示检查姓名、电话、住址</small></li>
                <li><b>数据导出</b><small>{{ usingMock ? '连接后端后开放' : '下载您的资料、聊天记录、故事卡和短文（JSON）' }}</small></li>
                <li><b>删除本机资料</b><small>仅清除浏览器中保存的资料</small></li>
                <li v-if="!usingMock"><b>注销账号</b><small>永久删除账号和全部故事，无法恢复</small></li>
              </ul>
              <div v-if="!usingMock" class="action-row">
                <button class="btn btn-ghost" type="button" data-testid="export-data" :disabled="busy" @click="downloadMyData">导出我的数据</button>
                <button class="btn btn-ghost danger" type="button" data-testid="open-delete" @click="openDelete">注销账号</button>
              </div>
              <form v-if="deleting" class="form-panel danger-panel" data-testid="delete-panel" @submit.prevent="confirmDelete">
                <p>注销后，您的账号、聊天记录、故事卡、短文和已发布的故事都会被永久删除，无法恢复。建议先导出数据。</p>
                <label for="deletePassword">请输入密码确认</label>
                <input id="deletePassword" v-model="deletePassword" type="password" autocomplete="current-password" maxlength="128" required>
                <p v-if="deleteError" class="feedback" role="alert">{{ deleteError }}</p>
                <div class="action-row">
                  <button class="btn btn-ghost" type="button" @click="deleting = false">取消</button>
                  <button class="btn btn-primary push danger-solid" type="submit" data-testid="confirm-delete" :disabled="busy || !deletePassword">永久删除</button>
                </div>
              </form>
            </div>

            <p class="mode">接口契约：{{ apiContract }} · {{ usingMock ? '本地演示' : '已连接后端' }}</p>
          </template>
        </section>

        <footer class="site-footer" role="contentinfo" aria-label="网站备案信息">
          <a
            href="https://beian.miit.gov.cn/"
            target="_blank"
            rel="noopener noreferrer"
          >鄂ICP备2026075646号</a>
        </footer>
      </main>

      <nav v-if="signedIn && !guestDemo" class="tabbar" :style="{ '--tab-index': activeTabIndex }" aria-label="主导航">
        <span class="tab-indicator" aria-hidden="true"></span>
        <button v-for="tab in tabs" :key="tab.id" type="button" class="tab"
          :aria-current="activeTab === tab.id ? 'page' : undefined" @click="switchTab(tab.id)">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor"
            stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path :d="tab.icon" />
          </svg>
          <span>{{ tab.label }}</span>
        </button>
      </nav>

      <PhotoStart ref="photoGuide" :begin="start" />

      <dialog ref="guideDialog" class="card-dialog story-guide" aria-labelledby="guide-title" @click.self="guideDialog.close()">
        <section class="dialog-content">
          <div class="dialog-head">
            <h2 id="guide-title">如何记录一段故事？</h2>
            <button type="button" class="btn btn-ghost" autofocus @click="guideDialog.close()">关闭</button>
          </div>
          <ol>
            <li>想起什么就说什么，从一句话开始就好。</li>
            <li>不喜欢助手的回复，点「换个问题」。如果已经讲得差不多了，拾光会先整理故事卡。</li>
            <li>点「整理故事」查看或修改故事卡。若想再补充，点「继续聊聊」。</li>
            <li>看过故事卡后，点「写故事」。写好后也能返回故事卡修改。</li>
            <li>点「满意，保存故事」，以后到「我的故事」查看全文。</li>
          </ol>
          <button type="button" class="btn btn-primary" @click="guideDialog.close()">我知道了</button>
        </section>
      </dialog>

      <dialog ref="cardDialog" class="card-dialog" @close="cardButton?.focus()" @click.self="cardDialog.close()">
        <section class="dialog-content">
          <div class="dialog-head"><h2>我的故事卡</h2><button class="btn btn-outline btn-sm" type="button" @click="cardDialog.close()">关闭</button></div>
          <StoryCard :card="state?.story_card" />
        </section>
      </dialog>
    </div>

    <Transition name="toast-pop">
      <div v-if="toastText" class="toast" role="status" aria-live="polite">{{ toastText }}</div>
    </Transition>
  </div>
</template>

<style scoped>
.check-panel { background: #fff8e9; border: 1px solid #e8cf99; border-radius: 14px; padding: 1rem; line-height: 1.8; overflow-wrap: anywhere; color: #543c1c; }
.check-panel { margin-bottom: 14px; }
.check-panel p { margin: 6px 0 12px; }
.check-panel mark { background: #ffe5a8; color: #543c1c; }
 .story-reading { white-space: pre-wrap; overflow-wrap: anywhere; font-size: var(--reading); line-height: 1.85; margin: 12px 0 20px; }
.draft-choices { display: grid; gap: 10px; }
.draft-choices button { width: 100%; }
.story-share { margin-top: 12px; border-top: 1px solid var(--line); }
.story-share summary { cursor: pointer; color: var(--primary); text-align: center; padding: 12px 0; font-size: var(--helper); }
</style>
