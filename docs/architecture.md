# FeelUOwn 软件设计规格说明书

| 项目 | 说明 |
| --- | --- |
| 软件名称 | FeelUOwn |
| 代码基线 | 本地 `FeelUOwn-master` 源码快照，`feeluown/__init__.py` 声明版本为 5.1.2 |
| 许可证 | GPL-3.0-or-later，以项目 [许可证](../LICENSE) 和 [包元数据](../pyproject.toml) 为准 |
| 文档基准日期 | 2026-12-17 |
| 适用读者 | 项目维护者、插件开发者、测试人员和评审人员 |
| 配套文档 | [接口设计与错误码](interfaces.md) · [架构决策记录](adr/README.md) |

## 1. 设计范围

FeelUOwn 是以桌面使用为主的个人音乐播放器。用户可在一个界面检索本地和已启用的在线来源，查看歌曲、专辑、艺人及歌单，播放媒体、维护播放队列、浏览歌词和保存本地收藏。外部程序可通过本机控制协议查询或操作同一个播放器。第三方平台的目录、账号数据与媒体可用性由对应 Provider 决定。

说明书以本地源码快照为准。GUI、CLI、TCP 服务和可选 Web／MCP 服务共享核心对象。本定制版在原有播放、队列和来源体系上增加了定时播放、个人歌单管理、听歌识曲和运行时主题切换。现代浅色／深色样式、播放详情横排标签已合入应用；项目根目录的 `run_modern.py` 和 `start-modern.cmd` 保留为本地 Windows 美化启动入口，用于补充占位封面和空首页引导。

## 2. 软件体系结构

### 2.1 分层与模块职责

系统采用单进程模块化架构。分层表示职责和主要依赖，GUI 和协议适配器通过应用组装后的对象调用核心能力，状态变化通过信号通知界面和订阅端。

| 层 | 模块 | 职责与边界 |
| --- | --- | --- |
| 交互与协议层 | `gui/`、`cli/`、`server/`、`webserver/`、`mcpserver.py` | 路由页面、采集用户操作、解析外部请求、序列化结果或推送信号。GUI 直接调用应用对象，现有 CLI 可转发到运行中的 TCP 服务。 |
| 应用组装层 | `entry_points/`、`app/`、`task.py`、`plugin.py` | 解析启动参数，加载配置，组装应用对象、任务与插件，恢复状态并调度生命周期。 |
| 领域层 | `library/`、`player/`、`collection.py` | 注册与调度 Provider、解析资源标识、编排队列与选源、跟踪歌词和收藏。 |
| 基础设施与数据源层 | `local/`、外部 Provider 插件、`mpv.py`、`utils/dispatch.py`、文件系统 | 读取媒体标签和路径，访问平台 API，解码和输出媒体，传递事件，持久化状态、收藏和缓存。 |

### 2.2 总体架构图

箭头表示主要调用和数据访问方向。进程框中的模块共享同一个运行实例。状态和事件沿播放信号回传给 GUI 与订阅端，具体见第 2.4 节。

```mermaid
flowchart TB
    USER["桌面用户"]
    CLIENT["CLI 或外部程序"]
    subgraph PROCESS["FeelUOwn 进程"]
        direction TB
        subgraph ENTRY["交互与协议层"]
            GUI["Qt GUI · 页面路由"]
            RPC["TCP RPC · Pub/Sub<br/>可选 HTTP · MCP"]
        end
        APP["应用组装层<br/>App · 配置 · 任务 · 插件管理"]
        subgraph DOMAIN["领域层"]
            LIB["Library · 资源模型 · URI"]
            QUEUE["Playlist · 播放编排与歌词"]
            COLL["CollectionManager"]
        end
        subgraph ADAPTERS["基础设施与数据源层"]
            PROVIDER["Provider · 本地及在线插件"]
            MPV["MpvPlayer · libmpv"]
        end
    end
    FILES["本地音频文件"]
    STORE[".fuo 收藏 · state.json"]
    REMOTE["外部音乐平台"]
    OUTPUT["音频输出或视频画面"]
    USER --> GUI
    CLIENT --> RPC
    GUI --> APP
    RPC --> APP
    APP --> LIB
    APP --> QUEUE
    APP --> COLL
    APP -->|"会话读写"| STORE
    LIB --> PROVIDER
    QUEUE -->|"选源"| LIB
    QUEUE -->|"Media 与元数据"| MPV
    COLL -->|"收藏读写"| STORE
    PROVIDER -->|"扫描与定位"| FILES
    PROVIDER -->|"搜索与媒体解析"| REMOTE
    MPV -->|"解码播放"| OUTPUT
```

