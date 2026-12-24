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
  complete: [{ type: 'restart', label: '讲述新故事' }],
}
const feelingWord = /开心|高兴|快乐|难过|害怕|害羞|紧张|感动|骄傲|成就感|不好意思|踏实|自在|兴奋|失落|着急|感激|安心|遗憾|自豪|沮丧|欣慰|满足|难忘|惊喜|轻松|有趣|舍不得|很累|既.{1,10}又/
const sceneWord = /第一次|那天|那晚|那一刻|当时|站在|坐在|刚开始|最后一排|突然|的时候|门口|路上|跟不上|听见|看到/
const mentionOfAction = /开始|学会|学做|参加|去过|去了|报名|遇到|收到|做了|跳舞|爬山|种花|跑步|骑车|散步|钓鱼|练习/

function error(status, message) {
  return Object.assign(new Error(message), { status })
}

function availableActions(session) {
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
  const opening = photo ? '看着这张照片，您最先想起了当时的哪件事？' : hobby ? `您可以讲一件和「${hobby}」有关的事，也可以讲别的经历。` : questions.event
  const session = {
    id,
    version: 1,
    phase: 'question',
    message: opening,
    question: { slot: 'event', text: opening },
    card: { title: '', event: '', action: null, result: null, feeling: null },
    draft: null,
    asked: new Set(),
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
  session.message = '故事卡已整理好，可以继续补充，也可以写故事。'
  session.messages.push({ role: 'guide', text: session.message })
}

function advance(session) {
  const { card, asked } = session
  const hasScene = sceneWord.test(card.event) || Boolean(card.action)
  if (card.event && hasScene && card.feeling) {
    review(session)
    return
  }
  const priorities = card.event
    ? [!hasScene && 'scene', !card.feeling && 'feeling', !card.result && 'result', 'action']
    : ['scene', 'action', 'result']
  const slot = priorities.find(candidate => candidate && !asked.has(candidate))
  if (!slot) {
    review(session)
    return
  }
  session.slot = slot
  session.asked.add(slot)
  session.message = questions[slot]
  session.question = { slot, text: questions[slot] }
  session.messages.push({ role: 'guide', text: questions[slot] })
}

function writeDraft(card) {
  const sentence = text => /[。！？!?]$/.test(text) ? text : `${text}。`
  return [card.event, card.action, card.result, card.feeling]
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
    if (session.draft) session.messages.push({ role: 'draft', text: session.draft.content })
    session.draft = null
    session.messages.push({ role: 'user', text: content })
    if (session.phase === 'question') {
      collect(session, content)
      advance(session)
    } else {
      session.card.event += ' ' + content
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
      case 'skip':
        if (session.phase !== 'question') throw error(409, '当前没有可以跳过的问题。')
        session.asked.add(session.slot)
        session.messages.push({ role: 'user', text: '这题先跳过。' })
        advance(session)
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
