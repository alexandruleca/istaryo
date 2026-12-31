import { useEffect, useState } from "react";
import { Copy, ExternalLink, Share2 } from "lucide-react";
import { toast } from "sonner";
import { copyText } from "@/components/agents/board/links";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel,
} from "@/components/ui/dropdown-menu";

// What a long press on a link offers (T-ejd1s). Android's WebView has no menu
// of its own for a link: it only tells the page, as `contextmenu`, and selects nothing.

/** A link held down: its address as written, and where the finger is. */
type Held = { link: HTMLAnchorElement; address: string; x: number; y: number };

/** The link under an event that has an address of its own: not a place in this page, nor a file to save. */
function linkOf(event: Event) {
  const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[href]") : null;
  return link && !link.hasAttribute("download") && !/^(#|$)/.test(link.getAttribute("href")!) ? link : null;
}

/** Hand a link's address to Android's share sheet, which only the app's host can open. */
export function share(address: string) {
  const refused = window.prompt("share-link", address);
  if (refused !== "") toast.error(refused ?? "Sharing needs Istaryo Ranyar, the Android app.");
}

/** Open, copy or share the link held down, anywhere in the page. Open does what a tap on the link does. */
export function LinkMenu() {
  const [held, setHeld] = useState<Held>();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const hold = (event: MouseEvent) => {
      const link = linkOf(event);
      if (!link) return;
      event.preventDefault();
      setHeld({ link, address: link.getAttribute("href")!, x: event.clientX, y: event.clientY });
      setOpen(true);
    };
    // A long press would otherwise pick the link up to drag it, and tell the page of the press only once it is dropped.
    const still = (event: DragEvent) => { if (linkOf(event)) event.preventDefault(); };
    document.addEventListener("contextmenu", hold);
    document.addEventListener("dragstart", still);
    return () => {
      document.removeEventListener("contextmenu", hold);
      document.removeEventListener("dragstart", still);
    };
  }, []);
  if (!held) return null;
  const { link, address, x, y } = held;
  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuContent anchor={{ getBoundingClientRect: () => new DOMRect(x, y, 0, 0) }} sideOffset={12} className="w-64 max-w-[90vw]">
        <DropdownMenuGroup>
          <DropdownMenuLabel className="line-clamp-2 break-all">{address}</DropdownMenuLabel>
          <DropdownMenuItem className="min-h-11" onClick={() => link.click()}><ExternalLink aria-hidden />Open link</DropdownMenuItem>
          <DropdownMenuItem className="min-h-11" onClick={() => {
            copyText(address).then(() => toast.success("Link copied"), () => toast.error("Could not copy the link"));
          }}><Copy aria-hidden />Copy link</DropdownMenuItem>
          {/^https?:/i.test(address) && (
            <DropdownMenuItem className="min-h-11" onClick={() => share(address)}><Share2 aria-hidden />Share link</DropdownMenuItem>
          )}
        </DropdownMenuGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
