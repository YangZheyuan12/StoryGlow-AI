import { expect, test } from '@playwright/test'
import fs from 'node:fs'

const INVITE = 'e2e-invite'
const PASSWORD = 'e2e-pass-123'

function uniqueName(prefix) {
  return `${prefix}_${Math.random().toString(36).slice(2, 9)}`
}

async function register(page, username, nickname) {
  await page.goto('/')
  await page.getByRole('button', { name: '没有账号' }).click()
  await page.getByLabel('用户名').fill(username)
  await page.getByLabel('密码').fill(PASSWORD)
  await page.getByLabel('昵称（可选）', { exact: true }).fill(nickname)
  await page.getByLabel('邀请码').fill(INVITE)
  await page.getByRole('button', { name: '注册并开始' }).click()
}

async function completeProfile(page) {
  await page.getByLabel('60–69 岁').check()
  await page.getByLabel('女', { exact: true }).check()
  await page.getByRole('button', { name: '开始讲故事' }).click()
  await expect(page.locator('#answerInput')).toHaveCount(0)
  await page.getByRole('button', { name: /直接聊聊/ }).click()
  await expect(page.locator('#answerInput')).toBeVisible()
}

async function writeAndPublish(page) {
  await page.locator('#answerInput').fill('退休后，我第一次参加了社区舞蹈队，一开始总跟不上节拍。')
  await page.getByRole('button', { name: '发送', exact: true }).click()
  await page.getByRole('button', { name: '整理故事' }).click()
  await page.getByRole('button', { name: '写故事' }).click()
  await expect(page.getByText('您的故事短文')).toBeVisible()
  await page.getByText('复制与分享').click()
  await page.getByRole('button', { name: '发布到社区' }).click()
  await expect(page.getByText('已发布到社区')).toBeVisible()
}

test('login wall, wrong invite code, and wrong credentials', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '登录拾光故事' })).toBeVisible()
  await expect(page.getByRole('navigation')).toHaveCount(0)
  await expect(page.getByRole('contentinfo').getByRole('link')).toHaveText('鄂ICP备2026075646号')
  await expect(page.getByRole('contentinfo').getByRole('link')).toHaveAttribute(
    'href',
    'https://beian.miit.gov.cn/',
  )

  await page.getByRole('button', { name: '没有账号' }).click()
  await page.getByLabel('用户名').fill('不合规')
  await page.getByLabel('密码').fill('12345678')
  await page.getByRole('button', { name: '注册并开始' }).click()
  await expect(page.getByText('账号名称需为 3–30 位小写字母、数字或下划线。')).toBeVisible()
  await expect(page.getByText('密码需同时包含字母，以及数字或符号。')).toBeVisible()

  await page.getByLabel('用户名').fill(uniqueName('bad'))
  await page.getByLabel('密码').fill(PASSWORD)
  await page.getByLabel('邀请码').fill('wrong')
  await page.getByRole('button', { name: '注册并开始' }).click()
  await expect(page.getByText('邀请码不存在或已失效，请联系管理员确认。')).toBeVisible()

  await page.getByRole('button', { name: '已有账号' }).click()
  await page.getByLabel('用户名').fill('nobody_here')
  await page.getByLabel('密码').fill('wrong-pass-1')
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('账号名称或密码不正确')
})

test('profile uses the registered nickname and persists edited nickname, occupation, and city', async ({ page }) => {
  const username = uniqueName('profile')
  await register(page, username, '初始昵称')
  await completeProfile(page)

  await page.locator('.tabbar').getByRole('button', { name: /^我的$/ }).click()
  await expect(page.getByRole('heading', { name: '您好，初始昵称' })).toBeVisible()
  await expect(page.locator('.profile-top')).toContainText('初始昵称')

  await page.getByRole('button', { name: '编辑资料' }).click()
  await page.getByLabel('昵称').fill('新的昵称')
  await page.getByLabel(/职业/).fill('退休教师')
  await page.getByLabel(/居住城市/).fill('杭州')
  await page.getByRole('button', { name: '保存资料' }).click()

  await expect(page.getByRole('heading', { name: '您好，新的昵称' })).toBeVisible()
  await expect(page.locator('.profile-top')).toContainText('退休教师 · 杭州')

  await page.reload()
  await page.locator('.tabbar').getByRole('button', { name: /^我的$/ }).click()
  await expect(page.getByRole('heading', { name: '您好，新的昵称' })).toBeVisible()
  await expect(page.locator('.profile-top')).toContainText('退休教师 · 杭州')
})

