// Measure the space left for the visitor's copy with the top line and the full
// dock in use. Wait for the roster to name this visitor: both that sentence and
// the People count can add a line on a phone.
export async function checkStage(page, check, {deck = false} = {}) {
  const portrait = [[390, 844], [375, 700]];
  const visitor = page.locator('#presence-said').filter({hasText: /You appear as Visitor \d+\./});
  await visitor.waitFor();
  await page.locator('#present-ping').waitFor();

  async function measure(sizes, answer) {
    const state = answer ? `after ${answer}` : 'while asking for a name';
    for (const [width, height] of sizes) {
      await page.setViewportSize({width, height});
      const minimum = width === 1280 ? 80 : 60;
      const result = await page.evaluate(({asking, deck}) => {
        const visible = (selector) => {
          const element = document.querySelector(selector);
          if (!element?.checkVisibility()) return false;
          const box = element.getBoundingClientRect();
          return box.width > 0 && box.height > 0 && box.left >= 0 && box.right <= innerWidth &&
            box.top >= 0 && box.bottom <= innerHeight;
        };
        const controls = ['#stage', '.banner strong', '.banner .care', '.banner #expiry', '#comment-dock #ic-comment', '#present-who',
          '#present-chapter', '#present-follow[aria-pressed="true"]', '#present-exact[aria-pressed="false"]',
          '#present-ping', '#present-people[aria-expanded="false"]', '#presence-said', '#presence-hide',
          '#presence-others'];
        if (asking) controls.push('#presence-name', '#presence-join', '#presence-skip');
        else controls.push('#presence-rename');
        if (deck) controls.push('#slide-prev', '#slide-count', '#slide-next');
        const height = (element) => element.getBoundingClientRect().height;
        const small = [...document.querySelectorAll('.foot :is(button, .switch, .field)')]
          .filter((element) => element.checkVisibility() && height(element) < 32).map((element) => element.id || element.className);
        const who = document.querySelector('#present-who');
        const banner = document.querySelector('.banner').innerText;
        const stage = document.querySelector('#stage').getBoundingClientRect();
        return {
          missing: controls.filter((selector) => !visible(selector)),
          small,
          cut: who.scrollWidth > who.clientWidth,
          wider: document.documentElement.scrollWidth > innerWidth,
          ready: banner.includes('Shared by an Istaryo user') && banner.includes("Don't enter passwords or personal details here") &&
            banner.includes('Available until') && document.querySelector('#present-who').innerText === 'Alex is presenting' &&
            document.querySelector('#present-chapter').innerText === 'Chapter: Pricing' && document.querySelector('#present-list').hidden,
          percent: 100 * stage.height / innerHeight,
        };
      }, {asking: !answer, deck});
      check(`${deck ? 'deck' : 'page'} at ${width}×${height} gets at least ${minimum}% of the height ${state}`,
        result.ready && !result.missing.length && result.percent >= minimum, JSON.stringify(result));
      check(`${deck ? 'deck' : 'page'} at ${width}×${height} has whole names and targets of 32 pixels ${state}`,
        !result.small.length && !result.cut && !result.wider, JSON.stringify(result));
    }
  }

  if (!deck) await measure(portrait);
  await page.fill('#presence-name', 'Ana Quill');
  await page.click('#presence-join');
  await page.locator('#presence-said').filter({hasText: 'You appear as Ana Quill.'}).waitFor();
  await measure(deck ? [[390, 844], [844, 390]] : [[1280, 800], [844, 390], [700, 375], ...portrait], 'Join');
  if (!deck) {
    await page.click('#presence-rename');
    await page.click('#presence-skip');
    await visitor.waitFor();
    await measure(portrait, 'Skip');
  }
}
