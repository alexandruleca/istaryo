import { test, expect, type Page } from '@playwright/test';
import { attach, bytes, chips, imageSize, png, transfer, type PickedFile } from './attachment-fixtures';

// Files and images in desktop Chat (T-k6p3k), answered by mocks of the API
// contract T-k8nk8 builds: attachments in POST /api/chat, in status and in
// the stored messages.

const now = Date.now() / 1000;
const MB = 1024 * 1024;
const TAKES = { images: true, documents: true, max_files: 6, max_image_bytes: 2 * MB, max_text_bytes: 256 * 1024, max_document_bytes: 10 * MB };
const STATUS = { installed: true, provider: 'connection', connection: 'Work', model: 'claude-opus-5-5', model_ready: true, model_path: '', error: null };
const sse = (...events: object[]) => events.map(event => `data: ${JSON.stringify(event)}\n\n`).join('');

type Options = { attachments?: object | null; sessions?: object[]; messages?: Record<string, object[]> };

async function chat(page: Page, { attachments = TAKES, sessions = [], messages = {} }: Options = {}) {
  const bodies: Record<string, unknown>[] = [];
  await page.route('**/api/ping', route => route.fulfill({ json: { ok: true } }));
  await page.route('**/api/version', route => route.fulfill({ json: { version: 'test' } }));
  await page.route('**/api/workspaces', route => route.fulfill({ json: { active: 'default', workspaces: ['default'] } }));
  await page.route('**/api/chat/status', route => route.fulfill({ json: attachments ? { ...STATUS, attachments } : STATUS }));
  await page.route('**/api/chat/sessions', route => route.request().method() === 'POST'
    ? route.fulfill({ json: { id: 'new1', title: 'New chat', created_at: now, updated_at: now } })
    : route.fulfill({ json: { sessions } }));
  await page.route('**/api/chat/sessions/*', route => {
    const id = decodeURIComponent(new URL(route.request().url()).pathname.split('/').pop()!);
    return route.fulfill({ json: { ...sessions.find(session => (session as { id: string }).id === id), messages: messages[id] ?? [] } });
  });
  await page.route('**/api/chat/sessions/*/attachments/*', route => route.fulfill({ contentType: 'image/png', body: png(800, 600, [70, 130, 180, 255]) }));
  await page.route('**/api/chat', route => {
    bodies.push(route.request().postDataJSON());
    return route.fulfill({ contentType: 'text/event-stream', body: sse({ type: 'token', text: 'Got them.' }, { type: 'done' }) });
  });
  return bodies;
}

const text = (name: string, content: string, mimeType = 'text/plain'): PickedFile => ({ name, mimeType, buffer: Buffer.from(content) });
const image = (name: string, width: number, height: number, alpha = 255): PickedFile =>
  ({ name, mimeType: 'image/png', buffer: png(width, height, [90, 140, 200, alpha]) });

test('the Attach button adds an image and a text file as chips; one is removed and the other goes with the message', async ({ page }) => {
  const bodies = await chat(page);
  await page.goto('/chat/');
  await attach(page, [image('photo.png', 400, 300), text('notes.md', '# Launch\nFriday', 'text/markdown')]);
  // An image without transparency goes as a JPEG, named so; its chip is its thumbnail.
  await expect(page.getByRole('img', { name: 'photo.jpg' })).toBeVisible();
  await expect(chips(page)).toHaveCount(2);
  await expect(chips(page).nth(1)).toContainText('notes.md');
  await expect(chips(page).nth(1)).toContainText('15 B · MD');
  await page.getByRole('button', { name: 'Remove photo.jpg' }).click();
  await expect(chips(page)).toHaveCount(1);
  await expect(page.getByRole('img', { name: 'photo.jpg' })).toHaveCount(0);

  const box = page.getByRole('textbox', { name: 'Message' });
  await box.fill('What is in my notes?');
  await box.press('Enter');
  await expect(page.getByText('Got them.')).toBeVisible();
  expect(bodies).toEqual([{ session_id: 'new1', message: 'What is in my notes?',
    attachments: [{ name: 'notes.md', mime: 'text/markdown', data: Buffer.from('# Launch\nFriday').toString('base64') }] }]);
  // The box empties, its files too; the sent turn shows the file.
  await expect(box).toHaveValue('');
  await expect(page.getByRole('list', { name: 'Attachments' })).toHaveCount(0);
  await expect(page.getByRole('group', { name: 'Attached files' })).toContainText('notes.md');
});