test('configure multiple models, select one for a story, and show usage records', async ({ page }) => {
  await register(page, uniqueName('models'), '模型测试')
  await completeProfile(page)

  await page.locator('.tabbar').getByRole('button', { name: /^我的$/ }).click()
  await expect(page.getByTestId('model-settings')).toBeVisible()
  await page.getByRole('button', { name: '添加模型' }).click()
  const form = page.getByTestId('model-form')
  await form.getByLabel('配置名称').fill('我的写作模型')
  await form.getByLabel('接口地址').fill('https://models.example.invalid/v1')
  await form.getByLabel('模型名称').fill('story-model-v1')
  await form.getByLabel('API Key').fill('sk-e2e-secret-1234')
  await form.getByRole('button', { name: '保存模型' }).click()

  const settings = page.getByTestId('model-settings')
  await expect(settings).toContainText('我的写作模型')
  await expect(settings).toContainText('••••1234')
  await expect(settings).not.toContainText('sk-e2e-secret-1234')
  await expect(settings).toContainText('默认')

  // Provider failures are shown as actionable UI feedback without exposing the saved key.
  await page.route('**/api/v1/me/models/*/test', route => route.fulfill({
    status: 502,
    contentType: 'application/json',
    body: JSON.stringify({
      error: {
        code: 'MODEL_CONNECTION_FAILED',
        message: '模型连接测试失败，请检查接口地址、API Key 和模型名称。',
        retryable: false,
        request_id: 'e2e-model-test',
        details: {},
      },
    }),
  }))
  await settings.getByRole('button', { name: '测试连接' }).click()
  await expect(settings.getByRole('status')).toContainText('连接测试失败')

  await page.locator('.tabbar').getByRole('button', { name: /讲故事/ }).click()
  const picker = page.getByTestId('story-model-picker').getByLabel('本故事使用模型')
  await picker.selectOption({ label: '我的写作模型 · story-model-v1' })
  await expect(picker).toHaveValue(/mc_/)

  await page.reload()
  await expect(page.getByTestId('story-model-picker').getByLabel('本故事使用模型')).toHaveValue(/mc_/)
  await page.locator('.tabbar').getByRole('button', { name: /^我的$/ }).click()
  await expect(page.getByTestId('model-settings')).toContainText('账号累计')
  await expect(page.getByTestId('model-settings')).toContainText('还没有自定义模型调用记录')
})

