// 从登记表生成 LikeC4 文本。同步和只读检查共用这一份生成逻辑。
import assert from 'node:assert/strict'
import { readFileSync, existsSync, realpathSync } from 'node:fs'
import { resolve } from 'node:path'

const read = path => JSON.parse(readFileSync(path, 'utf8'))
const q = value => JSON.stringify(value)
const indent = s => s.split('\n').map(line => line ? '  ' + line : '').join('\n')
const block = (header, body) => header + ' {\n' + indent(body.filter(Boolean).join('\n')) + '\n}'
const seq = i => String(i + 1).padStart(2, '0')
const list = (v, where, min = 0) => {
  assert(Array.isArray(v) && v.length >= min, where + ' 应为数组，最少 ' + min + ' 项')
  return v
}
function text(v, where) {
  assert(typeof v === 'string' && v.trim() && !/[\r\n]/.test(v) && !v.includes("'''"), where + ' 需要非空单行文字')
  return v
}
function key(v) {
  assert(/^[A-Za-z][A-Za-z0-9_]*$/.test(text(v, '标识')), '标识须以英文字母开头，只用字母、数字和下划线 ' + v)
  return v
}
function pathParts(v) {
  assert(!/[:\\]/.test(text(v, '相对路径')) && v.split('/').every(s=>s && s !== '.' && s !== '..'), '路径须为相对路径 ' + v)
  return v.split('/')
}
function unique(arr, where) {
  assert.equal(new Set(arr.map(x=>x.toLowerCase())).size, arr.length, where + ' 标识重复')
  return arr
}
const heading = item => [q(text(item.title,'标题')), 'description ' + q(text(item.summary,item.title)) ]
const node = (id, kind, item, extra = []) => {
  const [title, description] = heading(item)
  return block(id+' = '+kind+' '+title,[description,...extra])
}
function links(rows, ids, prefix = '') {
  return list(rows,'links').map(row=>{
    const [a,b,label]=list(row,'连线',3)
    assert(ids.includes(a) && ids.includes(b) && a!==b, '无效连线 '+q(row))
    return prefix+a+' -> '+prefix+b+' '+q(text(label,'连线说明'))
  })
}

const cell = s => text(s,'表格内容').replaceAll('|','\\|').replaceAll('<','&lt;').replaceAll('>','&gt;')
const code = s => '`'+text(s,'代码').replaceAll('`','ˋ').replaceAll('|','\\|')+'`'
function table(names, rows) {
  return [names,names.map(()=>'---'),...rows].map(row=>'| '+row.join(' | ')+' |').join('\n')
}
function manual(file, fullPath, sourceRoot) {
  const {status, summary, methods}=file
  assert(['已实现','设计','示例','待核实'].includes(status),fullPath+' 缺少有效状态')
  list(methods,fullPath+' 的 methods',1)
  unique(methods.map(m=>text(m.signature,fullPath+' 接口签名')),fullPath)
  let source
  if (status==='已实现' && sourceRoot) {
    const real=resolve(sourceRoot,fullPath)
    assert(existsSync(real),fullPath+' 未找到对应源码')
    assert(realpathSync(real)===real,fullPath+' 源码路径含链接，需核对')
    source=readFileSync(real,'utf8')
  }
  const entries=[],details=[]
  methods.forEach((m,i)=>{
    const ctx=fullPath+' '+m.signature
    if (source!==undefined && m.anchor) assert(source.includes(text(m.anchor,ctx)),ctx+' 未找到源码片段')
    const inputs=list(m.inputs,ctx+' 输入').map(row=>{
      const [name,type,note]=list(row,ctx+' 参数',3)
      return [code(name),code(type),cell(note)]
    })
    entries.push(['['+code(m.signature)+'](#method-'+i+')',cell(m.purpose),cell(m.access)])
    details.push('### 3.'+(i+1)+' '+code(m.signature)+' · '+cell(m.purpose),
      '**输入参数**', inputs.length ? table(['名称','类型','说明'],inputs) : '无',
      table(['项目','说明'],[['返回结果',cell(m.returns)],['异常处理',cell(m.errors)],['调用权限',cell(m.access)]]),
      '[返回接口列表](#api-index)')
  })
  return ['# '+code(fullPath)+' · '+status,'## 1. 文件职责',cell(summary),'## 2. 接口列表',
    table(['接口','用途','权限'],entries),'## 3. 接口说明',...details].join('\n\n')
}

