// Files attached to a chat message: which ones a message takes, and how an
// image is made small enough to send (T-k6p3k). The Composer's attachments
// mode (./attach) uses these; desktop Chat and Ranyar's Ask post the result.

const KB = 1024;
const MB = 1024 * KB;

export type AttachmentKind = "image" | "text" | "document";

/** A file ready to post with a message: `data` is base64 without a `data:` prefix. */
export type OutgoingAttachment = { name: string; mime: string; data: string };

/** What the answering laptop takes (GET /api/chat/status's `attachments`). */
export type AttachLimits = {
  images: boolean;
  documents: boolean;
  maxFiles: number;
  /** An image's size once scaled and encoded again. */
  maxImageBytes: number;
  maxTextBytes: number;
  maxDocumentBytes: number;
  /** Why images are off, such as a local model that reads no images. */
  note?: string;
};

/** The laptop's own limits, for a page that cannot ask them (Ranyar's Ask). */
export const DEFAULT_LIMITS: AttachLimits = {
  images: true, documents: true, maxFiles: 6, maxImageBytes: 2 * MB, maxTextBytes: 256 * KB, maxDocumentBytes: 10 * MB,
};

/** Status's `attachments` as limits; undefined when the laptop does not say (an older one takes none). */
export function limitsFromStatus(raw: unknown): AttachLimits | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const given = raw as Record<string, unknown>;
  const count = (key: string, fallback: number) => (typeof given[key] === "number" && given[key] > 0 ? given[key] : fallback);
  return {
    images: given.images === true,
    documents: given.documents === true,
    maxFiles: count("max_files", DEFAULT_LIMITS.maxFiles),
    maxImageBytes: count("max_image_bytes", DEFAULT_LIMITS.maxImageBytes),
    maxTextBytes: count("max_text_bytes", DEFAULT_LIMITS.maxTextBytes),
    maxDocumentBytes: count("max_document_bytes", DEFAULT_LIMITS.maxDocumentBytes),
    note: typeof given.note === "string" && given.note ? given.note : undefined,
  };
}

const IMAGE_TYPES: Record<string, string> = {
  png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", webp: "image/webp", gif: "image/gif",
};
const TEXT_EXTENSIONS = new Set([
  "txt", "text", "md", "markdown", "rst", "adoc", "csv", "tsv", "log", "json", "jsonl", "yaml", "yml", "toml", "ini",
  "cfg", "conf", "properties", "xml", "svg", "html", "htm", "css", "scss", "less", "js", "jsx", "mjs", "cjs", "ts",
  "tsx", "vue", "svelte", "py", "pyi", "ipynb", "go", "rs", "java", "kt", "kts", "scala", "swift", "c", "h", "cc",
  "cpp", "hpp", "cs", "rb", "php", "pl", "lua", "r", "dart", "sh", "bash", "zsh", "fish", "ps1", "bat", "sql",
  "graphql", "proto", "gradle", "tf", "tex", "diff", "patch",
]);
const TEXT_NAMES = new Set(["dockerfile", "makefile", "readme", "license", "changelog"]);
const TEXT_TYPES = new Set([
  "application/json", "application/xml", "application/yaml", "application/x-yaml", "application/toml",
  "application/javascript", "application/x-sh", "application/sql",
]);
/** The documents the laptop has readers for (imprint/chat_attachments.py); status says whether any is installed. */
const DOCUMENT_TYPES: Record<string, string> = {
  pdf: "application/pdf",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  pptx: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  xlsx: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  rtf: "application/rtf",
  epub: "application/epub+zip",
  doc: "application/msword",
  xls: "application/vnd.ms-excel",
  ppt: "application/vnd.ms-powerpoint",
  odt: "application/vnd.oasis.opendocument.text",
  ods: "application/vnd.oasis.opendocument.spreadsheet",
  odp: "application/vnd.oasis.opendocument.presentation",
};

const extension = (name: string) => (name.includes(".") ? name.split(".").pop()!.toLowerCase() : "");

/** What a file is to a message, by its name first (a browser calls a .ts file a video), then its type. */
export function kindOf(file: { name: string; type: string }): AttachmentKind | null {
  const ext = extension(file.name);
  if (IMAGE_TYPES[ext] || Object.values(IMAGE_TYPES).includes(file.type)) return "image";
  if (TEXT_EXTENSIONS.has(ext) || TEXT_NAMES.has(file.name.toLowerCase()) || TEXT_TYPES.has(file.type)) return "text";
  if (DOCUMENT_TYPES[ext] || Object.values(DOCUMENT_TYPES).includes(file.type)) return "document";
  return file.type.startsWith("text/") ? "text" : null;
}

/** The type a file is posted with: its own when it says what it is, else one from its name. */
export function mimeOf(file: { name: string; type: string }, kind: AttachmentKind): string {
  if (kind === "document") return DOCUMENT_TYPES[extension(file.name)] ?? file.type;
  if (kind === "image") return IMAGE_TYPES[extension(file.name)] ?? file.type;
  return file.type.startsWith("text/") || TEXT_TYPES.has(file.type) ? file.type : "text/plain";
}

