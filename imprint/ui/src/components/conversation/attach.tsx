"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { FileCode, FileText, Image as ImageIcon, Loader2, Paperclip, X } from "lucide-react";
import { toast } from "sonner";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { API_BASE } from "@/lib/api-base";
import { cn } from "@/lib/utils";
import {
  acceptedKinds, base64, dataUrl, encodedBytes, formatBytes, kindOf, MAX_FILES_IN_REQUEST, mimeOf, renamed, scaleImage, tooLarge,
  type AttachLimits, type AttachmentKind, type OutgoingAttachment,
} from "./attachments";
import type { Attachment } from "./types";

// The Composer's attachments mode (T-k6p3k): the files a draft holds, their
// chips, the drop zone around a conversation, and the files a sent turn shows.

/** A file in the draft; `data` is missing while it is still being read or made smaller. */
export type DraftFile = {
  id: number; name: string; kind: AttachmentKind; mime: string; size: number; preview?: string; data?: string;
  width?: number; height?: number;
};

/** What the Composer's Attach button needs: what the laptop takes, and where its chat settings open.
 * `refusal` says why this box takes no files at all now, such as an agent that cannot open them:
 * the Attach button, paste and drop then say it instead of adding any. */
export type AttachOptions = { limits: AttachLimits; openSettings?: () => void; refusal?: string };

function refuse(name: string, reason: string, action?: { label: string; onClick: () => void }) {
  toast.error(`Can't attach ${name}`, { description: reason, action });
}

/** Says why a box that takes no files refuses them. */
export function refuseFiles(reason: string) {
  toast.error("Can't attach files", { description: reason });
}

/** The files of a draft. They live in the Composer, beside its text, so a
 * chip coming or going renders the box alone (T-w81en). */
export function useDraftFiles(options: AttachOptions | undefined) {
  const [files, setFiles] = useState<DraftFile[]>([]);
  // Kept current at once, so files added together count against the limit.
  const live = useRef<DraftFile[]>([]);
  const next = useRef(0);
  const update = (change: (all: DraftFile[]) => DraftFile[]) => {
    live.current = change(live.current);
    setFiles(live.current);
  };
  const has = (id: number) => live.current.some((file) => file.id === id);
  useEffect(() => () => live.current.forEach((file) => file.preview && URL.revokeObjectURL(file.preview)), []);

  async function prepare(id: number, file: File, kind: AttachmentKind, limits: AttachLimits) {
    try {
      let change: Partial<DraftFile>;
      if (kind === "image") {
        const image = await scaleImage(file).catch(() => { throw new Error("It could not be read as an image."); });
        const over = tooLarge("image", image.blob.size, limits);
        if (over) throw new Error(over);
        change = {
          name: renamed(file.name, image.mime), mime: image.mime, size: image.blob.size, data: await base64(image.blob),
          width: image.width, height: image.height,
        };
        if (has(id)) change.preview = URL.createObjectURL(image.blob);
      } else {
        change = { data: await base64(file) };
      }
      if (has(id)) update((all) => all.map((item) => (item.id === id ? { ...item, ...change } : item)));
    } catch (error) {
      if (!has(id)) return;
      update((all) => all.filter((item) => item.id !== id));
      refuse(file.name, error instanceof Error ? error.message : String(error));
    }
  }

  /** Take the files that fit, and say for each one that does not why it was left out. */
  function add(picked: Iterable<File>) {
    if (!options) return;
    const { limits, openSettings, refusal } = options;
    if (refusal) {
      if ([...picked].length) refuseFiles(refusal);
      return;
    }
    // What a file takes in the request; an image still being made smaller, the most it may take.
    const carries = (kind: AttachmentKind, size: number, ready: boolean) =>
      encodedBytes(kind === "image" && !ready ? Math.min(size, limits.maxImageBytes) : size);
    for (const file of picked) {
      const name = file.name || "Pasted image";
      const kind = kindOf(file);
      if (!kind || (kind === "document" && !limits.documents)) { refuse(name, acceptedKinds(limits)); continue; }
      if (kind === "image" && !limits.images) {
        refuse(name, limits.note ?? "The chat model reads no images.", openSettings && { label: "Chat settings", onClick: openSettings });
        continue;
      }
      if (live.current.length >= limits.maxFiles) { refuse(name, `A message takes up to ${limits.maxFiles} files.`); continue; }
      const over = kind === "image" ? null : tooLarge(kind, file.size, limits);
      if (over) { refuse(name, over); continue; }
      const carried = live.current.reduce((sum, item) => sum + carries(item.kind, item.size, item.data !== undefined), 0);
      if (carried + carries(kind, file.size, false) > MAX_FILES_IN_REQUEST) {
        refuse(name, `The files of one message can take up to ${formatBytes(16 * 1024 * 1024)} together once encoded.`);
        continue;
      }
      const id = ++next.current;
      update((all) => [...all, { id, name, kind, mime: mimeOf(file, kind), size: file.size }]);
      void prepare(id, file, kind, limits);
    }
  }

  function remove(id: number) {
    const file = live.current.find((item) => item.id === id);
    if (file?.preview) URL.revokeObjectURL(file.preview);
    update((all) => all.filter((item) => item.id !== id));
  }

  function clear() {
    live.current.forEach((file) => file.preview && URL.revokeObjectURL(file.preview));
    update(() => []);
  }

  const outgoing = (): OutgoingAttachment[] => files.map(({ name, mime, data }) => ({ name, mime, data: data ?? "" }));
  /** The files as the sent turn shows them: an image from its own data, at its size, so nothing moves as it loads. */
  const shown = (): Attachment[] => files.map(({ name, kind, mime, size, data, width, height }) => ({
    name, kind, mime, size, ...(kind === "image" ? { width, height, src: dataUrl({ name, mime, data: data ?? "" }) } : {}),
  }));
  return { files, add, remove, clear, outgoing, shown, preparing: files.some((file) => file.data === undefined) };
}

