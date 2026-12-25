// Three lock screens for Ranyar, drawn so that plain Android views can do the same:
// strokes, gradients, text and one button. Sizes are Android dp.
(() => {
  const FINGER = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    ['M12 10a2 2 0 0 0-2 2c0 1.02-.1 2.51-.26 4', 'M14 13.12c0 2.38 0 6.38-1 8.88', 'M17.29 21.02c.12-.6.43-2.3.5-3.02', 'M2 12a10 10 0 0 1 18-6', 'M2 16h.01',
      'M21.8 16c.2-2 .131-5.354 0-6', 'M5 19.5C5.5 18 6 15 6 12a6 6 0 0 1 .34-2', 'M8.65 22c.21-.66.45-1.32.57-2', 'M9 6.8a6 6 0 0 1 9 5.2v2'].map(d => `<path d="${d}"/>`).join('') + '</svg>';
  const FACE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    ['M3 7V5a2 2 0 0 1 2-2h2', 'M17 3h2a2 2 0 0 1 2 2v2', 'M21 17v2a2 2 0 0 1-2 2h-2', 'M7 21H5a2 2 0 0 1-2-2v-2', 'M8 14s1.5 2 4 2 4-2 4-2', 'M9 9h.01', 'M15 9h.01'].map(d => `<path d="${d}"/>`).join('') + '</svg>';
  const AGAIN = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/></svg>';
  // The app's mark, as in res/drawable/istaryo.xml: 64 units wide, its arches centred on (32, 37.85).
  const MARK = 'M3.1 56V37.85A28.9 28.9 0 0 1 60.9 37.85V38M17.55 47V37.85A14.45 14.45 0 0 1 46.45 37.85V56M32 53.4V56';
  const mark = (cls = '') => `<g class="${cls}"><path d="${MARK}" fill="none" stroke="currentColor" stroke-width="8.4" stroke-linecap="round"/><circle cx="32" cy="38.85" r="5.21" fill="currentColor"/></g>`;
  let ids = 0;

  function random(seed) { return () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; }; }
  /** A ridge line across W by halving: the same few lines in Kotlin give the same mountains. */
  function ridge(W, points, rough, seed) {
    const rnd = random(seed); let line = points.map(([x, y]) => [x * W, y]);
    for (let step = 0, by = rough; step < 5; step++, by *= 0.52) {
      line = line.flatMap((p, i) => { const n = line[i + 1]; return n ? [p, [(p[0] + n[0]) / 2, (p[1] + n[1]) / 2 + (rnd() - 0.5) * by]] : [p]; });
    }
    return line;
  }
  const path = (line, W, H) => 'M' + line.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join('L') + `L${W} ${H}L0 ${H}Z`;

  function gate(W, H) {
    const size = Math.min(W * 0.36, 150), k = size / 64, cx = W / 2, cy = H * 0.27, id = 'g' + ids++;
    const rings = [];
    for (let i = 3; i * 14.45 * k < Math.max(W, H) * 0.95; i++) {
      const r = i * 14.45 * k;
      rings.push(`<path class="ring" style="--i:${i}" d="M${cx - r} ${H}V${cy}A${r} ${r} 0 0 1 ${cx + r} ${cy}V${H}" fill="none" stroke="currentColor" stroke-width="${8.4 * k}"/>`);
    }
    return `<svg class="art" viewBox="0 0 ${W} ${H}" aria-hidden="true"><defs>
      <radialGradient id="${id}r" gradientUnits="userSpaceOnUse" cx="${cx}" cy="${cy}" r="${Math.min(W * 0.95, H * 0.62)}"><stop offset="0.12" stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>
      <mask id="${id}m"><rect width="${W}" height="${H}" fill="url(#${id}r)"/></mask></defs>
      <g mask="url(#${id}m)">${rings.join('')}</g>
      <g transform="translate(${cx - 32 * k} ${cy - 37.85 * k}) scale(${k})">${mark('mark')}</g></svg>`;
  }

  function mountain(W, H) {
    const id = 'm' + ids++, wide = W > H, foot = H * (wide ? 0.55 : 0.5), cx = W / 2, rnd = random(77);
    const stars = Array.from({ length: wide ? 120 : 70 }, () => { const y = rnd() ** 1.5 * H * 0.42; return `<circle cx="${(rnd() * W).toFixed(1)}" cy="${y.toFixed(1)}" r="${(0.5 + rnd() * 0.9).toFixed(2)}" opacity="${(0.25 + rnd() * 0.7).toFixed(2)}"/>`; }).join('');
    const far = ridge(W, [[0, H * 0.3], [0.16, H * 0.24], [0.34, H * 0.33], [0.6, H * 0.28], [0.86, H * 0.21], [1, H * 0.27]], H * 0.05, 11);
    const mid = ridge(W, [[0, H * 0.4], [0.2, H * 0.34], [0.42, H * 0.41], [0.74, H * 0.36], [1, H * 0.33]], H * 0.045, 29);
    const half = wide ? 0.34 : 0.62, peak = ridge(W, [[0.5 - half, foot + 30], [0.5 - half * 0.5, H * 0.33], [0.5 - half * 0.17, H * 0.205], [0.5 + half * 0.03, H * 0.155], [0.5 + half * 0.22, H * 0.225], [0.5 + half * 0.55, H * 0.345], [0.5 + half, foot + 30]], H * 0.032, 5);
    // The lit side of the peak: from its top down the right, with a broken inner edge.
    const top = peak.reduce((a, b) => (b[1] < a[1] ? b : a)), right = peak.slice(peak.indexOf(top));
    const edge = ridge(1, [[top[0], top[1]], [top[0] + W * 0.02, H * 0.24], [top[0] + W * 0.08, H * 0.3], [top[0] + W * 0.06, H * 0.39], [top[0] + W * 0.17, foot + 30]], H * 0.03, 41);
    const lit = 'M' + [...right, ...edge.slice().reverse()].map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join('L') + 'Z';
    const front = ridge(W, [[0, foot - H * 0.02], [0.25, foot], [0.5, foot + 4], [0.75, foot + 2], [1, foot - H * 0.03]], H * 0.014, 63);
    const k = Math.min(W, H) * (wide ? 0.19 : 0.3) / 64, dw = 37 * k, dy = foot - 24 * k;   // the door: its arches' centre height
    const door = `M${cx - dw} ${foot + 9}V${dy}A${dw} ${dw} 0 0 1 ${cx + dw} ${dy}V${foot + 9}Z`;
    const road = `M${cx - dw * 0.62} ${foot + 8}C${cx - dw * 0.3} ${foot + H * 0.09} ${cx + dw * 1.5} ${foot + H * 0.13} ${cx + dw * 0.4} ${foot + H * 0.22}S${cx - dw * 2.6} ${H * 0.87} ${cx - dw * 1.5} ${H + 5}L${cx + dw * 3.1} ${H + 5}C${cx - dw * 0.4} ${H * 0.9} ${cx + dw * 1.6} ${foot + H * 0.29} ${cx + dw * 1.75} ${foot + H * 0.18}S${cx + dw * 0.9} ${foot + H * 0.07} ${cx + dw * 0.62} ${foot + 8}Z`;
    return `<svg class="art" viewBox="0 0 ${W} ${H}" aria-hidden="true"><defs>
      <linearGradient id="${id}s" x1="0" y1="0" x2="0" y2="0.6"><stop stop-color="var(--sky1)"/><stop offset="0.62" stop-color="var(--sky2)"/><stop offset="1" stop-color="var(--sky3)"/></linearGradient>
      <linearGradient id="${id}f" x1="0" y1="0" x2="0" y2="1"><stop stop-color="var(--front1)"/><stop offset="0.75" stop-color="var(--front2)"/></linearGradient>
      <linearGradient id="${id}p" gradientUnits="userSpaceOnUse" x1="0" y1="${foot}" x2="0" y2="${foot + H * 0.34}"><stop stop-color="var(--ember)" stop-opacity="0.75"/><stop offset="0.35" stop-color="var(--ember)" stop-opacity="0.2"/><stop offset="1" stop-color="var(--ember)" stop-opacity="0.03"/></linearGradient>
      <radialGradient id="${id}g"><stop stop-color="var(--ember)" stop-opacity="0.55"/><stop offset="0.45" stop-color="var(--ember)" stop-opacity="0.16"/><stop offset="1" stop-color="var(--ember)" stop-opacity="0"/></radialGradient>
      <radialGradient id="${id}l"><stop stop-color="var(--moon)" stop-opacity="0.35"/><stop offset="1" stop-color="var(--moon)" stop-opacity="0"/></radialGradient>
      <linearGradient id="${id}d" x1="0" y1="0" x2="0" y2="1"><stop stop-color="var(--door1)"/><stop offset="1" stop-color="var(--door2)"/></linearGradient></defs>
      <rect width="${W}" height="${H}" fill="url(#${id}s)"/>
      <g class="stars" fill="#fff">${stars}</g>
      <circle cx="${W * 0.8}" cy="${H * 0.13}" r="${Math.min(W, H) * 0.24}" fill="url(#${id}l)"/><circle cx="${W * 0.8}" cy="${H * 0.13}" r="${Math.min(W, H) * 0.052}" fill="var(--moon)"/>
      <path d="${path(far, W, H)}" fill="var(--far)"/><path d="${path(mid, W, H)}" fill="var(--mid)"/>
      <path d="${path(peak, W, foot + 40)}" fill="var(--peak)"/><path d="${lit}" fill="var(--lit)"/>
      <ellipse class="glow" cx="${cx}" cy="${dy + 4 * k}" rx="${dw * 2.6}" ry="${dw * 2.3}" fill="url(#${id}g)"/>
      <path d="${path(front, W, H)}" fill="url(#${id}f)"/>
      <path class="road" d="${road}" fill="url(#${id}p)"/>
      <path d="${door}" fill="url(#${id}d)" stroke="var(--frame)" stroke-width="${2.2 * k}"/>
      <g class="ember" transform="translate(${cx - 32 * k * 0.92} ${dy - 37.85 * k * 0.92}) scale(${k * 0.92})">${mark('mark')}</g></svg>`;
  }

  const WORDS = {
    sheet: { button: 'Unlock', hint: '' }, idle: { button: 'Unlock', hint: 'your screen lock' },
    opening: { button: 'Opening…', hint: '' }, failed: { button: 'Try again', hint: 'Ranyar could not start.' },
  };
  const SHEET = face => `<div class="scrim"></div><div class="sheet"><b>Ranyar</b><strong>Unlock Ranyar</strong><span class="sensor">${face ? FACE : FINGER}</span><small>${face ? 'Looking for your face…' : 'Touch the fingerprint sensor'}</small><em>Use ${face ? 'pattern' : 'PIN'}</em></div>`;

  /** One lock screen: variant a, b or c; state sheet, idle, opening or failed; W x H in dp; `face` on a device that knows faces, not fingers. */
  window.lockScreen = (variant, state, dark, W, H, face = false) => {
    const { button } = WORDS[state], icon = state === 'failed' ? AGAIN : face ? FACE : FINGER,
      hint = state === 'idle' ? (face ? 'Your face or screen lock' : 'Fingerprint or screen lock') : WORDS[state].hint, busy = state === 'opening';
    const body = {
      a: `${gate(W, H)}<div class="name" style="top:${H * 0.27 + Math.min(W * 0.36, 150) * 0.42}px"><h3>Ranyar</h3><p>${state === 'failed' ? hint : busy ? 'Opening…' : 'Locked'}</p></div>
        <div class="foot"><span class="btn${busy ? ' busy' : ''}">${icon}${button}</span><small>${state === 'idle' ? hint : ''}&nbsp;</small></div>`,
      b: `<svg class="logo" viewBox="0 0 64 64" aria-hidden="true">${mark()}</svg>
        <div class="say"><h3>Good evening.</h3><h3 class="soft">${busy ? 'Opening Ranyar…' : state === 'failed' ? 'Ranyar could not start.' : 'Ranyar is locked.'}</h3>${busy ? '<i class="bar"></i>' : ''}</div>
        <div class="touch"><span>${state === 'failed' ? 'Try again' : busy ? '' : 'Touch to unlock'}</span><span class="round${busy ? ' busy' : ''}">${icon}</span></div>`,
      c: `${mountain(W, H)}<div class="foot"><h3>Ranyar</h3><small>${busy ? 'The door is opening…' : hint || '&nbsp;'}</small><span class="btn${busy ? ' busy' : ''}">${icon}${button}</span></div>`,
    }[variant];
    return `<div class="lock v-${variant} s-${state} ${dark ? 'dark' : 'light'}${W > H ? ' wide' : ''}" style="width:${W}px;height:${H}px">
      ${body}<div class="status"><span>19:42</span><span class="dots"><i></i><i></i><i></i></span></div>${state === 'sheet' ? SHEET(face) : ''}<div class="home"></div></div>`;
  };
})();
