import { cn } from "@/lib/utils";

/** The strip knows this device by its switches. Needs you also supplies its name. */
type MendDevice = { here: true } | { name: string; here?: boolean };

export function MendLine({ devices, className }: { devices?: MendDevice[]; className?: string }) {
  if (!devices) return null;
  const names = devices.map(device => device.here ? "this device" : device.name);
  const line = names.length
    ? `Mend decides for you on ${names.join(", ")}`
    : "No device's Mend decides for you: what waits stays with you";
  return (
    <p className={cn("min-w-0 break-words text-xs text-muted-foreground", className)}
      title={line}>{line}</p>
  );
}
