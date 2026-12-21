/** Scrolls the box a list scrolls in so its current item shows, and nothing around it: scrollIntoView would also
 * scroll every box further out, such as Ranyar's page under a deck played from its mini player (T-x3qvx). */
export function reveal(item: HTMLElement | null) {
  let list = item?.parentElement;
  while (list && !/(auto|scroll)/.test(getComputedStyle(list).overflow)) list = list.parentElement;
  if (!item || !list) return;
  const shown = list.getBoundingClientRect();
  const box = item.getBoundingClientRect();
  const by = (start: number, end: number, from: number, to: number) => (start < from ? start - from : end > to ? end - to : 0);
  list.scrollBy({ left: by(box.left, box.right, shown.left, shown.right), top: by(box.top, box.bottom, shown.top, shown.bottom) });
}
