'use strict';
// The same small SVG sprite is used in messages, member cards and both maps.
const Hive = (() => {
  const palette = ['#28ab86','#9678ed','#ef8364','#569be4','#d872b8','#88b347','#df9349','#41b6c9'];
  const colors = new Map();
  const color = id => {
    if (id === 'coordinator') return '#efaf28';
    if (id.startsWith('reviewer-')) return '#9871d9';
    if (!colors.has(id)) colors.set(id, palette[colors.size % palette.length]);
    return colors.get(id);
  };
  function shape(name, attrs, parent, text) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', name);
    for (const [key,value] of Object.entries(attrs)) el.setAttribute(key, value);
    if (text != null) el.textContent = text;
    if (parent) parent.append(el);
    return el;
  }
  function sprite(id, status) {
    const awake = ['running','reviewing'].includes(status);
    const svg = shape('svg', {viewBox:'0 0 26 24', 'aria-hidden':true, class:awake?'buzz':'rest'});
    const g = shape('g', {'shape-rendering':'crispEdges'}, svg);
    const ink = '#372f3a', tint = color(id);
    function pixels(parent, fill, d) { shape('path', {d,fill}, parent); }
    const wings = shape('g', {class:'wings'}, g);
    pixels(wings, '#82aecb', 'M3 5h5v1h2v2h1V5h1V4h4v1h1v4h-1v3H5v-1H3V9H2V6h1Z');
    pixels(wings, '#f1fbff', 'M3 6h5v1h1v1h1v2H6V9H4V8H3ZM12 6h1V5h3v4h-1v1h-3Z');
    pixels(g, ink, 'M1 14h3v-2h1v-2h3V9h6v1h2V9h5v1h2v2h1v6h-1v2h-2v1h-5v-1h-2v2h-2v-2H9v2H7v-3H5v-2H3v-1H1Z');
    pixels(g, tint, 'M5 13h1v-2h2v7H6v-1H5ZM10 10h3v1h1v7h-1v1h-3ZM15 12h1v-1h2v-1h3v1h1v2h1v5h-1v1h-2v1h-3v-1h-2Z');
    pixels(g, '#fff2c8', 'M16 14h6v4h-1v1h-4v-1h-1Z');
    pixels(g, '#ffffffa6', 'M6 12h2v1H6ZM10 11h3v1h-3ZM17 11h3v1h-3Z');
    pixels(g, '#3e264137', 'M5 16h3v2H6v-1H5ZM10 17h4v2h-4Z');
    pixels(g, ink, awake ? 'M17 14h2v3h-2ZM21 14h2v3h-2Z' : 'M16 16h3v1h-3ZM21 16h2v1h-2Z');
    pixels(g, '#e7836e', 'M16 17h2v1h-2ZM21 17h1v1h-1Z');
    if (id === 'coordinator') {
      pixels(g, '#995916', 'M16 3h2v2h1V2h2v3h1V3h2v5h-1v1h-6V8h-1Z');
      pixels(g, '#ffcf54', 'M17 4h1v2h2V3h1v3h2V4h1v3h-1v1h-6Z');
    } else {
      pixels(g, ink, 'M18 10V8h-1V7h-1V5h2v2h1v3ZM20 10V7h2V5h2v2h-1v1h-2v2Z');
    }
    return svg;
  }

  function badge(id, status, size='') {
    const box = document.createElement('span');
    box.className = 'bee ' + size;
    box.style.setProperty('--tone',color(id));
    box.append(sprite(id,status));
    return box;
  }

  // Axial hex coordinates keep the coordinator in the centre as the team grows.
  function places(count, honey) {
    if (!honey) {
      const r = Math.max(181, 31*(count-1));
      return Array.from({length:count}, (_,i) => {
        const angle = 2*Math.PI*(i-1)/Math.max(count-1,1) - Math.PI/2 + .34;
        return i ? [Math.cos(angle)*r, Math.sin(angle)*r] : [0,0];
      });
    }
    const points = [[0,0]], steps = [[1,0],[0,1],[-1,1],[-1,0],[0,-1],[1,-1]];
    for (let radius=1; points.length<count; radius++) {
      let q=0, r=-radius;
      const ring=[];
      for (const [dq,dr] of steps) {
        for (let i=0;i<radius;i++) {
          ring.push([171*(q+r/2),148*r]);
          q+=dq; r+=dr;
        }
      }
      const needed = Math.min(count-points.length, ring.length);
      for (let i=0;i<needed;i++) points.push(ring[Math.floor(i*ring.length/needed)]);
    }
    return points;
  }
  function targets(event, ids) {
    const names = new Set([event.dest]);
    for (const match of event.body.matchAll(/(?:^|\s)@([a-z][a-z0-9_-]*)/gi)) names.add(match[1]);
    return [...names].filter(id => ids.has(id) && id !== event.sender);
  }
  function draw(host, members, posts, honey, select) {
    const points = places(members.length,honey);
    const byId = new Map(members.map((m,i) => [m.id,points[i]]));
    const xs = points.map(p=>p[0]), ys=points.map(p=>p[1]);
    const left=Math.min(...xs)-103, top=Math.min(...ys)-105;
    const width=Math.max(...xs)-left+103, height=Math.max(...ys)-top+105;
    const svg = shape('svg',{viewBox:[left,top,width,height].join(' '),class:'network','aria-label':honey?'团队蜂巢':'消息连线'});
    svg.style.minWidth = Math.min(1,width/height)*Math.min(height,390)+'px';
    const cells = shape('g',{},svg);
    const links = shape('g',{},svg);
    const people = shape('g',{},svg);
    const edges = new Map(), recent = posts.at(-1);
    for (const e of posts) {
      if (!byId.has(e.sender)) continue;
      for (const id of targets(e,byId)) {
        const key = e.sender+'>'+id;
        const prev = edges.get(key);
        edges.set(key,{a:e.sender,b:id,n:(prev?.n||0)+1,latest:e===recent});
      }
    }
    for (const {a,b,n,latest} of edges.values()) {
      if (honey && !latest) continue;
      const [x,y]=byId.get(a), [u,v]=byId.get(b);
      const dx=u-x, dy=v-y, dist=Math.hypot(dx,dy), angle=Math.atan2(dy,dx)*180/Math.PI;
      const line=shape('g',{transform:'translate('+x+' '+y+') rotate('+angle+')',
        'class':latest?'edge hot':'edge',color:color(a)},links);
      const bend = honey?0:Math.min(68,dist*.23), end = dist-47;
      shape('path',{d:'M45 0 Q '+dist/2+' '+(-bend)+' '+end+' 0',fill:'none',
        stroke:'currentColor','stroke-width':Math.min(5,1.5+Math.log2(n))},line);
      shape('path',{d:'M'+end+' 0l-10 -6v12Z',fill:'currentColor',
        transform:'rotate('+Math.atan2(bend,dist/2-45)*180/Math.PI+' '+end+' 0)'},line);
      if (!honey && n>1) {
        const label=shape('g',{transform:'translate('+dist/2+' '+(-bend/2)+') rotate('+(-angle)+')'},line);
        shape('circle',{r:11,class:'bubble'},label);
        shape('text',{y:4,class:'weight'},label,n);
      }
      shape('title',{},line,a+' → '+b+' · '+n+' 条消息');
    }
    members.forEach((m,i)=>{
      const [x,y]=points[i], at='translate('+x+' '+y+')';
      const cell = shape('g',{transform:at,class:'cell '+m.status},cells);
      if(honey) {
        shape('polygon',{points:'0,-94 81,-47 81,47 0,94 -81,47 -81,-47',class:'hex'},cell);
      } else {
        shape('circle',{r:43,cy:-5,class:'hex'},cell);
      }
      const item=shape('g',{transform:at,class:'person',tabindex:0,role:'button',
        'aria-label':m.name+' '+m.label},people);
      shape('title',{},item,m.name+' · '+m.label);
      shape('circle',{r:45,cy:-5,fill:'transparent'},item);
      const bee=sprite(m.id,m.status);
      Object.entries({x:-32,y:honey?-56:-38,width:64,height:60}).forEach(([k,v])=>bee.setAttribute(k,v));
      item.append(bee);
      const name=m.name.length>15?m.name.slice(0,13)+'…':m.name;
      shape('text',{y:honey?24:58,class:'name'},item,name);
      shape('text',{y:honey?45:75,class:'subname '+m.status},item,m.label);
      item.onclick=()=>select(m.id);
      item.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();select(m.id);}};
    });
    host.replaceChildren(svg);
    return edges.size;
  }
  return {badge,draw};
})();
