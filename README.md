# 恋爱日记 · 陈霖 & 文文

一份基于约会记录做成的静态纪念小站：首屏情书风、相爱天数统计、可筛选/搜索的时间线。

**在线访问：** [https://caleb411.github.io/love-diary/](https://caleb411.github.io/love-diary/)  
**仓库地址：** [https://github.com/Caleb411/love-diary](https://github.com/Caleb411/love-diary)

## 本地打开

最简单：双击 `index.html`，或双击 `打开网页.bat`，用浏览器打开即可。

Windows 也可在本目录右键「通过 Live Server 打开」（需 VS Code / Cursor 插件）。

## 目录结构

```
love-diary/
├── index.html      # 整站页面（单文件，含样式与数据）
├── 打开网页.bat    # Windows 一键用浏览器打开
├── SOURCE.md       # 项目原始数据（恋爱日记 Markdown）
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

## 自定义

| 想改什么 | 改哪里 |
|---------|--------|
| 标题 / 名字 | `index.html` 里 `.brand`、`.hero-title` |
| 表白起始日 | 脚本里 `START_DATE`（当前为 `2025-09-13`） |
| 约会条目 | 脚本里 `diaries` 数组 |
| 配色 | `:root` CSS 变量（`--rose`、`--rose-deep` 等） |

## 说明

- 无需构建、无后端依赖  
- 字体通过 Google Fonts 加载，首次打开需联网  
- 相爱天数按本地日期自动计算  
