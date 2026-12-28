import { createContext, useContext, useEffect, useRef } from "react";
import type { ClaimRow, Run, Step } from "./api";

export interface LiveEvents {
  claim_updated: ClaimRow;
  step_added: Step;
  run_updated: Run;
  reload: Record<string, never>;
}

export type EventType = keyof LiveEvents;
export type Listener = (type: EventType, data: unknown) => void;
export type Status = "connecting" | "live" | "reconnecting";

export interface Live {
  status: Status;
  subscribe: (listener: Listener, since: number) => () => void;
}

export const LiveContext = createContext<Live | null>(null);

export const TYPES: EventType[] = [
  "claim_updated",
  "step_added",
  "run_updated",
  "reload",
];

function useLive(): Live {
  const live = useContext(LiveContext);
  if (!live) throw new Error("useLive needs a LiveProvider");
  return live;
}

export function useLiveStatus(): Status {
  return useLive().status;
}

/** The time to pass as `since`, taken just before a page loads its data. */
export function now(): number {
  return performance.now();
}

/** Calls the latest handlers for each live event received since the page began
 * loading, including any that arrived before the page subscribed. */
export function useLiveEvents(
  since: number,
  handlers: { [T in EventType]?: (data: LiveEvents[T]) => void },
) {
  const { subscribe } = useLive();
  const latest = useRef(handlers);
  useEffect(() => {
    latest.current = handlers;
  });
  useEffect(
    () =>
      subscribe((type, data) => {
        const handler = latest.current[type] as
          ((data: unknown) => void) | undefined;
        handler?.(data);
      }, since),
    [subscribe, since],
  );
}
