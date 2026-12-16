import { chromium } from "playwright";
import assert from "node:assert/strict";
const browser=await chromium.launch({headless:true});
try{
 const offline=await browser.newPage();
 await offline.route("https://**/*",route=>route.abort());
 await offline.goto("http://127.0.0.1:8080/");
 await offline.waitForFunction(()=>document.documentElement.dataset.editorReady==="true");
 await offline.locator("[data-tab=insert]").click();
 assert.equal(await offline.locator("[data-panel=insert]").isVisible(),true);
 await offline.locator("#collapse").click();
 assert.equal(await offline.locator("#ribbon").isVisible(),false);
 await offline.close();
 const page=await browser.newPage({viewport:{width:1450,height:950},acceptDownloads:true});
 page.on("pageerror",e=>console.error("browser error",e));
 await page.goto("http://127.0.0.1:8080/");
 await page.waitForFunction(()=>document.documentElement.dataset.editorReady==="true",{},{timeout:60000});
 assert.equal(await page.locator("main #ribbon").count(),1);
 await page.locator("#togglePages").click();
 assert.equal(await page.locator("#pages").isVisible(),false);
 await page.locator("#togglePages").click();
 assert.equal(await page.locator("#pages").isVisible(),true);
 await page.locator("#toggleProperties").click();
 assert.equal(await page.locator("#inspector").isVisible(),false);
 await page.locator("#toggleProperties").click();
 assert.equal(await page.locator("#inspector").isVisible(),true);
 await page.locator("#welcome [data-act=new]").click();
 await page.locator("#sheet").waitFor({state:"visible"});
 await page.waitForFunction(()=>document.querySelector("#status").textContent.includes("1 / 1"));
 await page.locator('[data-panel=home] [data-mode=text]').click();
 const rect=await page.locator("#sheet").boundingBox();
 await page.mouse.move(rect.x+80,rect.y+80);await page.mouse.down();await page.mouse.move(rect.x+350,rect.y+175,{steps:12});await page.mouse.up();
 const body=page.locator(".object .body");await body.waitFor();
 await body.pressSequentially("Voltage ");
 await page.keyboard.press("Alt+Equal");
 const math=body.locator("math-field");await math.waitFor();
 await page.locator('[data-math]').filter({hasText:"対数 log"}).click();
 assert.match(await math.evaluate(el=>el.value),/\\log/);
 await page.locator('[data-act=exitMath]').click();
 await page.keyboard.type(" after");
 assert.equal(await page.locator(".object").count(),1);
 await page.locator("#collapse").click();
 assert.equal(await page.locator("#ribbon").isVisible(),false);
 await page.locator("#collapse").click();
 await page.locator('[data-tab=file]').click();
 const dl=page.waitForEvent("download");
 await page.locator('[data-act=projectSave]').click();
 assert.match((await dl).suggestedFilename(),/\.pdfedit$/);
 const pdf=page.waitForEvent("download");
 await page.locator("header [data-act=save]").click();
 assert.match((await pdf).suggestedFilename(),/\.pdf$/);
 const redacted=await page.evaluate(async()=>{
  const engine=await import("./web/engine.mjs?v=122");
  const PDFLib=await engine.ensureLib();
  const doc=await PDFLib.PDFDocument.create(),p=doc.addPage([300,300]);
  p.drawText("REMOVE",{x:40,y:230,size:12});p.drawText("KEEP",{x:40,y:170,size:12});
  const bytes=await doc.save(),source=await engine.openSource(bytes);
  try{
   const lines=await engine.getLines(source,0),line=lines.find(l=>l.text.includes("REMOVE"));
   const out=await engine.applyRedactions(bytes,0,line.rects.map(rect=>({rect,black:false})));
   const result=await engine.openSource(out);
   try{const t=await engine.getLines(result,0);return t.map(x=>x.text).join(" ");}finally{await result.destroy();}
  }finally{await source.destroy();}
 });
 assert.match(redacted,/KEEP/);assert.doesNotMatch(redacted,/REMOVE/);
 console.log("Browser smoke tests passed");
}finally{await browser.close();}