// 目录从实际登记的相对路径拆分。扩展名不参与节点识别。
function filesFor(app, sourceRoot) {
  const root={children:new Map()}, paths=[], includes=[], index=[]
  let count=0,dirs=0
  for (const mod of app.modules) for (const f of list(mod.files,mod.title+' 的 files')) {
    const parts=pathParts(f.path), name=parts.pop()
    const full=app.root==='.'?f.path:app.root+'/'+f.path
    paths.push(full)
    let dir=root
    for(const part of parts) {
      if(!dir.children.has(part)) dir.children.set(part,{children:new Map()})
      dir=dir.children.get(part)
      assert(dir.children,'文件与目录重名 '+full)
    }
    assert(!dir.children.has(name),'文件重复 '+full)
    dir.children.set(name,{file:f,full,mod})
  }
  unique(paths,app.id+' 源码')
  const parent='source.'+app.id
  const folder=(dir,path)=>Array.from(dir.children,([name,entry])=>{
    const id=entry.children?'dir_'+(++dirs):'file_'+(++count)
    const ref=path+'.'+id
    includes.push('include '+ref+(entry.children?' with { navigateTo '+app.id+'Frame }':''))
    if(entry.children) return block(id+' = folder '+q(name+'/'),folder(entry,ref))
    const {file,full,mod}=entry
    const body=manual(file,full,sourceRoot)
    for(const m of file.methods) index.push([code(full),code(m.signature),cell(m.purpose),cell(m.access),file.status])
    return block(id+' = apiFile '+q(name),[
      'summary '+q(file.summary),"description '''\n"+indent(body)+"\n'''",
      block('metadata',['path '+q(full),'status '+q(file.status),'moduleName '+q(mod.title),
        'interfaces '+q(file.methods.map(m=>m.signature))])
    ])
  })
  const tree=block(app.id+' = folder '+q(app.root+'/'),folder(root,parent))
  return {tree,includes,index,count}
}

const spec = `specification {
  color ocean #155C99
  color pine #116965
  element program { style { color indigo size lg } }
  element resource { style { color pine size lg } }
  element part { style { color blue size lg } }
  element folder { style { color slate border solid opacity 6% padding xs } }
  element apiFile { style { color ocean size sm padding xs textSize lg } }
  element phaseCard { style { color blue size lg textSize md } }
  element packet { style { color blue size lg textSize lg } }
  element collection { style { color slate } }
}`