test('a message of images alone sends, a 3000×2000 image goes at most 1568 px wide, and a transparent one stays PNG', async ({ page }) => {
  const bodies = await chat(page);
  await page.goto('/chat/');
  const send = page.getByRole('button', { name: 'Send message' });
  await expect(send).toBeDisabled();
  await attach(page, [image('wide.png', 3000, 2000), image('logo.png', 120, 80, 128)]);
  await expect(page.getByRole('img', { name: 'wide.jpg' })).toBeVisible();
  await expect(page.getByRole('img', { name: 'logo.png' })).toBeVisible();
  await expect(send).toBeEnabled();
  await send.click();
  await expect(page.getByText('Got them.')).toBeVisible();
  expect(bodies).toHaveLength(1);
  const [wide, logo] = bodies[0].attachments as { name: string; mime: string; data: string }[];
  expect(bodies[0].message).toBe('');
  expect([wide.name, wide.mime, logo.name, logo.mime]).toEqual(['wide.jpg', 'image/jpeg', 'logo.png', 'image/png']);
  expect(wide.data).not.toMatch(/^data:/);
  expect(imageSize(bytes(wide))).toEqual({ type: 'jpeg', width: 1568, height: 1045 });
  expect(imageSize(bytes(logo))).toEqual({ type: 'png', width: 120, height: 80 });
  // The turn shows the images just sent from their own data, and no empty bubble.
  const turn = page.getByRole('group', { name: 'Attached files' });
  await expect(turn.getByRole('button', { name: 'Open wide.jpg' }).locator('img')).toHaveAttribute('src', /^data:image\/jpeg;base64,/);
  await expect(page.locator('.rounded-3xl.bg-muted')).toHaveCount(0);
});

test('a seventh file, an oversized one and an unknown type are refused with a toast naming each', async ({ page }) => {
  await chat(page, { attachments: { ...TAKES, max_image_bytes: 2000 } });
  await page.goto('/chat/');
  await attach(page, Array.from({ length: 6 }, (_, i) => text(`part${i + 1}.txt`, `part ${i + 1}`)));
  await expect(chips(page)).toHaveCount(6);
  await attach(page, [text('seventh.txt', 'one too many'), text('tool.exe', 'MZ', 'application/x-msdownload')]);
  await expect(page.getByText("Can't attach seventh.txt")).toBeVisible();
  await expect(page.getByText('A message takes up to 6 files.')).toBeVisible();
  await expect(page.getByText("Can't attach tool.exe")).toBeVisible();
  await expect(page.getByText('You can attach images, text and code files, and documents such as PDF, Word and Excel files.')).toBeVisible();
  await expect(chips(page)).toHaveCount(6);

  await page.getByRole('button', { name: 'Remove part1.txt' }).click();
  await page.getByRole('button', { name: 'Remove part2.txt' }).click();
  await attach(page, [text('big.txt', 'x'.repeat(300 * 1024)),
    { name: 'noise.png', mimeType: 'image/png', buffer: png(600, 600, (x, y) => [(x * 7) % 256, (y * 13) % 256, (x * y) % 256, 255]) }]);
  await expect(page.getByText("Can't attach big.txt")).toBeVisible();
  await expect(page.getByText('A text file can be up to 256 KB; this one is 300 KB.')).toBeVisible();
  // An image is measured once made smaller.
  await expect(page.getByText("Can't attach noise.png")).toBeVisible();
  await expect(page.getByText(/^An image, once made smaller, can be up to 2 KB; this one is \d+ KB\.$/)).toBeVisible();
  await expect(chips(page)).toHaveCount(4);

  // A message and its files, in base64, stay under the 16 MB a request may carry.
  const pdf = (name: string) => ({ name, mimeType: 'application/pdf', buffer: Buffer.alloc(6 * MB, 0x25) });
  await attach(page, [pdf('report.pdf'), pdf('appendix.pdf')]);
  await expect(page.getByText("Can't attach appendix.pdf")).toBeVisible();
  await expect(page.getByText('The files of one message can take up to 16 MB together once encoded.')).toBeVisible();
  await expect(chips(page)).toHaveCount(5);
  await expect(chips(page).last()).toContainText('report.pdf');
});

