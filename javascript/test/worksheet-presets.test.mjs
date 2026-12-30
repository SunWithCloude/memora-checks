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
    value:"", style:{}, dataset:{}, parentNode:{}, files:[], children:[], setAttribute(){},
    focus(){ document.activeElement=this; },
    append(...children){ this.children.push(...children); },
    replaceChildren(...children){ this.children=children; }, click(){}, remove(){}
  });
  const ui = Object.fromEntries([...html.matchAll(/id="(\w+)"/g)].map(m=>[m[1],node()]));
  // Clearing a file input in the browser also empties its FileList.
  Object.defineProperty(ui.resume,"value",{set(value){ if (value==="") this.files=[]; }});
  const document = {getElementById:id=>ui[id],createElement:node,body:node(),documentElement:{}};
  const context = vm.createContext({
    document, location:{origin,pathname,hash,search:"?private=do-not-copy"},
    navigator:{language:"en",clipboard:{writeText:text=>{copied=text;}}},
    Option:class {}, Blob, TextDecoder, setTimeout(){},
    URL:{createObjectURL:b=>{blob=b;return "blob:example";}}
  });
  const read=code=>vm.runInContext(code,context);
  read(script);
  return {ui,read,document, async link(){await ui.shareDemo.onclick(); return copied;},
    async download(){return JSON.parse(await blob.text());}};
}

