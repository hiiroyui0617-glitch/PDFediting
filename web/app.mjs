import {clone,uid,esc,safeHTML,hydrate,serialize,textFrom,base64,unbase64,download,openSource,renderPage,getLines,compose,imageOfPage,encryptPDF,ensureLib,ensureMath} from "./engine.mjs?v=122";
const $=id=>document.getElementById(id), layer=$("layer"), sheet=$("sheet"), workspace=$("workspace");
const sources=new Map();
let pages=[],index=0,scale=1.2,mode="edit",selected=null,activeBody=null,activeMath=null,caret=null,history=[],future=[],name="document",busy=false,draw=null,lines=[],renderToken=0,thumbToken=0,dirty=false,continuous=false;
const pg=()=>pages[index], obj=()=>pg()?.objects.find(o=>o.id===selected);
const status=t=>$("status").textContent=t, hint=t=>$("hint").textContent=t;
const base=(type,r)=>({id:uid(),type,x:r[0],y:r[1],w:r[2],h:r[3],angle:0,font:$("font").value,size:+$("size").value||12,color:$("color").value,border:"#2563eb",bw:0,fill:null,html:""});
function requireDoc(){if(!pg())throw Error("PDFを開いてください。");}
function saveBody(){if(activeBody&&activeBody.isConnected){const id=activeBody.closest(".object")?.dataset.id,o=pg()?.objects.find(o=>o.id===id);if(o)o.html=serialize(activeBody);}}
function syncAll(){for(const b of layer.querySelectorAll(".body[contenteditable]")){const o=pg()?.objects.find(x=>x.id===b.closest(".object").dataset.id);if(o)o.html=serialize(b);}}
function snapshot(){syncAll();history.push({pages:clone(pages),index});if(history.length>35)history.shift();future=[];dirty=true;}
function markDirty(){dirty=true;}
async function undo(redo=false){requireDoc();syncAll();const from=redo?future:history,to=redo?history:future;if(!from.length)return;to.push({pages:clone(pages),index});const state=from.pop();pages=state.pages;index=Math.min(state.index,pages.length-1);selected=null;activeBody=null;activeMath=null;caret=null;dirty=true;await showPage(true);}
function tab(n){document.querySelectorAll("[data-tab]").forEach(b=>b.classList.toggle("active",b.dataset.tab===n));document.querySelectorAll("[data-panel]").forEach(p=>p.hidden=p.dataset.panel!==n);$("ribbon").hidden=false;}
function collapse(){ $("ribbon").hidden=!$("ribbon").hidden;$("collapse").textContent=$("ribbon").hidden?"⌄ リボン":"⌃ リボン"; }
document.querySelectorAll("[data-tab]").forEach(b=>{b.onclick=()=>tab(b.dataset.tab);b.ondblclick=()=>collapse();});
$("collapse").onclick=collapse;
function setMode(m){saveBody();mode=m;activeMath=null;caret=null;activeBody=null;selected=null;document.querySelectorAll("[data-mode]").forEach(b=>b.classList.toggle("active",b.dataset.mode===m));hint(({edit:"既存文章をクリックして編集。ボックス内をクリックして入力。",select:"枠や移動ハンドルをドラッグ。8方向のハンドルで拡大縮小。",text:"ページ上をドラッグしてテキストボックスを作成。",redact:"削除範囲をドラッグ。PDF保存時に元の内容を削除します。",crop:"残すページ範囲をドラッグ。"})[m]||"ページ上をドラッグして範囲を指定。");if(pg())drawObjects();}
document.querySelectorAll("[data-mode]").forEach(b=>b.onclick=()=>setMode(b.dataset.mode));
async function addSource(bytes){const source=await openSource(bytes);const id=uid();sources.set(id,{bytes,pdf:source});const result=[];for(let i=0;i<source.numPages;i++){const p=await source.getPage(i+1),v=p.getViewport({scale:1});result.push({id:uid(),source:id,num:i,w:v.width,h:v.height,rotation:0,objects:[],redactions:[],crop:null});}return result;}
async function loadFiles(files,append=false){if(!files.length)return;if(!append&&dirty&&!confirm("未保存の編集データを破棄しますか？"))return;
  const list=[];for(const file of files)list.push(...await addSource(new Uint8Array(await file.arrayBuffer())));
  if(append&&pages.length){snapshot();pages.splice(index+1,0,...list);index++;}else{pages=list;index=0;history=[];future=[];dirty=false;name=files[0].name.replace(/\.pdf$/i,"");}
  $("filename").textContent=name+".pdf";selected=null;activeBody=null;activeMath=null;caret=null;await showPage(true);setMode("edit");
}
async function blankSource(w=595.28,h=841.89){const PDFLib=await ensureLib(),d=await PDFLib.PDFDocument.create();d.addPage([w,h]);return addSource(await d.save());}
async function newDoc(){if(dirty&&!confirm("未保存の編集データを破棄しますか？"))return;pages=await blankSource();index=0;history=[];future=[];dirty=false;name="新規PDF";$("filename").textContent=name;selected=null;activeBody=null;activeMath=null;caret=null;await showPage(true);setMode("edit");}
async function showPage(thumbs=false){if(!pg())return;const token=++renderToken,p=pg();continuous=false;$("continuous").hidden=true;$("welcome").hidden=true;sheet.hidden=false;selected=null;activeBody=null;activeMath=null;caret=null;
  const source=sources.get(p.source);
  status("ページを描画中…");
  const result=await renderPage(source.pdf,p.num,scale*Math.min(devicePixelRatio||1,2));
  const blocks=await getLines(source.pdf,p.num);
  if(token!==renderToken)return;
  const canvas=$("pdf");canvas.width=result.canvas.width;canvas.height=result.canvas.height;canvas.style.width=p.w*scale+"px";canvas.style.height=p.h*scale+"px";canvas.getContext("2d").drawImage(result.canvas,0,0);
  sheet.style.width=p.w*scale+"px";sheet.style.height=p.h*scale+"px";layer.style.width=p.w+"px";layer.style.height=p.h+"px";layer.style.transform="scale("+scale+")";
  lines=blocks;drawObjects();updateStatus();if(thumbs)buildThumbs();else document.querySelectorAll(".thumb").forEach((b,i)=>b.classList.toggle("active",i===index));
}
function updateStatus(){status(pg()?String(index+1)+" / "+pages.length+" ページ  |  "+Math.round(pg().w)+" × "+Math.round(pg().h)+" pt":"文書未選択");$("zoom").textContent=Math.round(scale*100)+"%";}
async function go(n){if(n<0||n>=pages.length)return;syncAll();index=n;await showPage();}
async function buildThumbs(){const token=++thumbToken,aside=$("pages");aside.replaceChildren();pages.forEach((p,i)=>{const b=document.createElement("button");b.className="thumb"+(i===index?" active":"");b.draggable=true;b.textContent="ページ "+(i+1);b.onclick=()=>run(()=>go(i));b.ondragstart=e=>e.dataTransfer.setData("text/plain",String(i));b.ondragover=e=>e.preventDefault();b.ondrop=e=>{e.preventDefault();const from=+e.dataTransfer.getData("text/plain");if(Number.isInteger(from)&&from>=0&&from<pages.length&&from!==i)run(async()=>{snapshot();const [item]=pages.splice(from,1);pages.splice(i,0,item);index=i;await showPage(true);});};aside.append(b);});
  for(let i=0;i<pages.length;i++){if(token!==thumbToken)return;const p=pages[i],b=aside.children[i];try{const {canvas}=await renderPage(sources.get(p.source).pdf,p.num,Math.min(110/p.w,135/p.h));if(token!==thumbToken)return;const img=document.createElement("img");img.src=canvas.toDataURL();img.alt="ページ "+(i+1);b.prepend(img);}catch{}}
}
function overlaps(r,s){return r[0]<s[0]+s[2]&&r[0]+r[2]>s[0]&&r[1]<s[1]+s[3]&&r[1]+r[3]>s[1];}
function point(e){const r=layer.getBoundingClientRect();return {x:(e.clientX-r.left)/scale,y:(e.clientY-r.top)/scale};}
function geom(el,o){Object.assign(el.style,{left:o.x+"px",top:o.y+"px",width:o.w+"px",height:o.h+"px",transform:"rotate("+(o.angle||0)+"deg)",border:o.bw?o.bw+"px solid "+o.border:"1px solid transparent",background:o.fill||"transparent",fontFamily:o.font,fontSize:o.size+"px",color:o.color});if(o.type==="line"){el.style.border="1px solid transparent";const l=el.querySelector(".shape-line");if(l)l.style.borderTop=Math.max(1,o.bw)+"px solid "+o.border;}}
function drawObjects(){
  activeBody=null;activeMath=null;caret=null;
  layer.replaceChildren();if(!pg())return;layer.classList.toggle("drawing",!["edit","select"].includes(mode));
  for(const r of pg().redactions){const el=document.createElement("div");el.className="mask";Object.assign(el.style,{left:r.rect[0]+"px",top:r.rect[1]+"px",width:r.rect[2]+"px",height:r.rect[3]+"px",background:r.black?"black":"white"});layer.append(el);}
  if(mode==="edit")for(const l of lines){if(pg().redactions.some(r=>l.rects.some(s=>overlaps(s,r.rect))))continue;
    const hit=document.createElement("div");hit.className="text-hit";Object.assign(hit.style,{left:l.x+"px",top:l.y+"px",width:Math.max(l.w,5)+"px",height:Math.max(l.h,5)+"px"});hit.title="クリックして文章編集";hit.onclick=()=>run(()=>editOriginal(l));layer.append(hit);}
  if(pg().crop){const [x,y,w,h]=pg().crop,el=document.createElement("div");el.className="drag-preview";Object.assign(el.style,{left:x+"px",top:y+"px",width:w+"px",height:h+"px",background:"transparent",border:"2px dashed #f59e0b"});layer.append(el);}
  for(const o of pg().objects)mount(o);
  inspector();
}
function mount(o){
  const el=document.createElement("div");el.className="object"+(o.id===selected?" selected":"");el.dataset.id=o.id;el.tabIndex=0;
  if(o.type==="text"||o.type==="note"){
    const body=document.createElement("div");body.className="body";body.contentEditable=mode==="select"?"false":"true";body.spellcheck=false;hydrate(body,o.html);el.append(body);
    body.addEventListener("focusin",e=>{if(activeBody!==body){saveBody();snapshot();}select(o.id);activeBody=body;const mf=e.composedPath().find(n=>n.tagName==="MATH-FIELD");if(mf){activeMath=mf;tab("math");}});
    body.addEventListener("input",()=>{o.html=serialize(body);markDirty();});
    body.addEventListener("beforeinput",e=>{if(!body.dataset.editing){snapshot();body.dataset.editing="1";}});
    body.addEventListener("paste",e=>{if(e.composedPath().some(n=>n.tagName==="MATH-FIELD"))return;e.preventDefault();document.execCommand("insertText",false,e.clipboardData.getData("text/plain"));});
    body.addEventListener("pointerdown",e=>{if(mode!=="select"){select(o.id);if(!e.composedPath().some(n=>n.tagName==="MATH-FIELD"))activeMath=null;}});
    body.addEventListener("dblclick",()=>{if(mode==="select"){mode="edit";body.contentEditable="true";body.focus();}});
    body.addEventListener("keydown",e=>{if(e.composedPath().some(n=>n.tagName==="MATH-FIELD"))return;if(e.key==="Escape"){e.preventDefault();saveBody();body.blur();activeBody=null;activeMath=null;setMode("select");}});
  }else if(o.type==="image"){const img=document.createElement("img");img.className="image";img.src=o.src;img.draggable=false;el.append(img);}
  else if(o.type==="line"){const l=document.createElement("div");l.className="shape-line";el.append(l);}
  const move=document.createElement("div");move.className="move";move.title="ドラッグして移動";move.onpointerdown=e=>startTransform(e,o,el,"move");el.append(move);
  for(const [pos,x,y] of [["nw",0,0],["n",50,0],["ne",100,0],["e",100,50],["se",100,100],["s",50,100],["sw",0,100],["w",0,50]]){
    const h=document.createElement("div");h.className="handle";h.style.left=x+"%";h.style.top=y+"%";h.style.cursor=pos+"-resize";h.onpointerdown=e=>startTransform(e,o,el,pos);el.append(h);}
  const rot=document.createElement("div");rot.className="handle rotate";rot.title="回転";rot.onpointerdown=e=>startTransform(e,o,el,"rotate");el.append(rot);
  geom(el,o);
  el.addEventListener("pointerdown",e=>{if(e.target.closest(".handle,.move"))return;if(e.composedPath().some(n=>n.tagName==="MATH-FIELD"))return;select(o.id);if(mode==="select"||!["text","note"].includes(o.type)||e.target===el)startTransform(e,o,el,"move");});
  layer.append(el);
  return el;
}
function select(id){selected=id;layer.querySelectorAll(".object").forEach(el=>el.classList.toggle("selected",el.dataset.id===id));inspector();}
function focusObject(o){selected=o.id;drawObjects();const b=layer.querySelector('[data-id="'+o.id+'"] .body');if(b){b.contentEditable="true";b.focus();const r=document.createRange();r.selectNodeContents(b);r.collapse(false);const s=getSelection();s.removeAllRanges();s.addRange(r);caret=r.cloneRange();activeBody=b;}}
function editOriginal(l){snapshot();const p=pg();for(const r of l.rects)p.redactions.push({rect:[r[0],r[1],r[2],r[3]],black:false});const w=Math.max(l.w+12,Math.min(230,p.w-l.x));const o=base("text",[Math.max(0,l.x-3),Math.max(0,l.y-3),Math.min(w,p.w-l.x+3),Math.min(p.h-l.y+3,Math.max(l.h+14,l.size*2.2))]);o.size=Math.max(4,l.size);o.html=esc(l.text).replace(/\n/g,"<br>");o.original=true;p.objects.push(o);focusObject(o);}
function inspector(){const o=obj();$("selectionName").textContent=o?({text:"テキストボックス",image:"画像",rect:"四角形",line:"線",note:"コメント",highlight:"ハイライト",underline:"下線",strike:"取り消し線",white:"白塗り"})[o.type]||o.type:"未選択";
  for(const [id,k] of [["px","x"],["py","y"],["pw","w"],["ph","h"],["pr","angle"],["bw","bw"]]){$(id).disabled=!o;if(o)$(id).value=Math.round((o[k]||0)*10)/10;else $(id).value="";}
  for(const id of ["border","fill","nofill"])$(id).disabled=!o;
  if(o){$("border").value=o.border||"#2563eb";$("fill").value=/^#[0-9a-f]{6}$/i.test(o.fill||"")?o.fill:"#ffffff";$("nofill").checked=!o.fill;}
}
for(const [id,k] of [["px","x"],["py","y"],["pw","w"],["ph","h"],["pr","angle"],["bw","bw"],["border","border"],["fill","fill"],["nofill","fill"]]){
  $(id).addEventListener("change",()=>{const o=obj();if(!o)return;snapshot();let v=$(id).value;if(id==="nofill")v=$(id).checked?null:$("fill").value;else if(!["border","fill"].includes(id))v=Number(v);if(["w","h"].includes(k))v=Math.max(5,Math.min(4000,v));if(k==="bw")v=Math.max(0,Math.min(12,v));o[k]=v;drawObjects();});
}
function startTransform(e,o,el,kind){
  if(e.button!==0)return;e.preventDefault();e.stopPropagation();syncAll();snapshot();select(o.id);const p=point(e),orig=clone(o),center={x:o.x+o.w/2,y:o.y+o.h/2},a=(o.angle||0)*Math.PI/180,cs=Math.cos(a),sn=Math.sin(a);
  const move=ev=>{const q=point(ev),dx=q.x-p.x,dy=q.y-p.y;if(kind==="move"){o.x=orig.x+dx;o.y=orig.y+dy;}
    else if(kind==="rotate"){o.angle=orig.angle+(Math.atan2(q.y-center.y,q.x-center.x)-Math.atan2(p.y-center.y,p.x-center.x))*180/Math.PI;if(ev.shiftKey)o.angle=Math.round(o.angle/15)*15;}
    else{const lx=dx*cs+dy*sn,ly=-dx*sn+dy*cs;let l=-orig.w/2,r=orig.w/2,t=-orig.h/2,b=orig.h/2;
      if(kind.includes("w"))l=Math.min(r-8,l+lx);if(kind.includes("e"))r=Math.max(l+8,r+lx);if(kind.includes("n"))t=Math.min(b-8,t+ly);if(kind.includes("s"))b=Math.max(t+8,b+ly);
      const cx=(l+r)/2,cy=(t+b)/2;o.w=r-l;o.h=b-t;o.x=center.x+cx*cs-cy*sn-o.w/2;o.y=center.y+cx*sn+cy*cs-o.h/2;}
    geom(el,o);inspector();};
  const end=()=>{window.removeEventListener("pointermove",move);window.removeEventListener("pointerup",end);window.removeEventListener("pointercancel",end);dirty=true;};
  window.addEventListener("pointermove",move);window.addEventListener("pointerup",end);window.addEventListener("pointercancel",end);
}
layer.addEventListener("pointerdown",e=>{
  if(!pg()||e.button!==0||["edit","select"].includes(mode)||e.target.closest(".object"))return;
  e.preventDefault();const a=point(e),preview=document.createElement("div");preview.className="drag-preview";layer.append(preview);draw={a,preview};
  layer.setPointerCapture(e.pointerId);
});
layer.addEventListener("pointermove",e=>{if(!draw)return;const b=point(e),a=draw.a;Object.assign(draw.preview.style,{left:Math.min(a.x,b.x)+"px",top:Math.min(a.y,b.y)+"px",width:Math.abs(a.x-b.x)+"px",height:Math.abs(a.y-b.y)+"px"});});
layer.addEventListener("pointercancel",()=>{draw?.preview.remove();draw=null;});
layer.addEventListener("pointerup",e=>{if(!draw)return;const a=draw.a,b=point(e);draw.preview.remove();draw=null;let x=Math.max(0,Math.min(a.x,b.x)),y=Math.max(0,Math.min(a.y,b.y)),w=Math.min(pg().w-x,Math.abs(a.x-b.x)),h=Math.min(pg().h-y,Math.abs(a.y-b.y));
  if(w<4||h<4){if(mode==="text"||mode==="note"){w=Math.min(220,pg().w-x);h=Math.min(70,pg().h-y);}else return;}
  run(()=>createObject([x,y,w,h]));});
async function createObject(r){snapshot();const p=pg();if(mode==="crop"){p.crop=r;drawObjects();return;}if(mode==="redact"){if(confirm("指定範囲の文字・画像・線画を保存時に削除しますか？"))p.redactions.push({rect:r,black:true});drawObjects();return;}
  const o=base(mode,r);if(mode==="image"){pendingImage={object:o,page:p.id};$("image").click();return;}
  if(mode==="rect"){o.bw=1.5;o.border=$("color").value;}
  if(mode==="line"){o.bw=1.5;o.border=$("color").value;}
  if(mode==="highlight")o.fill="#fff17688";
  if(mode==="white")o.fill="#ffffff";
  if(mode==="underline"||mode==="strike"){o.type="line";o.y=r[1]+(mode==="underline"?r[3]-1:r[3]/2);o.h=2;o.bw=1;o.border=$("color").value;}
  p.objects.push(o);if(["text","note"].includes(o.type)){mode="edit";focusObject(o);}else{mode="select";selected=o.id;drawObjects();}
}
let pendingImage=null;
$("image").onchange=async()=>{const f=$("image").files[0];$("image").value="";if(!f||!pendingImage)return;const reader=new FileReader();reader.onload=()=>{const p=pages.find(p=>p.id===pendingImage.page);if(p){pendingImage.object.src=reader.result;p.objects.push(pendingImage.object);if(p===pg()){selected=pendingImage.object.id;mode="select";drawObjects();}}pendingImage=null;};reader.readAsDataURL(f);};
document.addEventListener("selectionchange",()=>{const s=getSelection();if(!s?.rangeCount)return;const r=s.getRangeAt(0),n=r.commonAncestorContainer.nodeType===1?r.commonAncestorContainer:r.commonAncestorContainer.parentElement;const b=n?.closest(".body");if(b&&layer.contains(b)){activeBody=b;caret=r.cloneRange();}});
function restoreCaret(){if(!activeBody?.isConnected){const o=obj();if(!o||!["text","note"].includes(o.type))return false;activeBody=layer.querySelector('[data-id="'+o.id+'"] .body');}activeBody.contentEditable="true";activeBody.focus();if(caret&&activeBody.contains(caret.commonAncestorContainer)){const s=getSelection();s.removeAllRanges();s.addRange(caret);}else{const r=document.createRange();r.selectNodeContents(activeBody);r.collapse(false);const s=getSelection();s.removeAllRanges();s.addRange(r);}return true;}
async function insertEquation(template=""){
  requireDoc();
  await ensureMath();
  if(activeMath?.isConnected&&activeMath.closest(".object")?.dataset.id===selected){activeMath.focus();if(template){snapshot();activeMath.insert(template,{selectionMode:"placeholder"});}saveBody();return;}
  if(!restoreCaret()){hint("テキストボックス内の数式を入れたい位置をクリックして Alt+= を押してください。");return;}
  snapshot();const s=getSelection(),range=s.rangeCount?s.getRangeAt(0):null;if(!range||!activeBody.contains(range.commonAncestorContainer))return;
  const mf=document.createElement("math-field");mf.setAttribute("contenteditable","false");mf.setAttribute("math-virtual-keyboard-policy","manual");range.deleteContents();range.insertNode(mf);
  const tail=document.createTextNode("\u00a0");mf.after(tail);
  mf.value="";activeMath=mf;tab("math");mf.focus();if(template)mf.insert(template,{selectionMode:"placeholder"});saveBody();
}
function exitMath(){if(!activeMath?.isConnected)return;const mf=activeMath,b=mf.closest(".body");activeMath=null;b.focus();const r=document.createRange();r.setStartAfter(mf);r.collapse(true);const s=getSelection();s.removeAllRanges();s.addRange(r);caret=r.cloneRange();activeBody=b;saveBody();tab("home");}
layer.addEventListener("input",e=>{const mf=e.composedPath().find(n=>n.tagName==="MATH-FIELD");if(mf){const b=mf.closest(".body");if(b){const o=pg().objects.find(x=>x.id===b.closest(".object").dataset.id);o.html=serialize(b);dirty=true;}}});
layer.addEventListener("focusin",e=>{const mf=e.composedPath().find(n=>n.tagName==="MATH-FIELD");if(mf){activeMath=mf;activeBody=mf.closest(".body");select(mf.closest(".object").dataset.id);tab("math");}});
layer.addEventListener("keydown",e=>{if(e.composedPath().some(n=>n.tagName==="MATH-FIELD")&&e.key==="Escape"){e.preventDefault();e.stopPropagation();exitMath();}});
document.querySelectorAll("[data-math],[data-format],#ribbon button[data-act='equation'],#ribbon button[data-act='exitMath'],[data-tab]").forEach(b=>b.addEventListener("pointerdown",e=>e.preventDefault()));
document.querySelectorAll("[data-math]").forEach(b=>b.onclick=()=>run(()=>insertEquation(b.dataset.math)));
function format(cmd,value=null){if(!restoreCaret())return;document.execCommand(cmd,false,value);saveBody();dirty=true;}
document.querySelectorAll("[data-format]").forEach(b=>b.onclick=()=>format(b.dataset.format));
$("font").onchange=()=>{if(activeBody)format("fontName",$("font").value);else if(obj()){snapshot();obj().font=$("font").value;drawObjects();}};
$("size").onchange=()=>{const n=Math.max(4,Math.min(144,+$("size").value||12));if(restoreCaret()){const s=getSelection();if(s.rangeCount&&!s.isCollapsed){document.execCommand("fontSize",false,"7");activeBody.querySelectorAll('font[size="7"]').forEach(f=>{f.removeAttribute("size");f.style.fontSize=n+"px";});saveBody();}else if(obj()){snapshot();obj().size=n;geom(activeBody.closest(".object"),obj());}}};
$("color").onchange=()=>{if(activeBody)format("foreColor",$("color").value);else if(obj()){snapshot();obj().color=$("color").value;drawObjects();}};
async function rotate(){requireDoc();const PDFLib=await ensureLib();snapshot();const p=pg(),src=sources.get(p.source),d=await PDFLib.PDFDocument.create(),original=await PDFLib.PDFDocument.load(src.bytes),[page]=await d.copyPages(original,[p.num]);d.addPage(page);page.setRotation(PDFLib.degrees((page.getRotation().angle+90)%360));const [n]=await addSource(await d.save());const h=p.h;for(const o of p.objects){const cx=o.x+o.w/2,cy=o.y+o.h/2;o.x=h-cy-o.w/2;o.y=cx-o.h/2;o.angle=(o.angle||0)+90;}const rot=r=>[h-r[1]-r[3],r[0],r[3],r[2]];p.redactions.forEach(r=>r.rect=rot(r.rect));if(p.crop)p.crop=rot(p.crop);p.source=n.source;p.num=0;p.w=n.w;p.h=n.h;await showPage(true);}
async function exportPDF(subset=pages,password=null){requireDoc();syncAll();const bytes=await compose(sources,subset);const result=password?await encryptPDF(bytes,password):bytes;download(result,name+(subset.length===pages.length?"_edited":"_extract")+".pdf","application/pdf");status("PDFを保存しました。編集情報を残す場合は編集データも保存してください。");}
async function saveProject(){requireDoc();syncAll();const used=[...new Set(pages.map(p=>p.source))];const data={version:1,name,pages,sources:used.map(id=>({id,bytes:base64(sources.get(id).bytes)}))};download(JSON.stringify(data),name+".pdfedit","application/json");dirty=false;}
async function openProject(file){if(dirty&&!confirm("未保存の編集データを破棄しますか？"))return;const data=JSON.parse(await file.text());if(data.version!==1||!Array.isArray(data.pages)||!data.pages.length||!Array.isArray(data.sources))throw Error("編集データの形式が不正です。");
  const mapping=new Map();for(const s of data.sources){const pp=await addSource(unbase64(s.bytes));mapping.set(s.id,pp);}
  const next=[];for(const p of data.pages){const ref=mapping.get(p.source)?.[p.num];if(!ref)throw Error("編集データのページが不正です。");const clean={...ref,id:uid(),objects:[],redactions:[],crop:null};for(const o of p.objects||[]){if(!["text","note","image","line","rect","white","highlight"].includes(o.type))continue;const v=base(o.type,[0,0,50,50]);for(const k of ["x","y","w","h","angle","size","bw"])if(Number.isFinite(o[k]))v[k]=Math.max(-5000,Math.min(5000,o[k]));v.w=Math.max(5,v.w);v.h=Math.max(5,v.h);v.size=Math.max(4,Math.min(144,v.size));for(const k of ["color","border","fill"])if(/^#[0-9a-f]{6}([0-9a-f]{2})?$/i.test(o[k]||""))v[k]=o[k];if(["Yu Gothic","Meiryo","Arial","Times New Roman","Consolas"].includes(o.font))v.font=o.font;v.html=safeHTML(o.html);if(o.type==="image"){if(!/^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/.test(o.src||""))continue;v.src=o.src;}clean.objects.push(v);}
    const valid=r=>Array.isArray(r)&&r.length===4&&r.every(Number.isFinite)&&r[2]>0&&r[3]>0;clean.redactions=(p.redactions||[]).filter(r=>valid(r.rect)).map(r=>({rect:r.rect,black:!!r.black}));if(valid(p.crop))clean.crop=p.crop;next.push(clean);}
  pages=next;index=0;history=[];future=[];dirty=false;name=String(data.name||"document");$("filename").textContent=name;await showPage(true);}
async function allText(){syncAll();const chunks=[];for(const p of pages){const blocks=await getLines(sources.get(p.source).pdf,p.num);chunks.push(blocks.filter(b=>!p.redactions.some(r=>b.rects.some(s=>overlaps(s,r.rect)))).map(b=>b.text).concat(p.objects.filter(o=>["text","note"].includes(o.type)).map(o=>textFrom(o.html))).join("\n"));}return chunks;}
async function continuousView(){requireDoc();syncAll();continuous=true;sheet.hidden=true;$("continuous").hidden=false;$("continuous").replaceChildren();for(let i=0;i<pages.length;i++){if(!continuous)return;const p=pages[i],{canvas}=await renderPage(sources.get(p.source).pdf,p.num,Math.min(1,680/p.w));canvas.className="continuous-page";canvas.title="ページ "+(i+1)+"（クリックして編集）";canvas.onclick=()=>run(()=>go(i));$("continuous").append(canvas);}hint("連続閲覧は元PDFのプレビューです。クリックして編集ページに戻ります。");}
let fileMode="open";
$("file").onchange=()=>{const files=[...$("file").files];$("file").value="";run(()=>loadFiles(files,fileMode==="merge"));};
$("project").onchange=()=>{const f=$("project").files[0];$("project").value="";if(f)run(()=>openProject(f));};
const actions={
 open:()=>{fileMode="open";$("file").click();},merge:()=>{fileMode="merge";$("file").click();},new:newDoc,save:()=>exportPDF(),projectSave:saveProject,projectOpen:()=>$("project").click(),
 undo:()=>undo(),redo:()=>undo(true),collapse,equation:()=>insertEquation(),exitMath,
 password:()=>{const p=prompt("保存パスワード（半角英数字、4〜64文字）");if(p)return exportPDF(pages,p);},
 remove:()=>{const o=obj();if(!o)return;snapshot();pg().objects=pg().objects.filter(x=>x.id!==o.id);selected=null;activeBody=null;activeMath=null;caret=null;drawObjects();},
 front:()=>{const o=obj();if(o){snapshot();pg().objects=pg().objects.filter(x=>x!==o).concat(o);drawObjects();}},back:()=>{const o=obj();if(o){snapshot();pg().objects=[o,...pg().objects.filter(x=>x!==o)];drawObjects();}},
 prev:()=>go(index-1),next:()=>go(index+1),zoomIn:()=>zoom(scale*1.2),zoomOut:()=>zoom(scale/1.2),fit:()=>zoom((workspace.clientWidth-65)/pg().w),continuous:continuousView,
 blank:async()=>{requireDoc();snapshot();pages.splice(index+1,0,...await blankSource());index++;await showPage(true);},
 duplicate:async()=>{requireDoc();snapshot();const p=clone(pg());p.id=uid();p.objects.forEach(o=>o.id=uid());pages.splice(index+1,0,p);index++;await showPage(true);},
 deletePage:async()=>{requireDoc();if(pages.length===1)throw Error("最後のページは削除できません。");if(confirm("このページを削除しますか？")){snapshot();pages.splice(index,1);index=Math.min(index,pages.length-1);await showPage(true);}},
 up:()=>movePage(-1),down:()=>movePage(1),rotate,extract:()=>exportPDF([pg()]),
 stamp:()=>{requireDoc();snapshot();pages.forEach((p,i)=>{const o=base("text",[20,p.h-35,p.w-40,25]);o.html='<div style="text-align:center">'+(i+1)+" / "+pages.length+"</div>";p.objects.push(o);});drawObjects();},
 search:async()=>{requireDoc();const q=prompt("検索文字");if(!q)return;for(let step=0;step<pages.length;step++){const i=(index+step)%pages.length,p=pages[i],blocks=await getLines(sources.get(p.source).pdf,p.num);if(blocks.some(b=>b.text.includes(q))||p.objects.some(o=>textFrom(o.html).includes(q))){await go(i);hint("検索結果：ページ "+(i+1));return;}}hint("見つかりませんでした。");},
 png:async()=>{requireDoc();syncAll();const c=await imageOfPage(await compose(sources,[pg()]));c.toBlob(b=>download(b,name+".png","image/png"));},
 txt:async()=>download((await allText()).join("\n\n"),name+".txt","text/plain;charset=utf-8")
};
async function zoom(n){requireDoc();syncAll();scale=Math.max(.25,Math.min(3,n));await showPage();}
async function movePage(delta){requireDoc();const i=index+delta;if(i<0||i>=pages.length)return;snapshot();[pages[index],pages[i]]=[pages[i],pages[index]];index=i;await showPage(true);}
async function run(fn){if(busy)return;try{busy=true;await fn();}catch(e){console.error(e);hint("エラー："+(e.message||e));status("操作に失敗しました。上部のエラーを確認してください。");}finally{busy=false;}}
document.querySelectorAll("[data-act]").forEach(b=>b.onclick=()=>run(()=>actions[b.dataset.act]?.()));
document.addEventListener("keydown",e=>{
  const k=e.key.toLowerCase(),inMath=e.composedPath().some(n=>n.tagName==="MATH-FIELD"),editable=e.composedPath().some(n=>n.classList?.contains("body")&&n.isContentEditable),ctrl=e.ctrlKey||e.metaKey;
  if(ctrl&&k==="f1"){e.preventDefault();collapse();return;}
  if(e.altKey&&(k==="="||e.code==="Equal")){e.preventDefault();run(()=>insertEquation());return;}
  if(inMath)return;
  if(ctrl&&editable){
    const commands={b:"bold",i:"italic",u:"underline",l:"justifyLeft",e:"justifyCenter",r:"justifyRight",j:"justifyFull"," ":"removeFormat"};
    if(commands[k]){e.preventDefault();format(commands[k]);return;}
    if(k==="="||k==="+"||e.code==="Equal"){e.preventDefault();format(e.shiftKey?"superscript":"subscript");return;}
    if(k==="z"||k==="y"||k==="a"||k==="c"||k==="v"||k==="x")return;
  }
  if(ctrl&&k==="s"){e.preventDefault();run(actions.save);return;}
  if(ctrl&&k==="o"){e.preventDefault();actions.open();return;}
  if(ctrl&&k==="z"){e.preventDefault();run(()=>undo(e.shiftKey));return;}
  if(ctrl&&k==="y"){e.preventDefault();run(()=>undo(true));return;}
  if(k==="delete"&&!editable&&!["INPUT","TEXTAREA","SELECT"].includes(e.target.tagName)){e.preventDefault();run(actions.remove);}
});
workspace.ondragover=e=>{if(e.dataTransfer.types.includes("Files"))e.preventDefault();};
workspace.ondrop=e=>{if(e.dataTransfer.files.length){e.preventDefault();run(()=>loadFiles([...e.dataTransfer.files]));}};
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue="";}});
setMode("edit");
status("準備完了 · v1.2.2");
// Stable startup marker for diagnostics; independent of external CDNs.
document.documentElement.dataset.editorReady="true";
export {actions,allText,run,pg,pages,sources,compose,download,name,snapshot,showPage,requireDoc,syncAll,addSource,base};
import("./conversions.mjs?v=122").then(m=>m.install({actions,allText,pg,getPages:()=>pages,sources,compose,download,getName:()=>name,snapshot,showPage,requireDoc,syncAll,addSource,base,hint,status})).catch(e=>hint("追加変換機能の読み込みに失敗："+e.message));
