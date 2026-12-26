import "./message-reader.mjs"

// 使用 LikeC4 原生文件详情。右上角按钮仍交给 LikeC4，点卡片正文也能打开。
const fileCard = '.react-flow__node[data-id^="source."][data-id*=".file_"]'
const manual = '.likec4-markdown-block:has(a[href="#api-index"])'

function readManual(event) {
  const target = event.target
  if (!(target instanceof Element)) return
  // 只把可跳转的标题做成快捷入口，保留画布原有的选择和拖动行为。
  const title = target.closest('[data-likec4-node-title], .likec4-compound-title, .likec4-compound-navigation')
  const nav = title?.closest('.react-flow__node')?.querySelector('button[aria-label="Navigate to view"]')
  if (nav && !target.closest('button, a, [data-testid="export-page"]')) {
    event.preventDefault()
    event.stopPropagation()
    nav.click()
    return
  }
  const card = target.closest(fileCard)
  if (card && !target.closest('a, button')) {
    event.preventDefault()
    event.stopPropagation()
    card.querySelector('.details-button button')?.click()
    return
  }

  // LikeC4 不保留 Markdown 中的 <a name>，在当前手册内按接口顺序定位，兼容任意语言和重载。
  const link = target.closest('.likec4-overlay .likec4-markdown-block a[href^="#"]')
  const root = link?.closest(manual)
  if (!root) return
  const key = link.hash.slice(1)
  const section = key === 'api-index'
    ? [...root.querySelectorAll('h2')].find(h => h.textContent.trim().endsWith('接口列表'))
    : root.querySelectorAll('h3')[Number(key.replace('method-', ''))]
  if (!section) return
  event.preventDefault()
  section.tabIndex = -1
  section.focus({ preventScroll: true })
  section.scrollIntoView({ block: 'start' })
}

// 打开文件时优先阅读手册。原始属性可用右侧箭头重新展开。
function openManual({target, newState}) {
  if (newState !== 'open' || !target.matches('dialog.likec4-overlay')) return
  // 离线版有时先打开窗口，再插入手册并恢复侧栏宽度。等手册出现后再折叠。
  let ready = 0
  let remaining = 16
  function collapse() {
    if (!target.open || --remaining < 0) return
    const button = target.querySelector('[data-separator] button[aria-expanded]')
    if (button && target.querySelector(manual)) {
      if (++ready >= 3) {
        if (button.getAttribute('aria-expanded') === 'false') return
        button.click()
      }
    }
    requestAnimationFrame(collapse)
  }
  requestAnimationFrame(collapse)
}

document.addEventListener('click', readManual, true)
document.addEventListener('toggle', openManual, true)
if (import.meta.hot) {
  import.meta.hot.dispose(() => {
    document.removeEventListener('click', readManual, true)
    document.removeEventListener('toggle', openManual, true)
  })
}

export default {}
