"use client"

import * as React from "react"
import { Combobox as ComboboxPrimitive } from "@base-ui/react/combobox"
import { CheckIcon, ChevronDownIcon, SearchIcon } from "lucide-react"
import { cn } from "@/lib/utils"
import { usePortalContainer } from "@/components/ui/portal-container"
import { selectTriggerClassName } from "@/components/ui/select"

/** One choice of a SearchSelect. */
export type SearchSelectItem = {
  value: string
  label: string
  /** Muted text such as a count or author. The search finds it too. */
  detail?: string
  detailTitle?: string
  /** The heading the item is listed under; neighbouring items of one group share it. */
  group?: string
  disabled?: boolean
}

type TriggerProps = Omit<React.ComponentProps<"button">, "value" | "defaultValue" | "onChange" | "children" | "type" | "ref">

export type SearchSelectProps = TriggerProps & {
  items: readonly SearchSelectItem[]
  /** The chosen item's value; null shows the placeholder. */
  value: string | null
  onValueChange: (value: string) => void
  /** Refresh choices when the picker opens, including from the keyboard. */
  onOpen?: () => void
  /** A custom button with its own contents for a compact toolbar. */
  renderTrigger?: React.ReactElement
  /** Give longer details a line of their own under the label. */
  detailBelow?: boolean
  /** Listed above the others whatever is typed, such as "All projects". */
  pinned?: readonly SearchSelectItem[]
  /** What the trigger says while nothing is chosen. */
  placeholder?: string
  /** The search box's placeholder and name, such as "Find a project". */
  searchPlaceholder?: string
  /** What the list says when nothing is left to show. */
  empty?: string
  size?: "sm" | "default"
  /** Shown before the chosen item's label in the trigger. */
  icon?: React.ReactNode
}

/** Case and accents do not count: "Ecole" finds "École". */
function fold(text: string) {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase()
}

/** Where `query` is in `text`, in `text`'s own characters, or null. */
function matchIn(text: string, query: string): [number, number] | null {
  if (!query) return null
  let folded = ""
  const starts: number[] = []
  const chars = Array.from(text)
  let at = 0
  for (const char of chars) {
    const part = fold(char)
    for (let i = 0; i < part.length; i++) starts.push(at)
    folded += part
    at += char.length
  }
  const found = folded.indexOf(query)
  if (found < 0) return null
  const end = found + query.length
  return [starts[found], end < starts.length ? starts[end] : text.length]
}

function Highlighted({ text, query }: { text: string; query: string }) {
  const range = matchIn(text, query)
  if (!range) return <>{text}</>
  const [start, end] = range
  return (
    <>
      {text.slice(0, start)}
      <mark className="bg-transparent font-semibold text-inherit">{text.slice(start, end)}</mark>
      {text.slice(end)}
    </>
  )
}

const NONE: readonly SearchSelectItem[] = []

/** A touch screen, or Ranyar on any screen, gets the sheet. */
function wantsSheet() {
  return window.matchMedia("(pointer: coarse)").matches || document.documentElement.dataset.satellite !== undefined
}

/** The sheet keeps to the top of the screen, where the on-screen keyboard leaves it in view. */
const SHEET_POSITION: React.CSSProperties = {
  position: "fixed",
  top: "max(0.75rem, env(safe-area-inset-top))",
  left: 0,
  right: 0,
  bottom: "auto",
  marginInline: "auto",
  width: "min(32rem, calc(100vw - 1rem))",
  transform: "none",
}

/** A picker for a list that comes from data, such as projects or
 * workspaces: the trigger looks like a SelectTrigger, and it opens a popup
 * with a search box. On a touch screen the popup is a sheet at the top. */
