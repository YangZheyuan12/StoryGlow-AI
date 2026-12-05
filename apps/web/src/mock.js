const sessions = new Map()
const limit = 3
const questions = {
  event: '您想分享哪一件事？可以从一句话说起。',
  scene: '这件事里，您最记得哪个具体的瞬间？',
  feeling: '经历这件事时，您心里是什么感觉？',
  result: '那件事后来怎么样了？',
  person: '当时有没有谁和您一起经历这件事？',
}
const actions = {
  question: [{ type: 'skip', label: '跳过' }, { type: 'organize', label: '先整理' }],
  review: [{ type: 'edit_card', label: '修改' }, { type: 'confirm_card', label: '确认并生成' }, { type: 'add_more', label: '返回补充' }],
  draft: [{ type: 'finish', label: '完成' }],
  end: [],
}
const feelingWord = /开心|高兴|快乐|难过|害怕|害羞|紧张|感动|骄傲|成就感|不好意思|踏实|自在|兴奋|失落|着急|感激|安心|遗憾|自豪|沮丧|欣慰|满足|难忘|惊喜|轻松|有趣|舍不得|很累|既.{1,10}又/
const sceneWord = /第一次|那天|那晚|那一刻|当时|站在|坐在|刚开始|最后一排|突然|的时候|门口|路上|跟不上|听见|看到/
const mentionOfAction = /开始|学会|学做|参加|去过|去了|报名|遇到|收到|做了|跳舞|爬山|种花|跑步|骑车|散步|钓鱼|练习/

function error(status, message) {
  return Object.assign(new Error(message), { status })
}

function snapshot(session) {
  const { id, version, phase, message, question, card, draft, questionCount } = session
  return structuredClone({
    conversation_id: id,
    version,
    ui_state: phase,
    message,
    question: phase === 'question' ? question : null,
    story_card: card.event ? card : null,
    draft,
    actions: phase === 'review' && questionCount >= limit
      ? actions.review.filter(({ type }) => type !== 'add_more')
      : actions[phase],
  })
}

export function createMockConversation(profile) {
  const id = crypto.randomUUID()
  const hobby = profile?.hobbies?.[0]
  const opening = hobby ? `您可以讲一件和「${hobby}」有关的事，也可以讲别的经历。` : questions.event
  const session = {
    id, version: 1, phase: 'question', message: opening, question: opening,
    card: { event: '', details: [], result: '', feelings: [] }, draft: null,
    questionCount: 0, asked: new Set(), slot: 'event', receipts: new Map(),
  }
  sessions.set(id, session)
  return snapshot(session)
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
      if (!card.feelings.includes(part)) card.feelings.push(part)
      if (!containsAction) continue
    }
    if (!card.event) {
      card.event = part
    } else if (/^(后来|最后|结果|终于|现在)/.test(part) && !card.result) {
      card.result = part
    } else if (part !== card.event && !card.details.includes(part)) {
      card.details.push(part)
    }
  }
}

function review(session) {
  session.phase = 'review'
  session.message = '请看看这些要点，有需要的话可以直接修改。'
}

function advance(session) {
  const { card, asked, questionCount } = session
  const hasScene = sceneWord.test(card.event) || card.details.length > 0
  if (card.event && ((hasScene && card.feelings.length) || questionCount >= limit)) {
    review(session)
    return
  }
  if (questionCount >= limit) {
    session.phase = 'end'
    session.message = '这次还没有记下一件可整理的经历。您可以重新开始。'
    return
  }
  const priorities = card.event
    ? [!hasScene && 'scene', !card.feelings.length && 'feeling', 'result', 'person']
    : ['scene', 'person', 'result']
  const slot = priorities.find(candidate => candidate && !asked.has(candidate))
  if (!slot) {
    if (card.event) review(session)
    else {
      session.phase = 'end'
      session.message = '您可以重新开始，先说一件想分享的事。'
    }
    return
  }
  session.phase = 'question'
  session.slot = slot
  session.asked.add(slot)
  session.questionCount += 1
  session.message = session.question = questions[slot]
}

function writeDraft(card) {
  const sentence = text => /[。！？!?]$/.test(text) ? text : `${text}。`
  return [
    [card.event, ...card.details],
    [card.result, ...card.feelings],
  ].map(parts => [...new Set(parts.filter(Boolean))].map(sentence).join('')).filter(Boolean).join('\n\n')
}

export function interactMock(id, input) {
  const session = sessions.get(id)
  if (!session) throw error(404, '这段对话已结束，请重新开始。')
  if (session.receipts.has(input.request_id)) return structuredClone(session.receipts.get(input.request_id))
  if (session.version !== input.version) throw error(409, '已重新读取对话，请再试一次。')
  if (session.phase === 'question' && input.input_type === 'text') {
    if (!input.content?.trim()) throw error(400, '请先输入您想说的话。')
    collect(session, input.content.trim())
    advance(session)
  } else if (input.input_type === 'command' && actions[session.phase].some(action => action.type === input.command)) {
    switch (input.command) {
      case 'skip':
        advance(session)
        break
      case 'organize':
        if (!session.card.event) throw error(400, '请先说一句您想分享的经历，再整理故事。')
        review(session)
        break
      case 'edit_card':
        if (!input.payload?.story_card?.event?.trim()) throw error(400, '请在「发生的事」里留下一句经历。')
        session.card = structuredClone(input.payload.story_card)
        break
      case 'add_more':
        if (session.questionCount >= limit) throw error(422, '这段故事已经达到追问上限。')
        session.phase = 'question'
        session.slot = 'event'
        session.message = session.question = '您想再补充哪一点？'
        break
      case 'confirm_card':
        session.phase = 'draft'
        session.draft = writeDraft(session.card)
        session.message = '这是根据您核对过的内容整理的短文。'
        break
      case 'finish':
        session.phase = 'end'
        session.message = '这一段故事已经整理好了。'
        break
    }
  } else {
    throw error(422, '当前无法进行这个操作，请刷新对话状态。')
  }
  session.version += 1
  const result = snapshot(session)
  session.receipts.set(input.request_id, result)
  return structuredClone(result)
}
