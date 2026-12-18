# FeelUOwn 软件体系结构设计说明书

## 1. 文档概述

本文说明 FeelUOwn 的软件体系结构，依据本地 FeelUOwn-master 源码快照编写。源码声明的版本是 5.1.2，文档修订日期为 2026 年 12 月 17 日。项目采用 GPL-3.0-or-later 许可证。版本和许可可查 [版本声明](../feeluown/__init__.py) 与 [项目许可证](../LICENSE)。

文档从四个视点讲同一个播放器。逻辑视点说明各功能怎样分工，部署视点说明它们运行在哪里、怎样连接，开发视点说明源码放在哪里、怎样扩展和测试，运行视点说明一次搜索或点播在程序里怎样一步步完成。

接口字段、请求示例和错误码见[附录 A 接口设计](interfaces.md)。关键决定的理由、备选方案和代价见[附录 B 架构决策记录](adr/README.md)。

## 2. 系统概述

FeelUOwn 是一款个人桌面音乐播放器。用户可以在同一个窗口搜索本地音乐和插件提供的在线音乐，浏览歌曲、专辑、艺人和歌单，播放媒体、查看歌词、管理待播曲目和收藏。一个来源能提供哪些内容、是否需要登录、某首歌能否播放，取决于相应平台和插件。

桌面窗口是日常入口，命令行和本机 TCP 接口也能查询或控制播放器。程序还支持接收播放和歌词变化的订阅客户端。需要让网页或 MCP 客户端接入时，可以选装相应服务。启用了哪些入口，取决于运行模式、配置和已经安装的依赖。

## 3. 设计目标和原则

### 3.1 多个来源用同一种方式操作

搜索、详情和播放都通过统一的音乐库 Library。每个来源提供一个 Provider，也就是负责接入该来源的插件模块。它把各平台的数据转换成约定好的资源对象，并声明能提供哪些功能。这样，接入一个新来源时，通常只需加一个插件，不用为每个平台重新做一套界面。

列表只需先展示歌名、艺人和时长等基本资料。打开详情或准备播放时，再请求当下需要的数据。资源地址带有来源、类型和编号，收藏可以引用不同来源的歌，同名歌曲也能区分开。

### 3.2 保持界面响应，统一播放状态

搜索和准备播放可能需要等网络或读文件。消息循环继续处理点击和窗口刷新，耗时操作交给后台任务。搜索可以先展示查得快的来源，后到的结果再补上。

窗口、命令接口和订阅服务在同一个运行实例里共享播放状态。一处切歌，其他入口便可读取新曲目或收到变化通知。Playlist 负责决定播放哪一项，libmpv 负责解码和输出，两个模块各自处理自己擅长的事。

### 3.3 根据个人桌面使用规模控制成本

常用功能放在一个桌面应用进程里，收藏和上次播放状态用本地文件保存。安装时不需要单独部署数据库服务。网页和 MCP 接入按需开启，个人用户只操作窗口时可以少装相应依赖。相关取舍见[架构决策记录](adr/README.md)。

## 4. 设计约束和现实限制

### 4.1 运行环境和外部来源

项目要求 Python 3.10 或以上版本。桌面窗口需要 PyQt6 和对应的事件循环支持，实际播放需要当前系统可用的 libmpv。在线平台的登录状况、访问限制、网络或插件故障都可能影响搜索、详情和播放。播放器在能力允许时可以尝试找其他来源的版本，但回退不保证一定成功。

Qt 事件循环通过 qasync 与 asyncio 协作。程序能取消对旧点播任务的等待，但已经开跑的同步网络或文件操作可能还会继续。碰到连续的来源读写错误时，现有实现还有可能反复尝试切歌。相关约束可查 [依赖配置](../pyproject.toml)、[任务管理](../feeluown/task.py) 和 [播放回退](../feeluown/player/playlist.py)。

### 4.2 文件保存和访问边界

会话和收藏直接写入本地文件。异常退出、断电或并发写入可能影响完整性。本地音乐索引在运行时建立，媒体库越大，启动扫描通常越耗时。项目按个人使用场景设计，运行现状应结合实际设备、曲库和来源验证。

控制服务默认只监听本机。开启局域网监听会扩大可连接的范围。常规 TCP 和 Web 控制接口没有统一的用户身份校验，平台账号登录由各自的插件处理。相关实现可查 [状态保存](../feeluown/app/app.py)、[本地扫描](../feeluown/local/db.py) 和 [服务配置](../feeluown/app/config.py)。

