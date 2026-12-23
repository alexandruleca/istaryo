// Measures how well a visitor who follows a Presentation in their own copy
// lands on the person's content when the two windows lay the page out at
// different widths (ADRs 0426, 0583 and 0584). The person is at 1280x800 and
// the visitor a 390x844 phone, both headless Chromium, on one HTML page.
//
//   node cmd/share/testdata/measure-follow.mjs --page PAGE.html \
//     --playwright imprint/ui/node_modules/playwright [--bridge present.js] [--pin pin.js] [--show]
//
// The person scrolls through the page in 120-pixel steps. At each step the
// bridge's own spot code (cut out of --bridge, imprint/artifacts/present.js by
// default) finds their place, and the visitor's copy is scrolled so that
// spot is at the top, as the pin tool's "top" does. The place is off when the
// text at the top of the visitor's view is under another heading (h1-h3) than
// the person's. At each step the person's pointer is also sampled over 35
// points of their view: the visitor's copy brings the pointer's spot into
// view, applies the pin tool's "reveal" (cut out of --pin,
// imprint/artifacts/pin.js by default), and the pointer is off when the text
// nearest it is more than 250 characters from the text under it at the
// person's, or past the phone's edge. It prints the counts; --show lists the
// misses. It reads the page only, and needs no relay or dashboard.

import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const option = (name, fallback) => {
  const at = args.indexOf(`--${name}`);
  return at >= 0 ? args[at + 1] : fallback;
};
const show = args.includes('--show');
if (!option('page') || !option('playwright')) throw new Error('--page and --playwright are required');
const {chromium} = createRequire(import.meta.url)(resolve(option('playwright')));
const html = readFileSync(option('page'), 'utf8');
const bridge = readFileSync(option('bridge', join(here, '..', '..', '..', 'imprint', 'artifacts', 'present.js')), 'utf8');
const pin = readFileSync(option('pin', join(here, '..', '..', '..', 'imprint', 'artifacts', 'pin.js')), 'utf8');

// A top-level function of a tool, from its line to its closing brace, and a constant's line.
const cut = (source, name, absent) => {
  const at = source.indexOf(`  function ${name}(`);
  if (at < 0 && absent !== undefined) return absent;
  if (at < 0) throw new Error(`${name} is not in the tool`);
  return source.slice(at, source.indexOf('\n  }\n', at) + 4);
};
const constant = (source, name) => source.split('\n').find((line) => line.startsWith(`  var ${name} =`)) || '';

// The person's side: the bridge's place and pointer section as it stands.
const start = bridge.indexOf("  // -- The person's place and pointer (ADR 0426)");
const end = bridge.indexOf('  /** Sends the place and the pointer when they changed');
if (start < 0 || end < start) throw new Error('the bridge\'s spot code moved: update measure-follow.mjs');
const personSrc = [constant(bridge, 'MAX_STEPS'), constant(bridge, 'STEP'), cut(bridge, 'elementAt'), bridge.slice(start, end),
  'window.__bridge = {placeSpot: placeSpot, pointerSpot: pointerSpot};'].join('\n');

// The visitor's side: the pin tool's lookup and reveal, its glide taken at once.
const visitorSrc = [constant(pin, 'MAX_STEPS'), constant(pin, 'STEP'), constant(pin, 'REVEAL_EDGE'), cut(pin, 'elementAt'),
  // A pin tool from before ADR 0584 has no reveal: the pointer stays where the box leaves it.
  cut(pin, 'scrollsSideways', ''), cut(pin, 'reveal', 'function reveal() {}'), `
function where(item) {
  var element = elementAt(item.pin.path);
  if (!element) return null;
  var r = element.getBoundingClientRect();
  if (!r.width && !r.height) return null;
  return {x: r.left + item.pin.x * r.width + scrollX, y: r.top + item.pin.y * r.height + scrollY};
}
window.__copy = {
  where: function (pin) { return where({pin: pin}); },
  reveal: function (pin) {
    var glide = Element.prototype.scrollTo;
    Element.prototype.scrollTo = function (to) { this.scrollLeft = to.left; this.scrollTop = to.top; };
    try { reveal(pin); } finally { Element.prototype.scrollTo = glide; }
  },
};`].join('\n');