/** The file picker's `accept`: images, text and code, and documents when the laptop takes them.
 * Images stay even when it takes none, so picking one says why it cannot go. */
export function acceptList(limits: AttachLimits): string {
  const images = Object.keys(IMAGE_TYPES).map((ext) => "." + ext).concat(Object.values(IMAGE_TYPES));
  const text = ["text/*", ...[...TEXT_EXTENSIONS].map((ext) => "." + ext)];
  const documents = limits.documents ? Object.keys(DOCUMENT_TYPES).map((ext) => "." + ext).concat(Object.values(DOCUMENT_TYPES)) : [];
  return [...new Set([...images, ...text, ...documents])].join(",");
}

export function formatBytes(bytes: number): string {
  if (bytes < KB) return `${bytes} B`;
  if (bytes < MB) return `${Math.round(bytes / KB)} KB`;
  return `${(bytes / MB).toFixed(bytes < 10 * MB ? 1 : 0).replace(/\.0$/, "")} MB`;
}

/** A whole request, its files in base64 and its text, stays under 16 MB; this leaves room for the text. */
export const MAX_FILES_IN_REQUEST = 16 * MB - 256 * KB;
/** What a file of this many bytes takes in the request, as base64. */
export const encodedBytes = (bytes: number) => Math.ceil(bytes / 3) * 4;

/** Why a file of this kind and size does not fit, or null when it does. */
export function tooLarge(kind: AttachmentKind, bytes: number, limits: AttachLimits): string | null {
  const max = kind === "image" ? limits.maxImageBytes : kind === "text" ? limits.maxTextBytes : limits.maxDocumentBytes;
  if (bytes <= max) return null;
  const what = kind === "image" ? "An image, once made smaller," : kind === "text" ? "A text file" : "A document";
  return `${what} can be up to ${formatBytes(max)}; this one is ${formatBytes(bytes)}.`;
}

/** What the box takes, for a file it refuses. */
export function acceptedKinds(limits: AttachLimits): string {
  const kinds = [limits.images && "images", "text and code files", limits.documents && "documents such as PDF, Word and Excel files"]
    .filter(Boolean);
  return `You can attach ${kinds.length > 1 ? `${kinds.slice(0, -1).join(", ")}, and ${kinds.at(-1)}` : kinds[0]}.`;
}

/** The longest side an image is sent with: larger ones only cost the model more. */
export const MAX_IMAGE_SIDE = 1568;
const JPEG_QUALITY = 0.85;

/** Whether any pixel lets what is behind it show. */
function transparent(context: CanvasRenderingContext2D, width: number, height: number): boolean {
  const { data } = context.getImageData(0, 0, width, height);
  for (let i = 3; i < data.length; i += 4) if (data[i] < 255) return true;
  return false;
}

/** An image at most MAX_IMAGE_SIDE on its long side, drawn again on a canvas:
 * JPEG, or PNG when it lets anything show through. A GIF keeps its first frame.
 * Drawing it again also drops what the file carried besides its pixels, such as where a photo was taken. */
export async function scaleImage(file: Blob): Promise<{ blob: Blob; mime: string; width: number; height: number }> {
  const bitmap = await createImageBitmap(file);
  try {
    const scale = Math.min(1, MAX_IMAGE_SIDE / Math.max(bitmap.width, bitmap.height));
    const width = Math.max(1, Math.round(bitmap.width * scale));
    const height = Math.max(1, Math.round(bitmap.height * scale));
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d", { willReadFrequently: true });
    if (!context) throw new Error("This browser cannot draw the image.");
    context.imageSmoothingQuality = "high";
    context.drawImage(bitmap, 0, 0, width, height);
    const png = file.type !== "image/jpeg" && transparent(context, width, height);
    const mime = png ? "image/png" : "image/jpeg";
    const blob = await new Promise<Blob>((resolve, reject) => canvas.toBlob(
      (made) => (made ? resolve(made) : reject(new Error("The image could not be encoded."))), mime, png ? undefined : JPEG_QUALITY));
    return { blob, mime, width, height };
  } finally {
    bitmap.close();
  }
}

/** The name an image is sent with once encoded again: its own, with the new type's extension. */
export function renamed(name: string, mime: string): string {
  const base = name.includes(".") ? name.slice(0, name.lastIndexOf(".")) : name;
  return `${base || "image"}.${mime === "image/png" ? "png" : "jpg"}`;
}

/** A file's bytes as base64, without the `data:` prefix. */
export function base64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const url = String(reader.result);
      resolve(url.slice(url.indexOf(",") + 1));
    };
    reader.onerror = () => reject(reader.error ?? new Error("The file could not be read."));
    reader.readAsDataURL(blob);
  });
}

/** An attachment sent from this page, shown from its own data until the laptop serves it. */
export const dataUrl = (attachment: OutgoingAttachment) => `data:${attachment.mime};base64,${attachment.data}`;