/** A draft's files: the Composer keeps its own, or a page that empties them only once a send succeeded passes them in. */
export type DraftFiles = ReturnType<typeof useDraftFiles>;

const fileIcon = (kind: AttachmentKind, name: string) =>
  kind === "image" ? ImageIcon : kind === "document" ? FileText : /\.(md|markdown|txt|text|csv|tsv|log|rst)$/i.test(name) ? FileText : FileCode;

const extensionOf = (name: string) => (name.includes(".") ? name.split(".").pop()!.toUpperCase() : "");

const KINDS: Record<AttachmentKind, string> = { image: "Image", text: "Text file", document: "Document" };

/** The draft's files above its text, in a row that scrolls sideways: an
 * image as its thumbnail, another file as its icon, name and size. */
export function DraftChips({ files, onRemove }: { files: DraftFile[]; onRemove: (id: number) => void }) {
  if (!files.length) return null;
  return (
    <ul aria-label="Attachments" className="flex gap-2 overflow-x-auto px-1 pt-1 pb-1.5">
      {files.map((file) => {
        const preparing = file.data === undefined;
        const remove = (
          <button type="button" aria-label={`Remove ${file.name}`} onClick={() => onRemove(file.id)}
            className={cn("flex shrink-0 rounded-full outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
              file.kind === "image" && file.preview
                ? "absolute top-0 right-0 size-7 items-start justify-end p-1 pointer-coarse:size-11"
                : "size-7 items-center justify-center text-muted-foreground hover:bg-muted hover:text-foreground pointer-coarse:size-11")}>
            <span className={cn("flex items-center justify-center rounded-full",
              file.kind === "image" && file.preview ? "size-5 bg-foreground/75 text-background shadow-sm" : "size-5")}>
              <X className="size-3.5" aria-hidden />
            </span>
          </button>
        );
        if (file.kind === "image" && file.preview) {
          return (
            <li key={file.id} className="relative size-14 shrink-0 overflow-hidden rounded-xl border border-border bg-muted pointer-coarse:size-16">
              <img src={file.preview} alt={file.name} title={`${file.name} · ${formatBytes(file.size)}`} className="size-full object-cover" />
              {remove}
            </li>
          );
        }
        const Icon = fileIcon(file.kind, file.name);
        return (
          <li key={file.id} aria-busy={preparing || undefined}
            className="flex h-14 max-w-64 shrink-0 items-center gap-2 rounded-xl border border-border bg-muted/50 pr-1 pl-2 pointer-coarse:h-16">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-background text-muted-foreground">
              {preparing ? <Loader2 className="size-4 animate-spin" aria-label={`Preparing ${file.name}`} /> : <Icon className="size-4" aria-hidden />}
            </span>
            <span className="min-w-0 leading-tight">
              <span className="block truncate text-sm font-medium" title={file.name}>{file.name}</span>
              <span className="block text-xs text-muted-foreground">
                {[preparing && file.kind === "image" ? "Making it smaller…" : formatBytes(file.size), extensionOf(file.name)].filter(Boolean).join(" · ")}
              </span>
            </span>
            {remove}
          </li>
        );
      })}
    </ul>
  );
}