### 2.3 启动、运行和停止

1. `feeluown` 和 `fuo` 进入同一启动函数。命令模式优先探测默认 TCP 端口 23333。未接入运行实例时，`show`、`play`、`search` 可走本地 CLI 模式，其余常规控制命令会提示连接失败。
2. 进程扫描插件、初始化配置项、加载用户配置，再合并命令行参数。常规启动在 GUI 依赖可用时启用窗口，并默认启用 TCP 服务。可用 `--no-window` 或 `--no-server` 独立关闭对应部分。
3. `create_app` 根据模式选择应用类型。初始化阶段扫描收藏、连接信号和启用插件，再恢复会话、运行应用并发出 `started` 信号。本地 Provider 收到启动信号后在后台扫描配置目录。
4. GUI 和 TCP 接口读写同一播放状态。正常退出时写入会话文件并释放播放资源。服务端默认监听回环地址。可选服务的启用开关、监听端口和错误边界见 [接口设计](interfaces.md)。

实现依据为 [入口分流](../feeluown/entry_points/run.py)、[运行模式](../feeluown/entry_points/base.py)、[启动顺序](../feeluown/entry_points/run_app.py)、[应用组装与会话](../feeluown/app/app.py) 和 [服务启动](../feeluown/app/server_app.py)。

### 2.4 关键数据流

| 场景 | 流向 | 状态或结果 |
| --- | --- | --- |
| 跨源搜索 | 搜索框 → Browser `/search` → 搜索组件 → `Library.a_search` → 各 Provider | 同步插件调用交给执行器，结果按完成顺序返回。界面分来源呈现结果、空结果和异常。 |
| 点播与切歌 | GUI 或命令处理器 → `Playlist.play_model` → 升级模型及选源 → `Media` → `MpvPlayer` | 媒体与元数据就绪后加载，播放器信号刷新控制条。媒体不足时可尝试 MV、跨源匹配或下一首。 |
| 本地收藏与恢复 | 收藏界面 → `CollectionManager` → `.fuo`；正常退出 → `state.json`；下次启动 → `resolve` | 收藏按 URI 找回资源；会话恢复队列、音量和进度。具体缺失资源处理见第 4、5 节。 |
| 播放状态推送 | Player／LiveLyric 信号 → `SignalPublisher` → Pub/Sub Gateway → 已订阅连接 | 信号主题和旧版歌词主题可由客户端异步消费。 |

## 3. 用户界面设计

### 3.1 主窗口布局

主窗口初始尺寸为 960 × 600。左栏与右侧页面由 `QSplitter` 组织。右侧顶部为导航和搜索，底部横向区域为持续可用的播放控制条。播放队列与播放详情使用独立覆盖层。

