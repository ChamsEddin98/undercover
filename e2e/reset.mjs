// Deletes the end-to-end tests' database, so their backend starts from data/.
import { rmSync } from "node:fs";

rmSync(new URL("e2e.db", import.meta.url), { force: true });
