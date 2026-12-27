import { createId } from './ids.js'

const sessions = new Map()

const questions = {
  event: '您想分享哪一件事？可以从一句话说起。',
  scene: '这件事里，您最记得哪个具体的瞬间？',
  feeling: '经历这件事时，您心里是什么感觉？',
  result: '那件事后来怎么样了？',
  action: '当时您做了什么？',
}
const actions = {
  question: [
    { type: 'submit', label: '提交' },
    { type: 'skip', label: '换个问题' },
    { type: 'organize', label: '整理故事' },
  ],
  review: [
    { type: 'edit_story_card', label: '修改故事卡' },
    { type: 'confirm_story_card', label: '确认故事卡' },
  ],
  complete: [
    { type: 'continue_editing', label: '继续修改' },
    { type: 'restart', label: '讲述新故事' },
  ],
}
const feelingWord = /开心|高兴|快乐|难过|害怕|害羞|紧张|感动|骄傲|成就感|不好意思|踏实|自在|兴奋|失落|着急|感激|安心|遗憾|自豪|沮丧|欣慰|满足|难忘|惊喜|轻松|有趣|舍不得|很累|既.{1,10}又/
const sceneWord = /第一次|那天|那晚|那一刻|当时|站在|坐在|刚开始|最后一排|突然|的时候|门口|路上|跟不上|听见|看到/
const mentionOfAction = /开始|学会|学做|参加|去过|去了|报名|遇到|收到|做了|跳舞|爬山|种花|跑步|骑车|散步|钓鱼|练习/
const organizeHints = {
  3: '想先看看，可以点「整理故事」。',
  5: '不用每题都答。点「整理故事」就能先看故事卡，之后还能补充。',
}
const organizeRequest = /(?:^|[，。！？,!?；;\n])\s*(?:好[了的]?[，, ]*)?(?:请|麻烦)?(?:你|您)?(?:现在|就)?(?:直接|先)?(?:帮我|给我|替我)?(?:先|直接)?(?:整理(?:一下|下)?(?:成)?(?:这段|这个|我的)?(?:故事卡|故事|短文)?|(?:生成|写)(?:一下|一篇|成)?(?:故事|短文)(?:看看)?|不问了|别问了|别再问了|不用再问了|(?:其他|别的)?没(?:有)?什么要补充的了|就讲到这里)(?:了|吧|啦|就好)*[。！!\s]*$/u

function error(status, message) {
  return Object.assign(new Error(message), { status })
}

function availableActions(session) {
  if (session.phase === 'question') {
    return session.question
      ? actions.question
      : actions.question.filter(action => action.type !== 'skip')
  }
  if (session.phase !== 'draft') return actions[session.phase]
  return session.draft
    ? [{ type: 'regenerate', label: '换一种写法' }, { type: 'finish', label: '完成' }]
    : [{ type: 'generate_draft', label: '写故事' }]
}

function snapshot(session) {
  const { id, version, phase, message, question, card, draft, messages } = session
  return structuredClone({
    conversation_id: id,
    version,
    ui_state: phase,
    message,
    question: phase === 'question' ? question : null,
    story_card: card.event ? card : null,
    draft,
    messages,
    actions: availableActions(session),
  })
}

export function createMockConversation(profile, photo = false) {
  const id = createId()
  const hobby = profile?.hobbies?.[0]
  const opening = photo ? '看着这张照片，您最先想起了当时的哪件事？' : hobby ? `您好，今天想聊聊“${hobby}”吗？也可以聊点别的，您慢慢讲。` : '您好，今天想跟我聊点什么？最近的一件小事，或是一直记在心里的往事，都可以慢慢讲。'
  const session = {
    id,
    version: 1,
    phase: 'question',
    message: opening,
    question: { slot: 'event', text: opening },
    card: { title: '', event: '', action: null, result: null, feeling: null },
    draft: null,
    asked: new Set(),
    turns: 0,
    slot: 'event',
    receipts: new Map(),
    messages: [{ role: 'guide', text: opening }],
  }
  sessions.set(id, session)
  return snapshot(session)
}

