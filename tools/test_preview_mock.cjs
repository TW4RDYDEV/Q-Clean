/* Test the standalone mock review contract. No native bridge or filesystem operations. */
const test=require("node:test");
const assert=require("node:assert/strict");
const {readFileSync}=require("node:fs");
const {resolve}=require("node:path");
const vm=require("node:vm");
function provider(){
  const context={window:{},setTimeout};
  vm.runInNewContext(readFileSync(resolve(__dirname,"preview-mock.js"),"utf8"),context);
  return context.window.pywebview.api;
}
test("preview pages, search and category match are stable",async()=>{
  const api=provider();
  const report=(await api.status()).report;
  const first=await api.review_files(report.token,1,"all","");
  const second=await api.review_files(report.token,2,"all","");
  assert.equal(first.items.length,100);
  assert.equal(first.total,report.files);
  assert.equal(second.items.length,100);
  assert.notEqual(first.items[0].path,second.items[0].path);
  const found=await api.review_files(report.token,1,"user_temp","sample-0001.tmp");
  assert.equal(found.total,1);
  assert.equal(first.bins[0].items,report.binItems);
});
test("preview review is invalidated and exact confirmation is required",async()=>{
  const api=provider(),report=(await api.status()).report;
  assert.equal((await api.clean(report.token,report.selected,"clean")).ok,false);
  await api.invalidate();
  assert.equal((await api.review_files(report.token,1,"all","")).ok,false);
});
