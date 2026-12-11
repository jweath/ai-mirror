'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const source = readFileSync(require.resolve('../web/final-delivery.js'), 'utf8');

// Offline DOM adapter. Every URL, filename and ItemID is synthetic.
class Element {
  constructor(tag) { this.tagName=tag; this.children=[]; this._text=''; this.hidden=false; }
  set textContent(value) { this._text=String(value); this.children=[]; }
  get textContent() { return this._text+this.children.map(child=>child.textContent).join(''); }
  set innerHTML(_) { throw new Error('Receipt rendering must not interpret markup'); }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children=children; this._text=''; }
  walk() { return this.children.flatMap(child=>[child,...child.walk()]); }
}
function setup() {
  const target=new Element('section');target.id='project-final-delivery';target.hidden=true;
  const context=vm.createContext({URL,document:{createElement:tag=>new Element(tag),getElementById:id=>id===target.id?target:null},
    fetch(){throw new Error('Offline renderer must not fetch');}});
  vm.runInContext(source,context);
  return {target,render:context.renderFinalDelivery,clear:context.clearFinalDelivery};
}
function data() {
  return {status:'saved_handoff_and_receipt_links',links:{
    final_commit:['https://github.com/example/app/commit/abcdef1234'],
    presentation:['https://example.com/submitted-readme'],promo_video:[],reflection:[]},
    attachment_receipts:{
      promo_video:[{url:'https://outlook.office365.com/owa/?ItemID=SYNTHETIC-VIDEO',filename:'Synthetic Promo.mp4'}],
      reflection:[{url:'https://outlook.office365.com/owa/?ItemID=SYNTHETIC-REFLECTION',filename:'Synthetic Reflection.pdf'}],
    }};
}

test('keeps direct links distinct and labels email references as opening the original email',async()=>{
  const {target,render}=setup();
  await render('synthetic-project',true,async()=>data());
  assert.equal(target.hidden,false);
  const anchors=target.walk().filter(node=>node.tagName==='a');
  assert.equal(anchors.length,4);
  assert.ok(anchors.some(a=>a.textContent==='Open final commit'));
  assert.ok(anchors.some(a=>a.textContent==='Open presentation / readme'));
  for(const filename of ['Synthetic Promo.mp4','Synthetic Reflection.pdf']){
    const a=anchors.find(a=>a.textContent==='Open submission email • '+filename);
    assert.ok(a);assert.equal(new URL(a.href).hostname,'outlook.office365.com');
    assert.equal(a.target,'_blank');assert.equal(a.rel,'noopener noreferrer');assert.equal(a.referrerPolicy,'no-referrer');
    assert.match(a.title,/original email/i);assert.match(a.title,/not (?:the )?attachment/i);
  }
  assert.match(target.textContent,/original UGA Outlook message/i);
  const list=target.walk().find(node=>node.tagName==='dl');
  for(const row of list.children){if(['Promo video','Reflection'].includes(row.children[0].textContent))assert.doesNotMatch(row.children[1].textContent,/No verified link recorded/);}
});

test('rejects unsafe email references in a response without damaging valid direct links',async()=>{
  const {target,render}=setup(),response=data();
  response.attachment_receipts.promo_video=[
    {url:'https://example.com/owa/?ItemID=SYNTHETIC',filename:'Synthetic Wrong Host.mp4'},
    {url:'https://outlook.office365.com/mail/?ItemID=SYNTHETIC',filename:'Synthetic Wrong Path.mp4'},
    {url:'https://outlook.office365.com/owa/',filename:'Synthetic Missing ID.mp4'},
    {url:'https://outlook.office365.com/owa/?ItemID=SYNTHETIC&token=secret',filename:'Synthetic Token.mp4'},
    {url:'https://outlook.office365.com/owa/?ItemID=SYNTHETIC',filename:'folder/Unsafe.mp4'},
  ];
  response.attachment_receipts.reflection=[];
  await render('synthetic-project',true,async()=>response);
  const anchors=target.walk().filter(node=>node.tagName==='a');
  assert.equal(anchors.length,2);assert.ok(anchors.every(a=>!a.textContent.startsWith('Open submission email')));
  assert.ok(anchors.some(a=>a.textContent==='Open final commit'));
});

test('noninstructor and cleared stale requests cannot render attachment reference data',async()=>{
  const {target,render,clear}=setup();let calls=0;
  await render('synthetic-project',false,async()=>{calls++;return data();});
  assert.equal(calls,0);assert.equal(target.hidden,true);assert.equal(target.children.length,0);
  let resolve;
  const pending=render('synthetic-project',true,()=>new Promise(done=>{resolve=done;}));
  clear();resolve(data());await pending;
  assert.equal(target.hidden,true);assert.equal(target.children.length,0);
});
