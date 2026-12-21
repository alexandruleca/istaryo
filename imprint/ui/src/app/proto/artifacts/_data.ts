// Invented data for the T-crd1q Artifacts prototypes: projects, agents,
// visitors and Artifacts are made up; only "You" is the person (Alex).
import type { ArtifactAuthor, ArtifactCard } from "@/lib/api";

const NOW = Math.floor(Date.now() / 1000);
const H = 3600, D = 86400;
export const ago = (seconds: number) => NOW - seconds;

const agent = (name: string, device_name = "Studio PC"): ArtifactAuthor => ({ kind: "agent", name, device_name });
const you: ArtifactAuthor = { kind: "user" };

const card = (c: Partial<ArtifactCard> & Pick<ArtifactCard, "id" | "title" | "kind" | "description">): ArtifactCard => ({
  project: null, tags: [], pinned: false, created_at: ago(10 * D), updated_at: ago(D), number: 1, latest: `${c.id}-v${c.number ?? 1}`,
  by: agent("Quillfox"), created_by: agent("Quillfox"), thumbnail: true, link: "", ...c,
});

/** The library, pinned first and then the newest, as the desktop sorts it. */
export const CARDS: ArtifactCard[] = [
  card({ id: "A-w3e7r", kind: "page", title: "Weekly metrics: bookings and refunds", pinned: true, number: 12, updated_at: ago(20 * H),
    latest_note: "Week 51 numbers", project: "tidewater-web", by: agent("Ledgerwise"),
    description: "Bookings, conversion and refunds for the week, with channels and top cities. Updated every Monday." }),
  card({ id: "A-r7k2m", kind: "deck", title: "Tidewater Q1 roadmap review", number: 4, updated_at: ago(2 * H), comments_open: 3, links_live: 1,
    latest_note: "Funnel slide with December numbers", project: "tidewater-web",
    description: "Eight slides for the product review on 14 January: Q4 numbers, the funnel, three bets, timeline and risks." }),
  card({ id: "A-n9u2f", kind: "deck", title: "Onboarding interviews: what we heard", number: 1, updated_at: ago(4 * H), thumbnail: false, latest_note: "",
    project: "fieldnotes-android",
    description: "Twelve interviews with new Fieldnotes users, grouped into five themes with quotes. Use it to pick the next onboarding fixes." }),
  card({ id: "A-c4n8p", kind: "canvas", title: "Checkout redesign: six screens", number: 3, updated_at: ago(5 * H), comments_open: 2,
    latest_note: "Apple Pay on the review screen", project: "tidewater-app", by: agent("Pixelsmith"),
    description: "The two-step checkout on a phone: stay, guest and payment, review, booked and a declined card. Play it from Your stay." }),
  card({ id: "A-p2q9w", kind: "page", title: "Pricing page: three tiers", number: 2, updated_at: ago(D + 3 * H), comments_open: 1, links_live: 2,
    latest_note: "Yearly toggle and a Most teams badge", project: "lumen-site",
    description: "Starter, Team and Business with a monthly or yearly price, and the questions people ask before buying." }),
  card({ id: "A-g5v1x", kind: "diagram", title: "Booking service: request path", number: 5, updated_at: ago(2 * D + 4 * H),
    latest_note: "Queue between bookings and email", project: "orchard-api", by: agent("Mapwright"),
    description: "How a booking travels from the apps through the gateway to payments, the database and the email worker." }),
  card({ id: "A-d6t3h", kind: "document", title: "Incident 12 Dec: duplicate payment retries", number: 1, updated_at: ago(3 * D + 6 * H),
    project: "orchard-api", by: agent("Ledgerwise", "Build server"),
    description: "What happened when retries charged 37 guests twice, the timeline, the root cause and three fixes." }),
  card({ id: "A-i8z4c", kind: "image", title: "App icon explorations", number: 2, updated_at: ago(4 * D + 2 * H),
    latest_note: "Six directions, larger", project: "fieldnotes-android", by: you, created_by: you,
    description: "Six directions for the Fieldnotes icon: leaf, notebook, loop, letter, lines and drops." }),
  card({ id: "A-s1y6b", kind: "document", title: "API style guide", number: 3, updated_at: ago(9 * D), thumbnail: false,
    latest_note: "Errors section", project: "orchard-api", by: agent("Mapwright"),
    description: "How Orchard's public endpoints name resources, page through lists and report errors, with examples to copy." }),
];

const find = (id: string) => CARDS.find((c) => c.id === id)!;
export const DECK = find("A-r7k2m");
export const CANVAS = find("A-c4n8p");
export const PAGE = find("A-p2q9w");

export const KIND_FILTERS: { kind: string; label: string }[] = [
  { kind: "", label: "All" }, { kind: "deck", label: "Decks" }, { kind: "canvas", label: "Canvases" }, { kind: "page", label: "Pages" },
  { kind: "document", label: "Documents" }, { kind: "diagram", label: "Diagrams" }, { kind: "image", label: "Images" },
];
export const kindCount = (kind: string) => (kind ? CARDS.filter((c) => c.kind === kind).length : CARDS.length);

export const SLIDES = ["Title", "Where we are", "Where bookings drop off", "Three bets for Q1", "Checkout in two steps", "Timeline", "Risks",
  "What we need"];