test('publish, read as another user, then export and delete the account', async ({
  browser,
  page,
}) => {
  const author = uniqueName('author')
  await register(page, author, '舞蹈作者')
  await completeProfile(page)
  await writeAndPublish(page)

  // A separate browser context is a different user with its own storage.
  const readerContext = await browser.newContext()
  const reader = await readerContext.newPage()
  await register(reader, uniqueName('reader'), '路过的读者')
  await completeProfile(reader)
  await reader.locator('.tabbar').getByRole('button', { name: /社区/ }).click()
  const communityStory = reader.locator('.feed-card', { hasText: '舞蹈作者' })
  await expect(communityStory).toBeVisible()
  await expect(communityStory.getByRole('button', { name: '朗读' })).toBeVisible()

  // Likes are stored by the backend, remain selected after a reload, and are
  // reflected in the author's profile rather than being a local-only counter.
  await communityStory.getByRole('button', { name: /^点赞，当前 0 个赞$/ }).click()
  await expect(communityStory.getByRole('button', { name: /^取消点赞，当前 1 个赞$/ })).toBeVisible()
  await communityStory.getByRole('button', { name: '评论', exact: true }).click()
  await communityStory.getByLabel('评论内容').fill('这个故事让我想起了年轻的时候。')
  await communityStory.getByRole('button', { name: '发送', exact: true }).click()
  await expect(communityStory.getByText('这个故事让我想起了年轻的时候。')).toBeVisible()
  await reader.reload()
  await reader.locator('.tabbar').getByRole('button', { name: /社区/ }).click()
  await expect(reader.locator('.feed-card', { hasText: '舞蹈作者' })
    .getByRole('button', { name: /^取消点赞，当前 1 个赞$/ })).toBeVisible()
  await readerContext.close()

  // The story list comes from the backend and survives a reload.
  await page.reload()
  await page.locator('.tabbar').getByRole('button', { name: /社区/ }).click()
  await page.getByRole('button', { name: /互动消息/ }).click()
  await expect(page.locator('.notification-item', { hasText: '路过的读者' })).toHaveCount(2)
  await expect(page.getByRole('button', { name: /互动消息/ })).not.toContainText(/\d/)
  await page.locator('.tabbar').getByRole('button', { name: /^我的$/ }).click()
  await expect(page.locator('.profile-stats')).toContainText('1获得点赞')
  await page.locator('.tabbar').getByRole('button', { name: /我的故事/ }).click()
  await expect(page.getByRole('heading', { name: '我的故事', exact: true })).toBeVisible()
  const library = page.locator('.side-card', { has: page.getByRole('heading', { name: '我的故事' }) })
  await expect(library.locator('.badge-mint', { hasText: '已发布' })).toBeVisible()

  // Export downloads JSON with the story and without secrets.
  await page.locator('.tabbar').getByRole('button', { name: /^我的$/ }).click()
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByTestId('export-data').click(),
  ])
  const exported = fs.readFileSync(await download.path(), 'utf-8')
  expect(JSON.parse(exported).user.username).toBe(author)
  expect(exported).toContain('舞蹈队')
  expect(exported.toLowerCase()).not.toContain('password')

  // A wrong password keeps the account; the right one deletes it for good.
  await page.getByTestId('open-delete').click()
  await page.getByLabel('请输入密码确认').fill('not-the-password-1')
  await page.getByTestId('confirm-delete').click()
  await expect(page.getByTestId('delete-panel').getByRole('alert')).toContainText('密码不正确')
  await expect(page.getByTestId('export-data')).toBeVisible()

  await page.getByLabel('请输入密码确认').fill(PASSWORD)
  await page.getByTestId('confirm-delete').click()
  await expect(page.getByRole('heading', { name: '登录拾光故事' })).toBeVisible()

  await page.getByLabel('用户名').fill(author)
  await page.getByLabel('密码').fill(PASSWORD)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('账号名称或密码不正确')
})

test('a device gets one free draft; a second story is blocked with a clear message', async ({
  page,
}) => {
  await register(page, uniqueName('quota'), '额度测试')
  await completeProfile(page)
  await expect(page.getByText('免费生成额度')).toHaveCount(0)

  await page.locator('#answerInput').fill('退休后，我第一次参加了社区舞蹈队。')
  await page.getByRole('button', { name: '发送', exact: true }).click()
  await page.getByRole('button', { name: '整理故事' }).click()
  await page.getByRole('button', { name: '写故事' }).click()
  await expect(page.getByText('您的故事短文')).toBeVisible()

  // Start a second story on the same device and try to generate its draft.
  await page.getByRole('button', { name: '满意，保存故事' }).click()
  await page.getByRole('button', { name: '讲一个新故事' }).click()
  await expect(page.locator('#answerInput')).toHaveCount(0)
  await page.getByRole('button', { name: /直接聊聊/ }).click()
  await expect(page.locator('#answerInput')).toBeVisible()
  await page.locator('#answerInput').fill('第二个故事：我在阳台种了青菜。')
  await page.getByRole('button', { name: '发送', exact: true }).click()
  await page.getByRole('button', { name: '整理故事' }).click()
  await page.getByRole('button', { name: '写故事' }).click()
  await expect(page.getByRole('alert')).toContainText('免费生成次数已用完')
})