export function deleteMockConversation(id) {
  sessions.delete(id)
}

export function listMockConversations() {
  return [...sessions.values()].reverse()
    .filter(session => session.messages.some(entry => entry.role === 'user'))
    .map(({ id, card, phase, draft }) => ({
      conversation_id: id,
      title: card.title || card.event.slice(0, 40) || '未命名故事',
      ui_state: phase,
      has_draft: Boolean(draft),
    }))
}

export function getMockConversation(id) {
  const session = sessions.get(id)
  if (!session) throw error(404, '这段对话已结束，请重新开始。')
  return snapshot(session)
}

function collect(session, text) {
  const { card, slot } = session
  const parts = text.split(/[。！？!?；;，,\n]+/u).map(part => part.trim()).filter(Boolean)
  for (const part of parts) {
    const containsAction = mentionOfAction.test(part) || sceneWord.test(part)
    if (feelingWord.test(part) || (slot === 'feeling' && !containsAction)) {
      card.feeling = card.feeling ? `${card.feeling}；${part}` : part
      if (!containsAction) continue
    }
    if (!card.event) {
      card.event = part
      card.title = part.slice(0, 20)
    } else if (/^(后来|最后|结果|终于|现在)/.test(part) && !card.result) {
      card.result = part
    } else if (part !== card.event) {
      card.action = card.action ? `${card.action}；${part}` : part
    }
  }
}

function review(session) {
  if (!session.card.event) {
    session.card.event = '（待补充具体经历）'
    session.card.title = '待完善的故事'
  }
  session.phase = 'review'
  session.question = null
  session.message = '我先把您讲的内容整理到故事卡里了。您可以看看，想起什么再补充。'
  session.messages.push({ role: 'guide', text: session.message })
}

function advance(session) {
  const { card, asked } = session
  const hasScene = sceneWord.test(card.event) || Boolean(card.action)
  const facts = [card.event, card.action, card.result, card.feeling].filter(Boolean)
  const supportedChars = facts.join('').replace(/\s/gu, '').length
  const estimatedChars = Math.min(800, 100 + supportedChars * 3 + facts.length * 110)
  if (card.event && hasScene && card.feeling && facts.length >= 3 && estimatedChars >= 500) {
    session.slot = 'event'
    session.message = `按目前素材预计可整理成约${estimatedChars}字的故事，需要我先为您整理故事卡看看效果吗？您也可以继续补充。`
    session.question = null
    session.messages.push({ role: 'guide', text: session.message })
    return
  }
  const priorities = card.event
    ? [!hasScene && 'scene', !card.feeling && 'feeling', !card.result && 'result', 'action']
    : ['scene', 'action', 'result']
  const slot = priorities.find(candidate => candidate && !asked.has(candidate))
  const nextSlot = slot || 'event'
  session.slot = nextSlot
  session.asked.add(nextSlot)
  session.message = slot ? questions[nextSlot] : '还有哪个细节是您想留下的？'
  const hint = organizeHints[session.turns]
  if (hint) session.message = `${session.message}\n${hint}`
  session.question = { slot: nextSlot, text: session.message }
  session.messages.push({ role: 'guide', text: session.message })
}

function splitOrganizeRequest(text) {
  const match = organizeRequest.exec(text)
  if (!match) return { requested: false, storyText: text }
  return {
    requested: true,
    storyText: text.slice(0, match.index).replace(/[\s，。！？,!?；;]+$/u, ''),
  }
}

function writeDraft(card) {
  const sentence = text => /[。！？!?]$/.test(text) ? text : `${text}。`
  return [card.time, card.place, card.people, card.event, card.action, card.result, card.feeling]
    .filter(Boolean)
    .map(sentence)
    .join('')
}

