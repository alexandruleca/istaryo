import { expect, test, type Frame, type Page } from '@playwright/test';
import { androidBack } from './satellite-fixtures';
import { NOW, openArtifact, phoneArtifacts, smallTargets, type FakeArtifact } from './satellite-artifacts-fixtures';

// Ranyar's Artifact viewer (T-x3qvx): the desktop's deck and canvas stages
// over the phone's local views, B's tabs on a tablet in landscape, C's peek
// bar and bottom sheet in portrait and on a phone, and the Comment box
// pinned at the bottom.

const SIZES = { landscape: { width: 1500, height: 900 }, portrait: { width: 900, height: 1500 }, phone: { width: 412, height: 915 } };

const slide = (id: string, title: string) => `<section id="${id}" style="padding:60px;font:48px sans-serif"><h1>${title}</h1></section>`;
const DECK_HTML = `<!DOCTYPE html><html><head><title>Roadmap</title></head><body>${slide('intro', 'Q1 roadmap')}${slide('funnel', 'Where bookings drop off')}${slide('bets', 'Three bets')}</body></html>`;
const screen = (title: string) => `<!DOCTYPE html><body style="margin:0;font:20px sans-serif"><h1>${title}</h1><button>Continue</button></body>`;
const BOARD = JSON.stringify({
  start: 'stay',
  screens: [
    { id: 'stay', title: 'Your stay', page: 'Checkout', file: 'stay.html', x: 0, y: 0, width: 390, height: 844 },
    { id: 'pay', title: 'Review and pay', page: 'Checkout', file: 'pay.html', x: 450, y: 0, width: 390, height: 844, links: [{ selector: 'button', to: 'done' }] },
    { id: 'done', title: 'Booked', page: 'Checkout', file: 'done.html', x: 900, y: 0, width: 390, height: 844 },
  ],
  notes: [{ id: 'n1', page: 'Checkout', x: 0, y: 900, text: 'Ask whether guests can skip the phone number.' }],
});

function artifacts(): FakeArtifact[] {
  return [
    {
      id: 'A-r7k2m', title: 'Tidewater Q1 roadmap review', description: 'Eight slides for the product review.', kind: 'deck', project: 'tidewater-web',
      versions: [
        { id: 'vdeck00002x', number: 2, note: 'Funnel slide with December numbers', files: {
          'index.html': DECK_HTML, 'notes.json': JSON.stringify({ intro: 'Welcome everyone.', funnel: 'Lead with the Room page to Checkout step.' }) } },
        { id: 'vdeck00001x', number: 1, note: 'First draft', files: { 'index.html': DECK_HTML.replace('Three bets', 'Two bets') } },
      ],
      comments: [
        { id: 'C-one01', version: 'vdeck00002x', text: 'Show Checkout as a share of Results.', at: NOW - 3600, pin: true },
        { id: 'C-two02', version: 'vdeck00002x', text: 'The funnel needs the November numbers beside December.', at: NOW - 5400 },
        { id: 'C-thr03', version: 'vdeck00002x', text: 'Name the owner of each bet.', at: NOW - 7200, visitor: 'Jonas Berg' },
        { id: 'C-fou04', version: 'vdeck00002x', text: 'Drop the agenda slide; the title says it.', at: NOW - 9000, state: 'resolved' },
        { id: 'C-fiv05', version: 'vdeck00001x', text: 'Two bets is too few for a quarter.', at: NOW - 86400 },
      ],
    },
    {
      id: 'A-c4n8p', title: 'Checkout redesign: three screens', description: 'Your stay, payment and the booking.', kind: 'canvas', project: 'tidewater-app',
      versions: [{ id: 'vcanv00001x', number: 1, note: 'Apple Pay on the review screen', files: {
        'board.json': BOARD, 'stay.html': screen('Harbour View Suite'), 'pay.html': screen('Pay €412'), 'done.html': screen('You are booked') } }],
      comments: [],
    },
    {
      id: 'A-p2q9w', title: 'Pricing page: three tiers', description: 'Yearly toggle and a Most teams badge.', kind: 'page', project: 'lumen-site',
      versions: [{ id: 'vpage00001x', number: 1, note: 'Three tiers', files: {
        'index.html': '<!DOCTYPE html><body><h1>Simple pricing</h1><p>Local preview</p><script>try { parent.document.title = "ran" } catch (e) { document.body.dataset.blocked = "yes" }</script></body>' } }],
      comments: [
        { id: 'C-mara1', version: 'vpage00001x', text: 'Could the yearly price show the saving?', at: NOW - 3000, visitor: 'Mara Lindqvist', pin: true },
        { id: 'C-you01', version: 'vpage00001x', text: 'Make the Pro tier stand out.', at: NOW - 7200 },
      ],
    },
  ];
}

