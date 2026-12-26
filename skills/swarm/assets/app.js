'use strict';
const $ = id => document.getElementById(id);
const key = location.hash.slice(1) || sessionStorage.getItem('board');
if (key) sessionStorage.setItem('board',key);
history.replaceState(null,'','/');
const labels = new Map(Object.entries({
  starting:'准备中',running:'执行中',pending:'等待中',blocked:'受阻',paused:'已暂停',
  reviewing:'审查中',done:'已完成',failed:'失败',stopped:'已停止',passed:'已通过',reported:'已上报，未验收'
}));
const doneStates = ['passed','reported','failed','stopped'];
let data, team=[], posts=[], current='overview', selected, toastTimer, lastRead=0;
let frame=null, timer=null, honey=true, feedLimit=100, ending=false, failures=0;
const member = id => team.find(m=>m.id===id);
const display = id => id==='coordinator'?'总指挥':id==='all'?'全体成员':id==='reviewer'?'全体审查员':
  id.startsWith('reviewer-')?'审查员 '+id.slice(9):'@'+id;
const clock = at => new Date(at*1000).toLocaleTimeString('zh-CN',{hour12:false});
function duration(n) {
  n=Math.max(0,Math.floor(n));
  const pad=v=>String(v).padStart(2,'0');
  return (n>=3600?pad(Math.floor(n/3600))+':':'')+pad(Math.floor(n/60)%60)+':'+pad(n%60);
}
function el(tag,cls='',text) {
  const e=document.createElement(tag);
  if(cls)e.className=cls;
  if(text!==undefined)e.textContent=text;
  return e;
}
function button(cls,name,click) {
  const b=el('button',cls);
  b.setAttribute('aria-label',name);
  b.onclick=click;
  return b;
}
function toast(message) {
  $('toast').textContent=message;
  $('toast').hidden=false;
  clearTimeout(toastTimer);
  toastTimer=setTimeout(()=>$('toast').hidden=true,3500);
}
async function command(action,payload=null) {
  try {
    const res=await fetch('/command',{method:'POST',headers:{'Content-Type':'application/json','X-Swarm':key},
      body:JSON.stringify({action,payload})});
    if(!res.ok) throw new Error((await res.json()).error||'指令未送达');
    return true;
  } catch(e){toast(e.message);return false;}
}
function people(d) {
  const lead={id:'coordinator',title:d.goal,status:d.live&&d.status==='passed'?'done':d.status,model:'当前会话',summary:d.result};
  const rows=[lead,...d.tasks,...d.reviewers.map(j=>({...j,judge:true,title:'独立审查'}))];
  return rows.map(t=>{
    const active=d.active[t.id], role=t.role||d.workers;
    const source=role.provider==='relay'?'中转 / '+role.owner:role.provider==='codex'?'本机 Codex':'';
    const status=d.status==='paused' && (active||t.status==='running')?'paused':t.status;
    const last=posts.findLast(e=>e.sender===t.id);
    const waiting=(t.depends_on||[]).filter(id=>d.tasks.find(x=>x.id===id)?.status!=='done');
    const label=t.judge?({done:'已通过',blocked:'要求返工',running:'审查中'})[status]:null;
    return {...t,status,last, name:display(t.id),label:label||labels.get(status),
      model:t.model||[source,role.model,role.reasoning,role.service_tier].filter(Boolean).join(' · '),
      note:active?.note||(status==='pending' && waiting.length?'等待 '+waiting.map(display).join('、'):
        t.summary||t.brief||last?.body||t.title)};
  });
}
function tag(m){return el('span','tag '+m.status,m.label);}
function details(id) {
  if(!member(id))return;
  selected=id;
  renderDetails();
  if(!$('detail').open)$('detail').showModal();
}
function renderDetails() {
  const m=member(selected);
  if(!m)return;
  const head=el('div','line');
  head.append(Hive.badge(m.id,m.status,'large'),el('b','',m.name),tag(m));
  const body=$('bio');
  body.replaceChildren(head);
  for (const [title,value] of [
    ['任务',m.title],['模型',m.model],['模型系列',m.role?.family],['方案中的智能排名',m.role?.intelligence],
    ['当前进度',m.note],['说明',m.brief!==m.note?m.brief:''],
    ['依赖',m.depends_on?.map(display).join('、')],['文件',m.files?.join('\n')],
    ['最近发言',m.last && m.last.body!==m.note?m.last.body:'']
  ])if(value)body.append(el('h3','',title),el('p','',value));
  $('contact').hidden=m.id==='coordinator';
}
function show(tab) {
  if(!data)return;
  if(current==='graph'&&tab!=='graph')pauseReplay();
  current=tab;
  for(const v of document.querySelectorAll('.view'))v.hidden=v.id!==tab;
  document.querySelectorAll('nav button').forEach(b=>{
    if(b.dataset.tab===tab)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');
  });
  window.scrollTo(0,0);
  renderView();
}
function taskList() {
  const list=$('tasks');
  const filter=$('taskFilter').value;
  const items=[];
  for(const status of ['blocked','failed','running','paused','pending','done','stopped']){
    if(filter && status!==filter)continue;
    const tasks=team.filter(m=>m.status===status && m.id!=='coordinator' && !m.judge);
    if(!tasks.length)continue;
    const group=el('section','group '+status);
    const header=el('h3','',labels.get(status));
    header.append(el('small','',tasks.length));
    group.append(header);
    for(const m of tasks){
      const card=button('task panel',m.title,()=>details(m.id));
      const info=el('div','info');
      const meta=el('div','meta');
      meta.append(el('span','',m.name));
      if(m.attempt>1)meta.append(el('span','','第 '+m.attempt+' 次'));
      if(data.active[m.id]){
        const jobClock=el('time','job-clock',duration(data.active[m.id].elapsed));
        jobClock.dataset.member=m.id;
        meta.append(jobClock);
      }
      info.append(el('b','',m.title),el('p','clamp',m.note),meta);
      card.append(Hive.badge(m.id,m.status,'large'),info,el('span','arrow','›'));
      group.append(card);
    }
    items.push(group);
  }
  list.replaceChildren(...(items.length?items:[el('p','panel empty',data.tasks.length?'没有匹配的任务':'等待成员上报任务')]));
}
function reviewTable(judges,round) {
  const box=el('div','panel review-table'), table=el('table'), head=table.createTHead().insertRow();
  const column=(row,title,scope='col')=>{
    const th=el('th','',title);
    th.scope=scope;
    row.append(th);
    return th;
  };
  column(head,'审查内容');
  for(const j of judges){
    const b=button('link',display(j.id),()=>details(j.id));
    b.append(el('b','',display(j.id)),el('span','',j.role.model));
    column(head,'').append(b);
  }
  column(head,'逐项结论');
  const body=table.createTBody();
  for(const item of data.review_items){
    const row=body.insertRow(), cell=column(row,'','row');
    const kind=item.id.split(':')[0];
    cell.append(el('small','',({task:'任务',file:'文件',acceptance:'验收',likec4:'图册'})[kind]),
                el('span','',item.label));
    let yes=0, rejected=false;
    for(const j of judges){
      const vote=j.votes[item.id], td=row.insertCell();
      td.dataset.who=display(j.id);
      if(!vote){
        td.append(el('span','waiting',({failed:'失败',running:'审查中',stopped:'已停止'})[j.status]||'待审'));
        continue;
      }
      const passed=vote.status==='pass';
      if(passed)yes++;else rejected=true;
      const evidence=el('details','vote '+(passed?'done':'failed'));
      evidence.dataset.key=JSON.stringify([round,item.id,j.id]);
      const label=item.id==='likec4'&&passed?(j.likec4==='updated'?'已同步':'无影响'):passed?'通过':'返工';
      evidence.append(el('summary','',label),el('p','',vote.evidence));
      td.append(evidence);
    }
    const split=item.id==='likec4' && yes===judges.length && new Set(judges.map(j=>j.likec4)).size>1;
    const all=yes===judges.length && !split;
    row.insertCell().append(el('span','tag '+(rejected||split?'failed':all?'done':'pending'),
      split?'意见不一致':rejected?'返工':all?'全票通过':yes+' / '+judges.length+' 通过'));
  }
  box.append(table);
  return box;
}
function reviewPanel(d) {
  const panel=$('reviews');
  panel.hidden=!d.reviewers.length;
  if(panel.hidden)return;
  const open=new Set([...panel.querySelectorAll('details[open]')].map(e=>e.dataset.key));
  const offsets=[...panel.querySelectorAll('.review-table')].map(t=>[t.scrollLeft,t.scrollTop]);
  const title=el('div','line heading');
  title.append(el('h2','','逐项审查'),el('span','waiting','第 '+d.round+' 轮 · 需全员通过'));
  panel.replaceChildren(title,reviewTable(d.reviewers,d.round));
  if(d.last_rejection){
    const prior=el('details','rejected'), r=d.last_rejection;
    prior.dataset.key='prior'+r.round;
    prior.append(el('summary','','第 '+r.round+' 轮返工意见'),reviewTable(r.reviewers,r.round));
    panel.append(prior);
  }
  for(const e of panel.querySelectorAll('details'))e.open=open.has(e.dataset.key);
  panel.querySelectorAll('.review-table').forEach((t,i)=>{if(offsets[i])t.scrollTo(...offsets[i]);});
}
function overview() {
  const d=data;
  const counts=s=>d.tasks.filter(t=>t.status===s).length;
  const total=d.tasks.length, complete=counts('done');
  const reviewed=d.reviewers.filter(j=>j.status==='done').length;
  const units=total+d.reviewers.length;
  const percent=d.status==='passed'?100:units?Math.min(d.reviewers.length?99:100,Math.floor(100*(complete+reviewed)/units)):0;
  $('goal').textContent=d.goal;
  $('status').textContent=d.live && d.status==='passed'?'已完成':labels.get(d.status);
  $('status').className='tag '+d.status;
  $('round').textContent=d.reviewers.length?'第 '+d.round+' 轮':'仅上报进度，未验收';
  $('bar').setAttribute('aria-valuenow',percent);
  $('bar').firstElementChild.style.width=percent+'%';
  $('percent').textContent=percent+'%';
  const stats=[['done','已完成 '+complete+'/'+total],['running','执行中 '+counts('running')],['pending','等待 '+counts('pending')]];
  for(const s of ['blocked','failed','stopped'])if(counts(s))stats.push([s,labels.get(s)+' '+counts(s)]);
  if(d.reviewers.length)stats.push(['reviewing','审查员通过 '+reviewed+'/'+d.reviewers.length]);
  $('stats').replaceChildren(...stats.map(([s,v])=>el('span',s,v)));
  reviewPanel(d);
  taskList();
  const lead=team[0], header=button('lead','总指挥',()=>details(lead.id));
  const desc=el('div','info');
  desc.append(el('b','',lead.name),el('p','clamp',lead.last?.body||lead.note));
  header.append(Hive.badge(lead.id,lead.status,'large'),desc);
  const crew=el('div','crew');
  for(const m of team.slice(1)){
    const item=button('tile '+m.status,m.name+' '+m.label,()=>details(m.id));
    item.title=m.name+' · '+m.label;
    item.append(Hive.badge(m.id,m.status),el('span','',m.name));
    crew.append(item);
  }
  $('team').replaceChildren(header,crew);
  $('recent').replaceChildren(...posts.slice(-3).reverse().map(e=>message(e,true)));
}
function message(event,short=false) {
  const row=el('article','message'+(short?' compact':''));
  const name=button('author',display(event.sender),()=>details(event.sender));
  name.append(Hive.badge(event.sender,member(event.sender)?.status,'mini'));
  const box=el('div','info'), line=el('div','line');
  line.append(el('b','',display(event.sender)));
  if(event.dest!=='all')line.append(el('span','recipient','→ '+display(event.dest)));
  line.append(el('span','push'),el('time','','#'+event.id+' · '+clock(event.ts)));
  const body=el('p',short?'clamp':'',event.body);
  box.append(line,body);
  if(!short&&event.body.length>420){
    const more=el('button','link','展开全文');
    body.classList.add('short');
    more.onclick=()=>more.textContent=body.classList.toggle('short')?'展开全文':'收起';
    box.append(more);
  }
  row.append(name,box);
  return row;
}
function filters() {
  const names=team.map(m=>m.id);
  const signature=names.join('/');
  if($('from').dataset.names===signature)return;
  $('from').dataset.names=signature;
  for(const [id,placeholder] of [['from','所有发件人'],['dest','所有收件人'],['to','全体成员']]){
    const s=$(id),prev=s.value;
    s.replaceChildren(new Option(placeholder,id==='to'?'all':''));
    if(id!=='from'&&data.reviewers.length)s.add(new Option(display('reviewer'),'reviewer'));
    for(const name of names)if(id!=='to'||name!=='coordinator')s.add(new Option(display(name),name));
    if([...s.options].some(o=>o.value===prev))s.value=prev;
  }
}
function feed() {
  const query=$('search').value.trim().toLowerCase(), from=$('from').value,dest=$('dest').value;
  const visible=posts.filter(e=>(!from||from===e.sender)&&(!dest||dest===e.dest)&&
    [e.body,e.sender,e.dest,display(e.sender),display(e.dest)].join(' ').toLowerCase().includes(query));
  const list=$('feed'),old=list.scrollTop, nodes=[];
  if(visible.length>feedLimit){
    const earlier=el('button','link','加载更早的消息');
    earlier.onclick=()=>{
      const height=list.scrollHeight;
      $('follow').checked=false;feedLimit+=100;feed();
      list.scrollTop=old+list.scrollHeight-height;
    };
    nodes.push(earlier);
  }
  let divider=false;
  for(const e of visible.slice(-feedLimit)){
    if(lastRead && !divider && e.id>lastRead){
      nodes.push(el('div','divider','新消息'));divider=true;
    }
    nodes.push(message(e));
  }
  list.replaceChildren(...(nodes.length?nodes:[el('p','empty','没有匹配的消息')]));
  if($('follow').checked)lastRead=posts.length;
  list.scrollTop=$('follow').checked?list.scrollHeight:old;
  $('latest').hidden=$('follow').checked;
  counts();
}
function roster() {
  const q=$('find').value.trim().toLowerCase(), cards=[];
  const groups=[['总指挥',['coordinator']],['执行中',['running','reviewing']],['需要关注',['blocked','failed']],
    ['等待中',['pending','paused']],['已结束',['done','stopped']]];
  for(const [title,states] of groups){
    const group=el('div','cards');
    for(const m of team) {
      if(!states.includes(m.id==='coordinator'?m.id:m.status))continue;
      if(![m.name,m.id,m.model,m.title].join(' ').toLowerCase().includes(q))continue;
      const card=button('member panel',m.name,()=>details(m.id));
      const info=el('div','info'), line=el('div','line');
      line.append(el('b','',m.name),tag(m));
      info.append(line,el('p','model',m.model||'未上报模型'),el('p','clamp',m.note));
      if(m.last)info.append(el('time','','最近发言 #'+m.last.id+' · '+clock(m.last.ts)));
      card.append(Hive.badge(m.id,m.status,'large'),info);
      group.append(card);
    }
    if(group.childElementCount)cards.push(el('h3','',title+' · '+group.childElementCount),group);
  }
  $('roster').replaceChildren(...(cards.length?cards:[el('p','empty','没有匹配的成员')]));
}
function graph() {
  const index=frame??posts.length, currentPosts=posts.slice(0,index), event=currentPosts.at(-1);
  $('position').max=Math.max(1,posts.length);
  $('position').value=index;
  $('frame').textContent=index+' / '+posts.length;
  $('now').setAttribute('aria-pressed',frame===null);
  $('play').textContent=timer?'Ⅱ':'▶';
  $('prev').disabled=$('first').disabled=index<=1;
  $('next').disabled=index>=posts.length;
  $('play').disabled=posts.length<2;
  const states=event?.states||{};
  const members=frame===null?team:team.filter(m=>Object.hasOwn(states,m.id)).map(m=>({
    ...m,status:states[m.id],label:labels.get(states[m.id])
  }));
  const edges=Hive.draw($('map'),members,currentPosts,honey,details);
  $('chart-note').textContent=honey?'点击成员查看详情':edges+' 组定向消息';
  $('caption').replaceChildren(...(event?[message(event)]:[]));
}
function pauseReplay(){
  clearInterval(timer);timer=null;
}
function jump(value){
  pauseReplay();
  frame=value===null?null:Math.max(1,Math.min(value,posts.length));
  graph();
}
$('play').onclick=()=>{
  if(timer)pauseReplay();
  else {
    if(frame===null||frame>=posts.length)frame=1;
    timer=setInterval(()=>{frame++;if(frame>=posts.length)pauseReplay();graph();},1100);
  }
  graph();
};
$('position').oninput=e=>jump(+e.target.value);
$('first').onclick=()=>jump(1);
$('prev').onclick=()=>jump((frame??posts.length)-1);
$('next').onclick=()=>jump((frame??posts.length)+1);
$('now').onclick=()=>jump(null);
for(const id of ['honey','links'])$(id).onclick=()=>{
  honey=id==='honey';
  $('honey').setAttribute('aria-pressed',honey);
  $('links').setAttribute('aria-pressed',!honey);
  graph();
};
function counts(){
  $('countPosts').textContent=posts.length;
  $('countPosts').classList.toggle('new',lastRead<posts.length);
  $('countMembers').textContent=team.length;
}
function renderView() {
  if(!data)return;
  if(current==='overview')overview();
  if(current==='members')roster();
  if(current==='board')feed();
  if(current==='graph')graph();
  if($('detail').open)renderDetails();
}
function paint(d) {
  const changed=!data || d.events.length || d.updated!==data.updated;
  if(!changed)return;
  const sameTasks=data && !d.events.length && data.status===d.status &&
    JSON.stringify(data.tasks)===JSON.stringify(d.tasks) && data.limit===d.limit &&
    JSON.stringify(data.reviewers)===JSON.stringify(d.reviewers) && data.round===d.round &&
    JSON.stringify(Object.values(data.active).map(a=>a.note))===JSON.stringify(Object.values(d.active).map(a=>a.note));
  for (const event of d.events) posts.push(event);
  data=d; team=people(d);
  $('project').textContent=d.project;
  $('branch').hidden=!d.branch;
  $('branch').textContent=d.branch;
  $('demo').hidden=!d.demo;
  $('source').textContent=d.demo?'模拟数据':d.live?'通用看板 · 外部上报':'模型和档位为请求值';
  $('id').textContent=d.id;
  $('tokens').textContent=d.tokens?d.tokens.toLocaleString()+' tokens':'';
  $('pause').hidden=$('scale').hidden=d.live;
  $('confirm').querySelector('h2').textContent=d.live?'关闭看板？':'停止本次协作？';
  $('pause').textContent=d.status==='paused'?'继续':'暂停';
  $('stop').textContent=d.live?'关闭看板':'停止';
  $('limit').textContent=d.limit;
  $('plus').disabled=d.limit>=d.cap;
  $('minus').disabled=d.limit<=1;
  $('delivery').textContent=d.live?'由外部成员读取':'下一轮送达';
  $('warning').textContent=d.live?'只结束看板，其他工具中的任务会继续运行。':'运行中的任务将停止，未通过审查的改动不会写入项目。';
  filters(); counts();
  if(!sameTasks) renderView();
  else if(current==='overview'){
    document.querySelectorAll('.job-clock').forEach(t=>{
      const id=t.dataset.member;
      if(d.active[id])t.textContent=duration(d.active[id].elapsed);
    });
  }
  if(doneStates.includes(d.status)){
    ending=true;pauseReplay();$('connection').textContent='已结束';
    setTimeout(()=>window.close(),950);
  }
}
async function poll(){
  try{
    const headers={'X-Swarm':key,'X-Swarm-Updated':String(data?.updated||0)};
    const res=await fetch('/state?since='+posts.length,{headers,cache:'no-store'});
    if(!res.ok)throw new Error();
    const d=await res.json();
    $('connection').textContent='实时';
    $('connection').className='online';
    if(!d.unchanged)paint(d);
    failures=0;
  } catch(e){
    failures++;
    $('connection').textContent='连接中断';
    $('connection').className='offline';
    if(failures>6&&data)window.close();
  }
  if(!ending)setTimeout(poll,document.hidden?2500:500);
}
setInterval(()=>{
  if(data)$('elapsed').textContent=duration((data.ended||data.paused_at||Date.now()/1000)-data.created-data.suspended);
},400);
for(const b of document.querySelectorAll('[data-tab],[data-go]'))b.onclick=()=>show(b.dataset.tab||b.dataset.go);
$('pause').onclick=()=>command(data.status==='paused'?'resume':'pause');
$('stop').onclick=()=>$('confirm').showModal();
$('cancel').onclick=()=>$('confirm').close();
$('yes').onclick=()=>{$('confirm').close();command('stop');};
$('minus').onclick=()=>command('scale',data.limit-1);
$('plus').onclick=()=>command('scale',data.limit+1);
$('close').onclick=()=>$('detail').close();
$('taskFilter').onchange=taskList;
$('find').oninput=roster;
for(const id of ['search','from','dest','follow'])$(id).oninput=()=>{feedLimit=100;feed();};
$('latest').onclick=()=>{$('follow').checked=true;feed();};
$('feed').onscroll=()=>{
  const box=$('feed');
  if(box.scrollHeight-box.clientHeight-box.scrollTop>35){
    $('follow').checked=false;
    $('latest').hidden=false;
  }
};
$('history').onclick=$('contact').onclick=e=>{
  const contact=e.currentTarget.id==='contact';
  $('detail').close();
  $('from').value=contact?'':selected;
  $('dest').value=$('search').value='';
  $('to').value=contact?selected:'all';
  $('follow').checked=true;
  show('board');
  if(contact)$('text').focus();
};
$('send').onsubmit=async e=>{
  e.preventDefault();
  const text=$('text').value.trim();
  if(text&&await command('send',{to:$('to').value,text})){
    $('text').value='';
    $('follow').checked=true;
  }
};
poll();
