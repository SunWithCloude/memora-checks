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
  let copied, blob, onHash, refreshed=false;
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
    window:{addEventListener:(event,fn)=>{if(event==="hashchange") onHash=fn;}},
    document, location:{origin,pathname,hash,reload(){ refreshed=true; },search:"?private=do-not-copy"},
    navigator:{language:"en",clipboard:{writeText:text=>{copied=text;}}},
    Option:class {}, Blob, TextDecoder, setTimeout(){},
    URL:{createObjectURL:b=>{blob=b;return "blob:example";}}
  });
  const read=code=>vm.runInContext(code,context);
  read(script);
  return {ui,read,document, copied:()=>copied, text:()=>blob.text(), async link(){await ui.shareDemo.onclick(); return copied;},
    changeHash(s){context.location.hash=s;onHash();return refreshed;},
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

// Shared reports round-trip using counts only. Reject malformed links instead of showing the preset.
for(const lang of ["en","es"]) {
  const session=openExample("#"+lang+"/one"), u=session.ui;
  assert.ok(u.team.hidden);
  Object.assign(u.approved,{value:"PRIVATE-A"});
  u.before.value="PRIVATE-A";u.after.value="-";u.again.value="PRIVATE-A";
  u.k.value="5";u.confirm.checked=true;
  await u.compare.onclick();
  assert.equal(u.err.textContent,"");
  assert.equal(u.team.hidden,false);
  assert.equal(u.shareDemo.hidden,true);
  assert.ok(u.shareBox.hidden && u.ciBox.hidden);
  u.shareTeam.onclick();
  assert.equal(u.shareBox.hidden,false);
  u.action.value="investigate";u.reason.value="other";
  await u.copyLink.onclick();
  const root=origin+pathname+"#"+lang;
  const healed=root+"/r1/5-2-1-0-0-0-1-0-0-0-10000";
  assert.equal(session.copied(),healed);
  assert.equal(u.preview.href,healed);
  await u.copyMd.onclick();
  assert.ok(session.copied().includes(healed));
  assert.doesNotMatch(session.copied(),/private|investigate|other|do-not-copy/i);
  u.steps.children[0].onclick();
  assert.equal(session.read("step"),1);
  assert.ok(u.shareBox.hidden);
  u.shareTeam.onclick();
  await u.copyLink.onclick();
  const broken=root+"/r1/5-1-1-0-1-0-0-0-1-10000-0";
  assert.equal(session.copied(),broken);
  const recipient=openExample(broken.slice((origin+pathname).length));
  const v=recipient.ui;
  assert.ok(v.startBar.hidden && v.hero.hidden && v.evidence.hidden && v.upload.hidden);
  assert.equal(v.summaryStats.children[0].children[0].textContent,"1");
  assert.equal(v.testOwn.href,root+"/one");
  assert.match(v.summaryLine.textContent,/Recall@5/);
  assert.match(v.sharedNote.textContent,lang==="es"?/editar/:/edit/);
  v.shareTeam.onclick();await v.copyLink.onclick();
  assert.equal(recipient.copied(),broken);
  v[lang==="es"?"en":"es"].onclick();
  await v.copyLink.onclick();
  assert.equal(recipient.copied(),broken.replace("#"+lang,lang==="es"?"#en":"#es"));
  v.setup.onclick();
  assert.ok(v.shareBox.hidden && !v.ciBox.hidden);
  assert.match(v.yaml.textContent,/on: pull_request\npermissions:\n  contents: read/);
  assert.match(v.yaml.textContent,/k: '5'/);
  v.useFiles.onclick();
  assert.match(v.yaml.textContent,/before, after, 5\)/);
  assert.doesNotMatch(v.yaml.textContent,/--github-summary|upload-artifact|pull_request_target|secrets\./);
  assert.match(v.yaml.textContent,/GITHUB_STEP_SUMMARY/);
  const configPage=openExample("#"+lang+"/pr"), c=configPage.ui;
  assert.ok(!c.ciBox.hidden && c.hero.hidden && c.shareTeam.hidden);
  assert.ok(!c.teamActions.hidden && !c.testOwn.hidden);
  assert.equal(c.testOwn.href,root+"/one");
  c.ciK.value="4";c.ciK.oninput();
  c.pythonSearch.value="shop.search:search";c.pythonSearch.oninput();
  await c.copyCI.onclick();c.downloadCI.onclick();
  assert.equal(configPage.copied()+"\n",await configPage.text());
  assert.match(configPage.copied(),/k: '4'\n[ ]+report-only: 'true'/);
  assert.match(configPage.copied(),/search: 'shop.search:search'/);
  for(const x of ["a-b:c","a:b\n  run: test","a:",":b","a..b:c","@repo:main"]) {
    c.pythonSearch.value=x;c.pythonSearch.oninput();
    assert.ok(c.copyCI.disabled && c.downloadCI.disabled);
    assert.equal(c.yaml.textContent,"");
  }
  c.useFiles.onclick();
  for (const k of ["0","1.9","1001","","3x"]) {
    c.ciK.value=k;c.ciK.oninput();
    assert.ok(c.copyCI.disabled);
    assert.equal(c.yaml.textContent,"");
  }
  // An unavailable clipboard must still give the user a copyable link.
  session.read("navigator.clipboard = null");
  await u.copyLink.onclick();assert.ok(u.linkStatus.textContent.includes(broken));
  u.choose.onclick();
  assert.ok(u.team.hidden && !u.publicLink.value && !u.linkStatus.textContent);
}
for (const tail of ["", "5-1-1-0-1-0-0-0-1-10000-10000", "5-1-1-0-0-0-1-0-0-10000-10000", "0-1-1-0-0-0-0-0-0-0-0", "1-2-501-0-0-0-0-0-0-0-0",
  "2-1-0-0-0-0-0-0-0-0-0","2-1-1-0-1-1-0-0-1-0-0","2-1-0-1-0-1-0-0-1-0-0",
  "2-1-1-0-0-0-0-0-0-0-10000","2-1-1-0-0-0-0-0-0-10001-10001","2-1-1-0-1-0-0-0-0-0-0",
  "02-1-1-0-0-0-0-0-0-0-0","2-1-1-0-0-0-0-0-0-0-0?PRIVATE","%3Cimg%3E"]) {
  const v=openExample("#en/r1/"+tail).ui;
  assert.ok(v.hero.hidden && v.summaryStats.hidden && v.setup.hidden && v.shareTeam.hidden);
  assert.match(v.sharedTitle.textContent,/invalid/);
}
{
  const a=openExample("#en/r1/2-1-0-1-1-0-0-0-1-0-0");
  assert.match(a.ui.summaryLine.textContent,/not applicable/);
  const f=openExample("#es"), z=f.ui;
  z.choose.onclick();
  const row=(ids)=>new Blob([JSON.stringify({id:"privateCase",group:"privateTeam",relevant:["R1","R2"],retrieved:ids})]);
  z.file0.files=[row(["R1"])];z.file1.files=[row(["R2"])];z.file2.files=[row(["R2"])];
  z.confirm.checked=true;z.k.value="5";
  await z.compare.onclick();assert.equal(z.err.textContent,"");
  z.shareTeam.onclick();await z.copyLink.onclick();
  assert.equal(f.copied(),origin+pathname+"#es/r1/5-2-1-0-0-0-0-0-1-5000-5000");
  z.steps.children[0].onclick();
  z.shareTeam.onclick();await z.copyLink.onclick();
  assert.equal(f.copied(),origin+pathname+"#es/r1/5-1-1-0-0-1-0-0-1-5000-5000");
  const reader=openExample(f.copied().slice((origin+pathname).length));
  assert.equal(reader.ui.summaryStats.children[0].children[0].textContent,"1");
}
console.log("Team links, recovery, invalid input, both CI modes and privacy OK");
for (const hash of ["#en/one","#en/r1/1-1-1-0-0-0-0-0-0-0-0","#es/pr"]) {
  assert.ok(openExample(hash).changeHash("#es/resume"));
}
