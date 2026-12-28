// The hi language pack. It must not import from the registry (or anything else in the main
// bundle): the app awaits this chunk before its first render, so a cycle would never resolve.
import type { LocalePack } from "../registry";
import { hi } from "../strings/hi";

const pack: LocalePack = { strings: hi };
export default pack;