| 区域 | 内容与操作 | 交互反馈 |
| --- | --- | --- |
| 左侧导航 | 访问主页、本地／在线来源与“我的歌单”，按来源进入账号或资源页面。 | 主页、发现、我的收藏会根据当前路由显示选中高亮；“+”菜单支持新建歌单和导入 .fuo 歌单；新建只需输入标题，重名时提示；右键可重命名或删除；歌曲可拖到歌单上。可用入口随插件和来源能力变化。 |
| 右侧工具栏 | 前进、后退、搜索、听歌识曲、定时播放、主题切换、设置。地址由 `Browser` 管理。 | 根据历史更新按钮状态。新增功能按钮支持 Tab 聚焦和快捷键（Ctrl+Shift+I/T/D）。搜索结果按来源陆续出现，展示单源失败、无结果和完成统计；搜索结果、收藏和模型页面的分类标签由 `TabBarRendererMixin` 放入内容区上方，页面切换时清空，工具栏保留搜索框。 |
| 右侧内容区 | 首页、搜索结果、歌曲表、艺人／专辑／歌单详情及本地收藏。 | 切换路由后更新内容，激活歌曲表中的歌曲可发起点播。歌曲表显示歌曲／歌手／专辑／时长／来源列头。首页推荐部件取决于配置和 Provider 能力。 |
| 底部播放条 | 72px 三段式布局：左侧封面与曲目信息，中间播放控制与进度，右侧喜欢／歌词／MV／音量／队列等辅助操作。 | 播放信号更新按钮、曲目信息和进度，进度条支持定位。封面可打开播放详情；视频模式使用摄像机图标而不是三角形。 |
| 播放详情与队列覆盖层 | 展示歌词、评论、相似歌曲和播放队列等内容；亦提供独立歌词窗口。 | 切歌刷新详情，歌词随进度变化；评论和相似歌曲依赖资源及来源能力。覆盖层始终填充不透明背景，返回按钮使用自绘箭头，圆角封面会提取主色生成柔和的背景渐变；空歌词／评论／相似歌曲显示占位提示，占位提示会随模型行的增删动态切换。 |
| 听歌识曲窗口 | 通过麦克风录制约 8 秒音频，或选择、拖入本地音频文件，联网识别歌曲并展示封面、歌名、歌手、专辑及流派。 | 识别成功后可在已启用来源中匹配歌曲并直接播放或加入本地歌单，也可搜索、复制或打开 Shazam 页面；最近结果保存在识别历史中，并支持删除、清空和导出为 JSON。 |
| 定时播放窗口 | 添加或取消定时播放、定时暂停任务，支持每天重复；支持按分钟数的倒计时；定时播放可选择当前播放队列或本地歌单；底栏时钟按钮显示是否存在活动任务。 | 到点自动播放或暂停当前队列，指定歌单时切换队列并播放首曲；结果同时更新消息栏和系统托盘通知；任务在下次启动时恢复。 |

### 3.2 路由、组件和快照中的界面变体

- `Browser.goto` 接收内部路径、模型或 URI。前进与后退各保留最多 10 个路径。搜索路由接受 `q`、`type`、`source_in`，其中 `type` 默认为歌曲（`so`），多来源用逗号分隔。
- `gui/widgets/` 放置通用 Qt 控件，`gui/components/` 放置依赖应用对象的复用单元，`gui/pages/` 负责路由级页面编排。页面与播放控制条分别消费路由和业务信号。
- Windows 美化入口通过额外启动脚本注入默认封面和空首页引导；播放详情的横排标签已内置到 `NowplayingOverlay`。浅色／深色现代样式以及主题切换逻辑由应用内置，不再由脚本替换 `ThemeManager`。该脚本以 `--no-server` 启动，引导中的音乐文件夹按钮用于打开目录。
- “我的歌单”页面工具栏提供重命名、删除和排序入口；排序可按标题或歌手执行，并通过 `Collection.reorder` 将新顺序写回 `.fuo` 文件，同时保留 TOML 元数据。

实现依据为 [主窗口](../feeluown/gui/ui.py)、[路由](../feeluown/gui/browser.py)、[搜索页](../feeluown/gui/pages/search.py)、[搜索组件](../feeluown/gui/components/search.py)、[歌单导航](../feeluown/gui/uimain/sidebar.py)、[播放条](../feeluown/gui/uimain/player_bar.py)、[播放详情](../feeluown/gui/uimain/nowplaying_overlay.py)、[主题管理](../feeluown/gui/theme.py)、[听歌识曲窗口](../feeluown/gui/components/recognition.py)、[定时播放窗口](../feeluown/gui/components/playback_timer.py) 和 [美化入口](../run_modern.py)。

## 4. 数据模型与存储

### 4.1 核心类图

下图描述应用对象关系，按关键字段和关系简化。资源模型之间省略 `BaseBriefModel`、`BaseNormalModel` 等公共父类。关系若指向 Brief 类型，也可包含其详情子类。虚线表示歌单曲目由 Provider 接口读取。