export function generate() {
  const project=read('project.json')
  assert(project.sourceRoot==='../..','sourceRoot 应指向项目根目录 ../..')
  const config=read('likec4.config.json')
  const sources=new Map(), charts=[], packets={}
  const save=(path,content)=>sources.set(path,content.trimEnd()+'\n')
  const add=(id,type,path)=>charts.push({id,type,path})
  const apps=list(project.programs,'programs').map(id=>({...read('架构/'+key(id)+'/接口.json'),id}))
  const resources=list(project.resources,'resources')
  const all=unique([...apps,...resources].map(x=>key(x.id)),'项目')
  const main=[], modules=[], trees=[], views=[], apiIndex=['# 接口索引','由各程序的接口登记表生成。']
  const overview=['title "【00】总体软件架构"','description '+q(text(project.summary,'项目说明'))]
  add('index','auto','架构/总架构.png')
  if(!apps.length) {
    assert(!resources.length,'请先登记程序')
    const guide=[
      ['setup','01 · 命名项目','填写 likec4.config.json 的名称与标题，在 project.json 写入项目简介。'],
      ['register','02 · 登记程序','在架构目录中填写各程序的接口登记表，将程序标识加入 programs。'],
      ['publish','03 · 生成图册','执行 npm run sync 更新图册。执行 npm run export 生成离线网页和高清图。']
    ]
    for(const [id,title,summary] of guide) {
      main.push(node(id,'program',{title,summary}))
      overview.push('include world.'+id)
    }
    main.push('setup -> register "登记"','register -> publish "生成"')
  }
  for (const [i,app] of apps.entries()) {
    const {id,title,root}=app
    if (root!=='.') pathParts(root)
    const color=['indigo','ocean','pine','amber'][i%4]
    main.push(node(id,'program',app,['style { color '+color+' }']))
    overview.push('include world.'+id+' with { navigateTo '+id+'Tree }')
    const mods=unique(list(app.modules,id+' 的 modules',1).map(x=>key(x.id)),id+' 模块')
    modules.push(block('extend world.'+id,[
      ...app.modules.map((mod,j)=>node(mod.id,'part',mod,['style { color '+['indigo','ocean','pine'][j%3]+' }'])),
      ...links(app.links,mods)
    ]))
    const files=filesFor(app,project.sourceRoot)
    assert(files.count,id+' 至少需要一份接口文件')
    trees.push(files.tree)
    apiIndex.push('## '+title,table(['文件','签名','用途','权限','状态'],files.index))
    const treeId=id+'Tree',frameId=id+'Frame'
    add(treeId,'tree','架构/'+id+'/01-目录结构.png')
    add(frameId,'auto','架构/'+id+'/02-软件框架.png')
    views.push(block('views '+q('软件架构/'+id),[
      block('view '+treeId+' of source.'+id,[
        'title '+q('【01】'+title+' · 目录结构'),
        'description "点文件查看接口手册。点目录名进入软件框架。"',
        'include source.'+id+' with { navigateTo '+frameId+' }',...files.includes,'autoLayout LeftRight 32 24'
      ]),
      block('view '+frameId+' of world.'+id,[
        'title '+q('【02】'+title+' · 软件框架'),'description '+q(app.summary),
        ...mods.map(m=>'include world.'+id+'.'+m+' with { navigateTo '+treeId+' }'),
        'style * { size lg textSize lg }','autoLayout LeftRight 90 100'
      ])
    ]))
  }
  for(const r of resources) {
    main.push(node(r.id,'resource',r))
    overview.push('include world.'+r.id)
  }
  main.push(...links(project.links,all))
  overview.push('style * { size lg textSize lg }','autoLayout LeftRight 90 140')
  views.unshift(block('views "软件架构"',[block('view index of world',overview)]))
  save('架构/spec.c4',spec)
  save('架构/model.c4',block('model',[block('world = collection '+q(text(config.title,'项目标题')),main)]))
  save('架构/modules.c4',modules.length?block('model',modules):'// 登记程序后生成软件框架。')
  save('架构/files.c4',trees.length?block('model',[block('source = folder "源码"',trees)]):'// 登记文件后生成接口手册。')
  save('架构/views.c4',views.join('\n\n'))
  save('架构/README.md',apiIndex.join('\n\n'))
  protocols(project,all,save,add,packets)
  plans(project,save,add)
  unique(charts.map(c=>c.id),'视图')
  save('工具/messages.json',JSON.stringify(packets,null,2))
  return {sources,charts}
}

function fieldNotes(data, dictionary) {
  const notes=new Map()
  function visit(value,prefix) {
    if(Array.isArray(value)) return value.forEach(v=>visit(v,prefix+'[]'))
    if(!value || typeof value!=='object') return
    for (const [name,item] of Object.entries(value)) {
      const path=prefix?prefix+'.'+name:name
      const info=dictionary[path]??dictionary[name]
      notes.set(path,text(info,'缺少字段说明 '+path))
      visit(item,path)
    }
  }
  visit(data,'')
  return notes.size ? [...notes] : [['{}','无业务字段']]
}

