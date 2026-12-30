# 截图耀 · Jietuyao

> 一款功能丰富、界面精美的 Windows 截图 & 剪贴板管理工具（PySide6 + Rust）。

本项目为 [jietuba](https://github.com/1003129155/jietuba) 的增强版（已更名为 **jietuyao / 截图耀**），
在原有 DeepL / Google / Amazon / Azure 翻译引擎基础上，**新增了百度翻译 API 支持**，并重新构建了可执行程序。

## 目录说明

| 路径 | 说明 |
|------|------|
| `jietuyao_pp.exe` | 已构建的单文件可执行程序（含 PP-OCR，约 55 MB） |
| `models/` | PP-OCR ONNX 模型（需与 exe 同级目录，OCR 功能必需） |
| `jietuyao-src/` | 完整源码与 GitHub 仓库（含修改后的 README、logo、百度翻译 Provider） |

## 使用

1. 直接运行 `jietuyao_pp.exe`（或在 `jietuyao-src\dist\` 中运行）。
2. 首次运行会进入设置向导。
3. 如需使用 **百度翻译**：设置 → 翻译，选择 **Baidu Translate**，填入
   [百度翻译开放平台](https://fanyi-api.baidu.com/) 申请的 **AppID** 与 **SecretKey**。

## 从源码构建

详见 `jietuyao-src/README.md`（中文）、`jietuyao-src/README_EN.md`（英文）、`jietuyao-src/README_JA.md`（日文）。

## 源码仓库

源码托管于 GitHub：[Jensen-Yao/jietuyao](https://github.com/Jensen-Yao/jietuyao)
