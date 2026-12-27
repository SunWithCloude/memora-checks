// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { record } from "../src/ranked.js";

const dir = mkdtempSync(join(tmpdir(), "memora-record-"));
test.after(() => rmSync(dir, { recursive: true, force: true }));

async function saved(cases, retrieved) {
  const path = join(dir, "saved.jsonl");
  await record(path, cases, async () => retrieved);
  return readFileSync(path, "utf8").trimEnd().split("\n").map((line) => JSON.parse(line));
}

test("a single expected source is one ID", async () => {
  assert.deepEqual(await saved({ invoice: "billing" }, ["billing"]), [{ id: "invoice", relevant: ["billing"], retrieved: ["billing"] }]);
  assert.deepEqual(await saved(new Map([["invoice", 7]]), [7]), [{ id: "invoice", relevant: [7], retrieved: [7] }]);
});

test("lists, sets and gaps are saved as they are", async () => {
  assert.deepEqual(await saved({ q: ["a", 2] }, ["a", null, 2]), [{ id: "q", relevant: ["a", 2], retrieved: ["a", null, 2] }]);
  assert.deepEqual(await saved({ q: new Set(["a", "b"]) }, new Set(["b"])), [{ id: "q", relevant: ["a", "b"], retrieved: ["b"] }]);
  assert.deepEqual(await saved({ q: [] }, []), [{ id: "q", relevant: [], retrieved: [] }]);
  assert.deepEqual(await saved(["q"], ["a"]), [{ id: "q", retrieved: ["a"] }]);
});

test("a search that does not return IDs is refused before a file is written", async () => {
  const path = join(dir, "refused.jsonl");
  const refused = async (result, message) => {
    // The first question is fine, so nothing of a run that fails later is saved.
    const search = async (question) => (question === "invoice?" ? result : ["a"]);
    await assert.rejects(record(path, { "refund?": ["a"], "invoice?": ["b"] }, search), message);
    assert.equal(existsSync(path), false);
  };
  for (const result of ["billing", null, undefined, 7, { id: "billing" }])
    await refused(result, /^Error: question "invoice\?": retrieved must be a list of IDs$/);
  for (const result of [[{ id: "billing" }], [undefined], [""], [1.5], new Map([["billing", 1]])])
    await refused(result, /^Error: question "invoice\?": retrieved holds something that is not an ID$/);
  await refused([2 ** 60], /question "invoice\?": retrieved holds a number too large for JavaScript/);
});

test("expected sources that are not IDs are refused before a file is written", async () => {
  const path = join(dir, "refused.jsonl");
  const search = async () => ["a"];
  await assert.rejects(record(path, { q: { id: "a" } }, search), /question "q": relevant must be a list of IDs/);
  await assert.rejects(record(path, { q: null }, search), /question "q": relevant must be a list of IDs/);
  await assert.rejects(record(path, { q: ["a", null] }, search), /question "q": relevant holds something that is not an ID/);
  await assert.rejects(record(path, { q: "" }, search), /question "q": relevant holds something that is not an ID/);
  assert.equal(existsSync(path), false);
});