const main = (page: Page, title: string) => page.locator(`iframe[title^="${title}, v"]`);
const controls = (page: Page) => page.getByRole('group', { name: 'Slide controls' });
/** The slide the deck shows. */
const shownSlide = (frame: Frame) => frame.evaluate(() => document.querySelector('body > section[data-imprint-slide="on"]')?.id);

async function swipe(page: Page, from: [number, number], to: [number, number]) {
  const cdp = await page.context().newCDPSession(page);
  const point = ([x, y]: [number, number]) => [{ x, y }];
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: point(from) });
  for (let step = 1; step <= 5; step++) {
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: point([from[0] + (to[0] - from[0]) * step / 5, from[1] + (to[1] - from[1]) * step / 5]) });
  }
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
}

test('Ranyar searches Versions in a top sheet even with a fine pointer', async ({ page }) => {
  await phoneArtifacts(page, artifacts());
  await openArtifact(page, 'Tidewater Q1 roadmap review');
  await page.getByRole('combobox', { name: /Version 2.*choose another/ }).click();
  const sheet = page.locator('[data-slot="search-select-content"][data-sheet]');
  await expect(sheet).toBeVisible();
  expect((await sheet.boundingBox())!.y).toBeLessThan(40);
  await sheet.getByRole('combobox', { name: 'Find a Version' }).fill('draft');
  await expect(sheet.getByRole('option')).toHaveCount(1);
  await sheet.getByRole('option', { name: /First draft/ }).click();
  await expect(main(page, 'Tidewater Q1 roadmap review')).toHaveAttribute('src', /\/vdeck00001x\/index\.html$/);
});