```mermaid
classDiagram
    direction TB
    class BaseModel {
        +str source
        +str identifier
        +ModelState state
        +ModelMeta meta
    }
    class BriefSongModel {
        +str title
        +str artists_name
        +str album_name
        +str duration_ms
    }
    class SongModel {
        +int duration
        +str pic_url
        +MediaFlags media_flags
    }
    class BriefAlbumModel {
        +str name
    }
    class AlbumModel {
        +str name
        +str cover
        +int song_count
    }
    class BriefArtistModel {
        +str name
    }
    class ArtistModel {
        +str pic_url
        +str description
    }
    class PlaylistModel {
        +str name
        +str cover
        +str description
    }
    class BriefUserModel {
        +str name
    }
    class Playlist {
        +PlaybackMode playback_mode
        +play_model(model)
    }
    class Collection {
        +str fpath
        +str name
        +CollectionType type
    }
    BaseModel <|-- BriefSongModel
    BriefSongModel <|-- SongModel
    BaseModel <|-- BriefArtistModel
    BriefArtistModel <|-- ArtistModel
    BaseModel <|-- BriefAlbumModel
    BriefAlbumModel <|-- AlbumModel
    BaseModel <|-- PlaylistModel
    BaseModel <|-- BriefUserModel
    SongModel --> "0..1" BriefAlbumModel : album
    SongModel --> "0..*" BriefArtistModel : artists
    SongModel --> "0..*" BriefSongModel : children
    AlbumModel --> "0..*" BriefArtistModel : artists
    AlbumModel --> "0..*" SongModel : songs
    ArtistModel --> "0..*" BriefSongModel : hot_songs
    PlaylistModel --> "0..1" BriefUserModel : creator
    PlaylistModel ..> BriefSongModel : Provider Reader
    Playlist o-- "0..*" BriefSongModel : queue
    Collection o-- "0..*" BaseModel : models
```

### 4.2 标识、字段与生命周期

| 对象 | 关键字段与规则 |
| --- | --- |
| 资源身份 | 由 `source`、`meta.model_type`、`identifier` 共同确定。模型将整数标识规范化为字符串，跨来源的同名资源保持独立。持久化和外部引用使用 `fuo://<source>/<namespace>/<identifier>`，如 `fuo://local/songs/123`。 |
| 歌曲 | `BriefSongModel` 保留列表展示字段，`duration_ms` 是字符串。详情模型 `SongModel.duration` 是整型毫秒数，另有 `album`、`artists`、`children` 等字段。图中的关联可承载相应的简要或详情模型。 |
| 专辑与艺人 | `AlbumModel.song_count=-1` 表示数量未知，`0` 表示空专辑。已有 `songs` 时可用内联数据，需要更多曲目时可按来源能力取得 Reader。艺人详情的 `hot_songs` 只表示热门曲目。 |
| 平台歌单 | `PlaylistModel` 保存名称、封面、简介及可选创建者，曲目通过 Provider 的 `playlist_create_songs_rd` 读取。 |
| 播放队列 | `player.Playlist` 维护待播／正在播放的曲目和播放模式，按顺序、循环或随机策略选择下一首。视频点播也可直接进入播放器。 |
| 本地收藏 | `Collection` 表示一份可混合存储模型引用的文件。运行时标识由文件路径派生，应作为不透明的本地标识使用。 |
| 个人歌单 | 由用户创建的本地 `Collection`（`CollectionType.mixed`）承担，可创建、重命名、删除及增删曲目；`CollectionManager.user_collections()` 区分系统收藏列表与个人歌单。 |
| 媒体描述 | `Media` 描述播放器可消费的 URL／文件路径及可选头信息、代理或音视频清单，由选源阶段建立。 |

### 4.3 本地存储设计

