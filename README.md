# OpenTutor — 开源 AI 导学助手

> 受 [AskSia / Sia](https://www.asksia.ai/) 启发、从其产品形态逆向学习后，从零实现的一个**完全开源、可在自己电脑上跑**的 AI 导师。
> 核心理念与 Sia 一致：**不直接给答案，用苏格拉底式提问一步步引导学生自己想出来。**

## 为什么做这个

Sia 是面向留学生的付费 AI 辅导软件：解题对话、白板分步板书、间隔复习记忆、学习产物、备考题库、游戏化进度——这些都很有价值，但它在云端计费、闭源。OpenTutor 把这些**核心学习体验**用开源方式重做一遍，模型由你自己选：接自己的 API，或跑本地模型，数据留在自己电脑。

## 功能

界面按 Sia 的产品形态设计：**桌宠常驻 + 侧边导航**，首页（课程中心）/ 对话导师 / Live 课堂 / 备考计划 / 练习场 / 我的成长 / 设置。

### 📚 课程中心（首页）
- 按**科目 → 课程**组织学习：点「＋ 新建课程」，填科目（如高等数学）和课程名（如第1章 函数极限）
- 每节课可**上传讲义**（txt / md / Word / PDF / 网页），点课程卡片进入导学
- 课程导学时，讲义作为该课的课本注入上下文，导师结合它一步步引导（离线模式会提示已读到讲义，接 API 后按全文讲解）
- 首页按科目分组显示每节课，点击即可跳转进去

#### 📁 导入文件夹：整门课一次导进来
点首页右上角「📁 导入文件夹」，选一个本地文件夹，**里面每篇讲义自动变成一课**：

- **自动编号**：按文件名顺序建课，标题统一为 `第N课 · 课程名`，卡片右上角显示序号角标；课程中心按 **第1课 → 第2课 → …** 顺序展示（不会倒序）
- **智能清洗课名**：自动去掉扩展名和开头序号，`01_函数与极限.txt` → `第1课 · 函数与极限`，`第2讲-不定积分.md` → `第2课 · 不定积分`，也认 `第1章 / 一、 / 1） / Lesson 3_` 等写法
- **自然排序**：`2_xxx` 排在 `10_xxx` 前面（按数字大小，不按字符串）
- **科目归属**：默认取所选文件夹的名字（可导入前手动改），也可统一指定科目
- **支持格式**：txt / md / markdown / json / csv / html / htm / xml / docx / pdf；其他类型自动跳过并在结果里说明原因
- **进度与结果**：导入时显示读取进度条，完成后列出「成功 N 课 / 跳过 N 个」，每课的标题、字数、来源文件名一目了然
- 单次最多 300 个文件。导入的课和手建的课一样，可以直接进导学

> 实现说明：浏览器出于安全限制拿不到文件夹的绝对路径，所以前端用 `webkitdirectory` 选目录、逐个读成 base64 传给本地服务解析——纯标准库，别人克隆下来也能直接用。

- 🐾 **桌宠伙伴**：会说话、会眨眼，提问/签到/换阶段/完成板书时都有台词；5 种皮肤可换（对应 Sia 的桌宠状态机 + equipped_skin）
- 💬 **对话导师 · 四阶段**：提示 → 演练 → 检查站 → 测验，一步步引导，不直接给答案（对应 Sia 四阶段教学法）
- 📋 **Live 课堂**：白板按句揭示 + 打字机播放 + 暂停/重播，像老师边写边讲（对应 Sia 的 board reveal 时间轴；本地版用字数估算节奏，无云端 TTS）
- 🧠 **间隔复习**：SM-2 简化版，1→3→7→16→35→60 天节奏，答错自动回炉（对应 tutor_memory）
- 📚 **学习产物**：对话一键整理成笔记 / 解题过程 / 抽认卡，带版本号（对应 artifact_versions）
- 🎯 **备考计划**：选考试 → 定目标 → 按天计划 → 预测分，可注入薄弱知识点（对应 test-prep）
- 🏆 **游戏化**：积分、等级、连续签到、徽章（对应 Sia 的 points / streak / badges / today）
- 💳 **订阅账号直连**：复用你已付费的 ChatGPT / Gemini / Claude **网页会员额度**来驱动导学（用你浏览器里的登录凭据）；凭据只存本机、脱敏显示，带「测试连接」
- 🔑 **API / 本地模型**：也能接自己的 API Key（DeepSeek 等）或本地 Ollama；自己填 key 的模式可用本地额度账本控制用量
- ⚙️ **四种模型来源**，随时切换（对应 Sia 把模型调用放在服务端，这里交给你自己）

## 四种模型来源

| 来源 | 适合谁 | 怎么配 |
|---|---|---|
| **离线导学** | 没网、没密钥、先体验 | 默认，规则式引导，永远可用 |
| **订阅账号直连** ⭐ | 已买 ChatGPT Plus / Gemini Advanced / Claude Pro | 设置里选订阅 → 点「一键登录」→ 弹出 Edge 登录 → 登录后凭据自动保存（失败可手动填） |
| **OpenAI 兼容 API** | 有 DeepSeek / OpenAI / 中转订阅 API Key | 设置页填 Base URL、Key、模型名；或用环境变量 |
| **本地 Ollama** | 想完全本地、不花钱调 API | 装 Ollama → `ollama pull qwen2.5` → 设置页选 Ollama |

### 关于订阅账号直连（重要）
- ChatGPT Plus / Gemini Advanced / Claude Pro 的**会员额度官方不开放给标准 API**（订阅和 API 是两套计费）。要复用你已付的会员额度，只能通过网页版登录凭据调用其内部接口——本项目就是这么做的。
- **一键登录**：设置里选好订阅，点「🔑 一键登录并自动连接」，会弹出一个独立 Edge 窗口打开对应登录页；你在里面正常登录（含验证码）后，程序自动取回凭据、保存并连上，全程不用手动复制。取凭据用的是本机 Edge 的调试协议（标准库实现，无需额外安装）。
- 一键登录失败时（如极少数环境拦截调试端口），可展开「手动填写凭据」按向导粘贴。
- 这些是**非官方内部接口，会变动**。凭据只存本机、脱敏显示；模型名和接口域名可在「高级」里改，并提供「测试连接」随时验证。若某天连不上，多半是接口更新了，把报错发我即可调整。

**API 模式任何 OpenAI 兼容端点都能接**：DeepSeek、OpenAI、通义、Moonshot、本地 LM Studio、自建中转……只要填对 Base URL + 模型名。

### 密钥安全
- 所有密钥/凭据**只存本机** `data/config.json`（已加入 `.gitignore`），API Key 也可走环境变量 `OPEN_TUTOR_API_KEY`（优先级更高）。
- 前端展示一律脱敏，日志和输出中从不打印密钥/凭据。
- **不要把填了凭据的 config.json 提交或分享。**

## 快速开始

### 方式一：桌面软件（推荐，Windows）

下载 `OpenTutor.exe`，双击即可。它会开出一个**独立窗口**（没有浏览器地址栏，和普通软件一样），关掉窗口软件就退出。

- 无需安装 Python，无需输入网址。
- 你的会话和设置存在 exe 同目录的 `data/` 里，关掉重开不会丢。
- 首次运行会在 `data/edge-profile/` 建一个独立浏览器配置，不影响你日常的 Edge。

自己打包：先 `pip install pyinstaller pillow`，再双击 `build.bat`，产物在 `dist/OpenTutor.exe`。

### 方式二：源码运行（全平台）

需要 Python 3.8+（只用标准库，无需 `pip install`）。

```bash
cd open-tutor
python selftest.py      # 可选：自检
python server.py
```

浏览器打开 **http://127.0.0.1:8766** 。Windows 用户可直接双击 `start.bat`。端口被占用会自动换一个。

## 目录结构

```
open-tutor/
├── server.py           # HTTP 服务与 API 路由
├── config.py           # 配置与密钥脱敏
├── model_provider.py   # 模型适配层：API / Ollama / 离线
├── tutor.py            # 导学、白板、产物生成
├── sia.py              # Sia 形态：四阶段/桌宠台词/板书时间轴/备考计划
├── game.py             # 游戏化：积分/等级/签到/徽章/皮肤
├── subscriptions.py    # 订阅账号直连：ChatGPT/Gemini/Claude 网页登录态 provider
├── sub_login.py        # 一键登录：弹窗登录自动取回凭据
├── cdp_client.py       # 极简 CDP 客户端（标准库驱动本机 Edge）
├── quota.py            # 本地额度账本：自己填 key 的 API 用量统计/扣减
├── documents.py        # 文稿解析：txt/md/html/docx/pdf → 纯文本
├── importer.py         # 文件夹批量导入：文件名清洗、第N课编号、科目推断、自然排序
├── memory.py           # 间隔复习算法
├── store.py            # SQLite 持久化
├── curriculum.py       # 内置题库与学科
├── selftest.py         # 自检（116 项）
├── paths.py            # 统一路径（源码/exe 通吃，数据落 exe 旁）
├── desktop.py          # 桌面版入口：内置服务 + Edge 独立窗口
├── make_icon.py        # 生成软件图标
├── build.bat           # 一键打包成 OpenTutor.exe
├── static/             # Web 前端（原生 HTML/CSS/JS）
├── start.py / start.bat# 源码启动脚本
├── data/               # 运行时生成：config.json、tutor.db（gitignore）
└── README.md / LICENSE
```

## 与 Sia 的对应关系

| Sia 的能力 | OpenTutor 实现 |
|---|---|
| 苏格拉底式解题对话 | `tutor.py` 系统提示 + 会话历史 |
| 四阶段教学（提示→演练→检查站→测验） | `sia.py` STAGE_PROMPT + `/api/stage/chat` |
| 白板逐步揭示（board reveal） | `sia.board_timeline` + 前端打字机播放 |
| tutor_memory 间隔复习 | `memory.py` SM-2 |
| artifact_versions 产物版本 | `store.add_artifact` 版本号自增 |
| test-prep 考试目录 / 按天计划 / 预测分 | `curriculum.py` + `sia.build_plan` |
| 桌宠状态机 / 台词 / 皮肤 | `sia.PET_CUES` + `game.SKINS` + 纯 CSS 桌宠 |
| 积分 / 连胜 / 徽章 / 每日任务（progress/sync） | `game.py` |
| 按分钟计费（credits 租约） | 未复刻（开源版不计费） |
| 实时语音课 ASR+TTS+音画字三轨同步 | 未复刻（依赖云端服务，超出轻量离线版范围）；本地用打字机板书替代 |

> 说明：上游真实模型、prompt、TTS 音色、定价均为 Sia 服务端未公开内容，本项目**不猜测、不冒充**，只复刻有公开证据的产品形态与教学法。

## 扩展

- 加题库：编辑 `curriculum.py` 的 `EXAMS` / `SAMPLE_QUESTIONS`
- 换提示词：编辑 `tutor.py` 顶部的 `SYSTEM_*` 常量
- 接新模型：只要兼容 OpenAI chat/completions 格式，直接用 openai 模式填 Base URL

## License

MIT — 随便用、随便改、随便分发。见 [LICENSE](LICENSE)。
