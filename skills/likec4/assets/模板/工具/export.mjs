// 先离线验证真实页面，再把全部高清图写入图册。
import assert from 'node:assert/strict'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { LikeC4 } from 'likec4'
import { chromium } from 'playwright'
import { generate } from './model.mjs'

process.chdir(fileURLToPath(new URL('..',import.meta.url)))
const {charts}=generate()
const messages=JSON.parse(readFileSync('工具/messages.json','utf8'))
const html=pathToFileURL(resolve('dist/index.html')).href
const chrome=process.env.CHROME_BIN || [
  '/usr/bin/google-chrome','/usr/bin/chromium','/usr/bin/chromium-browser',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'
].find(path=>existsSync(path))

async function checkCard(page,type,view) {
  const node=view.nodes.find(n=>n.kind===(type==='tree'?'apiFile':'packet'))
  const card=page.locator('.react-flow__node[data-id="'+node.id+'"]')
  await card.locator('.details-button button').waitFor({state:'visible'})
  await card.click()
  if(type==='tree') {
    const dialog=page.locator('dialog.likec4-overlay[open] .likec4-markdown-block')
    await dialog.locator('a[href="#method-0"]').first().click()
    await dialog.locator('h3:focus').waitFor()
    await dialog.locator('a[href="#api-index"]').first().click()
    await dialog.locator('h2:focus').waitFor()
    assert((await dialog.innerText()).includes(node.metadata.path),node.id+' 手册路径不符')
  } else {
    const dialog=page.locator('#packet-dialog[open]')
    const sample=messages[node.id]
    assert.deepEqual(JSON.parse(await dialog.locator('pre code').innerText()),sample.data)
    assert.equal(await dialog.locator('tbody tr').count(),sample.fields.length)
    await dialog.locator('.aw-copy').click()
    assert.deepEqual(JSON.parse(await page.evaluate(()=>window.copiedText)),sample.data)
    await page.keyboard.press('Escape')
    await dialog.waitFor({state:'detached'})
  }
}

async function capture(browser,layout) {
  const page=await browser.newPage({viewport:{width:1440,height:900},deviceScaleFactor:2,colorScheme:'light'})
  page.setDefaultTimeout(12000)
  const errors=[],images=[]
  page.on('pageerror',e=>errors.push(e.message))
  await page.route(/^https?:/,route=>route.abort())
  // 不改用户剪贴板，核对按钮传给浏览器的原文。
  await page.addInitScript(()=>{
    Object.defineProperty(navigator,'clipboard',{value:{writeText:async s=>{window.copiedText=s}}})
  })
  const url=html+'#/project/'+layout.$data.projectId
  const jump=layout.view('index').$layouted.nodes.find(n=>n.navigateTo)
  if(jump) {
    await page.goto(url+'/view/index/')
    await page.locator('[data-id="'+jump.id+'"] [data-likec4-node-title]').click()
    await page.waitForURL('**/view/'+jump.navigateTo+'/**')
    const folder=page.locator('.react-flow__node[data-id^="source."] .likec4-compound-title').first()
    await folder.click()
    const frame=jump.navigateTo.replace(/Tree$/, 'Frame')
    await page.waitForURL('**/view/'+frame+'/**')
    await page.locator('.react-flow__node [data-likec4-node-title]').first().waitFor()
  }
  for(const {id,type,path} of charts) {
    const view=layout.view(id).$layouted
    if(type==='tree'||type==='wire') {
      await page.goto('about:blank')
      await page.setViewportSize({width:1440,height:900})
      await page.goto(url+'/view/'+id+'/')
      await checkCard(page,type,view)
    }
    await page.goto('about:blank')
    const width=Math.max(1200,view.bounds.width+160)
    await page.setViewportSize({width,height:view.bounds.height+260})
    await page.goto(url+'/export/'+id)
    await page.waitForFunction(n=>document.querySelectorAll('.react-flow__node').length===n,view.nodes.length)
    await page.evaluate(()=>document.fonts.ready)
    const panel=page.getByTestId('export-page')
    await panel.getByText(view.nodes.at(-1).title,{exact:true}).first().waitFor({state:'attached'})
    await panel.evaluate((root,[title,desc])=>{
      root.style.gridTemplateAreas='"heading" "diagram"'
      root.style.minWidth='1080px'
      const header=document.createElement('header')
      header.style.cssText='grid-area:heading;display:flex;align-items:center;gap:28px;min-height:90px;padding:16px 26px;background:#eff4fa;color:#254868;font:18px/1.5 "Noto Sans CJK SC",sans-serif'
      const b=document.createElement('b')
      b.style.cssText='color:#122a43;font-size:26px;flex-shrink:0;max-width:55%'
      b.textContent=title
      header.append(b,desc)
      root.prepend(header)
    },[view.title.split(' / ').at(-1),view.description.txt])
    images.push([path,await panel.screenshot({animations:'disabled',type:'png'})])
    console.log('已核对',id)
  }
  assert.deepEqual(errors,[],'网页异常 '+errors.join('、'))
  for(const [path,data] of images) {
    mkdirSync(dirname(path),{recursive:true})
    writeFileSync(path,data)
  }
  console.log('已导出 '+images.length+' 张图片')
}

const project=await LikeC4.fromWorkspace('.')
try {
  const layout=await project.layoutedModel()
  const browser=await chromium.launch({headless:true,executablePath:chrome})
  try {await capture(browser,layout)} finally {await browser.close()}
} finally {await project.dispose()}
