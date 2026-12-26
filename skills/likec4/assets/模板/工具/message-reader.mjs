import messages from './messages.json'
import './message-reader.css'

const cardSelector = '.react-flow__node[data-id^="wire_"]'

// 只把固定界面写入模板。所有消息内容都以纯文本显示、复制。
function showMessage({kind, data, type, label, title, direction, fields}) {
  const dialog = document.createElement('dialog')
  dialog.id = 'packet-dialog'
  dialog.lang = 'zh-CN'
  dialog.setAttribute('aria-labelledby','packet-dialog-title')
  dialog.setAttribute('aria-describedby','packet-dialog-context')
  dialog.innerHTML = `
    <header>
      <div class="aw-title">
        <span class="aw-kind"></span>
        <h2 id="packet-dialog-title"></h2>
      </div>
      <div id="packet-dialog-context">
        <span class="aw-direction"></span>
        <span class="aw-action"></span>
        <span class="aw-example"></span>
      </div>
      <button class="aw-close" type="button" aria-label="关闭" autofocus>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>
      </button>
    </header>
    <div class="aw-body">
      <section class="aw-data">
        <div class="aw-toolbar">
          <h3>通讯数据 <span>JSON</span></h3>
          <button class="aw-copy" type="button">
            <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2"/></svg>
            <span aria-live="polite">复制 JSON</span>
          </button>
        </div>
        <pre><code></code></pre>
      </section>
      <section class="aw-fields">
        <h3 id="aw-fields-title">字段说明</h3>
        <table aria-labelledby="aw-fields-title"><tbody></tbody></table>
      </section>
    </div>`
  const get = selector => dialog.querySelector(selector)
  dialog.dataset.kind = kind
  get('.aw-kind').textContent = type
  get('h2').textContent = label
  get('.aw-direction').textContent = direction
  get('.aw-action').textContent = title
  get('.aw-example').textContent = '脱敏示例'

  const json = JSON.stringify(data,null,2)
  const code = get('pre code')
  // 仅着色，不改变空格和换行。复制按钮使用原始 JSON 文本。
  let offset = 0
  for (const match of json.matchAll(/"(?:[^"\\]|\\.)*"|true|false|null|-?\d+(?:\.\d+)?/g)) {
    code.append(json.slice(offset,match.index))
    offset = match.index + match[0].length
    const part = document.createElement('span')
    part.className = json[offset] === ':' ? 'aw-key' : match[0][0] === '"' ? 'aw-string' : 'aw-literal'
    part.textContent = match[0]
    code.append(part)
  }
  code.append(json.slice(offset))
  const body = get('tbody')
  for (const [name, description] of fields) {
    const row = body.insertRow()
    const key = document.createElement('th')
    key.scope = 'row'
    key.textContent = name
    row.append(key)
    row.insertCell().textContent = description
  }

  const copy = get('.aw-copy')
  const copyLabel = get('.aw-copy span')
  let timeout
  copy.addEventListener('click',async () => {
    clearTimeout(timeout)
    try {
      await navigator.clipboard.writeText(json)
      copyLabel.textContent = '已复制'
    } catch {
      // 非安全来源或浏览器禁用剪贴板时，选中纯文本供手动复制。
      if (!dialog.open) return
      window.getSelection()?.selectAllChildren(code)
      copyLabel.textContent = '已选中，请手动复制'
    }
    timeout = setTimeout(() => {copyLabel.textContent = '复制 JSON'}, 2200)
  })
  get('.aw-close').addEventListener('click',() => dialog.close())
  dialog.addEventListener('click',event => {
    if (event.target === dialog) dialog.close()
  })
  dialog.addEventListener('close',() => {
    clearTimeout(timeout)
    dialog.remove()
  }, {once:true})
  document.body.append(dialog)
  dialog.showModal()
}

function readPacket(event) {
  const target = event.target
  if (!(target instanceof Element)) return
  const card = target.closest(cardSelector)
  if (!card || target.closest('.action-buttons, [data-testid="export-page"]')) return
  if (event.type === 'keydown' && (target !== card || event.repeat || !['Enter',' '].includes(event.key))) return
  const message = messages[card.dataset.id]
  if (!message) return
  event.preventDefault()
  event.stopPropagation()
  if (!document.querySelector('#packet-dialog[open]')) showMessage(message)
}

document.addEventListener('click',readPacket,true)
document.addEventListener('keydown',readPacket,true)
if (import.meta.hot) {
  import.meta.hot.dispose(() => {
    document.removeEventListener('click',readPacket,true)
    document.removeEventListener('keydown',readPacket,true)
    document.querySelector('#packet-dialog')?.close()
  })
}