function protocols(project,all,save,add,packets) {
  const models=[],views=[],md=['# 通讯协议','图中点消息卡片可查阅 JSON 和字段说明。示例数据须脱敏。']
  for(const [i,keyName] of list(project.protocols,'protocols').entries()) {
    const id='wire_'+key(keyName)
    const p=read('通讯协议/'+keyName+'.json')
    const [title,desc]=heading(p)
    assert(all.includes(p.left) && all.includes(p.right) && p.left!==p.right,'检查通信双方 '+keyName)
    const graph=[],left=[],right=[]
    md.push('## '+p.title,p.summary)
    function packet(side,step,info,kind,label) {
      heading(info)
      const name=side+step
      const ref=id+'.'+name
      const fromRight=kind!=='request'
      const direction=fromRight?p.right+' → '+p.left:p.left+' → '+p.right
      const types={request:'请求',reply:'回复',notice:'通知'}
      const {data}=info
      assert(data && typeof data==='object' && !Array.isArray(data),label+' 的 data 须为对象')
      packets[ref]={data,kind,direction,label,title:info.title,fields:fieldNotes(data,p.fields??{}),type:types[kind]}
      graph.push(node(name,'packet',{...info,title:(side==='l'?String(Number(step)).padStart(2,'0')+'　':'')+info.title},
        ['style { color '+(side==='l'?'indigo':kind==='notice'?'pine':'blue')+' }']))
      const column=side==='l'?left:right
      column.push('include '+ref)
      if(kind!=='notice'||side==='r') {
        md.push('**'+direction+' · '+types[kind]+'**　'+info.summary,
          '```json\n'+JSON.stringify(data,null,2)+'\n```',table(['字段','说明'],packets[ref].fields.map(([k,v])=>[code(k),cell(v)])))
      }
    }
    list(p.steps,id+' 消息',1).forEach((s,j)=>{
      const num=String(j+1).padStart(4,'0')
      const label=text(s.label,id+' 消息名')
      md.push('### '+seq(j)+'　'+code(label))
      if(s.notice) {
        assert(!s.request && !s.reply,label+' 的单向通知不能混用请求与回复')
        packet('l',num,{...s.notice,title:'收到通知'},'notice',label)
        packet('r',num,s.notice,'notice',label)
        graph.push('r'+num+' -> l'+num+' '+q(label))
      } else {
        assert(s.request && s.reply,label+' 请同时填写 request 和 reply')
        packet('l',num,s.request,'request',label)
        packet('r',num,s.reply,'reply',label)
        graph.push('l'+num+' <-> r'+num+' '+q(label))
      }
    })
    models.push(block(id+' = collection '+title,graph))
    views.push(block('view '+id+' of '+id,[
      'title '+q('【'+seq(i)+'】'+p.title),desc,
      block('group '+q(p.left),['color indigo','opacity 6%',...left]),
      block('group '+q(p.right),['color blue','opacity 6%',...right]),
      'style * { size lg textSize lg padding sm }','autoLayout LeftRight 40 85'
    ]))
    add(id,'wire','通讯协议/'+keyName+'.png')
  }
  save('通讯协议/messages.c4',models.length?[block('model',models),block('views "通讯协议"',views)].join('\n\n'):'// 在 project.json 登记协议后生成。')
  save('通讯协议/README.md',md.join('\n\n'))
}

function plans(project,save,add) {
  const models=[],views=[],md=['# 开发计划']
  const sections=[['goals','开发目标','indigo'],['process','开发过程','blue'],['interfaces','实现接口','pine'],['verification','验证方案','green']]
  for (const path of list(project.plans,'plans')) {
    const archived=path.startsWith('归档/')
    const id='plan_'+key(archived?path.slice(3):path)
    const p=read('计划/'+path+'.json')
    const cards=[],groups=[]
    const [title,desc]=heading(p)
    md.push('## '+(archived?'已归档':'当前计划')+' · '+p.title,p.summary)
    sections.forEach(([name,section,color],j)=>{
      const heading=(j+1)+' '+section
      const links=[],rows=[]
      for(const [k,item] of list(p[name],p.title+' '+heading,1).entries()) {
        const [title,summary,target]=list(item,heading,2)
        const card='item'+j+'_'+k
        cards.push(node(card,'phaseCard',{title,summary},['style { color '+color+' }']))
        links.push('include '+id+'.'+card+(target?' with { navigateTo '+key(target)+' }':''))
        rows.push([name==='interfaces'?code(title):cell(title),cell(summary)])
      }
      groups.push(block('group '+q(heading),['color '+color,'opacity 8%',...links]))
      md.push('### '+heading,table([name==='interfaces'?'接口':'项目','说明'],rows))
    })
    models.push(block(id+' = collection '+title,cards))
    const content=block('view '+id+' of '+id,['title '+q(p.title+(archived?' · 已归档':'')),desc,...groups,'autoLayout TopBottom 48 64'])
    views.push(block('views '+q(archived?'计划/归档':'计划'),[content]))
    add(id,'plan','计划/'+path+'.png')
  }
  save('计划/plans.c4',models.length?[block('model',models),...views].join('\n\n'):'// 在 project.json 登记计划后生成。')
  save('计划/README.md',md.join('\n\n'))
}