| 数据 | 格式和时机 | 恢复及边界 |
| --- | --- | --- |
| 播放会话 | `state.json` 在正常退出时用 UTF-8 JSON 写入。`playlist`、`recently_played` 是资源行数组，`song` 为资源行或 `null`，另存 `volume`、`state`、`playback_mode` 和整秒 `position`；`gui.theme` 与 `gui.accent` 保存用户最近选择的界面主题和强调色。 | 启动读取并解析。文件缺失或 JSON 损坏时使用空状态；逐条恢复队列和历史时跳过解析失败项。对可恢复的当前曲目，以暂停方式准备媒体及恢复位置。 |
| 收藏与个人歌单 | UTF-8 `.fuo` 文件。可选 TOML 头部以 `+++` 包围，正文每行一个 FUO 资源引用，可附展示信息。 | 启动扫描默认与配置目录。部分缺少来源的资源保留为不可用占位对象，来源注册后可更新。重命名只修改 TOML 标题而不改文件名，以保持运行时标识稳定。 |
| 定时播放任务 | `data/scheduled_playback.json` 保存动作类型、触发时间戳、是否每天重复和任务标识。任务变更时写入，一次性任务触发后移除。 | 启动时载入。已过期的一次性任务被丢弃；每日任务根据本地时间计算下一次触发点。 |
| 识别历史 | `data/recognition_history.json` 保存最近最多 20 条识别结果（不含封面二进制数据）。 | 窗口启动时载入；同一首歌重复识别会去重并移动到最前。 |
| 本地音乐索引 | 内置 `local` Provider 启动后扫描配置目录，Mutagen 读取标签，运行时以字典映射歌曲、艺人、专辑和文件路径。 | 以文件为事实来源，重启时重建索引。源码中的 `DB.flush` 提供 JSON 写出方法，常规扫描路径未调用它。 |

目录由 `consts.py` 根据用户目录、系统和环境变量计算，Linux 支持 XDG 目录，兼容旧 `.FeelUOwn` 路径。文件存储适合当前单用户规模。现有实现直接写入会话与收藏文件，并发写入和异常掉电下的完整性应按文件实现评估。

实现依据为 [资源模型](../feeluown/library/models.py)、[URI 编解码](../feeluown/library/uri.py)、[Provider 协议](../feeluown/library/provider_protocol.py)、[Media](../feeluown/media.py)、[会话](../feeluown/app/app.py)、[收藏](../feeluown/collection.py)、[路径](../feeluown/consts.py) 和 [本地索引](../feeluown/local/db.py)。

## 5. 详细设计

### 5.1 Provider 注册、搜索与详情读取

1. 插件管理器扫描用户插件及 Python entry points，发现 `fuo.plugins_v1` 下的内置本地音乐和已安装来源，执行插件初始化与启用。Provider 注册时要求其满足框架类型约束，并拒绝重复标识。
2. `Library.a_search` 依据来源及资源类型创建独立执行器任务，将返回结果按完成顺序交给调用方。失败记录日志，GUI 请求返回错误信息时可将该来源的异常单独展示。同步命令接口使用 `Library.search`。
3. UI 激活卡片或歌曲时，可通过 Library 将简要模型升级为详情模型。Library 依据来源与 `Supports*` 能力分发到插件。平台歌单、专辑等批量内容可使用 Reader 分批读取，分页实现由来源和 Reader 决定。
4. URI 解析按命名空间重建资源身份，必要时获取详情。保存在资源行中的展示信息允许在来源暂不可用时保留可读占位。

### 5.2 播放编排、回退与并发

1. 点播触发 `Playlist.play_model`，将升级及准备工作交给任务管理器。连续点播时，同名抢占任务取消前一个异步任务；已进入执行器的阻塞调用可能继续运行。
2. `Library.song_prepare_media` 通过 Provider 能力选择音质与媒体。默认音质策略为 `hq<>`。若要求展开子曲目，则将子曲目加入队列并尝试播放第一首。Provider I/O 失败走下一首分支。
3. 缺少媒体时按配置尝试 MV。若仍无可用媒体，标记原曲并尝试跨来源候选。成功时准备候选元数据并将资源交给 mpv；仍失败时提示并调度下一首。连续 Provider I/O 失败时的重复切歌是源码已标注的风险。
4. `Playlist` 维护队列与当前曲目，通过锁保护关键修改，并发出曲目／媒体信号。mpv 处理实际播放及结束事件。队列根据播放模式选择后续曲目，GUI 与订阅端通过信号观察状态。
5. `LiveLyric` 在切歌后异步获取歌词并解析时间戳，使用播放器的位置代理更新当前句。位置代理配置为 300 ms，兼顾进度显示与事件频率。