export const SHOWN_SLIDE = 3;
export const SLIDE_NOTE = "Lead with the Room page to Checkout step: of the 38% who open a room, half leave before checkout starts.\n\n"
  + "December includes the holiday spike, so compare it with last December, not with November.";

export type Version = {
  id: string; number: number; note: string; at: number; by: ArtifactAuthor; task?: string; files: number; size: string;
  latest?: boolean; kept?: boolean; shared?: boolean;
};
export const DECK_VERSIONS: Version[] = [
  { id: "A-r7k2m-v4", number: 4, note: "Funnel slide with December numbers", at: ago(2 * H), by: agent("Quillfox"), task: "T-q1rd4", files: 10,
    size: "1.4 MB", latest: true, shared: true },
  { id: "A-r7k2m-v3", number: 3, note: "Risks slide, and a timeline that starts in February", at: ago(D + 2 * H), by: agent("Quillfox"),
    task: "T-q1rd4", files: 10, size: "1.3 MB" },
  { id: "A-r7k2m-v2", number: 2, note: "Speaker notes for every slide", at: ago(3 * D), by: agent("Quillfox"), files: 9, size: "1.1 MB", kept: true },
  { id: "A-r7k2m-v1", number: 1, note: "First draft from the planning notes", at: ago(4 * D), by: agent("Quillfox", "Travel laptop"), files: 8,
    size: "0.9 MB" },
];

export type Comment = {
  id: string; label: number; author: { kind: "user" } | { kind: "visitor"; name: string }; number: number; at: number; text: string;
  where?: string; state: "open" | "resolved"; addressed?: number; resolvedAt?: number;
  /** Where its pin sits on the slide or page, in percent; none for a Comment on the whole Artifact. */
  pin?: { x: number; y: number };
};
export const DECK_COMMENTS: Comment[] = [
  { id: "c1", label: 1, author: { kind: "user" }, number: 4, at: ago(90 * 60), state: "open", pin: { x: 37, y: 60 },
    text: "Show Room page → Checkout as a share of Results, not of Search. 38% reads like a win." },
  { id: "c2", label: 2, author: { kind: "visitor", name: "Mara Lindqvist" }, number: 4, at: ago(50 * 60), state: "open", pin: { x: 58, y: 40 },
    text: "Could we put last year's Q1 behind each bar as a faint line? The board will ask." },
  { id: "c3", label: 3, author: { kind: "user" }, number: 3, at: ago(D + H), state: "open", addressed: 4,
    where: "From v3, its spot found again here", text: "Timeline: the payments move can't start before 3 February." },
  { id: "c4", label: 4, author: { kind: "visitor", name: "Tomás Herrera" }, number: 2, at: ago(3 * D), state: "resolved", resolvedAt: ago(2 * D),
    where: "On v2; its spot is not in v4", text: "Speaker notes on slide 2 are longer than the talk." },
];
export const PAGE_COMMENTS: Comment[] = [
  { id: "p1", label: 1, author: { kind: "visitor", name: "Tomás Herrera" }, number: 2, at: ago(5 * H), state: "open", pin: { x: 47, y: 76 },
    text: "Under €12 say \"billed yearly\": people will read it as the monthly price." },
  { id: "p2", label: 2, author: { kind: "user" }, number: 1, at: ago(2 * D), state: "resolved", resolvedAt: ago(D + 3 * H), addressed: 2,
    where: "On the whole Artifact", text: "Add a yearly toggle and say how much it saves." },
];

export const CANVAS_COMMENTS: Comment[] = [
  { id: "k1", label: 1, author: { kind: "user" }, number: 3, at: ago(3 * H), state: "open", pin: { x: 50, y: 40 },
    text: "Review and pay: put Apple Pay below the card button, most guests pay by card." },
  { id: "k2", label: 2, author: { kind: "visitor", name: "Mara Lindqvist" }, number: 3, at: ago(H + 20 * 60), state: "open",
    text: "Can guests skip the phone number? The hotel only needs an email." },
];

export type Screen = { id: string; title: string; x: number; y: number };
export const SCREENS: Screen[] = [
  { id: "cart", title: "Your stay", x: 0, y: 0 }, { id: "details", title: "Guest and payment", x: 470, y: 0 },
  { id: "payment", title: "Card details", x: 940, y: 0 }, { id: "review", title: "Review and pay", x: 1410, y: 0 },
  { id: "done", title: "Booked", x: 1880, y: 0 }, { id: "declined", title: "Card declined", x: 1410, y: 1200 },
];
export const SCREEN_W = 390, SCREEN_H = 844;
export const PICKED_SCREEN = "review";
export const BOARD_NOTE = { x: 1880, y: 1200, text: "Ask Mara whether guests can skip the phone number on the hotel's side." };

/** The sidebar's running sessions, invented. */
export const RUNNING = [
  { key: "r1", title: "Retry payments once per booking", device: "Studio PC", waiting: false },
  { key: "r2", title: "Pricing page copy", device: "Travel laptop", waiting: true },
];
export const CHAT_TITLES = ["Q1 roadmap: what to cut", "Funnel numbers for December", "Icon feedback from the team"];
