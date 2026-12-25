// Exports are built on the reader's device. Only these public-facing fields are used.
export function storyText(data, summary = {}) {
  const title = data.story_card?.title?.trim() || summary.title || '未命名故事'
  const lines = data.draft?.content?.trim().split(/\r?\n/) || []
  if (lines[0]?.trim() === title) lines.shift()
  const body = lines.join('\n').trim()
  if (data.ui_state !== 'complete' || !body) {
    throw new Error('《' + title + '》还没有可导出的成稿，请刷新故事列表后重试。')
  }
  const time = summary.updated_at && new Date(summary.updated_at)
  const date = time && Number.isFinite(time.getTime())
    ? '更新于 ' + time.toLocaleDateString('zh-CN', { dateStyle: 'long' }) : ''
  return { title, date, body }
}

export function asText(stories) {
  return stories.map(s => [s.title, s.date, s.body].filter(Boolean).join('\n\n'))
    .join('\n\n────────────\n\n').replace(/\n/g, '\r\n')
}

export async function asWord(stories, book) {
  const { Document, Paragraph, TextRun, Packer, Footer, PageNumber, Bookmark, InternalHyperlink } = await import('docx')
  const pages = []
  const accent = book?.accent || '374B7C'
  const run = (text, size = 28, color = '242634', bold = false) =>
    new TextRun({ text: text.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g, ''), size, color, bold, font: '微软雅黑' })
  const line = (children, options = {}) => pages.push(new Paragraph({
    spacing: { after: 180, line: 400 }, children, ...options,
  }))
  const center = { alignment: 'center' }
  if (book) {
    line([run('回 忆 录', 28, accent)], { ...center, spacing: { before: 3200, after: 440 } })
    line([run(book.title, 60, accent, true)], center)
    if (book.author) line([run(book.author, 32)], { ...center, spacing: { before: 420 } })
    line([run('目录', 42, accent, true)], { pageBreakBefore: true })
    stories.forEach((s, i) => line([new InternalHyperlink({
      anchor: 'story_' + i, children: [run((i + 1) + '　' + s.title, 28, accent)],
    })]))
  }
  stories.forEach((s, i) => {
    line([new Bookmark({ id: 'story_' + i, children: [run(s.title, 38, accent, true)] })],
      { pageBreakBefore: !!book || i > 0, keepNext: true, outlineLevel: 0 })
    if (s.date) line([run(s.date, 23, '646879')], { keepNext: true })
    for (const paragraph of s.body.split(/\n+/)) {
      line([run(paragraph)], { indent: { firstLine: 560 }, widowControl: true, spacing: { line: 440, after: 140 } })
    }
  })
  const footer = new Footer({ children: [new Paragraph({ ...center, children: [
    new TextRun({ children: [PageNumber.CURRENT], color: '646879', size: 22 }),
  ] })] })
  return Packer.toBlob(new Document({ creator: '拾光故事', sections: [{
    properties: { titlePage: !!book }, footers: { default: footer }, children: pages,
  }] }))
}

export async function downloadStories(stories, format, book) {
  const name = book?.title || (stories.length === 1 ? stories[0].title : '我的故事')
  const blob = format === 'txt'
    ? new Blob(['\ufeff', asText(stories)], { type: 'text/plain;charset=utf-8' })
    : await asWord(stories, book)
  const link = document.createElement('a')
  link.download = (name.replace(/[\\/:*?"<>|\x00-\x1f]/g, '_').slice(0, 80) || '我的故事') + '.' + format
  link.href = URL.createObjectURL(blob)
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 60000)
}
