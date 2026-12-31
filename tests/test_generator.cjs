// Optional developer check. Requires Playwright and Chrome. No server is needed.
const { chromium } = require('playwright');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const assert = require('node:assert/strict');

async function checkGenerator() {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1360, height: 990 }, offline: true });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(pathToFileURL(path.resolve(__dirname, '../目标生成器.html')).href);
    const loc = id => page.locator('#' + id);
    const choice = (id, value) => loc(id).selectOption(value);
    const prompt = () => loc('prompt').inputValue();

    await loc('direction').fill('根据现有项目材料，确定下一批的排班和复核做法。');
    await page.locator('summary').click();
    assert.ok((await prompt()).startsWith('$persistent-goal 直接推进'));
    assert.ok(!(await prompt()).includes('$project-insight'));
    await choice('insight', 'maintain');
    assert.match(await prompt(), /\$project-insight/);

    await page.locator('[data-mode=plan]').click();
    const plan = await prompt();
    assert.match(plan, /只拟目标.*不要执行方案/);
    assert.match(plan, /【将来执行时的偏好】[\s\S]*\$project-insight/);
    await page.locator('[data-mode=run]').click();

    await choice('notes', 'file');
    await loc('notePath').fill('INSIGHT.md');
    assert.equal(await loc('notePath').getAttribute('aria-invalid'), 'true');
    assert.match(await prompt(), /过程草稿只放在对话里/);
    await loc('notePath').fill('工作草稿/选型.md');
    assert.equal(await loc('notePath').getAttribute('aria-invalid'), 'false');
    assert.match(await prompt(), /工作草稿\/选型.md/);
    await choice('insight', 'read');
    assert.match(await prompt(), /不新建、不修改报告/);

    await loc('prompt').fill('手工改过的任务指令');
    await choice('insight', 'maintain');
    assert.equal(await prompt(), '手工改过的任务指令');
    await loc('rebuild').click();
    assert.match(await prompt(), /\$project-insight/);
    await page.locator('[data-case=code]').click();
    assert.equal(await loc('insight').inputValue(), 'project');
    await page.locator('[data-case=own]').click();
    assert.equal(await loc('insight').inputValue(), 'maintain');

    for (const width of [1280, 955, 540, 390, 320]) {
      await page.setViewportSize({ width, height: 890 });
      assert.ok(await page.evaluate(() =>
        document.documentElement.scrollWidth <= window.innerWidth + 1), String(width));
    }
    assert.deepEqual(errors, []);
    console.log('PASS: report settings, read-only plan, manual edits, paths and five screen widths.');
  } finally {
    await browser.close();
  }
}

checkGenerator().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
