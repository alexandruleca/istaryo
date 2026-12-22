import { crc32, deflateSync } from 'node:zlib';
import type { Locator, Page } from '@playwright/test';

// Files to attach in the chat specs (T-k6p3k): PNGs made here, and the size of
// the image a page posted, read from its bytes.

type Pixel = [number, number, number, number];

/** A PNG of `width`×`height`, each pixel from `paint` (RGBA, 0-255). */
export function png(width: number, height: number, paint: Pixel | ((x: number, y: number) => Pixel)): Buffer {
  const rows: Buffer[] = [];
  const solid = Array.isArray(paint) ? paint : null;
  for (let y = 0; y < height; y++) {
    const row = Buffer.alloc(1 + width * 4);
    for (let x = 0; x < width; x++) row.set(solid ?? (paint as (x: number, y: number) => Pixel)(x, y), 1 + x * 4);
    rows.push(row);
    if (solid) break;
  }
  const raw = solid ? Buffer.concat(Array.from({ length: height }, () => rows[0])) : Buffer.concat(rows);
  const chunk = (type: string, data: Buffer) => {
    const length = Buffer.alloc(4);
    length.writeUInt32BE(data.length);
    const body = Buffer.concat([Buffer.from(type, 'ascii'), data]);
    const crc = Buffer.alloc(4);
    crc.writeUInt32BE(crc32(body));
    return Buffer.concat([length, body, crc]);
  };
  const header = Buffer.alloc(13);
  header.writeUInt32BE(width, 0);
  header.writeUInt32BE(height, 4);
  header[8] = 8; // bits per channel
  header[9] = 6; // RGBA
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', header), chunk('IDAT', deflateSync(raw)), chunk('IEND', Buffer.alloc(0)),
  ]);
}

/** A soft diagonal gradient, so a screenshot shows a picture rather than a block of colour. */
export const gradient = (width: number, height: number): ((x: number, y: number) => Pixel) =>
  (x, y) => [40 + Math.round(150 * x / width), 90 + Math.round(100 * y / height), 200 - Math.round(80 * x / width), 255];

/** The type and size of a posted image, from its PNG header or its JPEG frame header. */
export function imageSize(data: Buffer): { type: 'png' | 'jpeg'; width: number; height: number } {
  if (data.subarray(1, 4).toString('ascii') === 'PNG') return { type: 'png', width: data.readUInt32BE(16), height: data.readUInt32BE(20) };
  if (data[0] !== 0xff || data[1] !== 0xd8) throw new Error('neither PNG nor JPEG');
  for (let i = 2; i + 9 < data.length;) {
    if (data[i] !== 0xff) throw new Error(`no JPEG marker at ${i}`);
    const marker = data[i + 1];
    if (marker >= 0xc0 && marker <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(marker)) {
      return { type: 'jpeg', height: data.readUInt16BE(i + 5), width: data.readUInt16BE(i + 7) };
    }
    i += 2 + data.readUInt16BE(i + 2);
  }
  throw new Error('no JPEG frame header');
}

export type PickedFile = { name: string; mimeType: string; buffer: Buffer };

/** Pick files with the Composer's Attach button, as the file dialog would. */
export async function attach(page: Page, files: PickedFile[]) {
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'Attach files' }).click();
  await (await chooser).setFiles(files);
}

/** A DataTransfer in the page holding these files, for paste and drop events. */
export function transfer(page: Page, files: PickedFile[]) {
  return page.evaluateHandle(list => {
    const data = new DataTransfer();
    for (const file of list) {
      const bytes = Uint8Array.from(atob(file.data), c => c.charCodeAt(0));
      data.items.add(new File([bytes], file.name, { type: file.mimeType }));
    }
    return data;
  }, files.map(file => ({ name: file.name, mimeType: file.mimeType, data: file.buffer.toString('base64') })));
}

/** The draft's chips. */
export const chips = (page: Page): Locator => page.getByRole('list', { name: 'Attachments' }).getByRole('listitem');

/** A posted attachment's bytes. */
export const bytes = (attachment: unknown) => Buffer.from((attachment as { data: string }).data, 'base64');