export function interactMock(id, input) {
  const session = sessions.get(id)
  if (!session) throw error(404, '这段对话已结束，请重新开始。')
  if (session.receipts.has(input.request_id)) return structuredClone(session.receipts.get(input.request_id))
  if (session.version !== input.version) throw error(409, '页面内容已更新，请刷新后重试。')

  if (session.phase !== 'complete' && input.input_type === 'text') {
    if (!input.content?.trim()) throw error(422, '请先输入您想说的话。')
    const content = input.content.trim()
    const { requested, storyText } = splitOrganizeRequest(content)
    if (session.draft) session.messages.push({ role: 'draft', text: session.draft.content })
    session.draft = null
    session.messages.push({ role: 'user', text: content })
    session.turns += 1
    if (session.phase === 'question') {
      if (storyText) collect(session, storyText)
      if (requested || session.turns >= 8) review(session)
      else advance(session)
    } else {
      if (storyText) session.card.event += ' ' + storyText
      review(session)
    }
  } else if (input.input_type === 'command') {
    switch (input.command) {
      case 'back_to_card':
        if (session.phase !== 'draft') throw error(409, '请先打开短文。')
        if (session.draft) session.messages.push({ role: 'draft', text: session.draft.content })
        session.draft = null
        session.phase = 'review'
        session.message = '可以修改故事卡，或继续聊聊。'
        break
      case 'continue_chat': {
        if (session.phase !== 'review') throw error(409, '请先打开故事卡。')
        const slot = ['scene', 'action', 'result', 'feeling'].find(key => !session.asked.has(key)) || 'event'
        session.phase = 'question'
        session.slot = slot
        session.asked.add(slot)
        session.message = slot === 'event' ? '还有哪段对话或哪个画面是您想留下的？' : questions[slot]
        session.question = { slot, text: session.message }
        session.messages.push({ role: 'guide', text: session.message })
        break
      }
      case 'continue_editing':
        if (session.phase !== 'complete' || !session.draft) throw error(409, '当前没有可以继续修改的成稿。')
        session.messages.push({ role: 'draft', text: session.draft.content })
        session.draft = null
        session.phase = 'question'
        session.slot = 'event'
        session.question = null
        session.message = '您想怎样修改这篇故事？可以直接告诉我需要删掉、补充或改写的内容。'
        session.messages.push({ role: 'guide', text: session.message })
        break
      case 'skip':
        if (session.phase !== 'question' || !session.question) throw error(409, '当前没有可以跳过的问题。')
        session.asked.add(session.slot)
        session.messages.push({ role: 'user', text: '这题先跳过。' })
        session.turns += 1
        if (session.turns >= 8) review(session)
        else advance(session)
        break
      case 'organize':
        if (session.phase !== 'question' || !session.card.event) throw error(409, '请先说一句您想分享的经历，再整理故事。')
        review(session)
        break
      case 'edit_story_card':
        if (session.phase !== 'review' || !input.payload?.story_card?.event?.trim()) throw error(409, '当前无法修改故事卡。')
        session.card = structuredClone(input.payload.story_card)
        session.message = '故事卡已更新，请确认无误后再写故事。'
        break
      case 'confirm_story_card':
        if (session.phase !== 'review') throw error(409, '当前无法确认故事卡。')
        session.phase = 'draft'
        session.draft = null
        session.message = '故事卡已确认，可以写故事。'
        break
      case 'generate_draft':
      case 'regenerate':
        if (session.phase !== 'draft') throw error(409, '当前无法写故事。')
        session.draft = {
          content: writeDraft(session.card),
          verification: { status: 'passed', issues: [] },
        }
        session.message = '故事写好了，您可以换一种写法，也可以完成并保存。'
        break
      case 'recheck_draft':
        if (!session.draft || !input.payload?.content?.trim()) throw error(409, '请先填写正文。')
        session.draft = { content: input.payload.content.trim(), verification: { status: 'passed', issues: [], ai_additions: [] } }
        break
      case 'finish':
        if (session.phase !== 'draft' || !session.draft) throw error(409, '请先写故事。')
        session.phase = 'complete'
        session.message = '故事已经完成。'
        break
      default:
        throw error(409, '当前无法进行这个操作，请刷新对话状态。')
    }
  } else {
    throw error(409, '当前无法进行这个操作，请刷新对话状态。')
  }

  session.version += 1
  const result = snapshot(session)
  session.receipts.set(input.request_id, result)
  return structuredClone(result)
}
