'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source=fs.readFileSync('web/course.js','utf8');
class Node {
 constructor(tag,doc){this.tagName=tag;this.doc=doc;this.children=[];this.dataset={};this.attributes={};this.hidden=false;this.className='';this._text='';this.classList={toggle(){},add(){},remove(){}};}
 get textContent(){return this._text+this.children.map(n=>n.textContent||'').join('');}
 set textContent(value){this._text=String(value);this.children=[];}
 get lastChild(){return this.children.at(-1);}
 append(...nodes){for(const n of nodes){n.parentElement=this;this.children.push(n);}}
 prepend(n){n.parentElement=this;this.children.unshift(n);}
 insertBefore(n,ref){n.parentElement=this;this.children.splice(this.children.indexOf(ref),0,n);}
 replaceChildren(...nodes){this.children=[];this._text='';this.append(...nodes);}
 replaceWith(n){const p=this.parentElement;n.parentElement=p;p.children.splice(p.children.indexOf(this),1,n);this.parentElement=null;}
 remove(){if(this.parentElement){const p=this.parentElement;p.children.splice(p.children.indexOf(this),1);this.parentElement=null;}}
 setAttribute(k,v){this.attributes[k]=String(v);}
 getAttribute(k){return this.attributes[k]??null;}
 querySelector(selector){return this.walk().find(n=>selector.startsWith('.')?n.className.split(' ').includes(selector.slice(1)):n.tagName===selector)||null;}
 walk(){return this.children.flatMap(n=>[n,...(n.walk?n.walk():[])]);}
 focus(){this.doc.activeElement=this;}
 addEventListener(){}
}
const doc={createElement(tag){return new Node(tag,this);},getElementById(id){return this.body.walk().find(n=>n.id===id)||null;},querySelector(selector){return this.body.querySelector(selector);},querySelectorAll(selector){return selector==='[data-project]'?this.body.walk().filter(n=>n.dataset.project):[];}};
doc.body=new Node('body',doc);doc.body.dataset.courseBase='/synthetic-course';
const make=(id,parent=doc.body,tag='div')=>{const n=new Node(tag,doc);n.id=id;parent.append(n);return n;};
const heading=make('heading');make('board-title',heading);for(const id of ['overview','result-count','course-label','project-current','project-showcase','activity'])make(id);
const detail=make('project-detail');const back=new Node('a',doc);back.className='project-back';back.href='#';detail.append(back);
const scrolls=[];const context=vm.createContext({document:doc,matchMedia:()=>({matches:false}),URL,URLSearchParams,Intl,console,location:{hash:''},scrollY:812,scrollTo:(...args)=>scrolls.push(args),fetch:()=>{throw Error('Offline test must not fetch');},projectName:p=>p.name,renderShowcase:()=>{},galleryPositions:new Map(),clearFinalDelivery:()=>{},renderFinalDelivery:()=>{}});
vm.runInContext(source.slice(0,source.indexOf("$('login-form').addEventListener")),context);
vm.runInContext('renderCurrent=()=>{};loadEvents=()=>{};',context);
const fixtures=[{id:'alpha',name:'Alpha'},{id:'ai-assisted-radiology',name:'Synthetic Imaging'},{id:'gamma&delta',name:'Gamma <script>plain text</script>'}].map(p=>({...p,showcase_revision:1,activity_revision:1,revision:1}));
context.fixtures=fixtures;vm.runInContext('snapshot={projects:fixtures};returnProject="alpha";returnScroll=812;',context);
const select=id=>{context.location.hash='#project='+encodeURIComponent(id);vm.runInContext('syncView(true)',context);return doc.getElementById('project-navigation');};
const control=(nav,direction)=>nav.children.find(n=>n.className.includes('project-navigation-'+direction));
let nav=select('alpha');
assert.equal(nav.tagName,'nav');assert.equal(nav.attributes['aria-label'],'Project navigation');assert.equal(detail.children[0],nav);assert.equal(detail.querySelector('.project-back'),null);
assert.equal(control(nav,'previous').attributes['aria-disabled'],'true');assert.equal(control(nav,'previous').href,undefined);assert.equal(control(nav,'next').href,'#project=ai-assisted-radiology');assert.match(nav.textContent,/Project 1 of 3/);
nav=select('ai-assisted-radiology');assert.equal(control(nav,'previous').href,'#project=alpha');assert.equal(control(nav,'next').href,'#project=gamma%26delta');assert.match(nav.textContent,/Project 2 of 3/);assert.equal(doc.activeElement,doc.getElementById('board-title'));assert.deepEqual(scrolls.at(-1),[0,0]);
assert.equal(control(nav,'next').children[1].children.length,0);assert.equal(control(nav,'next').attributes['aria-label'],'Next project: Gamma <script>plain text</script>');
const unchanged=nav;vm.runInContext('syncView(false)',context);assert.equal(doc.getElementById('project-navigation'),unchanged,'quiet refresh preserves focused navigation nodes');
nav=select('gamma&delta');assert.equal(control(nav,'previous').href,'#project=ai-assisted-radiology');assert.equal(control(nav,'next').attributes['aria-disabled'],'true');assert.equal(control(nav,'next').href,undefined);assert.match(nav.textContent,/Project 3 of 3/);
context.location.hash='#';vm.runInContext('syncView(true)',context);assert.equal(doc.getElementById('overview').hidden,false);assert.equal(detail.hidden,true);assert.deepEqual(scrolls.at(-1),[0,812]);assert.equal(vm.runInContext('returnProject',context),'alpha');
nav=select('unavailable');assert.match(nav.textContent,/Project unavailable/);assert.equal(nav.children[1].children[0].href,'#');assert.equal(control(nav,'previous').href,undefined);assert.equal(control(nav,'next').href,undefined);
vm.runInContext('snapshot={projects:[fixtures[1]]}',context);nav=select('ai-assisted-radiology');assert.match(nav.textContent,/Project 1 of 1/);assert.equal(control(nav,'previous').attributes['aria-disabled'],'true');assert.equal(control(nav,'next').attributes['aria-disabled'],'true');
const css=fs.readFileSync('web/pinup.css','utf8');assert.match(css,/@media\(max-width:599px\)\{\.project-navigation\{grid-template-columns:repeat\(2,minmax\(0,1fr\)\)/);assert.match(css,/\.project-navigation-overview\{grid-column:1\/-1;grid-row:1/);assert.match(css,/@media print\{\.project-navigation\{display:none\}\}/);
console.log('PASS: first/middle/last/singleton/unknown projects, encoded hashes, native link semantics, inert labels, stable refresh nodes, overview return scroll, mobile and print rules; no network or private data used.');