实现依据为 [插件管理](../feeluown/plugin.py)、[任务管理](../feeluown/task.py)、[Library](../feeluown/library/library.py)、[队列编排](../feeluown/player/playlist.py)、[mpv 播放器](../feeluown/player/mpvplayer.py) 和 [歌词](../feeluown/player/lyric.py)。

### 5.3 接口边界

对外请求由 TCP DSL、可选 HTTP／JSON-RPC 或 MCP 适配层处理。业务调度调用现有 App、Library、Playlist 和 Player。TCP 用可计算长度的帧承载文本或 JSON，可通过另一个端口订阅实时事件。插件边界使用按能力拆分的 Python Protocol。各接口的请求字段、响应结构、错误码与兼容行为列于 [接口设计](interfaces.md)。

### 5.4 扩展功能实现

1. **运行时主题切换与强调色。** `ThemeManager` 维护 `requested_theme`（`auto`／`light`／`dark`／兼容的 `macos_dark`）、解析后的 `theme` 以及 `accent`；启动时从 `.fuorc` 的 `config.THEME`／`config.ACCENT` 读取初始值。切换主题或强调色时同时应用 `QPalette`、基础 QSS 和按当前主题生成的强调色 QSS 覆盖层（`gui/accent.py`），并监听系统配色变化；`GuiApp.dump_state` 将所选主题和强调色写入 `gui.theme`／`gui.accent`，启动恢复状态后在 `started` 信号触发时重新加载。工具栏主题菜单、设置对话框和快捷键调用同一入口。
2. **本地歌单管理。** `Collection.rename` 只原地更新 TOML 元数据标题，保留正文曲目和文件名；`Collection.reorder` 在模型集合不变的前提下按新顺序重写正文并更新 `updated` 时间；`Collection.remove_many` 用一次文件写回删除多首歌曲。URL 行匹配按完整资源边界判断，避免删除 ID 为 `1` 的歌曲时误删 ID `10` 等前缀相同的资源。`CollectionManager` 增加 `create_playlist`、`rename_playlist`、`import_playlist`、`export_playlist`、`user_collections` 等方法，统一处理重名、非法标题、外部 .fuo 导入、导出和系统收藏保护。创建、重命名、删除确认、导入和导出入口集中在 `gui/components/playlist_actions.py`，供侧栏、歌单页、歌曲右键菜单和播放队列复用；歌单页工具栏同时提供重命名、删除、排序和导出按钮，歌曲表支持多选批量删除。保存当前队列时按倒序调用 `Collection.add`，因为后者每次前插，这样最终文件中的歌曲顺序与队列一致。
3. **定时播放。** `player/scheduler.py` 使用单个一次性 `QTimer` 指向最近任务，持久化动作列表。动作记录可选择 `playlist_id`，到点播放时优先切换并播放该本地歌单，否则按“正在播放→忽略；暂停→继续；停止→播放当前歌曲或队首”的顺序处理。`_on_timeout` 只触发真正到期的任务，再重新计算每日任务的下一次时间。界面层 `PlaybackTimerDialog` 负责任务编辑，支持时刻、每天重复、倒计时和指定歌单，工具栏按钮显示活动状态；触发结果通过 `GuiApp.notify` 同时写入消息栏并发送系统托盘通知。
4. **听歌识曲。** `recognition/fingerprint.py` 用标准库实现与 Shazam 兼容的 16 kHz 单声道 PCM 指纹生成和签名编码；`recognition/shazam.py` 负责请求、响应解析和封面下载；`recognition/audio.py` 提供音频格式转换；`recognition/history.py` 持久化最近结果并支持删除单条、导入合并去重和导出 JSON；`recognition/matcher.py` 对来源搜索结果按标题与歌手相似度评分，只有达到阈值才返回最佳匹配，搜索结果会尊重浏览器的来源过滤。GUI 使用 QtMultimedia 采集麦克风或解码文件，支持文件拖入，音频处理放在后台线程，识别结果通过队列信号回到主线程；匹配、播放和加入歌单操作在事件循环内执行并带竞态保护。