## 5. 逻辑视点的体系结构设计

### 5.1 整体架构和模块分工

FeelUOwn 把主要功能放在同一个应用进程里。图 1 展示各层之间的调用方向。界面或脚本发出操作，应用找到对应业务模块，再由具体来源、文件系统或播放引擎完成工作。

交互与协议层接收用户操作和外部请求。GUI 负责窗口、页面与控件，命令行负责解析用户命令，TCP 和可选的 Web、MCP 接口负责请求格式、返回结果和事件订阅。

应用组装层由 App 和启动代码负责，把配置、插件、后台任务和各核心对象连接起来，并安排初始化、恢复与退出。Qt／TCP 等入口会调用同一套核心对象。

领域层处理音乐业务。Library 负责搜索、资源标识和选源。Playlist 管理播放队列、当前歌曲和切歌策略。LiveLyric 根据播放进度更新歌词，CollectionManager 负责读取和保存本地收藏。

基础设施与数据源层对接外部系统。Provider 访问本地文件或外部音乐平台，Mutagen 读取音频标签，MpvPlayer 通过 libmpv 播放媒体，文件系统保存收藏和会话。各模块通过信号把曲目与进度变化传回界面和订阅端。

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

图 1　FeelUOwn 总体架构

### 5.2 用户界面设计

主窗口初始为 960 × 600。左侧是导航，可以进入主页、各音乐来源和本地收藏。收藏创建时填写文件标识和标题，重名会提示，删除时需确认。

右侧工具栏提供前进、后退、搜索和设置。Browser 保存导航历史，前进和后退各最多 10 个路径。右侧内容区显示搜索结果、歌曲列表、收藏和资源详情，可双击曲目点播。搜索页支持关键词 q、资源类型 type 和来源 source_in，默认搜索歌曲，多个来源用逗号分开。

底部播放条采用三段式布局：左侧为封面与歌曲信息，中间为播放控制和进度，右侧为喜欢、歌词、MV、音量与队列入口；视频模式使用摄像机图标。点击封面会打开播放详情。播放详情使用圆角封面，并从封面提取主色生成柔和背景渐变。歌词随进度更新，评论与相似歌曲由有能力的来源提供。歌曲列表显示列头，侧栏主导航会高亮当前页面。首页能显示哪些推荐，也依赖已启用的来源和配置。界面实现可查 [主窗口](../feeluown/gui/ui.py)、[导航](../feeluown/gui/browser.py) 和 [播放条](../feeluown/gui/uimain/player_bar.py)。

### 5.3 资源模型

图 2 展示歌曲、专辑、艺人、平台歌单、播放队列和本地收藏之间的关系。一首歌可关联一个专辑和多位艺人，也可能包含多个子曲目。图中的虚线表示平台歌单的曲目需要通过来源的 Reader 读取。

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

图 2　FeelUOwn 核心数据模型

资源由来源 `source`、资源类型 `meta.model_type` 和编号 `identifier` 一起确定，编号在模型里统一为字符串。程序用 `fuo://<source>/<namespace>/<identifier>` 保存资源引用。例如，`fuo://local/songs/123` 表示本地来源的一首歌。

BriefSongModel 用于列表，包含标题、艺人名、专辑名等基本信息，duration_ms 是用于展示的字符串。详情对象 SongModel 可以包含 album、artists 和 children，duration 是整型毫秒数。专辑的 song_count 为 -1 代表数量未知，为 0 代表没有歌曲。艺人的 hot_songs 字段表示热门曲目。

平台歌单 PlaylistModel 保存名称、封面、简介和可选创建者，曲目由 Provider 提供。播放队列 player.Playlist 表示这一次准备播放的歌曲，决定顺序、循环或随机。收藏 Collection 可以长期引用多种资源。播放前生成的 Media 则把实际网址或文件路径交给播放器，必要时带请求头、代理或音视频清单。模型和各来源能力可查 [资源模型定义](../feeluown/library/models.py)、[URI 编解码](../feeluown/library/uri.py) 与 [Provider 协议](../feeluown/library/provider_protocol.py)。

### 5.4 配置和本地存储

正常退出时，程序把上次会话存入 state.json。文件保存音量、播放状态、播放模式、以整秒记录的进度、当前歌曲、待播队列、最近播放记录，以及 `gui.theme` 和 `gui.accent` 中用户最近选择的界面主题与强调色。当前歌曲可以为空，队列和历史中存的是可解析的资源引用。