// A reader following the main link should land on the form, not the sample.
for (const name of ["README.md","README.es.md","README.pt-BR.md","README.ja.md","README.zh-CN.md"]) {
  const readme = readFileSync(new URL("../../"+name, import.meta.url), "utf8");
  const lang = name==="README.es.md" ? "es" : "en";
  const links = [...readme.matchAll(/https:\/\/danielfullsite\.github\.io\/memora-checks\/try\/(#[a-z/]+)/g)];
  assert.deepEqual(links.slice(0,2).map(m=>m[1]),["#"+lang+"/one","#"+lang+"/resume"],name);
}

for (const lang of ["es","en"]) {
  for (const [slug,[k,id]] of Object.entries(cases)) {
    const hash = "#" + lang + "/" + slug;
    const {ui,read,link,download}=openExample(hash);
    assert.equal(read("language"),lang);
    assert.doesNotMatch(ui.repo.textContent,/Star|estrella/);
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
for (const hash of ["","#en","#es","#es/unknown","#en/pdf?private=xyz","#en/one/extra","#en/resume?case=Q1"]) {
  const {read,link,ui}=openExample(hash);
  assert.equal(read("selected"),0);
  assert.equal(ui.upload.hidden,true);
  assert.equal(ui.resumeLink.hidden,true);
  assert.equal(await link(),origin+pathname+(hash.startsWith("#es")?"#es":"#en"));
}

assert.ok(html.includes('id="repo" href="https://github.com/danielfullsite/memora-checks" target="_blank" rel="noopener noreferrer"'));
for (const lang of ["en","es"]) {
  const start = openExample("#"+lang+"/one");
  const form = start.ui;
  assert.equal(start.document.activeElement,form.approved);
  assert.equal(form.report.hidden,true);
  assert.equal(form.manual.hidden,false);
  assert.doesNotMatch(form.repo.textContent,/Star|estrella/);
  form.approved.value="D2";
  form.before.value="D2 D1";
  form.after.value="D1 D2";
  form.k.value="1";
  form.confirm.checked=true;
  await form.compare.onclick();
  assert.equal(form.report.hidden,false);
  assert.equal(start.read("losses(data.pairs[0])"),1);
  assert.match(form.repo.textContent,lang==="es"?/estrella/:/Star/);
  assert.equal(form.resumeLink.hidden,false);
  assert.equal(form.resumeLink.href,origin+pathname+"#"+lang+"/resume");
  assert.equal(await start.link(),origin+pathname+"#"+lang);
  form.keep.onclick();
  const saved=await start.download();
  const next=openExample(form.resumeLink.href.slice((origin+pathname).length));
  const again=next.ui;
  assert.equal(next.document.activeElement,again.resume);
  assert.equal(again.confirm.checked,false);
  assert.equal(again.resume.files.length,0);
  for (const field of ["approved","before","after","again"]) assert.equal(again[field].value,"");
  again.resume.files=[new Blob([JSON.stringify(saved)])];
  await again.resume.onchange();
  assert.ok(again.pairInfo.textContent.includes(lang==="es"?"Fuente aprobada D2":"Approved source D2"));
  assert.ok(again.pairInfo.textContent.includes("k = 1"));
  assert.ok(again.pairInfo.textContent.includes(lang==="es"?"Posición anterior 2":"Previous rank 2"));
  again.after.value="D2";
  again.confirm.checked=true;
  await again.compare.onclick();
  assert.equal(again.err.textContent,"");
  assert.equal(next.read("step"),2);
  assert.equal(next.read("describe(data,2)[0].regained"),true);
  again.keep.onclick();
  const updated=await next.download();
  assert.deepEqual(updated.reference,saved.reference);
  assert.equal(updated.k,1);
  assert.deepEqual(updated.previous[0].retrieved,["D2"]);
  assert.equal(again.pairInfo.textContent,"");

  const follow=openExample("#"+lang+"/resume");
  const pick=async file=>{
    follow.ui.resume.files=file ? [file] : [];
    await follow.ui.resume.onchange();
  };
  const u=follow.ui;
  const original=new Blob([JSON.stringify(saved)]);
  const other=new Blob([JSON.stringify(saved).replaceAll("D2","Z9").replace('"k":1','"k":2')]);
  await pick(original);
  u.after.value="D2";u.confirm.checked=true;
  await pick(other);
  assert.equal(u.after.value,"");
  assert.equal(u.confirm.checked,false);
  assert.match(u.pairInfo.textContent,/Z9 · k = 2/);
  u[lang==="es"?"en":"es"].onclick();
  assert.ok(u.pairInfo.textContent.includes(lang==="es"?"Approved source Z9":"Fuente aprobada Z9"));
  u[lang].onclick();
  u.confirm.checked=true;
  await u.compare.onclick();
  assert.equal(u.report.hidden,true);
  assert.ok(u.err.textContent);
  await pick(null);
  assert.equal(u.pairInfo.textContent,"");
  assert.equal(u.confirm.checked,false);

  // A late read, even of the exact same File, cannot replace the latest selection.
  let finish,fail;
  const delayed={size:original.size,arrayBuffer:()=>new Promise((resolve,reject)=>{finish=resolve;fail=reject;})};
  const old=pick(delayed);
  assert.ok(u.compare.disabled && u.after.disabled && u.confirm.disabled);
  u.confirm.checked=true;
  await u.compare.onclick();
  assert.equal(u.report.hidden,true);
  await pick(other);
  u.after.value="Z9";u.confirm.checked=true;
  finish(await original.arrayBuffer());await old;
  assert.match(u.pairInfo.textContent,/Z9 · k = 2/);
  assert.equal(u.after.value,"Z9");
  assert.equal(u.confirm.checked,true);
  assert.equal(u.compare.disabled,false);
  const lateError=pick(delayed);
  await pick(original);
  fail(Error("read failed"));await lateError;
  assert.match(u.pairInfo.textContent,/D2 · k = 1/);
  assert.equal(u.compare.disabled,false);
  const firstRead=pick(delayed);
  const finishFirst=finish;
  const secondRead=pick(delayed);
  finishFirst(await original.arrayBuffer());await firstRead;
  assert.ok(u.compare.disabled && u.after.disabled && u.confirm.disabled);
  assert.doesNotMatch(u.pairInfo.textContent,/D2/);
  finish(await original.arrayBuffer());await secondRead;
  assert.equal(u.compare.disabled,false);
  const pending=pick(delayed);
  u.choose.onclick();
  finish(await original.arrayBuffer());await pending;
  assert.equal(u.pairInfo.textContent,"");
  assert.equal(u.compare.disabled,false);
  assert.equal(u.files.hidden,false);
  u.one.onclick();

  const mismatch=JSON.parse(JSON.stringify(saved));
  mismatch.previous[0].relevant=["Z9"];
  for (const invalid of [new Blob(["{}"]),new Blob([JSON.stringify(mismatch)]),{size:1048577}]) {
    await pick(invalid);
    assert.ok(u.compare.disabled && u.after.disabled && u.confirm.disabled);
    assert.doesNotMatch(u.pairInfo.textContent,/D2|Z9/);
    assert.match(u.pairInfo.textContent,/1 MiB/);
  }
  for (const id of ["<em>X</em>", "file 01", "A".repeat(65)]) {
    await pick(new Blob([JSON.stringify(saved).replaceAll("D2",id)]));
    assert.ok(u.compare.disabled && u.confirm.disabled);
    assert.ok(!u.pairInfo.textContent.includes(id));
    assert.match(u.pairInfo.textContent,/Use my files|Usar mis archivos/);
  }
  await pick(original);
  u.after.value="D2";u.confirm.checked=true;
  await u.compare.onclick();
  assert.equal(follow.read("describe(data,2)[0].regained"),true);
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
