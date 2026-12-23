import { expect, test } from '@playwright/test';

for (const width of [1440, 430, 360]) {
  test(`public feature site works without an API at ${width}px`, async ({ page }) => {
    const errors: string[] = [];
    const apiRequests: string[] = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => {
      if (/\/(assistant|codex|collections|psalms|lxx|greek|project)(\/|\?|$)/.test(new URL(request.url()).pathname)) apiRequests.push(request.url());
    });
    await page.setViewportSize({ width, height: 1000 });
    await page.goto('./');
    await expect(page.getByRole('heading', { name: 'Psalms Copyleft Workbench', exact: true })).toBeVisible();
    const walkthrough = page.getByRole('region', { name: 'See a psalm become a song', exact: true });
    await expect(walkthrough).toBeVisible();
    await expect(page.getByRole('link', { name: /Watch walkthrough/ })).toHaveAttribute('href', 'https://youtu.be/-vwQj9QbHfw');
    await expect(walkthrough.getByRole('img').first()).toBeInViewport();
    await expect(walkthrough.getByRole('link', { name: /Enlarge screenshot:/ })).toHaveCount(6);
    for (const image of await walkthrough.getByRole('img').all()) {
      await image.scrollIntoViewIfNeeded();
      await expect(image).toBeVisible();
      const expectedWidth = (await image.getAttribute('src'))?.includes('/phone-') ? 860 : 1265;
      await expect.poll(() => image.evaluate(element => (element as HTMLImageElement).naturalWidth)).toBe(expectedWidth);
      const link = image.locator('..');
      await expect(link).toHaveAttribute('href', await image.getAttribute('src') ?? '');
      await expect(link).toHaveAttribute('target', '_blank');
    }
    expect(await walkthrough.evaluate(element => {
      const setup = document.querySelector('#run-it');
      return setup !== null && Boolean(element.compareDocumentPosition(setup) & Node.DOCUMENT_POSITION_FOLLOWING);
    })).toBe(true);
    await expect(page.getByRole('heading', { name: 'Brief, decide, translate', exact: true })).toBeVisible();
    const chapters = page.getByRole('region', { name: 'Inside the workbench' }).getByRole('listitem');
    await expect(chapters).toHaveCount(7);
    for (const chapter of await chapters.all()) {
      const [minutes, seconds] = (await chapter.locator('span').innerText()).split(':').map(Number);
      await expect(chapter.getByRole('link')).toHaveAttribute('href', `https://youtu.be/-vwQj9QbHfw?t=${60 * minutes + seconds}`);
    }
    await page.getByText('Source coverage and review').click();
    await expect(page.getByText(/Lexical lookup resources cover Septuagint and Greek New Testament forms/)).toBeVisible();
    await expect(page.getByRole('button', { name: /Open assistant/ })).toHaveCount(0);
    await expect(page.getByRole('link', { name: 'Open Workbench', exact: true })).toHaveCount(0);
    await page.getByRole('link', { name: 'Get started locally', exact: true }).click();
    await expect(page).toHaveURL(/#run-it$/);
    await expect(page.getByRole('heading', { name: 'Quick local startup', exact: true })).toBeInViewport();
    expect(await page.locator('body').evaluate(element => element.scrollWidth <= window.innerWidth + 1)).toBe(true);
    await page.goto('./#source-credits');
    await page.reload();
    await expect(page.getByText(/These screenshots show a local Psalm 26 draft/)).toBeInViewport();
    await page.goto('./#/workbench');
    await expect(page.getByRole('heading', { name: 'Psalms Copyleft Workbench', exact: true })).toBeVisible();
    expect(apiRequests).toEqual([]);
    expect(errors).toEqual([]);
    if (width === 1440) await page.screenshot({ path: '.run/public-feature-site-desktop.png', fullPage: true });
    if (width === 430) await page.screenshot({ path: '.run/public-feature-site-phone.png', fullPage: true });
  });
}