验证入口见 [识别测试](../tests/test_recognition.py)、[匹配测试](../tests/test_matcher.py)、[歌单测试](../tests/test_local_playlist.py)、[定时测试](../tests/test_scheduler.py)、[功能按钮测试](../tests/test_feature_ui.py)、[主题测试](../tests/test_theme.py) 和 [播放详情测试](../tests/test_nowplaying_ui.py)。

## 6. 技术选型

| 技术 | 选型理由及规模适配 |
| --- | --- |
| Python ≥ 3.10、PyQt6 | Python 便于维护插件和平台适配，Qt 提供原生控件、信号槽、跨平台窗口和媒体画面承载。对个人桌面客户端，一套桌面进程即可提供交互和控制。 |
| asyncio、qasync、线程执行器 | 让 Qt 事件循环与异步任务协作，兼容现有同步 Provider，搜索结果可逐源显示。对来源数有限、I/O 为主的负载，执行器隔离阻塞调用即可。 |
| libmpv | 复用成熟的多格式解码、流媒体加载、进度定位和播放事件。项目聚焦资源发现与体验，运行时需部署对应的本机库。 |
| Pydantic、Provider Protocol | 对插件产出的模型进行类型校验及兼容处理，对插件能力做细粒度拆分。可按需升级详情模型，减少列表展示引发的请求。 |
| Mutagen、JSON、TOML 和 FUO URI | Mutagen 读取本地音频标签；JSON 保存会话；TOML 和资源行保留收藏的可读性，个人环境可直接备份和迁移。 |
| asyncio TCP、可选 Sanic／JSON-RPC 与 MCP SDK | 基础控制服务与核心同进程，安装成本低。HTTP 和工具接入通过可选依赖开启，共用同一业务状态。 |

依赖定义见 [pyproject.toml](../pyproject.toml)。选型比较、成本与维护边界见 [ADR-001 至 ADR-006](adr/README.md)。

## 7. 设计验证对应项

| 验证点 | 预期行为 | 已有测试或验证入口 |
| --- | --- | --- |
| 资源身份与跨源搜索 | 相同来源、类型和标识解析为同一逻辑资源。单一 Provider 异常时其余结果仍可处理。 | [模型测试](../tests/library/test_model_v2.py)、[Library 测试](../tests/library/test_library.py) |
| 切歌、备选与歌词 | 队列按模式切换，缺媒体按策略回退，歌词随时间更新。 | [队列测试](../tests/player/test_playlist.py)、[备选测试](../tests/library/test_standby.py)、[歌词测试](../tests/player/test_lyric.py) |
| 界面路由与收藏 | 前进后退更新地址，收藏能解析并更新模型。 | [浏览器测试](../tests/gui/test_browser.py)、[收藏测试](../tests/test_collection.py) |
| TCP 协议及命令 | v2 请求能解析，响应带状态与字节长度，无效请求进入相应错误分支。 | [协议测试](../tests/server/test_protocol.py)、[DSL 测试](../tests/server/test_dslv2.py) |
| 启停与恢复 | 观察启动、搜索和播放流程。正常退出后再次启动可恢复可解析的队列、音量与位置。 | [应用测试目录](../tests/app/)、[集成测试入口](../integration-tests/run.py)、[Makefile](../Makefile) |
| 定时播放、歌单管理与听歌识曲 | 定时任务到点触发且每日任务会重新排程；保存队列时保持顺序；本地歌单可创建、重命名、删除并拒绝重名；音频指纹、响应解析与来源匹配正确；新增按钮可键盘聚焦。 | [定时测试](../tests/test_scheduler.py)、[歌单测试](../tests/test_local_playlist.py)、[识别测试](../tests/test_recognition.py)、[匹配测试](../tests/test_matcher.py)、[功能按钮测试](../tests/test_feature_ui.py) |
| 播放详情与主题样式 | 播放详情覆盖层完整填充背景，内置横排标签，返回按钮可见；空歌词等显示占位提示；主题与强调色可切换并持久化。 | [播放详情测试](../tests/test_nowplaying_ui.py)、[功能按钮测试](../tests/test_feature_ui.py)、[主题测试](../tests/test_theme.py) |

本节将说明书条目映射到项目测试入口，记录的是核查范围。
