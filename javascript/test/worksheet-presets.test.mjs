// SPDX-License-Identifier: Apache-2.0
// Run with node --test javascript/test/worksheet-presets.test.mjs. No network, browser or dependencies required.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const html = readFileSync(new URL("../../examples/two-updates/review.html", import.meta.url), "utf8");
assert.equal(html, readFileSync(new URL("../../docs/try/index.html", import.meta.url), "utf8"));
assert.ok(html.includes("connect-src 'none'"));
const script = html.split("<script>")[1].split("</script>")[0];
const origin = "https://danielfullsite.github.io", pathname = "/memora-checks/try/";
const cases = {
  neighbors:[10,"Q01"], passages:[2,"setup"], memory:[3,"project-rule"],
  revision:[1,"birch-hold"], documents:[3,"manual-index"], pdf:[5,"equation"],
  languages:[2,"hi-eligibility"], coverage:[3,"coverage"],
  hybrid:[5,"description"], ranking:[3,"preference"]
};

function openExample(hash) {
  let copied, blob;
  const node = () => ({
    value:"", style:{}, dataset:{}, parentNode:{}, files:[], children:[], setAttribute(){}, focus(){},
    append(...children){ this.children.push(...children); },
    replaceChildren(...children){ this.children=children; }, click(){}, remove(){}
  });
  const ui = Object.fromEntries([...html.matchAll(/id="(\w+)"/g)].map(m=>[m[1],node()]));
  const document = {getElementById:id=>ui[id],createElement:node,body:node(),documentElement:{}};
  const context = vm.createContext({
    document, location:{origin,pathname,hash,search:"?private=do-not-copy"},
    navigator:{language:"en",clipboard:{writeText:text=>{copied=text;}}},
    Option:class {}, Blob, TextDecoder, setTimeout(){},
    URL:{createObjectURL:b=>{blob=b;return "blob:example";}}
  });
  const read=code=>vm.runInContext(code,context);
  read(script);
  return {ui,read, async link(){await ui.shareDemo.onclick(); return copied;},
    async download(){return JSON.parse(await blob.text());}};
}

for (const lang of ["es","en"]) {
  for (const [slug,[k,id]] of Object.entries(cases)) {
    const hash = "#" + lang + "/" + slug;
    const {ui,read,link,download}=openExample(hash);
    assert.equal(read("language"),lang);
    assert.equal(read("presets[selected].slug"),slug);
    assert.equal(read("data.k"),k);
    assert.equal(ui.k.value,String(k));
    assert.equal(read("losses(data.pairs[0])"),1);
    assert.equal(read("data.pairs[0].worse[0].id"),id);
    assert.equal(read("data.pairs[0].better.length"),1);
    assert.equal(read("data.pairs[0].recall_before === data.pairs[0].recall_after"),true);
    assert.equal(await link(),origin+pathname+hash);
    ui.steps.children[0].onclick();
    assert.equal(read("step"),2);
    assert.equal(read("losses(data.pairs[1]) + losses(data.fixed)"),0);
    assert.equal(read("describe(data,2).find(row=>row.regained).id"),id);
    ui.receipt.onclick();
    assert.equal((await download()).source,"simulation");
    ui.scenario.value="0";
    ui.scenario.onchange();
    assert.equal(read("data.k"),3);
    assert.equal(await link(),origin+pathname+"#"+lang);
  }
}
for (const hash of ["","#en","#es","#es/unknown","#en/pdf?private=xyz"]) {
  const {read,link}=openExample(hash);
  assert.equal(read("selected"),0);
  assert.equal(await link(),origin+pathname+(hash.startsWith("#es")?"#es":"#en"));
}

const {ui,read,link,download}=openExample("#en/pdf");
ui.es.onclick();
assert.equal(await link(),origin+pathname+"#es/pdf");
ui.one.onclick();
for (const [key,value] of Object.entries({approved:"D2",before:"D2 D1 D3",after:"D1 D3 D2",k:"2"})) {
  ui[key].value=value;
}
ui.confirm.checked=true;
await ui.compare.onclick();
assert.equal(ui.err.textContent,"");
assert.equal(read("selected"),-1);
assert.equal(read("losses(data.pairs[0])"),1);
assert.equal(await link(),origin+pathname+"#es");
ui.keep.onclick();
assert.equal((await download()).previous[0].retrieved[2],"D2");
console.log("Preset links, cutoffs, recoveries and local sharing OK");
