const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const html = fs.readFileSync("index.html", "utf8");
const script = html.match(/<script>\s*\(function\(\)\{[\s\S]+?<\/script>/)[0]
  .replace(/^<script>|<\/script>$/g, "").replace('var LIVE_ENDPOINT = "";', 'var LIVE_ENDPOINT = "/fixture";');
const els = new Map();
const pageEvents = {};
const el = (id) => {
  if (!els.has(id)) els.set(id, {
    innerHTML:"", textContent:"", hidden:false, handlers:{},
    setAttribute(){}, getAttribute(k){return this[k];},
    addEventListener(k,f){this.handlers[k]=f;},
    click(){this.handlers.click();}
  });
  return els.get(id);
};
let stale = false;
const document = {
  getElementById:el, querySelectorAll:()=>[], hidden:false,
  documentElement:{dataset:{}}, addEventListener:(key, fn)=>pageEvents[key]=fn
};
const now = Math.floor(Date.now()/1000);
const ctx = { document, Intl, Date, AbortSignal, setInterval(){},
  fetch:async()=>({ok:true,json:async()=>({updatedAt:stale?now-150:now,directions:{
    katayama:{route:"泉30",scheduled:now+300,expected:now+480}
  }})})
};
(async()=>{
  vm.runInNewContext(script, ctx);
  await new Promise(setImmediate);
  const label = el("liveDeparture");
  assert.equal(label.hidden,false);
  assert.match(label.textContent,/約3分遅れ/);
  el("dirB").click();
  assert.equal(label.hidden,true);
  assert.match(el("heroBody").innerHTML,/00110253/);
  el("dirA").click();
  assert.equal(label.hidden,false);
  stale = true;
  await pageEvents.visibilitychange();
  assert.equal(label.hidden,true);
  assert.match(el("heroBody").innerHTML,/00111009/);
  console.log("OK: live delay, direction change, missing/stale data, and both official fallback links");
})().catch((e)=>{console.error(e);process.exitCode=1;});
