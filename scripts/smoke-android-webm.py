#!/usr/bin/env python3
"""Seek real Opus packets after the Android rewrite, without a tablet.

Run with the laptop's Python dependencies and imprint/ui's Playwright
dependencies and Chromium installed. Only generated audio is used.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]

from test_satellite_webm import opus_recording, webm

CHECK = """
const { chromium } = require('playwright');
const audio = require('node:fs').readFileSync(process.argv[1]).toString('base64');
(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    await page.evaluate(async data => {
      const bytes = Uint8Array.from(atob(data), c => c.charCodeAt(0));
      const player = document.createElement('audio');
      player.muted = true;
      player.src = URL.createObjectURL(new Blob([bytes], {type: 'audio/webm'}));
      document.body.append(player);
      await player.play();
    }, audio);
    for (const second of [8, 2]) {
      await page.evaluate(t => { document.querySelector('audio').currentTime = t; }, second);
      await page.waitForFunction(t => {
        const player = document.querySelector('audio');
        if (player.error) throw new Error(player.error.message);
        return !player.seeking && player.currentTime > t + 0.3 && player.currentTime < t + 2;
      }, second, {timeout: 5000});
      console.log('Playback advanced after seeking to', second, 'seconds');
    }
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""


def main():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'audio.webm'
        original = opus_recording()
        path.write_bytes(original)
        webm.index(path)
        if path.read_bytes() == original:
            raise RuntimeError('The fixture was not indexed')
        subprocess.run(['node', '-e', CHECK, str(path)], cwd=ROOT / 'imprint/ui', check=True, timeout=30)


if __name__ == '__main__':
    main()
