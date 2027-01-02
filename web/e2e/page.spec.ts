import { expect, test, type Page } from '@playwright/test'

const GATE_5 = 2.81 // s, the time of the lap that opens first, flight 13p lap 8, at gate 5
const errors: string[] = []

test.beforeEach(async ({ page }) => {
  errors.length = 0
  page.on('pageerror', (e) => errors.push(String(e)))
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
})

const open = async (page: Page) => {
  await page.goto('./')
  await expect(page.locator('canvas')).toBeVisible()
}
const button = (page: Page, name: string | RegExp) => page.getByRole('button', { name, exact: typeof name === 'string' })
const place = async (page: Page) => Number(await page.getByRole('slider').getAttribute('aria-valuenow'))
const openPanel = async (page: Page, name: string) => {
  const opener = button(page, name)
  if ((await opener.getAttribute('aria-expanded')) !== 'true') await opener.click()
}

test('plays a lap and stops', async ({ page }) => {
  await open(page)
  const before = await place(page)
  await expect.poll(() => place(page)).not.toBe(before)
  await button(page, 'Pause').click()
  const stopped = await place(page)
  await page.waitForTimeout(300)
  expect(await place(page)).toBe(stopped)
  expect(errors).toEqual([])
})

test('has 43 laps, and a picked lap shows its time', async ({ page }) => {
  await open(page)
  await openPanel(page, 'Laps')
  await expect(page.locator('.lap-list li')).toHaveCount(43)
  await button(page, /^16p, lap 4/).click()
  await openPanel(page, 'Report')
  await expect(page.locator('.side-panel')).toContainText('The best lap: 4.154 s')
  expect(errors).toEqual([])
})

test('a reason leads to its moment', async ({ page }) => {
  await open(page)
  await button(page, 'Pause').click()
  await openPanel(page, 'Report')
  // A slow entry is the moment at the gate, so the time stands exactly at the end of the part before it.
  await button(page, /^Gate 5 to 6/).click()
  await button(page, 'Pause').click()
  await openPanel(page, 'Report') // on a phone it closed to show the part
  await page.locator('li', { has: button(page, /^Gate 5 to 6/) }).getByRole('button', { name: /^Slow entry/ }).click()
  await expect.poll(() => place(page)).toBe(GATE_5)
  expect(errors).toEqual([])
})

test('races against the calculated lap', async ({ page }) => {
  await open(page)
  await button(page, 'Pause').click()
  await expect(page.locator('.tag.ghost')).toHaveText('Best lap')
  await button(page, /^Calculated, 3\.\d\d s$/).click()
  await expect(page.locator('.tag.ghost')).toHaveText('Calculated lap')
  await page.getByRole('slider').press('End')
  await expect(page.locator('.figures b').last()).toHaveText(/^\+[01]\.\d\d s$/)
  expect(errors).toEqual([])
})

test('races against the line from the camera', async ({ page }) => {
  await open(page)
  await button(page, 'Pause').click()
  await expect(button(page, 'Camera')).toHaveCount(0) // flight 13p has no camera line
  await openPanel(page, 'Laps')
  await button(page, /^16p, lap 4/).click()
  await button(page, 'Camera').click()
  await expect(page.locator('.tag.ghost')).toHaveText('Seen by the camera')
  await expect(page.locator('.figures')).toContainText(/\d cm/)
  await openPanel(page, 'Report')
  await expect(page.locator('.side-panel')).toContainText('camera')
  expect(errors).toEqual([])
})

test('each camera draws a different picture', async ({ page }) => {
  await open(page)
  await button(page, 'Pause').click()
  const { width, height } = page.viewportSize()!
  // Only the hall, without the buttons. Chromium without a window returns a black canvas for a clip of the full width.
  const clip = { x: 0, y: height * 0.25, width: width / 2, height: height * 0.25 }
  const pictures: string[] = []
  for (const name of ['Chase', 'Cockpit', 'Side', 'Track']) {
    await button(page, name).click()
    await expect(button(page, name)).toHaveAttribute('aria-pressed', 'true')
    let last = ''
    // The camera glides to its new place. Wait until the picture is a new one and stands still.
    await expect
      .poll(async () => {
        const now = (await page.screenshot({ clip })).toString('base64')
        const still = now === last
        last = now
        return still && !pictures.includes(now)
      }, { intervals: [1000] })
      .toBe(true)
    expect(last.length, 'the hall is drawn, not only the labels').toBeGreaterThan(30_000)
    pictures.push(last)
  }
  expect(errors).toEqual([])
})

test('comes back after the browser took the 3D memory', async ({ page }) => {
  await open(page)
  await page.evaluate(() => {
    const gl = document.querySelector('canvas')!.getContext('webgl2')!
    gl.getExtension('WEBGL_lose_context')!.loseContext()
  })
  await expect(page.getByRole('alert')).toContainText('The browser stopped the 3D view')
  await button(page, 'Show it again').click()
  await expect(page.getByRole('alert')).toHaveCount(0)
  const gone = () => page.evaluate(() => document.querySelector('canvas')!.getContext('webgl2')!.isContextLost())
  expect(await gone()).toBe(false)
  await expect(page.locator('canvas')).toHaveCount(1)
  const before = await place(page)
  await button(page, 'Play').click()
  await expect.poll(() => place(page)).not.toBe(before)
})

test('says so when the laps do not load', async ({ page }) => {
  await page.route('**/race.scene*', (route) => route.abort())
  await page.goto('./')
  await expect(page.getByRole('alert')).toContainText('The laps did not load')
  await page.unroute('**/race.scene*')
  await button(page, 'Try again').click()
  await expect(page.locator('canvas')).toBeVisible()
})

test('says so when the browser has no WebGL', async ({ page }) => {
  await page.addInitScript(() => {
    HTMLCanvasElement.prototype.getContext = () => null
  })
  await page.goto('./')
  await expect(page.getByRole('alert')).toContainText('This page needs WebGL 2')
})
