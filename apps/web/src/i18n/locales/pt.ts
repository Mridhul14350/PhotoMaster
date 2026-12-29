// The pt language pack. It must not import from the registry (or anything else in the main
// bundle): the app awaits this chunk before its first render, so a cycle would never resolve.
import type { LocalePack } from "../registry";
import { pt } from "../strings/pt";

const pack: LocalePack = { strings: pt };
export default pack;
