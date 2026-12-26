import { LikeC4 } from 'likec4'
import { existsSync, readFileSync, writeFileSync, mkdirSync } from 'node:fs'
import { dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import assert from 'node:assert/strict'
import { generate } from './model.mjs'
import { arrange } from './layout.mjs'

const check=process.argv.includes('--check')
// 工作树没有 node_modules。使用主项目脚本和依赖，在工作树的图册目录运行。
if(!check && !process.argv.includes('--worktree')) process.chdir(fileURLToPath(new URL('..',import.meta.url)))
const {sources,charts}=generate()
function sync(file,body) {
  const previous=existsSync(file)?readFileSync(file,'utf8'):null
  if(previous===body) return
  assert(!check,file+' 与登记表不一致，请运行 npm run sync')
  mkdirSync(dirname(file),{recursive:true})
  writeFileSync(file,body)
  console.log('更新',file)
}
for(const [path,value] of sources) sync(path,value)
const project=await LikeC4.fromWorkspace('.')
try {
  assert(!project.hasErrors(),'模型有误，请运行 npx --no-install likec4 validate 查看详情')
  const layout=await project.layoutedModel()
  const {views}=layout.$data
  const snapshots=[]
  for (const {id,type} of charts) {
    const view=views[id]
    assert(view,'缺少视图 '+id)
    for(const item of [...view.nodes,...view.edges]) {
      if(item.navigateTo) assert(views[item.navigateTo],id+' 的目标视图不存在 '+item.navigateTo)
    }
    if(type==='auto') continue
    snapshots.push(['.likec4/'+id+'.likec4.snap',JSON.stringify(arrange(type,view),null,2)+'\n'])
    if(check) {
      const actual=layout.view(id)
      assert(actual.hasManualLayout && !actual.hasLayoutDrifts,id+' 的布局已过期，请运行 npm run sync')
    }
  }
  for (const [path,value] of snapshots) sync(path,value)
  console.log(check?'检查通过':'同步完成',charts.length+' 个视图，'+snapshots.length+' 份布局')
} finally { await project.dispose() }