test('continuous conversation after card and draft', async ({ page }) => {
  await register(page, uniqueName('chat'), '聊天测试')
  await completeProfile(page)
  const answer = page.locator('#answerInput')
  const click = name => page.getByRole('button', { name, exact: true }).click()
  await answer.fill('第一次参加舞蹈队。')
  await click('发送')
  await click('整理故事')
  await click('收起故事卡')
  await expect(page.locator('.story-field')).toHaveCount(0)
  await click('查看故事卡')
  await click('继续聊聊')
  await expect(page.locator('.transcript li').last()).toContainText('舞蹈队')
  await expect(answer).toBeFocused()
  await answer.fill('那天下着小雨。')
  await click('发送')
  await click('整理故事')
  await expect(page.locator('.story-field textarea').first()).toHaveValue(/小雨/)
  await click('写故事')
  await expect(answer).toHaveCount(0)
  await click('我还想改一改')
  await click('回到故事卡补充细节')
  await click('继续聊聊')
  await expect(answer).toBeFocused()
  await answer.fill('还带了红伞。')
  await click('发送')
  await click('整理故事')
  await expect(page.locator('.story-field textarea').first()).toHaveValue(/红伞/)
  await expect(page.locator('.past-story')).toHaveCount(1)
  await expect(page.getByRole('button', { name: '满意，保存故事' })).toHaveCount(0)
  await click('写故事')
  await expect(page.locator('.story-reading')).toContainText(/小雨.*红伞/)
  await click('满意，保存故事')
  await expect(page.locator('.saved-body')).toContainText(/小雨.*红伞/)
  await click('返回我的故事')
  await click('查看全文')
  await expect(page.locator('.saved-body')).toContainText(/小雨.*红伞/)
})

test('delete a single story after confirmation', async ({ page }) => {
  await register(page, uniqueName('delete'), '删除测试')
  await completeProfile(page)
  const click = name => page.getByRole('button', { name, exact: true }).click()
  await writeAndPublish(page)
  await click('我的故事')
  await click('删除')
  await expect(page.getByRole('dialog')).toContainText('社区移除')
  await click('取消')
  await expect(page.locator('.recent-row')).toHaveCount(1)
  await click('删除')
  await click('确认删除')
  await expect(page.getByText('故事已删除。')).toBeVisible()
  await expect(page.locator('.recent-row')).toHaveCount(0)
  await click('讲故事')
  await expect(page.getByRole('button', { name: /直接聊聊/ })).toBeVisible()
  await page.reload()
  await click('我的故事')
  const library = page.locator('section.page-inner').filter({
    has: page.getByRole('heading', { name: '我的故事', exact: true })
  })
  await expect(library.getByText(/还没有故事/)).toBeVisible()
})

test('dictation preserves typed text and requires explicit sending', async ({ page }) => {
  await page.addInitScript(() => {
    window.SpeechRecognition = class {
      start() {
        window.mic = this
        this.onstart()
        this.onresult({ results: [[{ transcript: '去苏州' }]] })
      }
      stop() {
        this.onresult({ results: [[{ transcript: '去了苏州。' }]] })
        this.onend()
      }
      abort() { this.onend() }
    }
  })
  await register(page, uniqueName('voice'), '小林')
  await completeProfile(page)
  const input = page.locator('#answerInput')
  const button = name => page.getByRole('button', { name, exact: true })
  await input.fill('去年我')
  await button('语音输入').click()
  await button('取消').click()
  await page.evaluate(() => window.mic.stop())
  await expect(input).toHaveValue('去年我')
  await button('语音输入').click()
  await button('说完了').click()
  await button('放入输入框').click()
  await expect(input).toHaveValue('去年我去了苏州。')
  await button('语音输入').click()
  await page.evaluate(() => window.mic.onerror({error:'not-allowed'}))
  await expect(page.getByText(/请在浏览器的网站设置/)).toBeVisible()
  await button('取消').click()
  await expect(input).toHaveValue('去年我去了苏州。')
  await button('发送').click()
  await expect(input).toHaveValue('')
})

test('photo preview stays local when starting without upload', async ({ page }) => {
  await register(page, uniqueName('photo'), '小林')
  await page.getByLabel('60–69 岁').check()
  await page.getByLabel('女', { exact: true }).check()
  await page.getByRole('button', { name: '开始讲故事' }).click()
  await page.getByRole('button', { name: /从照片开始/ }).click()
  const png = await page.evaluate(() => document.createElement('canvas').toDataURL().split(',')[1])
  await page.locator('.photo-start input').setInputFiles({
    name: 'photo.png', mimeType: 'image/png', buffer: Buffer.from(png, 'base64')
  })
  await expect(page.getByAltText('您选中的照片')).toBeVisible()
  const request = page.waitForRequest(r => r.method() === 'POST' && r.url().endsWith('/conversations'))
  await page.getByRole('button', { name: /看图讲述/ }).click()
  expect((await request).postDataJSON().photo_jpeg).toBeNull()
  await expect(page.getByAltText('本次讲述的照片')).toBeVisible()
  await expect(page.getByText(/看着这张照片，您最先想起/)).toBeVisible()
  await page.locator('#answerInput').fill('去年第一次学骑车。')
  await page.getByRole('button', { name: '发送', exact: true }).click()
  await expect(page.locator('#answerInput')).toHaveValue('')
})