function SearchSelect({
  items,
  value,
  onValueChange,
  onOpen,
  renderTrigger,
  detailBelow,
  pinned = NONE,
  placeholder = "Choose",
  searchPlaceholder = "Find",
  empty,
  size = "default",
  icon,
  className,
  disabled,
  ...trigger
}: SearchSelectProps) {
  const [open, setOpen] = React.useState(false)
  const [sheet, setSheet] = React.useState(false)
  const [query, setQuery] = React.useState("")
  const highlighted = React.useRef<string | undefined>(undefined)
  // Letters typed on the closed trigger, for the search box once it has focus.
  const typed = React.useRef("")
  const container = usePortalContainer()

  const all = React.useMemo(() => [...pinned, ...items], [pinned, items])
  const byValue = React.useMemo(() => new Map(all.map((item) => [item.value, item])), [all])
  const folded = fold(query.trim())
  const matches = React.useMemo(
    () => (folded ? items.filter((item) => fold(item.label).includes(folded) || (item.detail !== undefined && fold(item.detail).includes(folded))) : items),
    [items, folded]
  )
  const values = React.useMemo(() => all.map((item) => item.value), [all])
  const shown = React.useMemo(() => [...pinned, ...matches].map((item) => item.value), [pinned, matches])
  const selected = value === null ? undefined : byValue.get(value)

  const changeOpen = (next: boolean) => {
    if (next) {
      onOpen?.()
      setSheet(wantsSheet())
      highlighted.current = undefined
    } else {
      typed.current = ""
    }
    setOpen(next)
  }
  const choose = (next: string | null) => {
    if (next !== null && next !== value) onValueChange(next)
  }

  // Rows of one group, in the order given, each under its heading.
  const sections: { group?: string; rows: SearchSelectItem[] }[] = []
  for (const item of matches) {
    const last = sections[sections.length - 1]
    if (last && last.group === item.group) last.rows.push(item)
    else sections.push({ group: item.group, rows: [item] })
  }

  const row = (item: SearchSelectItem) => (
    <ComboboxPrimitive.Item
      key={item.value}
      value={item.value}
      disabled={item.disabled}
      data-slot="search-select-item"
      className={cn(
        "relative flex w-full cursor-default rounded-md py-1.5 pr-8 pl-2 text-sm outline-hidden select-none data-disabled:pointer-events-none data-disabled:opacity-50 data-highlighted:bg-accent data-highlighted:text-accent-foreground data-selected:font-medium group-data-sheet/search-select:min-h-11",
        detailBelow ? "flex-col justify-center" : "items-center gap-2"
      )}
    >
      <span className={cn("line-clamp-2 min-w-0 break-words", !detailBelow && "flex-1")}>
        <Highlighted text={item.label} query={folded} />
      </span>
      {item.detail && (
        <>
          {" "}
          <span title={item.detailTitle} className={cn("text-xs font-normal text-muted-foreground tabular-nums",
            detailBelow ? "break-words" : "max-w-[45%] shrink-0 truncate")}>
            <Highlighted text={item.detail} query={folded} />
          </span>
        </>
      )}
      <ComboboxPrimitive.ItemIndicator className="pointer-events-none absolute top-1/2 right-2 flex size-4 -translate-y-1/2 items-center justify-center">
        <CheckIcon className="size-4" />
      </ComboboxPrimitive.ItemIndicator>
    </ComboboxPrimitive.Item>
  )

  const nothing = matches.length === 0
  const emptyText = empty ?? (query.trim() ? `Nothing matches “${query.trim()}”` : "Nothing to choose from")

  return (
    <ComboboxPrimitive.Root<string>
      items={values}
      filteredItems={shown}
      value={value}
      onValueChange={choose}
      inputValue={query}
      onInputValueChange={(next) => setQuery(next)}
      open={open}
      onOpenChange={changeOpen}
      onItemHighlighted={(next) => { highlighted.current = next }}
      itemToStringLabel={(next) => byValue.get(next)?.label ?? next}
      disabled={disabled}
      modal={sheet}
    >
      <ComboboxPrimitive.Trigger
        render={renderTrigger}
        data-slot="select-trigger"
        data-size={size}
        className={cn(!renderTrigger && selectTriggerClassName, className)}
        {...trigger}
        onKeyDown={(event) => {
          // Escape before focus reaches the search box, as on a busy device: Base UI closes the picker from the
          // search box only, so the key would reach a sheet or dialog around it and close that too.
          if (event.key === "Escape" && open) {
            event.preventBaseUIHandler()
            event.stopPropagation()
            changeOpen(false)
            return
          }
          // A letter typed on the trigger starts the search with it.
          if (event.key.length !== 1 || event.key === " " || event.ctrlKey || event.metaKey || event.altKey) return
          event.preventBaseUIHandler()
          event.preventDefault()
          typed.current += event.key
          if (!open) changeOpen(true)
        }}
      >
        {!renderTrigger && <>
          {icon}
          <span data-slot="select-value" className="flex min-w-0 flex-1 text-left">
            <span className="truncate">{selected?.label ?? (value || placeholder)}</span>
          </span>
          <ChevronDownIcon aria-hidden className="pointer-events-none size-4 text-muted-foreground" />
        </>}
      </ComboboxPrimitive.Trigger>
      <ComboboxPrimitive.Portal container={container ?? undefined}>
        {sheet && (
          <ComboboxPrimitive.Backdrop className="fixed inset-0 z-50 bg-black/10 duration-100 supports-backdrop-filter:backdrop-blur-xs data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0 dark:bg-black/50" />
        )}
        <ComboboxPrimitive.Positioner
          side="bottom"
          align="start"
          sideOffset={4}
          positionMethod={sheet ? "fixed" : "absolute"}
          className="isolate z-50"
          style={sheet ? SHEET_POSITION : undefined}
        >
          <ComboboxPrimitive.Popup
            data-slot="search-select-content"
            data-sheet={sheet ? "" : undefined}
            // Closing, it fades out: hidden from assistive technology meanwhile, so it is not found twice.
            aria-hidden={open ? undefined : true}
            className={cn(
              "group/search-select relative isolate z-50 flex flex-col overflow-hidden rounded-lg bg-popover text-popover-foreground shadow-md ring-1 ring-foreground/10 outline-none duration-100 data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0",
              sheet
                ? "w-full rounded-xl shadow-lg data-open:slide-in-from-top-4"
                : "max-h-[min(var(--available-height),26rem)] w-max max-w-[min(22rem,calc(100vw-1rem))] min-w-[max(var(--anchor-width),14rem)] origin-(--transform-origin) data-[side=bottom]:slide-in-from-top-2 data-[side=top]:slide-in-from-bottom-2 data-open:zoom-in-95 data-closed:zoom-out-95"
            )}
          >
            <label className="flex shrink-0 items-center gap-2 border-b border-border px-2.5 group-data-sheet/search-select:px-3">
              <SearchIcon aria-hidden className="size-4 shrink-0 text-muted-foreground" />
              <ComboboxPrimitive.Input
                aria-label={searchPlaceholder}
                placeholder={searchPlaceholder}
                autoComplete="off"
                spellCheck={false}
                enterKeyHint="go"
                className="h-9 min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground group-data-sheet/search-select:h-11 group-data-sheet/search-select:text-base"
                onFocus={(event) => {
                  // As if typed here: the search filters, and the highlight goes as it does for typing.
                  const text = typed.current
                  typed.current = ""
                  if (!text) return
                  const input = event.currentTarget
                  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set?.call(input, input.value + text)
                  input.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText", data: text }))
                }}
                onKeyDown={(event) => {
                  // Typed and Enter with no row picked: the first that matches.
                  if (event.key !== "Enter" || highlighted.current !== undefined || !folded) return
                  const first = matches.find((item) => !item.disabled)
                  if (!first) return
                  event.preventBaseUIHandler()
                  event.preventDefault()
                  choose(first.value)
                  setOpen(false)
                }}
              />
            </label>
            <ComboboxPrimitive.List
              className={cn(
                "min-h-0 flex-1 overflow-y-auto overscroll-contain p-1 empty:hidden",
                sheet ? "max-h-[max(9rem,calc(50dvh-5rem))]" : "max-h-80"
              )}
            >
              {pinned.map(row)}
              {pinned.length > 0 && !nothing && <ComboboxPrimitive.Separator className="pointer-events-none -mx-1 my-1 h-px bg-border" />}
              {sections.map((section, i) =>
                section.group ? (
                  <ComboboxPrimitive.Group key={`${section.group}-${i}`}>
                    <ComboboxPrimitive.GroupLabel className="px-2 pt-2 pb-1 text-xs font-medium text-muted-foreground">
                      {section.group}
                    </ComboboxPrimitive.GroupLabel>
                    {section.rows.map(row)}
                  </ComboboxPrimitive.Group>
                ) : (
                  <React.Fragment key={`rows-${i}`}>{section.rows.map(row)}</React.Fragment>
                )
              )}
            </ComboboxPrimitive.List>
            <div role="status" aria-live="polite" className="shrink-0 px-3 text-sm text-muted-foreground">
              {nothing ? <p className="py-4 text-center">{emptyText}</p> : null}
            </div>
          </ComboboxPrimitive.Popup>
        </ComboboxPrimitive.Positioner>
      </ComboboxPrimitive.Portal>
    </ComboboxPrimitive.Root>
  )
}

export { SearchSelect }