收藏用 UTF-8 的 .fuo 文件保存。每行可放一个资源引用及其展示信息，文件开头可以用一对 `+++` 包住 TOML 格式的标题等内容。本地曲库由 local 插件启动后扫描，用 Mutagen 读取标签并在内存中建立索引。源码有索引写出方法，常规扫描流程未调用它。个人歌单复用这种 .fuo 收藏文件；定时播放任务另存为 `scheduled_playback.json`，听歌识曲的最近记录另存为 `recognition_history.json`。相关文件见 [会话实现](../feeluown/app/app.py)、[收藏实现](../feeluown/collection.py)、[定时任务](../feeluown/player/scheduler.py)、[识别历史](../feeluown/recognition/history.py) 和 [本地索引](../feeluown/local/db.py)。

## 6. 部署视点的体系结构设计

### 6.1 运行节点与启动模式

FeelUOwn 的主要部署节点是用户的 Windows、macOS 或 Linux 计算机。一个 FeelUOwn 进程持有音乐库、播放队列和播放器状态。图形界面、命令处理和订阅推送按启动模式在同一进程内组装，libmpv 由播放器在进程内加载。在线音乐平台位于外部节点，Provider 插件访问平台的资源接口，播放器按 `Media` 给出的地址加载媒体。本地音乐模式下，Provider 扫描用户配置的目录，播放器直接读取本地媒体文件。[项目元数据](../pyproject.toml) · [应用组装](../feeluown/app/app.py) · [本地 Provider](../feeluown/local/provider.py) · [播放引擎](../feeluown/player/mpvplayer.py)

在 GUI 依赖可用、启动参数和配置均采用默认值时，`fuo` 启动 `MixedApp`，同时显示窗口并开启服务。`fuo --no-server` 启动图形界面模式，`fuo --no-window` 启动无窗口服务模式。带子命令的 `fuo` 先检查默认 RPC 端口，服务可用时通过 `127.0.0.1:23333` 发送请求。端口空闲时，`show`、`search` 和 `play` 可以通过一次性 `CliApp` 执行。[启动模式判定](../feeluown/entry_points/base.py) · [命令路由](../feeluown/entry_points/run.py) · [启动预检](../feeluown/entry_points/run_app.py) · [CLI 客户端](../feeluown/cli/cli.py)

本地源码还带有 Windows 美化入口。通过 `start-modern.cmd` 启动时，会补充默认封面和空首页引导，并关闭服务。播放详情横排标签、浅色／深色主题、主题切换、个人歌单、定时播放和听歌识曲均属于应用内置能力；这套入口继续使用同一个播放核心。相关文件见 [启动脚本](../start-modern.cmd)、[美化入口](../run_modern.py)、[主题管理](../feeluown/gui/theme.py) 和 [浅色样式](../feeluown/gui/assets/themes/light.qss)。

### 6.2 网络端口与可选服务

服务模式默认在 TCP `23333` 提供 FUO 请求与响应，在 TCP `23334` 提供事件订阅，例如播放状态和实时歌词变化。两者的端口分别由 `RPC_PORT` 和 `PUBSUB_PORT` 配置。监听地址默认为 `127.0.0.1`，启用 `ALLOW_LAN_CONNECT` 时改为 `0.0.0.0`。CLI 客户端固定使用默认地址和端口，修改服务监听配置时需考虑这一兼容行为。[端口与绑定配置](../feeluown/app/config.py) · [监听地址](../feeluown/app/app.py) · [服务启动](../feeluown/app/server_app.py) · [CLI 客户端](../feeluown/cli/cli.py)

Web 服务和 MCP 服务默认关闭。启用 `ENABLE_WEB_SERVER` 且装有 `webserver` 扩展依赖时，Sanic 在默认 `23332` 提供 HTTP 和 WebSocket 接口。启用 `ENABLE_MCP_SERVER` 且装有 `mcpserver` 扩展依赖时，MCP 在默认 `23335` 提供 Streamable HTTP。两者使用与 FUO 服务相同的监听地址，所需模块导入失败时由服务启动逻辑记录错误。[服务配置](../feeluown/app/config.py) · [可选依赖](../pyproject.toml) · [Web 服务入口](../feeluown/webserver/server.py) · [MCP 服务入口](../feeluown/mcpserver.py)