type AddFiles = (files: File[]) => void;
/** Hands the zone the Composer's way to add files; what it returns takes that back. */
const DropTarget = createContext<((add: AddFiles) => () => void) | null>(null);

const carriesFiles = (event: React.DragEvent) => event.dataTransfer.types.includes("Files");

/** Files dropped anywhere inside go to the Composer within, which shows them
 * as chips; while files are dragged over, the area says so. Without a
 * Composer with attachments inside, drops are left to the browser. */
export function AttachDropZone({ children, className }: { children: React.ReactNode; className?: string }) {
  const target = useRef<AddFiles | null>(null);
  const [over, setOver] = useState(false);
  // dragenter and dragleave come for each element inside crossed on the way.
  const depth = useRef(0);
  const takes = (event: React.DragEvent) => !!target.current && carriesFiles(event);
  const register = useCallback((add: AddFiles) => {
    target.current = add;
    return () => { if (target.current === add) target.current = null; };
  }, []);
  return (
    <DropTarget.Provider value={register}>
      <div
        className={cn("relative", className)}
        onDragEnter={(event) => {
          if (!takes(event)) return;
          event.preventDefault();
          depth.current += 1;
          setOver(true);
        }}
        onDragOver={(event) => {
          if (!takes(event)) return;
          event.preventDefault();
          event.dataTransfer.dropEffect = "copy";
        }}
        onDragLeave={(event) => {
          if (!takes(event)) return;
          depth.current = Math.max(0, depth.current - 1);
          if (!depth.current) setOver(false);
        }}
        onDrop={(event) => {
          if (!takes(event)) return;
          event.preventDefault();
          depth.current = 0;
          setOver(false);
          target.current?.([...event.dataTransfer.files]);
        }}
      >
        {children}
        {over && (
          <div role="status" className="pointer-events-none absolute inset-2 z-30 flex items-center justify-center gap-2 rounded-3xl border-2 border-dashed border-ring bg-background/85 text-sm font-medium text-foreground backdrop-blur-[1px]">
            <Paperclip className="size-4" aria-hidden /> Drop files to attach them
          </div>
        )}
      </div>
    </DropTarget.Provider>
  );
}

/** Lets the AttachDropZone around a Composer hand it what is dropped. */
export function useDropTarget(add: AddFiles | null) {
  const register = useContext(DropTarget);
  useEffect(() => (register && add ? register(add) : undefined));
}

const served = (attachment: Attachment) =>
  attachment.url ? (attachment.url.startsWith("/") ? API_BASE + attachment.url : attachment.url) : attachment.src;

