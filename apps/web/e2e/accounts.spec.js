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
  await page.getByLabel(/昵称/).fill(nickname)
  await page.getByLabel('邀请码').fill(INVITE)
  await page.getByRole('button', { name: '注册并开始' }).click()
}

async function completeProfile(page) {
  await page.getByLabel('60–69 岁').check()
  await page.getByLabel('女', { exact: true }).check()
  await page.getByRole('button', { name: '开始讲故事' }).click()
}

async function writeAndPublish(page) {
  await page.locator('#answerInput').fill('退休后，我第一次参加了社区舞蹈队，一开始总跟不上节拍。')
  await page.getByRole('button', { name: '发送回答' }).click()
  await page.getByRole('button', { name: '先整理' }).click()
  await page.getByRole('button', { name: '确认故事卡并生成' }).click()
  await expect(page.getByText('您的故事短文')).toBeVisible()
  await page.getByRole('button', { name: '发布到社区' }).click()
  await expect(page.getByText('已发布到社区')).toBeVisible()
}

test('login wall, wrong invite code, and wrong credentials', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '登录拾光故事' })).toBeVisible()
  await expect(page.getByRole('navigation')).toHaveCount(0)

  await page.getByRole('button', { name: '没有账号' }).click()
  await page.getByLabel('用户名').fill(uniqueName('bad'))
  await page.getByLabel('密码').fill(PASSWORD)
  await page.getByLabel('邀请码').fill('wrong')
  await page.getByRole('button', { name: '注册并开始' }).click()
  await expect(page.getByRole('alert')).toContainText('邀请码不正确')

  await page.getByRole('button', { name: '已有账号' }).click()
  await page.getByLabel('用户名').fill('nobody_here')
  await page.getByLabel('密码').fill('wrong-pass-1')
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('用户名或密码不正确')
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
  await expect(reader.locator('.feed-card', { hasText: '舞蹈作者' })).toBeVisible()
  await readerContext.close()

  // The story list comes from the backend and survives a reload.
  await page.reload()
  await page.locator('.tabbar').getByRole('button', { name: /素材/ }).click()
  await expect(page.getByText('我的故事', { exact: true })).toBeVisible()
  const library = page.locator('.side-card', { has: page.getByRole('heading', { name: '我的故事' }) })
  await expect(library.locator('.badge-mint', { hasText: '已发布' })).toBeVisible()

  // Export downloads JSON with the story and without secrets.
  await page.locator('.tabbar').getByRole('button', { name: /我的/ }).click()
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
  await expect(page.getByRole('alert')).toContainText('用户名或密码不正确')
})

test('a device gets one free draft; a second story is blocked with a clear message', async ({
  page,
}) => {
  await register(page, uniqueName('quota'), '额度测试')
  await completeProfile(page)
  await expect(page.getByTestId('quota')).toContainText('剩余 1 / 1')

  await page.locator('#answerInput').fill('退休后，我第一次参加了社区舞蹈队。')
  await page.getByRole('button', { name: '发送回答' }).click()
  await page.getByRole('button', { name: '先整理' }).click()
  await page.getByRole('button', { name: '确认故事卡并生成' }).click()
  await expect(page.getByText('您的故事短文')).toBeVisible()
  await expect(page.getByTestId('quota')).toContainText('剩余 0 / 1')

  // Start a second story on the same device and try to generate its draft.
  await page.getByRole('button', { name: '完成并保存' }).click()
  await page.getByRole('button', { name: '讲一个新故事' }).click()
  await page.locator('#answerInput').fill('第二个故事：我在阳台种了青菜。')
  await page.getByRole('button', { name: '发送回答' }).click()
  await page.getByRole('button', { name: '先整理' }).click()
  await page.getByRole('button', { name: '确认故事卡并生成' }).click()
  await expect(page.getByRole('alert')).toContainText('免费生成次数已用完')
})