### 6.3 运行依赖与本地数据

源码部署需要 Python 3.10 或以上版本。图形界面使用 `qt` 扩展中的 PyQt6 和项目依赖 qasync。听歌识曲使用 PyQt6 自带的 QtMultimedia 采集或解码音频，指纹计算由标准库实现，不增加第三方 Python 依赖，但麦克风识别需要可用的系统输入设备，联网识别需要访问 Shazam 接口。`feeluown/mpv.py` 通过 `ctypes` 加载 libmpv，优先使用 `MPV_DYLIB_PATH` 指定的库文件，随后按平台查找 `mpv-1.dll` 或 `mpv`。`battery` 扩展集中声明在线音乐插件，本地音乐插件通过项目包的 `fuo.plugins_v1` 入口点注册。[依赖清单](../pyproject.toml) · [Qt 事件循环](../feeluown/entry_points/run_app.py) · [听歌识曲](../feeluown/recognition/shazam.py) · [libmpv 加载](../feeluown/mpv.py)

应用在启动时建立用户数据目录。Linux 新环境使用 XDG 配置、数据、状态和缓存目录。Windows、macOS 及保留旧目录的 Linux 环境沿用 `.FeelUOwn` 布局，状态位于其 `data/state.json`，收藏和个人歌单位于 `collections/`，用户配置通过用户主目录下的 `.fuorc` 加载。`FEELUOWN_USER_HOME` 可改变用户主目录的取值。播放状态、主题选择随应用退出保存，收藏操作写入 `.fuo` 文件，定时任务和识别历史分别写入数据目录中的 JSON 文件，本地音乐索引在启动后根据配置目录扫描生成。[目录常量](../feeluown/consts.py) · [目录准备](../feeluown/entry_points/base.py) · [状态保存](../feeluown/app/app.py) · [收藏格式](../feeluown/collection.py) · [定时任务](../feeluown/player/scheduler.py) · [识别历史](../feeluown/recognition/history.py) · [本地扫描](../feeluown/local/__init__.py)

## 7. 开发视点的体系结构设计

### 7.1 入口与应用组装

`pyproject.toml` 将 `feeluown` 和 `fuo` 注册到 `feeluown.__main__:main`，`python -m feeluown` 也进入同一启动逻辑。`entry_points/` 负责解析命令、准备配置和运行环境，`app/` 负责选择应用模式、创建共享对象和安排初始化、状态恢复与退出。修改启停顺序、运行模式或配置默认值时，分别从启动代码和 `app/config.py` 定位。[项目入口配置](../pyproject.toml) · [模块入口](../feeluown/__main__.py) · [启动生命周期](../feeluown/entry_points/run_app.py) · [应用配置](../feeluown/app/config.py)

### 7.2 源码目录与职责

`gui/uimain/` 组装窗口、侧栏和播放控制区，`gui/pages/` 将路由请求转换为页面，`gui/components/` 放置需要应用对象或业务管理器的可复用界面组件，`gui/widgets/` 提供基础控件。调整导航或页面结构时在 GUI 层完成，搜索与播放等行为由页面和组件调用共享核心。[主界面代码](../feeluown/gui/uimain/__init__.py) · [搜索页](../feeluown/gui/pages/search.py) · [搜索组件](../feeluown/gui/components/search.py)

`library/` 定义媒体资源模型、Provider 能力、URI 和跨来源查询。`local/` 实现本地文件扫描、标签读取和 Provider 适配。`player/playlist.py` 负责播放队列、媒体准备及回退，`player/mpvplayer.py` 封装引擎，`player/scheduler.py` 管理定时播放任务。`collection.py` 管理本地收藏与个人歌单，`recognition/` 实现音频指纹、Shazam 请求与识别历史，`gui/theme.py` 管理运行时主题。`task.py` 管理同名任务的抢占，`utils/dispatch.py` 提供事件连接与跨线程投递。[音乐库](../feeluown/library/library.py) · [本地索引](../feeluown/local/db.py) · [播放队列](../feeluown/player/playlist.py) · [播放器](../feeluown/player/mpvplayer.py) · [定时任务](../feeluown/player/scheduler.py) · [收藏](../feeluown/collection.py) · [听歌识曲](../feeluown/recognition/fingerprint.py) · [主题管理](../feeluown/gui/theme.py) · [任务管理](../feeluown/task.py) · [事件机制](../feeluown/utils/dispatch.py)

