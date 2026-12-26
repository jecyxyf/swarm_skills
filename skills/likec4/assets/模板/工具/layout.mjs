// 只调坐标和尺寸，节点关系与跳转由模型定义。
import assert from 'node:assert/strict'

function place(node,x,y,width,height) {
  Object.assign(node,{x,y,width,height})
  delete node.labelBBox
}

function tree(view,children) {
  const root=view.nodes.find(n=>!n.parent)
  const gap=16, head=52, pad=18
  // 根目录横向分栏，子目录纵向递归排列，适用于单文件和多层目录。
  function box(node) {
    const items=children(node).map(box)
    const columns=node===root?Math.min(4,items.length):1
    const height=items.length?head+pad-gap:104
    const width=Math.max(404,...items.map(it=>it.width))
    const rows=[]
    for(let i=0;i<items.length;i+=columns) {
      const row=items.slice(i,i+columns)
      rows.push({row,h:Math.max(...row.map(it=>it.height))})
    }
    return {node,rows,width:items.length?columns*(width+gap)-gap+pad*2:width,
      height:height+rows.reduce((h,row)=>h+row.h+gap,0)}
  }
  function draw(box,x,y,width,height) {
    place(box.node,x,y,width,height)
    let top=y+head
    for (const {row,h} of box.rows) {
      const w=(width-2*pad+gap)/row.length-gap
      row.forEach((item,i)=>draw(item,x+pad+i*(w+gap),top,w,h))
      top+=h+gap
    }
  }
  const layout=box(root)
  draw(layout,0,0,layout.width,layout.height)
  return [root.width,root.height]
}

function plan(view,children) {
  const groups=view.nodes.filter(n=>n.kind==='@group').sort((a,b)=>a.title.localeCompare(b.title))
  assert.equal(groups.length,4)
  const width=1416, gap=18, h=146, head=48
  let y=0
  for(const group of groups) {
    const items=children(group)
    const total=head+Math.ceil(items.length/3)*(h+gap)
    place(group,0,y,width,total)
    for(let i=0;i<items.length;i+=3) {
      const row=items.slice(i,i+3)
      const w=(width-gap)/row.length-gap
      row.forEach((item,col)=>place(item,gap+col*(w+gap),y+head+Math.floor(i/3)*(h+gap),w,h))
    }
    y+=total+gap
  }
  return [width,y-gap]
}

function wire(view,children,nodes) {
  const groups=view.nodes.filter(n=>n.kind==='@group').sort((a,b)=>a.children[0].localeCompare(b.children[0]))
  const channel=Math.max(300,...view.edges.map(e=>e.labelBBox.width+70))
  const pad=20,w=476,h=132,gap=16,head=58,panel=w+2*pad
  const width=2*panel+channel,height=head+groups[0].children.length*(h+gap)-gap+pad
  groups.forEach((group,i)=>{
    const x=i*(panel+channel)
    place(group,x,0,panel,height)
    children(group).sort((a,b)=>a.id.localeCompare(b.id)).forEach((card,j)=>place(card,x+pad,head+j*(h+gap),w,h))
  })
  for (const edge of view.edges) {
    // LikeC4 按源码路径分配关系 ID，加载布局时从模型恢复。快照不保存机器相关的 ID。
    edge.relations=[]
    const a=nodes.get(edge.source),b=nodes.get(edge.target)
    assert(a.y===b.y && a.x!==b.x,edge.label+' 两端未对齐')
    const sign=Math.sign(b.x-a.x)
    const x1=a.x+(sign>0?w:0),x2=b.x+(sign>0?0:w),y=a.y+h/2
    edge.points=[[x1+(edge.tail?10:0)*sign,y],[x1+20*sign,y],[x2-20*sign,y],[x2-10*sign,y]]
    edge.labelBBox.x=(width-edge.labelBBox.width)/2
    edge.labelBBox.y=y-edge.labelBBox.height
  }
  return [width,height]
}

export function arrange(type,source) {
  const view=structuredClone(source)
  // 有快照时解析器会额外标记自动布局，初次和后续生成应完全一致。
  delete view._layout
  const nodes=new Map(view.nodes.map(n=>[n.id,n]))
  const children=node=>node.children.map(id=>nodes.get(id))
  const [width,height]=({tree,wire,plan})[type](view,children,nodes)
  view.bounds={x:0,y:0,width,height}
  return view
}
