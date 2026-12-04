// Load independent dependencies on demand: a failed math CDN must not stop PDF controls.
const CDN="https://cdn.jsdelivr.net/npm/";
let pdfPromise,mathPromise;
async function tryImports(urls,label){
  const errors=[];
  for(const url of urls){
    try{return await import(url);}catch(e){errors.push(String(e));}
  }
  throw Error(label+" を読み込めません。ネット接続を確認して再試行してください。 ("+errors.at(-1)+")");
}
export function ensurePdf(){
  if(!pdfPromise)pdfPromise=tryImports([
    CDN+"pdfjs-dist@4.10.38/legacy/build/pdf.mjs",
    "https://unpkg.com/pdfjs-dist@4.10.38/legacy/build/pdf.mjs"
  ],"PDF表示ライブラリ").then(m=>{
    m.GlobalWorkerOptions.workerSrc=CDN+"pdfjs-dist@4.10.38/legacy/build/pdf.worker.mjs";
    return m;
  }).catch(e=>{pdfPromise=null;throw e;});
  return pdfPromise;
}
export function ensureMath(){
  if(!mathPromise)mathPromise=tryImports([
    CDN+"mathlive@0.105.3/mathlive.min.mjs",
    "https://unpkg.com/mathlive@0.105.3/mathlive.min.mjs"
  ],"数式ライブラリ").then(m=>{
    if(!customElements.get("math-field")||typeof m.convertLatexToMarkup!=="function")throw Error("数式ライブラリの初期化に失敗しました。");
    m.MathfieldElement.fontsDirectory=CDN+"mathlive@0.105.3/fonts";
    if(!document.querySelector("link[data-math-css]")){
      const link=document.createElement("link");
      link.rel="stylesheet";link.href=CDN+"mathlive@0.105.3/mathlive-static.css";
      link.dataset.mathCss="1";document.head.append(link);
    }
    return m;
  }).catch(e=>{mathPromise=null;throw e;});
  return mathPromise;
}
const scripts=new Map();
export function ensureScript(global,path){
  if(window[global])return Promise.resolve(window[global]);
  if(!scripts.has(global))scripts.set(global,new Promise((resolve,reject)=>{
    const s=document.createElement("script");s.src=CDN+path;s.async=true;
    const timer=setTimeout(()=>{s.remove();reject(Error(global+" の取得がタイムアウトしました。"));},18000);
    s.onload=()=>{clearTimeout(timer);if(window[global])resolve(window[global]);else reject(Error(global+" が初期化されませんでした。"));};
    s.onerror=()=>{clearTimeout(timer);reject(Error(global+" の読み込みに失敗しました。"));};
    document.head.append(s);
  }).catch(e=>{scripts.delete(global);throw e;}));
  return scripts.get(global);
}
export const ensureLib=()=>ensureScript("PDFLib","pdf-lib@1.17.1/dist/pdf-lib.min.js");
export const ensureCanvas=()=>ensureScript("html2canvas","html2canvas@1.4.1/dist/html2canvas.min.js");
// Local allow-list sanitizer: document parsing is inert and only safe elements
// and explicit attributes are copied. No external URLs or event handlers.
const allowedTags=new Set(["DIV","P","BR","SPAN","B","STRONG","I","EM","U","S","STRIKE","SUB","SUP","FONT"]);
const safeAttrs=new Set(["style","color","face","size","align","data-latex"]);
export function sanitize(html){
  const src=document.createElement("template");src.innerHTML=String(html||"");
  const out=document.createElement("template");
  function copy(node,parent){
    if(node.nodeType===3){parent.append(document.createTextNode(node.textContent));return;}
    if(node.nodeType!==1)return;
    if(["SCRIPT","STYLE","IFRAME","OBJECT","EMBED","SVG","MATH","IMG","LINK","META","TEMPLATE"].includes(node.tagName.toUpperCase()))return;
    if(!allowedTags.has(node.tagName)){for(const ch of node.childNodes)copy(ch,parent);return;}
    const el=document.createElement(node.tagName.toLowerCase());
    for(const a of node.attributes)if(safeAttrs.has(a.name))el.setAttribute(a.name,a.value);
    for(const ch of node.childNodes)copy(ch,el);
    parent.append(el);
  }
  for(const n of src.content.childNodes)copy(n,out.content);
  return out.innerHTML;
}
export const clone=x=>JSON.parse(JSON.stringify(x));
export const uid=()=>crypto.randomUUID();
export const esc=s=>String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
export function safeHTML(html){
  const t=document.createElement("template");t.innerHTML=sanitize(html);
  for(const el of t.content.querySelectorAll("[style]")){
    const allowed=["font-family","font-size","font-weight","font-style","color","text-align","text-decoration","vertical-align","background-color"];
    const clean=document.createElement("span").style;
    for(const k of allowed){const v=el.style.getPropertyValue(k);if(v&&!/url\(|expression|var\(/i.test(v))clean.setProperty(k,v);}
    el.setAttribute("style",clean.cssText);
  }
  return t.innerHTML;
}
export function hydrate(body,html){
  body.innerHTML=safeHTML(html);
  for(const placeholder of body.querySelectorAll("span[data-latex]")){
    const math=document.createElement("math-field");
    math.setAttribute("contenteditable","false");
    math.setAttribute("math-virtual-keyboard-policy","manual");
    const latex=placeholder.dataset.latex;
    math.textContent=latex;
    placeholder.replaceWith(math);
    if(customElements.get("math-field"))math.value=latex;
    else ensureMath().then(()=>{if(math.isConnected)math.value=latex;}).catch(e=>{math.title=e.message;math.classList.add("math-unavailable");});
  }
}
export function serialize(body){
  const copy=body.cloneNode(true);
  const actual=body.querySelectorAll("math-field"),copies=copy.querySelectorAll("math-field");
  copies.forEach((node,i)=>{const span=document.createElement("span");span.dataset.latex=actual[i].value??actual[i].textContent??"";node.replaceWith(span);});
  return safeHTML(copy.innerHTML);
}
export function textFrom(html){
  const t=document.createElement("div");t.innerHTML=safeHTML(html);
  for(const span of t.querySelectorAll("[data-latex]"))span.textContent=span.dataset.latex;
  return t.textContent;
}
export function base64(bytes){let s="";for(let i=0;i<bytes.length;i+=32768)s+=String.fromCharCode(...bytes.subarray(i,i+32768));return btoa(s);}
export function unbase64(s){return Uint8Array.from(atob(s),c=>c.charCodeAt(0));}
export function download(data,name,type="application/octet-stream"){
  const blob=data instanceof Blob?data:new Blob([data],{type});
  const u=URL.createObjectURL(blob),a=document.createElement("a");
  a.href=u;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(u),30000);
}
export async function openSource(bytes){
  const pdfjs=await ensurePdf();
  const task=pdfjs.getDocument({data:bytes.slice(),isEvalSupported:false,
    cMapUrl:"https://cdn.jsdelivr.net/npm/pdfjs-dist@4.10.38/cmaps/",cMapPacked:true,
    standardFontDataUrl:"https://cdn.jsdelivr.net/npm/pdfjs-dist@4.10.38/standard_fonts/"});
  task.onPassword=(update,reason)=>{const p=prompt(reason===2?"パスワードが違います。再入力":"PDFのパスワード");if(p===null)task.destroy();else update(p);};
  return task.promise;
}
export async function renderPage(source,page,scale=1){
  const p=await source.getPage(page+1),vp=p.getViewport({scale});
  const canvas=document.createElement("canvas");
  canvas.width=Math.ceil(vp.width);canvas.height=Math.ceil(vp.height);
  await p.render({canvasContext:canvas.getContext("2d"),viewport:vp}).promise;
  return {canvas,p,vp};
}
export async function getLines(source,page){
  const pdfjs=await ensurePdf();
  const p=await source.getPage(page+1),v=p.getViewport({scale:1});
  const tc=await p.getTextContent(),lines=[];
  for(const item of tc.items){
    if(!item.str?.trim())continue;
    const t=pdfjs.Util.transform(v.transform,item.transform);
    if(Math.abs(t[1])>Math.abs(t[0])*.15||Math.abs(t[2])>Math.abs(t[3])*.15)continue;
    const h=Math.hypot(t[2],t[3]),x=t[4],y=t[5]-h*.88,w=Math.max(1,item.width);
    if(!Number.isFinite(h)||h<1)continue;
    const l=lines.at(-1);
    if(l&&Math.abs(l.y-y)<h*.35&&x>=l.x-1&&x-l.x-l.w<h*2){
      const gap=x-(l.x+l.w);l.text+=(gap>h*.18?" ":"")+item.str;l.w=Math.max(l.w,x+w-l.x);l.h=Math.max(l.h,h);
      l.rects.push([x,y,w,h*1.12]);
    }else lines.push({x,y,w,h,text:item.str,rects:[[x,y,w,h*1.12]],size:h});
  }
  // Conservative paragraph grouping: consecutive similarly aligned lines.
  const blocks=[];
  for(const line of lines){
    const b=blocks.at(-1);
    if(b&&Math.abs(line.x-b.x)<Math.max(7,line.size*.7)&&Math.abs(line.size-b.size)<2&&line.y>b.lastY+line.size*.5&&line.y-b.lastY<line.size*2.0){
      b.text+="\n"+line.text;b.w=Math.max(b.w,line.x+line.w-b.x);b.h=line.y+line.h-b.y;b.lastY=line.y;b.rects.push(...line.rects);
    }else blocks.push({...line,lastY:line.y,rects:[...line.rects]});
  }
  return blocks;
}
export async function makeOverlay(obj){
  const html2canvas=await ensureCanvas();
  const math=obj.html?.includes("data-latex")?await ensureMath():null;
  const c=document.createElement("div");
  c.className="export-body";
  Object.assign(c.style,{position:"absolute",left:"0",top:"0",zIndex:"-100",pointerEvents:"none",width:obj.w+"px",height:obj.h+"px",background:obj.fill||"transparent",border:obj.bw?obj.bw+"px solid "+obj.border:"none",fontFamily:obj.font,fontSize:obj.size+"px",color:obj.color});
  if(obj.type==="image"){
    const img=document.createElement("img");img.src=obj.src;img.style.cssText="width:100%;height:100%;object-fit:contain;display:block";c.append(img);
  }else if(obj.type==="line"){
    const l=document.createElement("div");l.style.cssText="position:absolute;left:0;top:50%;width:100%;border-top:"+Math.max(obj.bw,1)+"px solid "+obj.border;c.append(l);
  }else if(["text","note"].includes(obj.type)){
    c.innerHTML=safeHTML(obj.html);
    for(const p of c.querySelectorAll("[data-latex]")){
      const latex=p.dataset.latex;
      p.innerHTML=math.convertLatexToMarkup(latex,{defaultMode:"math"});
      p.style.display="inline-block";p.style.verticalAlign="middle";
    }
  }
  document.body.append(c);
  try{
    await document.fonts.ready;
    await Promise.all([...c.querySelectorAll("img")].map(i=>i.decode()));
    if(c.scrollHeight>c.clientHeight+2&&["text","note"].includes(obj.type))throw Error("テキストボックスの高さが不足しています。枠を広げてください。");
    const canvas=await html2canvas(c,{backgroundColor:null,scale:Math.min(3,4500/Math.max(obj.w,obj.h)),logging:false,useCORS:false,scrollX:0,scrollY:0});
    return canvas.toDataURL("image/png");
  }finally{c.remove();}
}
let mupdfPromise;
async function mu(){if(!mupdfPromise)mupdfPromise=import("https://cdn.jsdelivr.net/npm/mupdf@1.26.4/dist/mupdf.js").catch(e=>{mupdfPromise=null;throw e;});const m=await mupdfPromise;return m.default||m;}
export async function applyRedactions(bytes,pg,regions){
  if(!regions.length)return bytes;
  const m=await mu(),doc=m.Document.openDocument(bytes,"application/pdf");
  try{
    if(typeof doc.needsPassword==="function"&&doc.needsPassword())throw Error("暗号化PDFの内容削除はWindows版を使用してください。");
    const p=doc.loadPage(pg);
    try{
      if(typeof p.applyRedactions!=="function")throw Error("墨消しエンジンが利用できません。");
      const bounds=p.getBounds();
      for(const region of regions){
        const r=region.rect,annot=p.createAnnotation("Redact");
        try{
          annot.setRect([bounds[0]+r[0],bounds[1]+r[1],bounds[0]+r[0]+r[2],bounds[1]+r[1]+r[3]]);
          annot.update();
          // For text editing remove glyphs only; for actual redaction remove image pixels and touched vectors.
          if(typeof annot.applyRedaction==="function")annot.applyRedaction(region.black,region.black?2:0,region.black?2:0,0);
          else {
            if(p.getAnnotations().filter(a=>a.getType()==="Redact").length>1)throw Error("既存の墨消し注釈があるため、Windows版で処理してください。");
            p.applyRedactions(region.black,region.black?2:0,region.black?2:0,0);
          }
        }finally{annot.destroy();}
      }
      p.update();
      const b=doc.saveToBuffer("garbage=4,compress");
      try{return b.asUint8Array().slice();}finally{b.destroy();}
    }finally{p.destroy();}
  }finally{doc.destroy();}
}
export async function encryptPDF(bytes,password){
  const m=await mu(),d=m.Document.openDocument(bytes,"application/pdf");
  try{
    // Restrict delimiters in MuPDF option syntax to prevent malformed options.
    if(!/^[A-Za-z0-9!@#$%^&*_.+-]{4,64}$/.test(password))throw Error("パスワードは4〜64文字の半角英数字・指定記号で入力してください。");
    const b=d.saveToBuffer("garbage=4,compress,encrypt=aes-256,user-password="+password+",owner-password="+password);
    try{return b.asUint8Array().slice();}finally{b.destroy();}
  }finally{d.destroy();}
}
export async function compose(sources,pages){
  const {PDFDocument,degrees}=await ensureLib(),out=await PDFDocument.create(),cache=new Map();
  for(const pg of pages){
    const src=sources.get(pg.source);
    let doc;
    if(pg.redactions.length){
      const bytes=await applyRedactions(src.bytes,pg.num,pg.redactions);
      doc=await PDFDocument.load(bytes);
    }else{
      if(!cache.has(pg.source))cache.set(pg.source,await PDFDocument.load(src.bytes));
      doc=cache.get(pg.source);
    }
    const [p]=await out.copyPages(doc,[pg.num]);out.addPage(p);
    const pdfPage=await src.pdf.getPage(pg.num+1),vp=pdfPage.getViewport({scale:1});
    const rotation=pdfPage.rotate;
    for(const o of pg.objects){
      if(o.type==="redact")continue;
      if(o.type==="text"&&!textFrom(o.html).trim()&&!o.html.includes("data-latex")&&!o.bw&&!o.fill)continue;
      const image=await out.embedPng(await makeOverlay(o));
      // Object rotation is clockwise on screen; PDF coordinates are y-up.
      const rad=(o.angle||0)*Math.PI/180,cs=Math.cos(rad),sn=Math.sin(rad);
      const cx=o.x+o.w/2,cy=o.y+o.h/2;
      const x=cx-o.w/2*cs-o.h/2*sn,y=cy-o.w/2*sn+o.h/2*cs;
      const [px,py]=vp.convertToPdfPoint(x,y);
      p.drawImage(image,{x:px,y:py,width:o.w,height:o.h,rotate:degrees(rotation-(o.angle||0))});
    }
    if(pg.crop){
      const [x,y,w,h]=pg.crop;
      const a=vp.convertToPdfPoint(x,y),b=vp.convertToPdfPoint(x+w,y+h);
      p.setCropBox(Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.abs(a[0]-b[0]),Math.abs(a[1]-b[1]));
    }
    p.setRotation(degrees((rotation+pg.rotation+360)%360));
  }
  return out.save();
}
export async function imageOfPage(bytes,index=0,scale=2){
  const src=await openSource(bytes);
  try{return (await renderPage(src,index,scale)).canvas;}finally{await src.destroy();}
}