`server/` 管理 FUO 协议、会话和命令分派，`server/handlers/` 中的处理器把请求交给共享业务对象。`serializers/` 决定模型对外表示。`webserver/` 和 `mcpserver.py` 提供可选接入方式，`nowplaying/` 负责对接操作系统的媒体控制服务。[FUO 服务](../feeluown/server/server.py) · [命令分派](../feeluown/server/handlers/handle.py) · [序列化入口](../feeluown/serializers/__init__.py) · [系统媒体接入](../feeluown/nowplaying/__init__.py)

### 7.3 扩展方式

新增音乐来源时，插件可以通过包的 `fuo.plugins_v1` 入口点或用户插件目录被发现，通过 `enable(app)` 将 Provider 注册到 `app.library`。Provider 采用唯一标识，并实现需要开放的能力接口，例如 `SupportsSongGet` 和 `SupportsSongMultiQuality`。需要自定义配置的插件可提供 `init_config(config)`，需要图形界面入口的插件可在 GUI 模式注册自己的 Provider UI。本地 Provider 是这一扩展流程的实例。[插件发现与启用](../feeluown/plugin.py) · [能力接口](../feeluown/library/provider_protocol.py) · [本地插件注册](../feeluown/local/__init__.py)

当一种操作同时面向图形界面和协议客户端时，业务行为放入共享业务模块，调用方各自完成交互输入和结果展示。修改 Provider 资源字段时，应一并核对简要模型、完整模型、URI 转换和序列化输出，避免搜索结果、收藏文件与远程命令对同一资源采用不同标识。[资源模型](../feeluown/library/models.py) · [URI 转换](../feeluown/library/uri.py) · [序列化入口](../feeluown/serializers/__init__.py)

### 7.4 技术选型及理由

Python 便于开发和维护音乐来源插件。PyQt6 提供跨平台窗口、通用控件和消息机制。asyncio 与 qasync 负责协调异步工作，把插件的同步网络操作交给后台执行时，界面仍可接受输入和刷新。

libmpv 已能处理常见音视频格式、网络流和进度定位，项目可以专注搜索、选源和队列。Pydantic 帮助检查插件返回的资源字段，Provider 能力接口允许各插件选择自己能实现的功能。需要详情时再获取，有利于缩短搜索列表的等待时间。

Mutagen 直接读取音频标签。JSON 和带可选 TOML 头部的收藏文件适合个人用户查看和备份。可选的 Sanic、JSON-RPC 和 MCP SDK 共享同一个应用核心，用户可按实际需求安装。技术依赖可查 [项目配置](../pyproject.toml)，备选方案见 [架构决策记录](adr/README.md)。

### 7.5 验证入口

单元验证按改动边界选择用例。变更 Provider 或模型时检查 `tests/library/` 中的能力识别、搜索和模型升级。变更播放流程时检查 `tests/player/test_playlist.py` 中的简要模型升级、无资源回退和切歌。变更收藏时检查 `tests/test_collection.py` 中的文件读写与格式兼容，变更个人歌单时运行 `tests/test_local_playlist.py`。定时播放、听歌识曲分别由 `tests/test_scheduler.py` 和 `tests/test_recognition.py` 覆盖，识曲结果匹配由 `tests/test_matcher.py` 覆盖，功能按钮的键盘可达性由 `tests/test_feature_ui.py` 覆盖，主题和强调色由 `tests/test_theme.py` 覆盖，播放详情覆盖层由 `tests/test_nowplaying_ui.py` 覆盖。歌单批量删除、历史导入和 `.fuorc` 强调色默认值分别补充在歌单、识别和主题测试中。变更传输与分派时检查 `tests/server/` 的协议解析和命令处理。[音乐库用例](../tests/library/test_library.py) · [播放队列用例](../tests/player/test_playlist.py) · [收藏用例](../tests/test_collection.py) · [歌单用例](../tests/test_local_playlist.py) · [定时用例](../tests/test_scheduler.py) · [识别用例](../tests/test_recognition.py) · [匹配用例](../tests/test_matcher.py) · [功能按钮用例](../tests/test_feature_ui.py) · [主题用例](../tests/test_theme.py) · [播放详情用例](../tests/test_nowplaying_ui.py) · [协议用例](../tests/server/test_protocol.py)