test('memoir, individual and batch exports include only completed stories', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  const items = ['第一篇', '第二篇', '未完成'].map((title, i) => ({
    title, conversation_id: 'sample' + i, ui_state: i === 2 ? 'question' : 'complete',
    updated_at: '2026-12-01T04:00:00Z',
  }))
  await page.route('**/me/conversations', route => route.fulfill({ json: { items } }))
  await page.route('**/conversations/sample*', route => {
    const s = items.find(row => route.request().url().endsWith(row.conversation_id))
    return route.fulfill({ json: { ...s, story_card: { title: s.title },
      draft: { content: s.title + '\n正文' + s.title }, messages: [{ role: 'user', text: '不应导出' }], actions: [] } })
  })
  await register(page, uniqueName('book'), '作者')
  await completeProfile(page)
  const click = name => page.getByRole('button', { name, exact: true }).click()
  const download = async name => {
    const file = page.waitForEvent('download')
    await click(name)
    return await file
  }
  await click('切换到深色模式')
  await click('切换到浅色模式')
  await click('通知')
  await expect(page.getByText('还没有互动消息')).toBeVisible()
  await click('我的')
  await expect(page.getByText('最近故事')).toHaveCount(0)
  await expect(page.getByTestId('export-data')).toBeVisible()
  await click('我的故事')
  await page.getByRole('button', { name: '导出', exact: true }).first().click()
  const single = await download('纯文本 TXT')
  expect(single.suggestedFilename()).toBe('第一篇.txt')
  expect(fs.readFileSync(await single.path(), 'utf8')).not.toContain('第二篇')
  await click('批量导出')
  await click('全选')
  const txt = fs.readFileSync(await (await download('纯文本 TXT')).path(), 'utf8')
  expect(txt).toContain('正文第二篇')
  expect(txt).not.toMatch(/未完成|不应导出/)
  await click('制作我的回忆录')
  await page.getByLabel('书名').fill('山海之间')
  await click('全选')
  await page.getByRole('button', { name: '上移' }).last().click()
  const doc = await download('下载回忆录（Word）')
  expect(doc.suggestedFilename()).toBe('山海之间.docx')
  expect(fs.readFileSync(await doc.path()).subarray(0, 2).toString()).toBe('PK')
  await page.getByRole('button', { name: '查看全文' }).first().click()
  await click('导出故事')
  expect((await download('Word 文档')).suggestedFilename()).toBe('第一篇.docx')
})

test('ready card invites once without interrupting chat', async ({ page }) => {
  await register(page, uniqueName('ready'), '拾光')
  await completeProfile(page)
  let count = 0
  await page.route('**/conversations/*/turns', async route => {
    const response = await route.fetch()
    const body = await response.json()
    count += 1
    body.messages.at(-1).card_ready = true
    if (count >= 2) {
      body.messages.at(-1).card_updates = count === 3 ? 3 : 1
      body.messages[2].card_ready = true
      body.question = null
    }
    await route.fulfill({ response, json: body })
  })
  for (const text of ['我退休后开始在公园练太极。', '后来我带新人一起练。', '大家周六集合。']) {
    await page.locator('#answerInput').fill(text)
    await page.getByRole('button', { name: '发送', exact: true }).click()
    await expect(page.getByRole('button', { name: /查看(更新后的)?故事卡/ })).toBeEnabled()
    await expect(page.locator('#answerInput')).toBeEditable()
    await expect(page.locator('.card-prompt')).toHaveCount(count === 2 ? 0 : 1)
  }
  await expect(page.getByRole('button', { name: '换个问题' })).toHaveCount(0)
  await page.getByRole('button', { name: '查看更新后的故事卡' }).click()
  await expect(page.getByRole('heading', { name: '故事卡', exact: true })).toBeVisible()
})