test.describe('on a tablet in landscape', () => {
  test.use({ viewport: SIZES.landscape, hasTouch: true });

  test('a deck plays one slide at a time with its notes, its Versions and Comments in tabs below it', async ({ page }) => {
    const { reads, served } = await phoneArtifacts(page, artifacts());
    await openArtifact(page, 'Tidewater Q1 roadmap review');
    const viewer = page.getByRole('region', { name: 'Artifact' });
    await expect(viewer).toHaveAttribute('data-layout', 'tabs');
    const frame = main(page, 'Tidewater Q1 roadmap review');
    await expect(frame).toHaveAttribute('sandbox', 'allow-scripts');
    await expect(frame).toHaveAttribute('src', /^http:\/\/[^/]+\/artifact\/[0-9a-f]{64}\/A-r7k2m\/vdeck00002x\/index\.html$/);
    await expect(controls(page)).toContainText('1 of 3');
    const deck = page.frameLocator('iframe[title^="Tidewater Q1 roadmap review, v"]');
    await expect(deck.locator('#intro')).toHaveAttribute('data-imprint-slide', 'on');
    await page.getByRole('button', { name: 'Next slide' }).click();
    await expect(controls(page)).toContainText('2 of 3');
    await expect(deck.locator('#funnel')).toHaveAttribute('data-imprint-slide', 'on');
    await expect(deck.locator('#intro')).toHaveAttribute('data-imprint-slide', 'off');
    // The speaker notes come from the phone's own copy, never from the frame's server.
    await expect(page.getByRole('complementary', { name: 'Speaker notes' })).toContainText('Lead with the Room page to Checkout step.');
    expect(reads).toContainEqual({ id: 'A-r7k2m', version: 'vdeck00002x', path: 'notes.json' });
    expect(served.some((path) => path.includes('notes.json'))).toBe(false);
    await page.getByRole('navigation', { name: 'Slides' }).getByRole('button', { name: 'Slide 3: Three bets' }).click();
    await expect(controls(page)).toContainText('3 of 3');
    await page.getByRole('button', { name: 'Previous slide' }).first().click();
    await expect(controls(page)).toContainText('2 of 3');

    // The tabs under it; reading them, the slide stays in reach in the mini player.
    await expect(page.getByRole('tab', { name: /Comments/ })).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByRole('listitem', { name: 'Comment 1' })).toContainText('Show Checkout as a share of Results.');
    const mini = page.locator('[data-mini-player]');
    await expect(mini).toHaveCount(0);
    await page.locator('[data-artifact-detail]').evaluate((element) => element.scrollTo(0, element.scrollHeight));
    await expect(mini).toContainText('Slide 2 of 3');
    await mini.getByRole('button', { name: 'Next slide' }).click();
    await expect(mini).toContainText('Slide 3 of 3');
    await expect(deck.locator('#bets')).toHaveAttribute('data-imprint-slide', 'on');
    expect(await smallTargets(page)).toEqual([]);
    await page.getByRole('tab', { name: /Versions/ }).click();

    // An older Version opens, says so, and the latest is one tap away.
    await page.getByRole('button', { name: 'Open v1' }).click();
    await expect(page.getByRole('status').filter({ hasText: 'You are looking at v1. The latest is v2.' })).toBeVisible();
    await expect(frame).toHaveAttribute('src', /\/vdeck00001x\/index\.html$/);
    await expect(deck.locator('#bets h1')).toHaveText('Two bets');
    expect(reads).toContainEqual({ id: 'A-r7k2m', version: 'vdeck00001x' });
    await page.getByRole('button', { name: 'Open the latest' }).click();
    await expect(frame).toHaveAttribute('src', /\/vdeck00002x\/index\.html$/);

    // Full screen: the slide alone, a tap or swipe moves it, and the bar leaves it.
    await page.getByRole('button', { name: 'Full screen' }).click();
    const bar = page.getByRole('group', { name: 'Full screen' });
    await expect(bar).toBeVisible();
    await expect(controls(page)).toHaveCount(0);
    const box = (await frame.boundingBox())!;
    expect(box.width).toBeGreaterThan(1400);
    await bar.getByRole('button', { name: /Exit full screen/ }).click();
    await expect(controls(page)).toBeVisible();
  });
});

