import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  LiveContext,
  TYPES,
  now,
  type EventType,
  type Listener,
  type Status,
} from "./live";

const RECENT = 500;
const SILENCE_MS = 35_000;
const RETRY_MS = 2_000;

interface Received {
  at: number;
  type: EventType;
  data: unknown;
}

/** One EventSource for the whole dashboard. The browser reconnects by itself and
 * sends the last event id, so the backend resends anything missed. Recent events
 * are kept so a page that subscribes after loading still sees what arrived since
 * it began loading. */
export function LiveProvider({ children }: Readonly<{ children: ReactNode }>) {
  const [status, setStatus] = useState<Status>("connecting");
  const listeners = useRef(new Set<Listener>());
  const recent = useRef<Received[]>([]);
  const [live] = useState(() => ({
    subscribe: (listener: Listener, since: number) => {
      for (const event of recent.current) {
        if (event.at >= since) listener(event.type, event.data);
      }
      listeners.current.add(listener);
      return () => {
        listeners.current.delete(listener);
      };
    },
  }));

  useEffect(() => {
    const send = (type: EventType, data: unknown) => {
      recent.current = [
        ...recent.current.slice(1 - RECENT),
        { at: now(), type, data },
      ];
      for (const listener of listeners.current) listener(type, data);
    };
    let source: EventSource;
    let watchdog: ReturnType<typeof setTimeout>;
    const connect = () => {
      source = new EventSource("/api/events");
      source.onopen = () => {
        setStatus("live");
        if (stale) {
          stale = false;
          send("reload", {});
        }
      };
      source.onerror = () => {
        setStatus("reconnecting");
        // The browser retries a dropped stream by itself, but gives up for good
        // on an error response, such as a proxy's while the backend is down.
        if (source.readyState === EventSource.CLOSED) {
          clearTimeout(watchdog);
          watchdog = setTimeout(reconnect, RETRY_MS);
        }
      };
      for (const type of TYPES) {
        source.addEventListener(type, (event: MessageEvent<string>) => {
          alive();
          send(type, JSON.parse(event.data));
        });
      }
      source.addEventListener("ping", () => {
        alive();
      });
      alive();
    };
    // A new connection starts from now, so once it opens the pages reload what
    // they show.
    let stale = false;
    const reconnect = () => {
      source.close();
      setStatus("reconnecting");
      stale = true;
      connect();
    };
    // A connection that goes quiet past the backend's pings may be dead behind a
    // proxy, so it is replaced.
    const alive = () => {
      clearTimeout(watchdog);
      watchdog = setTimeout(reconnect, SILENCE_MS);
    };
    connect();
    return () => {
      clearTimeout(watchdog);
      source.close();
    };
  }, []);

  return (
    <LiveContext value={{ status, subscribe: live.subscribe }}>
      {children}
    </LiveContext>
  );
}
