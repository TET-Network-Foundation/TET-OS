// What the page does, from a command line, with the page's own code (for tests and for a contact who
// prefers a terminal):
//
//   node countersign_cli.mjs <hand-over folder> <key file: 12 words>   writes <folder>/countersigned.json
//   node countersign_cli.mjs --pin <key file>                          prints the key's two key ids
//
// Exit 0 when written, 1 when refused (the reason on stderr), 2 on a usage error.
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { loadPage } from "./load_page.mjs";

const args = process.argv.slice(2);
if (args.length !== 2) {
  console.error("usage: node countersign_cli.mjs <folder> <key file> | --pin <key file>");
  process.exit(2);
}
const { C, pqc, WORDS } = await loadPage();
try {
  const key = await C.keyFromPhrase(readFileSync(args[1], "utf8"), WORDS, pqc);
  if (args[0] === "--pin") {
    process.stdout.write(key.pin.join("\n") + "\n");
  } else {
    const f = (n) => readFileSync(join(args[0], n));
    const chain = C.parseChain(f("chain.json").toString("utf8"));
    const already = readdirSync(args[0]).filter((n) => /^countersigned.*\.json$/i.test(n)).map((n) => f(n).toString("utf8"));
    const text = await C.countersign(new Uint8Array(f("record.bin")), f("sig-operator.json").toString("utf8"), chain, key, pqc, already);
    writeFileSync(join(args[0], "countersigned.json"), text, { flag: "wx" });
  }
} catch (e) {
  console.error(e instanceof C.Refused ? e.message : `not written: ${e.code ?? e.message}`);
  process.exit(1);
}
