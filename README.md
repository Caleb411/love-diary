# 恋爱日记

一份基于约会记录做成的静态纪念小站：首屏情书风、相爱天数统计、加密照片墙、可筛选/搜索的时间线，以及 AI「织成今日」情书/短诗。

**在线访问：** [https://caleb411.github.io/love-diary/](https://caleb411.github.io/love-diary/)  
**仓库地址：** [https://github.com/Caleb411/love-diary](https://github.com/Caleb411/love-diary)

## 本地打开

照片墙解密依赖浏览器的安全上下文，请用本地 HTTP 服务打开，不要直接双击 `index.html`。

- **推荐：** 双击 `打开网页.bat`，会启动 `http://127.0.0.1:8765/` 并打开浏览器
- 也可在本目录右键「通过 Live Server 打开」（需 VS Code / Cursor 插件）

关闭标题为 `love-diary-server` 的窗口即可停止本地服务。

## 从本地小米笔记同步

本机需已安装小米电脑端笔记（数据在 `%LOCALAPPDATA%\MI\XiaoaiAgent\miclaw.sqlite`），且笔记标题为「恋爱日记」。

- **一键：** 双击 `同步小米笔记.bat`
- **命令行：** `.venv\Scripts\python.exe sync_from_mi_notes.py`

会更新 `SOURCE.md` 与 `index.html` 中的 `diaries`。已有条目的标签会尽量保留；新条目按关键词自动打标签。固定纪念日文案在 `sync_from_mi_notes.py` 的 `SPECIAL_LABEL` 里维护。

## 从一刻相册同步照片墙

相册来源是一刻相册分享链接。同步脚本会下载照片、生成照片墙封面和大图、抽出实况短视频并转成手机可播放的较小尺寸，同时从原图定位识别拍摄地点，再用口令加密照片后写入 `photos/` 与 `photos.json`。支持普通 JPG、安卓动态照片，以及 iPhone 的 LIVP/HEIC 实况包。页面以拍立得形式展示相册，每张显示拍摄日期和地点。

- **一键：** 双击 `同步一刻相册.bat`
- **命令行：** `.venv\Scripts\python.exe sync_from_yike.py`

首次同步会要求输入并确认口令；之后增量同步需输入同一口令。口令不会写入仓库。页面打开后需输入口令才能解密显示。同一浏览器输入一次后会记住，再次打开不用重新输入。

相册更新后重新跑一遍同步即可。

### 隐私说明

口令加密能挡住随便点开的访客，但不是真正的访问控制：密文仍随公开站点发布，知道口令的人可以解密，过短的口令也可能被尝试破解。拍摄日期和地点会以明文写在 `photos.json` 里，精确经纬度不会入库。请使用足够长的口令，且不要把口令写进仓库或发给无关的人。

## AI「织成今日」

页面中段可随机抽取 5～8 条真实日记，调用 DeepSeek 织成**情书**或**短诗**。

1. 打开站点 → 滑到「织成今日」→ **API 设置**
2. 填写 [DeepSeek API Key](https://platform.deepseek.com/api_keys)（只存在本机 `localStorage`，不会上传仓库）
3. 选文体 → **织一篇**
4. 可点 **生成分享卡片**，预览后下载 PNG（含日期、相爱天数、正文）

若网络失败，可点「复制提示词」粘贴到 DeepSeek 网页版手动生成。

## 目录结构

```
love-diary/
├── index.html           # 整站页面（单文件，含样式与数据）
├── 打开网页.bat         # 启动本地 HTTP 服务并打开页面
├── 同步小米笔记.bat     # 从本地小米笔记一键同步日记
├── 同步一刻相册.bat     # 从一刻相册同步并加密照片墙
├── sync_from_mi_notes.py
├── sync_from_yike.py
├── photos.json          # 照片墙元数据：加密文件索引，以及明文日期和地点（不含口令）
├── photos/              # 加密后的封面、大图与实况视频
├── SOURCE.md            # 项目原始数据（恋爱日记 Markdown）
└── README.md
```

## 部署：GitHub Pages

本站是纯静态页，**发布根目录就是本文件夹**，入口为 `index.html`。

1. 把本目录推送到 GitHub 仓库
2. 仓库 **Settings → Pages**
3. Source 选 `Deploy from a branch`
4. Branch 选 `main`，文件夹选 `/ (root)`
5. 保存后等待 1～2 分钟，访问：

   `https://<用户名>.github.io/<仓库名>/`

若仓库名是 `username.github.io`，则直接访问 `https://username.github.io/`。

线上 HTTPS 可直接解密照片墙；本地请继续用 `打开网页.bat`。

## 自定义

| 想改什么 | 改哪里 |
|---------|--------|
| 标题 / 名字 | `index.html` 里 `.brand`、`.hero-title` |
| 表白起始日 | 脚本里 `START_DATE`（当前为 `2025-09-13`） |
| 约会条目 | 脚本里 `diaries` 数组 |
| 照片墙相册 | `sync_from_yike.py` 的邀请码，或环境变量 `YIKE_INVITE_CODE` |
| 配色 | `:root` CSS 变量（`--rose`、`--rose-deep` 等） |

## 说明

- 无需构建、无后端依赖  
- 字体通过 Google Fonts 加载，首次打开需联网  
- 相爱天数按本地日期自动计算