test('with a mouse, a pasted image and files dropped on the conversation are attached', async ({ page }) => {
  const bodies = await chat(page, {
    sessions: [{ id: 'chat1', title: 'Launch', created_at: now, updated_at: now }],
    messages: { chat1: [{ role: 'user', content: 'When is the launch?' },
      { role: 'assistant', content: `On Friday. ${'The plan has many steps. '.repeat(120)}` }] },
  });
  await page.goto('/chat/');
  await expect(page.getByText('On Friday.')).toBeVisible();
  const box = page.getByRole('textbox', { name: 'Message' });
  const pasted = await transfer(page, [image('image.png', 64, 64)]);
  await box.evaluate((el, data) => el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true })), pasted);
  await expect(page.getByRole('img', { name: 'image.jpg' })).toBeVisible();
  // Copied cells come with a picture of them: they paste as text.
  const cells = await page.evaluateHandle(() => {
    const data = new DataTransfer();
    data.setData('text/plain', 'A1\tB1');
    data.items.add(new File(['x'], 'cells.png', { type: 'image/png' }));
    return data;
  });
  await box.evaluate((el, data) => el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true })), cells);
  await expect(chips(page)).toHaveCount(1);

  const dropped = await transfer(page, [text('plan.md', 'the plan'), image('chart.png', 50, 40)]);
  const reply = page.getByText('On Friday.');
  await reply.dispatchEvent('dragenter', { dataTransfer: dropped });
  await expect(page.getByRole('status').filter({ hasText: 'Drop files to attach them' })).toBeVisible();
  await reply.dispatchEvent('dragover', { dataTransfer: dropped });
  await reply.dispatchEvent('drop', { dataTransfer: dropped });
  await expect(page.getByText('Drop files to attach them')).toHaveCount(0);
  await expect(chips(page)).toHaveCount(3);
  await expect(page.getByRole('img', { name: 'chart.jpg' })).toBeVisible();
  await box.fill('These');
  await box.press('Enter');
  // The images sent show at their size at once, so the long chat stays at its latest turn.
  await expect(page.getByText('Got them.')).toBeInViewport();
  await expect(page.getByRole('button', { name: 'Jump to latest' })).toHaveCount(0);
  expect((bodies[0].attachments as { name: string }[]).map(file => file.name)).toEqual(['image.jpg', 'plan.md', 'chart.jpg']);
});

test('a stored turn shows its image, which opens full size, and its file, which downloads', async ({ page }) => {
  await chat(page, {
    sessions: [{ id: 'chat1', title: 'The diagram', created_at: now, updated_at: now }],
    messages: { chat1: [
      { role: 'user', content: 'Explain this diagram', attachments: [
        { id: 'a1', name: 'diagram.png', kind: 'image', mime: 'image/png', size: 4321, width: 800, height: 600, url: '/api/chat/sessions/chat1/attachments/a1' },
        { id: 'a2', name: 'plan.pdf', kind: 'document', mime: 'application/pdf', size: 204800, url: '/api/chat/sessions/chat1/attachments/a2' },
      ] },
      { role: 'assistant', content: 'It shows the launch plan.' },
    ] },
  });
  await page.goto('/chat/');
  await expect(page.getByText('It shows the launch plan.')).toBeVisible();
  const files = page.getByRole('group', { name: 'Attached files' });
  const thumbnail = files.getByRole('button', { name: 'Open diagram.png' });
  await expect(thumbnail).toBeVisible();
  await expect.poll(() => thumbnail.locator('img').evaluate(img => (img as HTMLImageElement).naturalWidth)).toBe(800);
  const box = await thumbnail.boundingBox();
  expect(box!.height).toBeLessThanOrEqual(162);
  const download = files.getByRole('link', { name: /plan\.pdf/ });
  await expect(download).toHaveAttribute('href', '/api/chat/sessions/chat1/attachments/a2');
  await expect(download).toHaveAttribute('download', 'plan.pdf');
  await expect(download).toContainText('200 KB');
  await expect(page.getByText('Explain this diagram')).toBeVisible();

  await thumbnail.click();
  const dialog = page.getByRole('dialog', { name: 'diagram.png' });
  await expect(dialog).toBeVisible();
  const full = dialog.getByRole('img', { name: 'diagram.png' });
  await expect.poll(() => full.evaluate(img => (img as HTMLImageElement).naturalWidth)).toBe(800);
  // As large as the 1280×720 screen lets it be: 80% of its height (576 px) at 4:3. Its layout
  // width: the dialog opens with a zoom, which a bounding box would include.
  expect(await full.evaluate(img => (img as HTMLElement).offsetWidth)).toBe(768);
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
});

test('a model that reads no images refuses one with the reason and a way to Chat settings', async ({ page }) => {
  // The laptop's own words for its local model (imprint/chat_attachments.py).
  const note = "The local model can't read images. Choose a cloud model in Chat settings to send them.";
  const bodies = await chat(page, { attachments: { ...TAKES, images: false, note } });
  await page.goto('/chat/');
  await attach(page, [image('photo.png', 100, 100), text('todo.txt', 'pack')]);
  await expect(page.getByText("Can't attach photo.png")).toBeVisible();
  await expect(page.getByText(note)).toBeVisible();
  await expect(chips(page)).toHaveCount(1);
  await expect(chips(page)).toContainText('todo.txt');
  await page.getByRole('button', { name: 'Chat settings' }).click();
  await expect(page).toHaveURL(/\/settings\/#settings-chat$/);
  expect(bodies).toEqual([]);
});

test('a laptop whose status says nothing of attachments shows no Attach button', async ({ page }) => {
  await chat(page, { attachments: null });
  await page.goto('/chat/');
  await expect(page.getByRole('button', { name: 'Add' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Attach files' })).toHaveCount(0);
  await expect(page.locator('input[type=file]')).toHaveCount(0);
});
