# 项目架构图册 · 填写说明

登记首个程序后，入门图会变成总体架构、目录结构和软件框架。

## 运行

本目录使用 Node.js 24 和 LikeC4 1.61.1。缺依赖时执行 `npm ci --ignore-scripts --no-audit --no-fund`。

| 命令 | 用途 |
|---|---|
| `npm run dev -- --listen 127.0.0.1 --port 5173` | 启动前同步，在浏览器打开 http://127.0.0.1:5173/ |
| `npm run sync` | 读取 JSON，更新模型、Markdown 索引、弹窗数据和布局。编辑 JSON 后再同步一次 |
| `npm run check` | 只读检查登记表、生成物、视图和布局是否一致，并执行 LikeC4 零警告校验 |
| `npm run build` | 自动同步、检查并构建离线网页 `dist/index.html` |
| `npm run export` | 自动构建，离线检查跳转和弹窗，按视图输出 PNG |

导出使用后台 Chrome 或 Chromium。找不到时用 `CHROME_BIN` 指定路径。

## 从一个程序开始

按项目填写 `likec4.config.json` 的 `name`、`title`。标识以字母开头，可含数字和下划线。名称可用中文，路径用正斜线，说明用单行。

**第一步**　在 `project.json` 登记程序。数据库或外部服务放进 `resources`。

```json
{
  "summary": "命令行读取文本文件并统计行数。",
  "sourceRoot": "../..",
  "programs": ["Cli"],
  "resources": [{"id":"disk","title":"本地文件","summary":"用户选择的文本文件。"}],
  "links": [["Cli","disk","读取内容"]],
  "protocols": [],
  "plans": []
}
```

**第二步**　新建 `架构/Cli/接口.json`。每个程序至少登记一个模块和一份有接口的文件。同一个文件在本程序只登记一次。

```json
{
  "title": "命令行工具",
  "root": "src",
  "summary": "读取指定文件，打印总行数。",
  "modules": [{
    "id": "reader",
    "title": "读取文本",
    "summary": "按行读取，避免一次加载整个文件。",
    "files": [{
      "path": "io/count.py",
      "summary": "统计行数",
      "status": "设计",
      "methods": [{
        "signature": "count_lines(path)",
        "purpose": "计算文件行数",
        "access": "命令行入口调用",
        "inputs": [["path","str","可读文本文件的路径"]],
        "returns": "整数，空文件返回 0。",
        "errors": "无法读取时报告文件错误。"
      }]
    }]
  }],
  "links": []
}
```

**第三步**　运行 `npm run build` 后打开 `dist/index.html`。点程序进入目录，点文件看手册，点目录看框架。

## 数据约定

- `programs` 中的标识对应 `架构/<标识>/接口.json`。项目连线按 `[发起方标识, 接收方标识, 说明]` 填写。程序内部的 `links` 使用模块标识。无连线写 `[]`。
- `root` 为相对项目根的程序路径，根目录用 `.`。文件 `path` 相对该路径，支持多级目录和任意扩展名。状态可选“已实现”“设计”“示例”“待核实”。无输入时 `inputs` 写 `[]`，每个参数独占一项。
- 保留 `"sourceRoot":"../.."` 核对已实现文件。用 `"anchor":"def count_lines("` 核对源码原文，业务行为另行验证。
- 图中摘要宜在 45 字以内。长说明放进参数和结果表。标识要唯一。使用英文引号时按 JSON 转义，正文避免三个连续的英文单引号。

## 通讯协议

将 `"count"` 加入 `protocols`，新建 `通讯协议/count.json`。两端使用程序或资源标识。按实际通信填写。

```json
{
  "title": "读取统计结果",
  "summary": "选择卡片查看示例报文。",
  "left": "Cli",
  "right": "disk",
  "steps": [{
    "label": "read.count",
    "request": {"title":"读取","summary":"指定报告名。","data":{"name":"demo"}},
    "reply": {"title":"返回结果","summary":"返回统计值。","data":{"lines":12}}
  }],
  "fields": {"name":"报告名","lines":"行数"}
}
```

每行用一组 `request` 和 `reply`。右方向左方单独通知时，改用同结构的 `notice`。无正文用 `{}`。嵌套字段可写 `items[].id`，同名字段也可统一写 `id`。字段说明必须覆盖示例中的每个键。示例须脱敏。

## 开发计划

将 `"first"` 加入 `plans`，新建 `计划/first.json`。每项由标题、内容和可选的跳转目标组成。每个接口独占一项。

```json
{
  "title": "阶段 1 · 统计行数",
  "summary": "支持读取本地文本。",
  "goals": [["用户目标","看到总行数。"]],
  "process": [["读取","逐行计数。","CliFrame"]],
  "interfaces": [["count_lines(path)","输入路径，返回行数。","CliTree"]],
  "verification": [["空文件","输出 0。"]]
}
```

可跳转到 `index`、`<程序标识>Tree`、`<程序标识>Frame`、`wire_<协议标识>` 或 `plan_<计划标识>`。归档时将文件移到 `计划/归档/`，把清单中对应项改为 `归档/first`。同一标识不能同时出现在当前与归档清单中。

## 文件归属

日常只编辑项目配置和上面的登记表。程序自动维护 `架构/{spec,model,modules,files,views}.c4`、`计划/plans.c4`、`通讯协议/messages.c4`、三个分类目录的 `README.md`、`工具/messages.json`、`.likec4/` 布局和导出产物。手写补充说明请另建文件。移除或更名后，旧的 PNG 和布局文件不会自动删除，按清单核对残留。

[接口索引](架构/README.md) · [通讯协议](通讯协议/README.md) · [开发计划](计划/README.md)
