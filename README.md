# Zotero Bilingual PDF

适用于 Zotero 9 和 macOS 的英文论文批量翻译插件。插件调用 Doc2X 进行
OCR 与版面识别，调用 DeepSeek 翻译，并生成左侧原文、右侧中文的双语 PDF。

> 当前是早期版本。请先用少量文献测试，并留意 Doc2X 与 DeepSeek 的 API 费用。

## 功能

- 在 Zotero 中一次选择多篇文献并加入翻译队列
- 单任务串行处理，单篇失败不会阻塞后续任务
- 支持扫描件、文本型 PDF 和混合 PDF
- 保留原始图片、公式与复杂表格
- 输出可搜索、可复制中文的左右对照 PDF
- 自动将结果作为子附件保存到原 Zotero 条目
- OCR 和翻译缓存支持断点重试
- API Key 保存到 macOS Keychain

## 系统要求

- macOS
- Zotero 9
- Python 3.11 或更高版本
- Doc2X API Key
- DeepSeek API Key

## 安装

### 1. 下载项目

从 GitHub Releases 下载源码和最新的 `.xpi` 插件文件，或克隆本仓库。

### 2. 安装本地服务

在终端进入项目目录：

```bash
cd service
chmod +x scripts/install-macos.sh
./scripts/install-macos.sh
```

安装脚本会创建独立 Python 虚拟环境和用户级 LaunchAgent。本地服务只监听：

```text
http://127.0.0.1:23120
```

检查服务状态：

```bash
curl http://127.0.0.1:23120/health
```

### 3. 安装 Zotero 插件

1. 打开 Zotero。
2. 进入“工具 -> 插件”。
3. 点击齿轮图标，选择“Install Plugin From File”。
4. 选择下载的 `.xpi` 文件。
5. 完全退出并重新打开 Zotero。

### 4. 配置 API

在 Zotero 文献列表中右键，选择“`双语 PDF：API 设置`”，填写：

- Doc2X API Key
- DeepSeek API Key

密钥只写入 macOS Keychain，不会写入源码、Zotero 首选项、任务数据库或日志。

## 使用

1. 在 Zotero 中选择一篇或多篇带 PDF 附件的文献。
2. 右键选择“`批量生成中文双语 PDF`”。
3. 打开“`双语 PDF：任务队列`”查看进度。
4. 完成后，双语 PDF 会自动出现在原文献条目下。

任务状态：

```text
排队 -> 上传 -> OCR -> 翻译 -> 排版 -> 自动入库
```

失败任务可以重试或删除。已完成的 OCR 和翻译内容会尽量从本地缓存恢复。

## 隐私与费用

- 原始 PDF 会上传至 Doc2X。
- OCR 提取出的文本会发送至 DeepSeek。
- API 请求产生的费用由用户自己的 Doc2X 和 DeepSeek 账户承担。
- 本项目不收集或代理 API Key。
- 本地任务数据保存在
  `~/Library/Application Support/Zotero Bilingual PDF/`。
- 服务日志保存在 `~/Library/Logs/Zotero Bilingual PDF/`。

不要在 Issue、截图、日志或提交记录中公开 API Key。若密钥意外泄露，请立即在对应
平台撤销并重新生成。

## 卸载

卸载后台服务：

```bash
cd service
./scripts/uninstall-macos.sh
```

然后在 Zotero 插件管理器中移除 Zotero Bilingual PDF。

卸载脚本默认保留任务数据库、缓存和 Keychain 密钥，避免误删用户数据。

## 开发

### 本地服务

```bash
cd service
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
PYTHONPATH=src .venv/bin/pytest
```

### Zotero 插件

```bash
cd plugin
npm install
npm run typecheck
npm run build
```

构建结果位于 `plugin/build/`。

## 架构

```text
Zotero 9 plugin
    -> 127.0.0.1:23120
FastAPI local service
    -> Doc2X OCR/layout analysis
    -> DeepSeek translation
    -> PyMuPDF bilingual rendering
    -> Zotero child attachment
```

更详细的设计说明见 [插件原理解释.md](./插件原理解释.md)。

## 安全设计

- 服务仅监听 `127.0.0.1`
- API Key 使用 macOS Keychain
- 日志不记录鉴权头和 API Key
- 仓库忽略 `.env`、数据库、PDF、XPI、缓存和日志
- 不修改原始 Zotero PDF 附件

## 当前限制

- 仅正式支持 macOS 和 Zotero 9
- 仅支持英文到简体中文
- 依赖 Doc2X 和 DeepSeek 在线服务
- 中文重排仍可能在复杂论文版式中出现局部偏差

## License

[MIT](./LICENSE)