test.describe('on a tablet in portrait', () => {
  test.use({ viewport: SIZES.portrait, hasTouch: true });

  test('a canvas shows its screens on the board and in its list, opens one alone, and its Versions open from the sheet', async ({ page }) => {
    await phoneArtifacts(page, artifacts());
    await openArtifact(page, 'Checkout redesign: three screens');
    await expect(page.getByRole('region', { name: 'Artifact' })).toHaveAttribute('data-layout', 'sheet');
    const board = page.getByRole('group', { name: 'Board: Checkout' });
    await expect(board.locator('[data-screen]')).toHaveCount(3);
    // Each screen runs in a sandboxed frame of its own, from the phone's server.
    const pay = board.locator('[data-screen="pay"] iframe');
    await expect(pay).toHaveAttribute('sandbox', 'allow-scripts');
    await expect(pay).toHaveAttribute('src', /^http:\/\/[^/]+\/artifact\/[0-9a-f]{64}\/A-c4n8p\/vcanv00001x\/pay\.html\?prototype&pin$/);
    await expect(page.frameLocator('[data-screen="pay"] iframe').getByRole('heading')).toHaveText('Pay €412');
    await expect(page.getByText('Ask whether guests can skip the phone number.')).toBeVisible();
    const list = page.getByRole('navigation', { name: 'Screens' });
    await expect(list.getByRole('button')).toHaveText(['Checkout', 'Your stay', 'Review and pay', 'Booked']);
    await list.getByRole('button', { name: 'Booked' }).click();
    await page.getByRole('button', { name: 'Open screen' }).click();
    await expect(page.getByRole('group', { name: 'Board controls' })).toContainText('Booked');
    await expect(page.frameLocator('iframe[src$="/done.html?pin"]').getByRole('heading')).toHaveText('You are booked');
    await page.getByRole('button', { name: 'Previous screen' }).click();
    await expect(page.getByRole('group', { name: 'Board controls' })).toContainText('Review and pay');
    await page.getByRole('button', { name: 'Back to the board' }).click();
    await expect(board).toBeVisible();
    expect(await smallTargets(page)).toEqual([]);

    await page.getByRole('button', { name: /^Versions: showing v1/ }).click();
    const sheet = page.getByRole('dialog', { name: 'Artifact details' });
    await expect(sheet.getByRole('tab', { name: /Versions/ })).toHaveAttribute('aria-selected', 'true');
    await expect(sheet.getByRole('region', { name: 'Versions' }).getByRole('listitem')).toContainText(['v1LatestShowingApple Pay on the review screen']);
    expect(await smallTargets(page)).toEqual([]);
    await page.keyboard.press('Escape');
    await expect(sheet).toHaveCount(0);
  });
});

// A finger, unlike CDP's exact taps, drifts a few pixels: the owner could not pick a
// screen on the tablet (T-djsrd). The Lenovo Tab P11 Plus's CSS sizes.
for (const [held, size] of [['landscape', { width: 1333, height: 800 }], ['portrait', { width: 800, height: 1333 }]] as const) {
  test.describe(`by touch on a tablet in ${held}`, () => {
    test.use({ viewport: size, hasTouch: true, isMobile: true });

    test('a drifting tap picks a screen to open, a drag moves the board, a double tap opens a screen and two fingers zoom', async ({ page }) => {
      await phoneArtifacts(page, artifacts());
      await openArtifact(page, 'Checkout redesign: three screens');
      const board = page.getByRole('group', { name: 'Board: Checkout' });
      await expect(page.frameLocator('[data-screen="pay"] iframe').getByRole('heading')).toHaveText('Pay €412');
      const cdp = await page.context().newCDPSession(page);
      const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', ...points: [number, number][]) =>
        cdp.send('Input.dispatchTouchEvent', { type, touchPoints: points.map(([x, y], id) => ({ x, y, id })) });
      const centre = async (id: string): Promise<[number, number]> => {
        await expect(async () => {
          const before = await board.locator(`[data-screen="${id}"]`).boundingBox();
          await page.waitForTimeout(100);
          expect(await board.locator(`[data-screen="${id}"]`).boundingBox()).toEqual(before);
        }).toPass();
        const box = (await board.locator(`[data-screen="${id}"]`).boundingBox())!;
        return [box.x + box.width / 2, box.y + box.height / 2];
      };
      /** A tap whose finger drifts about 9 px before it lifts. */
      const tap = async ([x, y]: [number, number]) => {
        await touch('touchStart', [x, y]);
        await touch('touchMove', [x + 4, y + 3]);
        await touch('touchMove', [x + 7, y + 5]);
        await touch('touchEnd');
      };

      await tap(await centre('pay'));
      await expect(board.locator('[data-screen="pay"]')).toHaveAttribute('data-picked', 'true');
      await page.getByRole('button', { name: 'Open', exact: true }).tap();
      await expect(board).toBeHidden();
      await expect(page.getByRole('group', { name: 'Board controls' })).toContainText('Review and pay');
      await page.getByRole('button', { name: 'Back to the board' }).tap();
      await expect(board).toBeVisible();

      // Past the slop a finger drags the board and picks nothing.
      const [sx, sy] = await centre('stay');
      await touch('touchStart', [sx, sy]);
      for (let step = 1; step <= 4; step++) await touch('touchMove', [sx - step * 15, sy]);
      await touch('touchEnd');
      const [movedX] = await centre('stay');
      expect(sx - movedX).toBeGreaterThan(50);
      await expect(board.locator('[data-screen="pay"]')).toHaveAttribute('data-picked', 'true');

      // A double tap opens the screen, also where the WebView makes no dblclick of it.
      await page.evaluate(() => document.addEventListener('dblclick', (event) => event.stopPropagation(), true));
      const done = await centre('done');
      await tap(done);
      await page.waitForTimeout(60);
      await tap(done);
      await expect(board).toBeHidden();
      await expect(page.getByRole('group', { name: 'Board controls' })).toContainText('Booked');
      await page.getByRole('button', { name: 'Back to the board' }).tap();

      // Two fingers that land on screens zoom the board.
      const width = (await board.locator('[data-screen="pay"]').boundingBox())!.width;
      const [px, py] = await centre('pay');
      await touch('touchStart', [px - 20, py]);
      await touch('touchStart', [px - 20, py], [px + 20, py]);
      for (let step = 1; step <= 5; step++) await touch('touchMove', [px - 20 - step * 12, py], [px + 20 + step * 12, py]);
      await touch('touchEnd');
      await expect.poll(async () => (await board.locator('[data-screen="pay"]').boundingBox())!.width / width).toBeGreaterThan(2);
    });
  });
}