项目通过 `Makefile` 提供 `pytest`、`lint` 和 `integration_test` 等目标。默认 pytest 参数忽略 `feeluown/gui/` 和 `feeluown/webserver/` 源码目录中的收集项。GUI 行为可定向运行 `tests/gui/` 下的测试，并在具备 Qt 和 libmpv 的环境中核对实际交互。集成脚本启动播放器进程，校验默认 RPC 端口、搜索命令、歌词订阅及退出后的状态文件。[测试配置](../pyproject.toml) · [Makefile](../Makefile) · [GUI 用例](../tests/gui/uimain/test_uimain.py) · [集成脚本](../integration-tests/run.py)

本地运行环境可通过项目根目录的 `check_env.py` 自检，脚本复用推荐启动方式的环境准备，检查 Python、PyQt6、QtMultimedia、音频输入、libmpv、可选的 ffmpeg 以及启用 `--network` 时的 Shazam 连通性。[环境自检脚本](../check_env.py)

## 8. 运行视点的体系结构设计

### 8.1 启动与初始化

启动入口先解析参数。执行普通控制命令时，CLI 可将请求发给已运行的播放器。需要启动播放器时，程序先扫描插件的配置声明，读取用户配置，再应用命令行参数。初始化期间，App 建立音乐库、播放队列和任务管理对象，扫描收藏并启用插件。插件可向 Library 注册来源，随后程序恢复上次会话，再按运行模式显示窗口、启动控制服务或同时启用两者。对应实现见[启动入口](../feeluown/entry_points/run.py)、[启动流程](../feeluown/entry_points/run_app.py)和[应用初始化](../feeluown/app/app.py)。

### 8.2 从输入关键词到显示结果

用户在搜索框输入关键词并回车后，Browser 把关键词、资源类型及可选的来源范围传给搜索页。Library 把各来源的同步检索交给线程执行，某个来源完成后，页面就可以追加该组结果。某个来源异常时，搜索页显示该来源的错误，其他来源的结果仍可陆续显示。全部返回后，页面显示有结果的来源数和用时。对应实现见[搜索页](../feeluown/gui/pages/search.py)、[结果视图](../feeluown/gui/components/search.py)和[音乐库检索](../feeluown/library/library.py)。

### 8.3 从点播到媒体输出

用户在列表中点播歌曲时，列表把曲目交给 Playlist。Playlist 尝试补全模型，再让 Library 根据曲目的来源和音质偏好准备媒体。如果来源指出媒体由子曲目提供，Playlist 会把子曲目加入队列并尝试播放第一首。缺少可用媒体时，程序按配置尝试该曲目的 MV，之后可以尝试其他来源的候选。找不到候选时，界面提示并尝试下一首。来源读写错误也可能触发切歌。媒体准备成功后，Playlist 补充播放元数据，把媒体和元数据交给 MpvPlayer 加载。对应实现见[曲目操作](../feeluown/gui/page_containers/table.py)、[播放编排](../feeluown/player/playlist.py)和[媒体解析](../feeluown/library/library.py)。

连续点播时，新请求尝试取消同名的旧任务，队列锁保护切歌与队列更新涉及的共享数据。上一首和下一首由队列选定，播放、暂停和跳转进度由播放器执行。播放器把进度和状态传回界面。主循环约每 300 毫秒采样一次播放位置，歌词组件据此更新当前行。曲目变化会触发重新读取歌词，媒体播放结束会触发队列选择下一首。服务模式下，订阅客户端也可收到歌词、媒体元数据和播放器状态变化。对应实现见[任务管理](../feeluown/task.py)、[播放控制](../feeluown/gui/components/btns.py)、[进度条](../feeluown/gui/widgets/progress_slider.py)、[位置采样](../feeluown/player/delegate.py)、[歌词同步](../feeluown/player/lyric.py)和[服务事件](../feeluown/app/server_app.py)。

### 8.4 退出与会话恢复

正常退出时，应用先触发保存会话的信号，将音量、队列、播放模式、当前曲目和进度等写入 state.json，然后停止进度采样并关闭播放器。下次启动时，应用读出资源引用，恢复队列和最近播放记录。恢复上次曲目时，应用先暂停播放器，把起播位置设为保存的秒数，再重新准备媒体。状态文件缺失或 JSON 格式损坏时，使用空会话启动。对应实现见[会话保存与恢复](../feeluown/app/app.py)和[最近播放记录](../feeluown/player/recently_played.py)。
