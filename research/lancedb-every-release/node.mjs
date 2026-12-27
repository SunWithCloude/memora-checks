// The same 300 questions with the Node package, one release per run.
// npm i @lancedb/lancedb@0.22.3 apache-arrow@18.1.0 && node node.mjs work/built/squad-en
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import * as lancedb from "@lancedb/lancedb";

const read = (name) => readFileSync(join(process.argv[2], name), "utf8").trim().split("\n").map((l) => JSON.parse(l));
const db = await lancedb.connect(mkdtempSync(join(tmpdir(), "lance-")));
const table = await db.createTable("t", read("docs.jsonl"));
await table.createIndex("text", { config: lancedb.Index.fts() });

const questions = read("questions.jsonl");
let found = 0;
for (const { question, relevant } of questions) {
  const rows = await table.search(question, "fts").limit(10).toArray();
  if (rows.slice(0, 5).some((row) => relevant.includes(row.id))) found++;
}
console.log(`${found} of ${questions.length}`);