test.describe('on a phone', () => {
  test.use({ viewport: SIZES.phone, hasTouch: true });

  test('a page runs sandboxed, and a Comment added in the sheet is kept on the phone and shows with its author, time and Version', async ({ page }) => {
    const { writes } = await phoneArtifacts(page, artifacts());
    await openArtifact(page, 'Pricing page: three tiers');
    // The Artifact's own bar stands in for the shell's; its Back returns to the library.
    await expect(page.getByRole('navigation', { name: 'Satellite' })).toBeHidden();
    const frame = main(page, 'Pricing page: three tiers');
    await expect(frame).toHaveAttribute('sandbox', 'allow-scripts');
    const preview = page.frameLocator('iframe[title^="Pricing page: three tiers, v"]');
    await expect(preview.getByText('Local preview')).toBeVisible();
    // Its script runs, at an opaque origin: the page around it is out of its reach.
    await expect(preview.locator('body')).toHaveAttribute('data-blocked', 'yes');
    expect(await page.title()).not.toBe('ran');
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(SIZES.phone.width);

    // The peek bar shows the newest open Comment and opens the sheet.
    const peek = page.getByRole('button', { name: /^Comments: newest from Mara Lindqvist/ });
    await expect(peek).toContainText('Could the yearly price show the saving?');
    expect(await smallTargets(page)).toEqual([]);
    await peek.click();
    const sheet = page.getByRole('dialog', { name: 'Artifact details' });
    await expect(sheet.getByRole('listitem', { name: 'Comment 1' })).toContainText('Visitor via a Public link');
    await expect(sheet.getByRole('listitem', { name: 'Comment 1' })).toContainText(/“Mara Lindqvist” \(unverified\)·v1·5\d min ago/);
    await expect(sheet.getByRole('listitem', { name: 'Comment 2' })).toContainText('You·v1·2 h ago');
    await expect(sheet.getByRole('listitem', { name: 'Comment 2' })).toContainText('On the whole Artifact');
    // The Comment box is pinned at the bottom of the sheet, at the bottom of the screen.
    const input = sheet.getByRole('textbox', { name: 'Comment' });
    const field = (await input.boundingBox())!;
    expect(field.y + field.height).toBeGreaterThan(SIZES.phone.height - 70);
    expect(await smallTargets(page)).toEqual([]);
    await input.fill('Put the yearly saving under each price.');
    await sheet.getByRole('button', { name: 'Add Comment' }).click();
    await expect(input).toHaveValue('');
    expect(writes).toEqual([['artifact-comment', { id: 'A-p2q9w', version: 'vpage00001x', text: 'Put the yearly saving under each price.' }]]);
    await expect(sheet.getByRole('listitem', { name: 'Comment 3' })).toContainText('Put the yearly saving under each price.');
    await expect(sheet.getByRole('listitem', { name: 'Comment 3' })).toContainText('You·v1·');
    await sheet.getByRole('button', { name: 'Close the details' }).last().click();
    await expect(sheet).toHaveCount(0);
    await expect(page.getByRole('button', { name: '3 open Comments' })).toBeVisible();

    await page.getByRole('button', { name: 'All Artifacts' }).click();
    await expect(page.getByRole('region', { name: 'Artifact' })).toHaveCount(0);
    await expect(page.getByRole('navigation', { name: 'Satellite' })).toBeVisible();
  });

  test('a deck on a phone moves by a swipe and by Previous and Next, and its Comment button opens the box', async ({ page }) => {
    await phoneArtifacts(page, artifacts());
    await openArtifact(page, 'Tidewater Q1 roadmap review');
    const frame = main(page, 'Tidewater Q1 roadmap review');
    await expect(controls(page)).toContainText('1 of 3');
    const box = (await frame.boundingBox())!;
    expect(box.width).toBeGreaterThan(400);
    const middle = box.y + box.height / 2;
    await swipe(page, [320, middle], [80, middle + 8]);
    await expect(controls(page)).toContainText('2 of 3');
    const deck = page.frames().find((f) => f.url().includes('/vdeck00002x/index.html'))!;
    expect(await shownSlide(deck)).toBe('funnel');
    await swipe(page, [80, middle], [320, middle]);
    await expect(controls(page)).toContainText('1 of 3');
    await page.getByRole('button', { name: 'Next slide' }).click();
    await expect(controls(page)).toContainText('2 of 3');
    expect(await smallTargets(page)).toEqual([]);
    await page.getByRole('button', { name: 'Comment', exact: true }).click();
    const sheet = page.getByRole('dialog', { name: 'Artifact details' });
    await expect(sheet.getByRole('textbox', { name: 'Comment' })).toBeFocused();
  });

  test("Android's Back leaves the full screen, a screen alone and the sheet before it leaves the Artifact", async ({ page }) => {
    await phoneArtifacts(page, artifacts());
    await openArtifact(page, 'Checkout redesign: three screens');
    const back = await androidBack(page);
    const viewer = page.getByRole('region', { name: 'Artifact' });
    const board = page.getByRole('group', { name: 'Board: Checkout' });
    const full = page.getByRole('group', { name: 'Full screen' });
    const sheet = page.getByRole('dialog', { name: 'Artifact details' });
    const goBack = async () => expect(await back.press()).toBe(false);

    await page.getByRole('button', { name: 'Full screen' }).click();
    await expect(full).toBeVisible();
    await board.locator('[data-screen="pay"]').click();
    await page.getByRole('button', { name: 'Open screen' }).click();
    await expect(board).toBeHidden();
    await goBack();
    await expect(full).toBeHidden();
    await expect(board).toBeHidden();
    await goBack();
    await expect(board).toBeVisible();
    await page.getByRole('button', { name: 'Comment', exact: true }).click();
    await expect(sheet).toBeVisible();
    await goBack();
    await expect(sheet).toBeHidden();
    await expect(viewer).toBeVisible();
    await goBack();
    await expect(viewer).toBeHidden();
    expect(await back.press()).toBe(true);
  });
});