/** A sent turn's files: its images in a row, as thumbnails that open full
 * size, and under them its other files as chips that download. A file the
 * laptop does not serve here shows by name. */
export function TurnAttachments({ attachments }: { attachments: Attachment[] }) {
  const [open, setOpen] = useState<Attachment | null>(null);
  // The open image's own size, to fit the dialog to it within the screen.
  const [size, setSize] = useState<{ width: number; height: number } | null>(null);
  const shown = open ? served(open) : undefined;
  const images = attachments.filter((attachment) => attachment.kind === "image" && served(attachment));
  const others = attachments.filter((attachment) => !images.includes(attachment));
  const view = (attachment: Attachment) => {
    setSize(attachment.width && attachment.height ? { width: attachment.width, height: attachment.height } : null);
    setOpen(attachment);
  };
  const row = "flex flex-wrap justify-end gap-2";
  return (
    <div role="group" aria-label="Attached files" className="flex max-w-[85%] flex-col items-end gap-2">
      {!!images.length && (
        <ul className={row}>
          {images.map((attachment, i) => {
            const sized = attachment.width && attachment.height
              ? { height: Math.min(160, attachment.height), aspectRatio: `${attachment.width} / ${attachment.height}` } : undefined;
            return (
              <li key={i}>
                <button type="button" aria-label={`Open ${attachment.name}`} onClick={() => view(attachment)}
                  className="block overflow-hidden rounded-2xl border border-border bg-muted outline-none focus-visible:ring-3 focus-visible:ring-ring/50">
                  <img src={served(attachment)} alt="" style={sized} className="block max-h-40 max-w-64 object-cover" />
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {!!others.length && (
        <ul className={row}>
          {others.map((attachment, i) => {
            const source = served(attachment);
            const Icon = fileIcon(attachment.kind, attachment.name);
            const body = (
              <>
                <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground">
                  <Icon className="size-4" aria-hidden />
                </span>
                <span className="min-w-0 leading-tight">
                  <span className="block truncate text-sm font-medium">{attachment.name}</span>
                  {/* A file this device does not serve, such as one sent to another device's agent, also says what it is. */}
                  {(attachment.size !== undefined || !source) && (
                    <span className="block text-xs text-muted-foreground">
                      {[!source && KINDS[attachment.kind], attachment.size !== undefined && formatBytes(attachment.size)].filter(Boolean).join(" · ")}
                    </span>
                  )}
                </span>
              </>
            );
            const chip = "flex h-12 max-w-64 items-center gap-2 rounded-xl border border-border bg-card pr-3 pl-2 text-left pointer-coarse:h-14";
            return (
              <li key={i}>
                {source
                  ? <a href={source} download={attachment.name} title={`Download ${attachment.name}`}
                    className={cn(chip, "outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50")}>{body}</a>
                  : <span className={chip}>{body}</span>}
              </li>
            );
          })}
        </ul>
      )}
      <Dialog open={!!open} onOpenChange={(isOpen) => { if (!isOpen) setOpen(null); }}>
        {/* Centred by its margins, not by half its width, so a large image can take the whole screen's width. */}
        <DialogContent className="right-0 left-0 mx-auto w-fit max-w-[calc(100%-2rem)] translate-x-0 gap-3 sm:max-w-[calc(100%-2rem)]">
          <DialogTitle className="truncate pr-8">{open?.name}</DialogTitle>
          {shown && (
            <img src={shown} alt={open?.name ?? ""}
              onLoad={(event) => setSize({ width: event.currentTarget.naturalWidth, height: event.currentTarget.naturalHeight })}
              style={size ? { width: `min(${size.width}px, calc(100vw - 4rem), calc(80vh * ${size.width / size.height}))` } : undefined}
              className="mx-auto block h-auto max-h-[80vh] max-w-full rounded-lg object-contain" />
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

