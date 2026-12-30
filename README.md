# Horizon 日报

Horizon 从指定的信息源采集资讯和社交平台内容，去重后由 AI 评分、筛选并生成日报。

| 想看什么 | Windows 启动方式 | 输出目录 |
| --- | --- | --- |
| [综合日报](#综合日报)，按信息源和主题筛选资讯 | 双击 `Horizon-Run.cmd` | `data/summaries/` |
| [国内社媒日报](#国内社媒日报与五平台日报)，查看抖音和小红书的作品、互动数据与选题 | 在 PowerShell 运行 `.\Horizon-SocialDaily.cmd --domestic-only` | `data/social-daily/` |
| [五平台日报](#国内社媒日报与五平台日报)，将 GitHub、X 和 RSS 资讯与国内作品对照 | 双击 `Horizon-SocialDaily.cmd` | `data/creator-daily/`，同时保留国内版 |
| [五平台周报](#分析与监控)，汇总所选日期及此前 6 天的缓存 | 在后台打开「分析与监控 → 周报」 | `data/weekly/` |

## 本地管理后台

完成下方的依赖安装后，在 Windows 双击 [Horizon-Admin.cmd](Horizon-Admin.cmd)，或在项目根目录执行以下命令。

```powershell
uv run python -m src.dashboard --open
```

后台只监听本机，默认打开 [http://127.0.0.1:18765](http://127.0.0.1:18765/)。端口占用时自动改用空闲端口，实际地址见终端。用 `--port 19000` 可手动指定端口。保持终端运行，任务完成后按 Ctrl+C 停止服务。

| 页面 | 可用操作 |
| --- | --- |
| 数据概览、内容库、选题分析 | 按日期查看五平台缓存。点击平台、入选数量或关键词筛选作品，查看评分、互动数据、选题引用和原文 |
| 日报中心 | 生成综合、国内或五平台日报，预览历史记录，下载 Markdown 或 HTML。首次体验可选择“国内版离线样例” |
| [深度分析](#五平台深度分析) | 按日期查看同题分组、历史关联、X 追踪结果、RSS 正文和联网来源，调整设置或使用已有缓存重新分析 |
| [分析与监控](#分析与监控) | 查看趋势、跨天去重和互动增长，设置多页采集和博主追踪，分析评论需求和视频口播，生成周报 |
| 信息源管理、关键词管理 | 开关已配置的来源，添加海外 RSS 和 GitHub 仓库，编辑国内及 X 关键词，对照入选样本 |
| 系统设置 | 修改采集时段、当前模型名称、并行分析数、入选分数和精选数量，更新本地密钥 |
| 运行记录、MCP 工具 | 查看任务状态与当前会话日志，校验综合配置，分步执行任务和阅读各阶段结果 |
| 功能中心 | 进入已接入的分析功能。点击尚未接入或待开发的功能，会提示“尚未实现” |

打开后台、浏览缓存和刷新页面不会启动采集。生成真实日报、重采或重新分析可能产生费用，运行前请查看任务说明。后台修改 JSON 前会把上一版备份到 `data/dashboard/`。运行记录仅保留最近 50 个任务的状态和时间，重启后不保留控制台原文。

## 快速开始

在项目根目录运行命令。Windows 启动脚本使用项目的 `.venv`。如果已有可用的虚拟环境和配置，可以直接运行上表中的命令。

首次安装需要 Python 3.11.5 或更高版本和 uv。如果本机未将 uv 加入 PATH，但项目内有 `.uv\tools\bin\uv.exe`，可将命令中的 `uv` 替换为 `.\.uv\tools\bin\uv.exe`。

执行以下命令安装依赖，并用模拟数据预览国内版日报。预览无需密钥，不调用采集接口或模型。

```powershell
uv sync
uv run python -m src.social_daily --demo --open
```

浏览器会打开 `data/social-daily/sample.html`。要生成真实日报，按下方对应入口配置密钥和信息源。

## 国内社媒日报与五平台日报

### 配置与运行

在项目根目录的 `.env` 中填写以下两项。已有文件时保留其他配置，缺少文件时可参考 [.env.example](.env.example) 创建。

```dotenv
SOCIALDATAX_API_KEY=你的SocialDataX密钥
DEEPSEEK_API_KEY=你的DeepSeek密钥
```

默认配置通过 SocialDataX 查询抖音、小红书和 X，通过 DeepSeek 筛选和解读内容。运行以下命令生成五平台日报并在浏览器中打开。

```powershell
uv run python -m src.social_daily --open
```

两个版本都按北京时间保存 `YYYY-MM-DD.html` 和 `YYYY-MM-DD.md`。去掉 `--open` 可只生成文件。此入口只在本地生成日报，不发送通知，也不创建定时任务。

### 调整搜索与筛选规则

在 [data/config.socialdatax.json](data/config.socialdatax.json) 中调整采集时段、国内关键词和筛选规则。

| 配置项 | 默认行为 |
| --- | --- |
| `collection.time_window_hours` | 采集近 24 小时的内容。GitHub 趋势榜反映采集时的榜单 |
| `sources.douyin.keywords`、`sources.xiaohongshu.keywords` | 搜索 AI 工具、AI 编程、AI 视频、大模型、Claude Code、Codex、Agent 和 AI 工作流。每词默认查一页，可在后台设置多页。抖音按点赞数优先，小红书按综合排序 |
| 各平台的 `image_keywords` | 对已有关键词限定图文搜索，默认是“AI 工具”和“AI 工作流” |
| `processing.profile_settings.ai-creator.threshold` | 保留实用性评分至少 5 分的内容 |
| `digest.category_groups` 下各平台的 `limit` | 每个平台最多精选 5 条，兼顾关键词覆盖和高收藏作品，有合适内容时至少选 2 篇图文 |

在 [data/sources.overseas.json](data/sources.overseas.json) 中调整 GitHub 仓库、X 搜索词和 RSS 订阅。默认读取 GitHub 日榜，跟踪 Codex、Claude Code 和 LangGraph 的版本更新，并在 X 搜索 Claude Code、Codex 和 AI agents。

### 阅读日报

国内作品按 ID 去重，并排除已标记的广告和商业合作。DeepSeek 根据标题、摘要、类型和话题评分，同分时优先展示互动总量较高的作品。

国内版列出各关键词的入选数量、最高点赞数、精选作品和原文链接。五平台版对照国内外入选内容，最多生成 3 个跨平台选题，附原文、对照解读和验证步骤。

模型没有观看完整视频或读取国内作品全文。关键词统计和“国内已有同题”“国内有相近需求”“国内样本未见同题”三类判断仅覆盖本次样本，选题中的实验方案仍需验证。

### 五平台深度分析

在后台选择「深度分析」，切换到相应功能后保存设置。保存不启动任务。新生成的五平台日报使用这些设置。已有日报可在右上角选择日期，点击「重新分析所选日报」，确认后更新该日五平台版，国内版保持不变。

| 功能 | 使用方法和默认范围 |
| --- | --- |
| 五平台 AI 主题去重 | 对入选内容判断是否报道同一事件或具体方法。每组优先保留高分条目，国内和海外各取代表做对照。点击分组可查看全部原文，平台入选统计保留原始数量 |
| 历史日报检索与关联 | 输入关键词检索本地五平台、国内和综合日报，点击结果打开对应日报。自动关联默认查找日报日期之前 90 天的记录，从排名前 12 的主题中最多展示 5 组，每组最多 2 条 |
| X 指定博主追踪 | 在「X 博主追踪」中填写用户名，每行一个，可带 `@`。默认名单为空。启用 X 后，生成新日报或刷新今日海外数据时查询。清空名单并保存即可停止追踪，不影响 X 关键词 |
| RSS 全文提取 | 默认按评分最多读 5 篇。优先复用网页正文。网页不可用时尝试读取订阅自带的长文，并在下一次分析时重试网页。两者都不可用时沿用原摘要。超过 18,000 字符时取开头、中段和结尾。点击「阅读正文」可查看提取结果与来源 |
| 联网背景调查 | 默认对去重后评分至少 8 分的最多 3 条内容搜索公开资料。五平台日报把主题标题或仓库名提交到 Bing 搜索，模型根据返回的摘要整理背景并附引用链接。重跑时使用当前检索结果 |

去重、历史关联、正文提取和联网调查默认开启，可分别关闭。配置保存在 [data/config.creator.json](data/config.creator.json)。追踪名单保存在 [data/sources.overseas.json](data/sources.overseas.json) 的 `twitter.users`。手动检索历史和阅读已缓存的正文不调用模型。

在使用代理的环境中，如果已启用的 HTTPS 订阅站点仅解析到 `198.18.0.0/15` 地址，程序会通过 Google 公共 DNS 核对站点域名，再连接通过公网检查的地址并验证原站证书。此步骤只发送域名。五平台日报使用 DeepSeek 流式响应，连接或读取超时后自动重试一次。可在「运行记录」查看正文来源统计、任务进度和模型用量。

### 分析与监控

在后台打开「分析与监控」，右上角选择数据日期。设置保存在 [data/config.monitor.json](data/config.monitor.json)。浏览缓存和保存设置不会启动采集。

| 功能 | 用法 |
| --- | --- |
| 历史趋势分析 | 选近 7、30 或 90 天，按平台、标题、摘要或关键词筛选。图中断点表示缺少快照，入选作品数按 ID 去重。 |
| 跨天去重 | 默认对照前 7 天的入选内容，按作品 ID、链接和相近标题判断，标题相似度阈值默认 88%。保留识别到的版本更新。先看预览，再用「缓存深度分析」更新五平台日报。内容库和原始入选数保留。 |
| 国内平台多页采集 | 分平台设置每词页数，为个别词指定 1–10 页。作品上限填 0 表示不限制。先查博主，再查关键词，达到上限时停止。排序在「关键词管理」中设置。 |
| 抖音博主追踪、小红书博主追踪 | 分别填入抖音 `sec_user_id`、小红书用户 ID 或对应平台的完整 HTTPS 主页地址。每行一个，默认名单为空。保存后下次采集时查询，清空名单可停止追踪。相同作品合并关键词与博主来源。 |
| 评论区需求分析 | 每条作品最多取 120 条有效评论，由模型归纳需求和选题，给出样本数与评论摘录。同一天、同一作品和相同页数可复用已有结果。 |
| 热点增长监控 | 选择作品、轮数和间隔。按两次记录共有的赞、收藏、评论、转发计算变化量、变化率和每小时互动增量。多轮采样期间需保持后台运行，可在任务详情停止。 |
| 视频内容解析 | 查询视频时长，超过上限或时长未知时跳过转写。对口播生成摘要、操作步骤与延伸选题，不分析画面。已有任务编号时，重新运行可继续查询。 |
| 周报 | 本地汇总所选日期及此前 6 天的快照，注明实际覆盖天数。周报和日报中心都可以预览、下载 Markdown 和 HTML。同一截止日重新生成会覆盖原周报。 |

评论、增长采样和视频任务默认关闭。启用并保存后，可从内容详情选择单条作品，也可批量选择国内高分入选作品，默认取评分至少 7 分的前 3 条。点击「查看用量并运行」核对作品和积分后确认。已有分析保存在 `data/monitor/`。重新分析五平台日报会引用入选作品的已有结果，不会自动购买这三项服务。

国内和五平台日报、监控任务每次运行的 SocialDataX 预算默认为 200 积分，可在「每次预算」中调整。预计超出上限会阻止任务。搜索、博主作品和评论按每页 10 积分估算，作品详情每次 10 积分。口播转写按每分钟 10 积分估算，不足一分钟按一分钟计，查询任务状态免费。转写前按设置的最长时长预估，提交时按详情返回的时长预留。实际计费见 [SocialDataX 接口目录](https://mcp.socialdatax.com/socialdatax/api/v1/docs/catalog)。模型费用另计，模型会收到过滤过常见联系方式的评论或口播文本。

### 缓存与刷新

当天已有日报且相关缓存未更新时，直接运行会复用结果。以下参数加在 `uv run python -m src.social_daily` 后，也可传给 `Horizon-SocialDaily.cmd`。

| 参数 | 适用情况 | 接口调用 |
| --- | --- | --- |
| `--domestic-only` | 只生成或打开国内版 | 跳过 GitHub、X 和 RSS |
| `--enhance YYYY-MM-DD` | 指定日期已有国内采集、国内评分和海外采集缓存，按当前设置重新分析五平台日报 | 不查询 SocialDataX。调用模型，并按设置读取 RSS 正文和检索背景 |
| `--reanalyze` | 已有当天采集缓存，想重新评分或重试模型分析 | 不查询 SocialDataX。重新调用模型，五平台分析按设置访问网页。没有海外缓存时只处理国内版 |
| `--refresh-overseas` | 已有当天国内日报和缓存，只更新海外来源及对照分析 | 重新查询 X 并调用模型 |
| `--refresh` | 修改了搜索词、采集时段，或需要重新采集 | 重新查询所选平台并调用模型 |

默认国内搜索共 16 页，X 关键词共 3 页，追踪的每个 X 账号另加 1 页。按程序每页 10 积分的估算，未添加账号时全部刷新约需 190 个 SocialDataX 积分。去重、正文解读、背景整理和选题对照会增加模型用量。实际消耗以服务商账单为准。

国内目录中的 `.search.json` 和 `.review.json` 分别保存采集结果和模型评分。五平台目录中的 `.overseas.json`、`.overseas.review.json` 保存海外采集结果和评分，`.topics.json` 保存选题与深度分析结果，`.articles.json` 保存成功提取的 RSS 正文。

采集成功后若模型报错，优先用 `--reanalyze` 重试，避免重复付费查询。SocialDataX 明确返回临时不可用（错误码 `1005`）时，程序最多补查两次，超时不会自动重发。

## 综合日报

综合日报使用独立的 `data/config.json`。首次运行可双击 `Horizon-Setup.cmd` 或执行 `uv run horizon-wizard`，选择模型和信息源。也可以复制 [data/config.example.json](data/config.example.json) 为 `data/config.json` 后编辑。将模型密钥写入 `.env`，在 `ai.api_key_env` 中填写对应的环境变量名。

```powershell
uv run horizon
```

- 在 `sources` 中选择**信息源**。支持 RSS、GitHub、Hacker News、Reddit、Telegram、X、Bluesky、Mastodon、Google 新闻、GDELT、OpenBB、抖音和小红书。部分来源需要额外依赖或密钥，详见[配置指南](docs/configuration.md)。
- 在 `processing` 中设置[评分与去重规则](docs/profiles.md)，在 `digest` 中限制总条数和各分类条数。内置科技新闻、技术长文、财经新闻、AI 创作素材和飞行模拟动态五类规则，可按需补充历史背景和社区讨论。
- 在 `ai.languages` 中设置**输出语言**，例如 `["zh"]`。程序按 UTC 日期保存 Markdown 到 `data/summaries/horizon-YYYY-MM-DD-zh.md`，并将站点文章写入 `docs/_posts/`。可按需启用邮件、微信或 Webhook 推送。

| 命令示例 | 用途 |
| --- | --- |
| `uv run horizon --hours 12` | 本次只采集最近 12 小时的内容 |
| `uv run horizon --config data/config.json` | 指定配置文件，保留原数据目录 |
| `uv run horizon --data-dir data` | 指定数据目录，默认从该目录读取 `config.json` |
| `uv run horizon --log-level INFO` | 查看更详细的运行日志 |

## MCP 接入

在 [MCP 客户端配置](src/mcp/integration.md)中将工作目录设为项目根目录，启动命令设为 `uv run horizon-mcp`。服务通过标准输入输出通信，使用综合日报的配置。

| 操作 | 工具 |
| --- | --- |
| 检查配置、执行完整流程 | `hz_validate_config`、`hz_run_pipeline` |
| 分步采集、评分、筛选、补充背景、生成摘要 | `hz_fetch_items`、`hz_score_items`、`hz_filter_items`、`hz_enrich_items`、`hz_generate_summary` |
| 查看运行记录、阶段数据和摘要 | `hz_list_runs`、`hz_get_run_meta`、`hz_get_run_stage`、`hz_get_run_summary` |
| 查询运行指标、发送 Webhook 通知 | `hz_get_metrics`、`hz_send_webhook` |

分步执行时，使用采集步骤返回的 `run_id` 继续处理。中间结果保存在 `data/mcp-runs/<run_id>/`。重新执行某一步会清除该次运行后续步骤的结果。需要将完整流程的日报写入综合日报目录时，设置 `save_to_horizon_data=true`。

<!-- whats-new:start -->
<!-- whats-new:end -->
