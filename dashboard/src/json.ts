export type JsonScalar = string | number | boolean | null;
export type Json = JsonScalar | Json[] | JsonObject;
// An interface, because a recursive Record type collapses to `any`.
export interface JsonObject {
  [key: string]: Json;
}
export type JsonContainer = Json[] | JsonObject;

/** Parse text as a JSON object or array, or return undefined. */
export function parseJson(text: string): JsonContainer | undefined {
  const start = text.trimStart()[0];
  if (start !== "{" && start !== "[") return undefined;
  try {
    const value: unknown = JSON.parse(text);
    return typeof value === "object" && value !== null
      ? (value as JsonContainer)
      : undefined;
  } catch {
    return undefined;
  }
}