// Both sides: where a point of the view, or the top of the view, is in the page's text, and under which heading.
const textSrc = `
window.__text = (function () {
  var nodes = [];
  var total = 0;
  var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {acceptNode: function (n) {
    return /\\S/.test(n.data) && n.parentElement && !n.parentElement.closest('style, script') ? 1 : 3;
  }});
  for (var n = walker.nextNode(); n; n = walker.nextNode()) {
    nodes.push({node: n, at: total});
    total += n.data.length;
  }
  function floats(element) {
    for (var a = element; a && a !== document.body; a = a.parentElement) {
      var position = getComputedStyle(a).position;
      if (position === 'fixed' || position === 'sticky') return true;
    }
    return false;
  }
  function offsetOf(container, offset) {
    if (container.nodeType === 3) {
      for (var i = 0; i < nodes.length; i++) if (nodes[i].node === container) return nodes[i].at + offset;
    }
    var probe = document.createRange();
    probe.setStart(container, offset);
    for (var j = 0; j < nodes.length; j++) {
      try {
        if (probe.comparePoint(nodes[j].node, 0) >= 0) return nodes[j].at;
      } catch (error) {
        return null;
      }
    }
    return total;
  }
  // The first character of the page's text, fixed and sticky boxes aside, that reaches below the top of the view.
  function top() {
    var r = document.createRange();
    for (var i = 0; i < nodes.length; i++) {
      if (floats(nodes[i].node.parentElement)) continue;
      r.selectNodeContents(nodes[i].node);
      var box = r.getBoundingClientRect();
      if ((!box.width && !box.height) || box.bottom <= 1) continue;
      var data = nodes[i].node.data;
      var lo = 0;
      var hi = data.length - 1;
      while (lo < hi) {
        var mid = (lo + hi) >> 1;
        r.setStart(nodes[i].node, mid);
        r.setEnd(nodes[i].node, mid + 1);
        if (r.getBoundingClientRect().bottom <= 1) lo = mid + 1;
        else hi = mid;
      }
      return nodes[i].at + lo;
    }
    return total;
  }
  function at(x, y) {
    var caret = document.caretRangeFromPoint(x, y);
    return caret ? offsetOf(caret.startContainer, caret.startOffset) : null;
  }
  var heads = Array.prototype.map.call(document.body.querySelectorAll('h1, h2, h3'), function (h) {
    var r = document.createRange();
    r.setStartBefore(h);
    return {text: h.textContent.trim().slice(0, 50), at: offsetOf(r.startContainer, r.startOffset)};
  });
  function section(offset) {
    var found = '';
    heads.forEach(function (h) { if (h.at <= offset) found = h.text; });
    return found;
  }
  return {total: total, top: top, at: at, section: section};
})();`;

const browser = await chromium.launch();
const person = await (await browser.newContext({viewport: {width: 1280, height: 800}})).newPage();
const visitor = await (await browser.newContext({viewport: {width: 390, height: 844}, isMobile: true, hasTouch: true,
  deviceScaleFactor: 3})).newPage();
for (const tab of [person, visitor]) {
  await tab.setContent(html, {waitUntil: 'load'});
  await tab.addScriptTag({content: textSrc});
}
await person.addScriptTag({content: personSrc});
await visitor.addScriptTag({content: visitorSrc});

const most = await person.evaluate(() => document.documentElement.scrollHeight - innerHeight);
const places = [];
const pointers = [];
for (let top = 0; top <= most; top += 120) {
  const at = await person.evaluate((top) => {
    window.scrollTo({top, behavior: 'instant'});
    const offset = __text.top();
    return {offset, section: __text.section(offset), spot: __bridge.placeSpot()};
  }, top);
  const got = await visitor.evaluate((spot) => {
    const found = __copy.where(spot);
    if (!found) return null;
    window.scrollTo({top: found.y, behavior: 'instant'});
    const offset = __text.top();
    return {offset, section: __text.section(offset)};
  }, at.spot);
  places.push({top, path: at.spot.path, y: at.spot.y, person: at.section, visitor: got && got.section,
    off: !got || got.section !== at.section, chars: got ? Math.abs(got.offset - at.offset) : null});
  const across = await person.evaluate(() => {
    const box = (document.querySelector('main') || document.body).getBoundingClientRect();
    return {left: box.left, right: box.right};
  });
  for (let i = 0; i < 5; i++) {
    for (let j = 0; j < 7; j++) {
      const x = across.left + 24 + (across.right - across.left - 48) * i / 4;
      const y = 40 + 720 * j / 6;
      const pointed = await person.evaluate(([x, y]) => ({offset: __text.at(x, y), spot: __bridge.pointerSpot(x, y)}), [x, y]);
      if (pointed.offset === null) continue;
      const seen = await visitor.evaluate((spot) => {
        let found = __copy.where(spot);
        if (!found) return {why: 'not on the page'};
        window.scrollTo({top: Math.max(0, found.y - innerHeight / 2), behavior: 'instant'});
        __copy.reveal(spot);
        found = __copy.where(spot);
        const x = found.x - scrollX;
        if (x < 0 || x > innerWidth) return {why: 'past the edge'};
        return {offset: __text.at(x, found.y - scrollY)};
      }, pointed.spot);
      if (seen.why || seen.offset === null) {
        pointers.push({path: pointed.spot.path, why: seen.why || 'no text there'});
        continue;
      }
      const chars = Math.abs(seen.offset - pointed.offset);
      pointers.push({path: pointed.spot.path, chars, off: chars > 250});
    }
  }
}
await browser.close();

const counted = pointers.filter((p) => p.why === undefined);
const edge = pointers.filter((p) => p.why === 'past the edge').length;
const percent = (n, of) => `${(100 * n / Math.max(1, of)).toFixed(0)}%`;
console.log(`place under another heading: ${places.filter((p) => p.off).length} of ${places.length}`);
console.log(`pointer off by more than 250 characters: ${percent(counted.filter((p) => p.off).length, counted.length)} of ${counted.length}`);
console.log(`pointer past the phone's edge: ${percent(edge, pointers.length)} of ${pointers.length}`);
if (show) {
  console.log('places off:', places.filter((p) => p.off));
  const by = {};
  for (const p of counted.filter((p) => p.off)) by[p.path] = (by[p.path] || 0) + 1;
  console.log('pointers off, by spot:', Object.entries(by).sort((a, b) => b[1] - a[1]).slice(0, 10));
}
