# FeelUOwn 接口设计与错误码

本文对应 FeelUOwn 5.1.2 本地源码快照。返回类型使用 JSON 表示时，字段标注为可选表示该字段可能省略。

## 1. 接入点和默认配置

| 接入方式 | 默认端口 | 开启条件 | 用途 |
| --- | --- | --- | --- |
| FUO TCP RPC | 23333 | 启用服务模式 | 查询与控制播放、检索和读取资源 |
| FUO TCP Pub/Sub | 23334 | 启用服务模式 | 订阅播放状态、元数据与歌词 |
| HTTP／WebSocket | 23332 | 服务模式、`ENABLE_WEB_SERVER=True`、安装 `webserver` 可选依赖 | 状态与播放控制、JSON-RPC、信号推送 |
| MCP Streamable HTTP | 23335 | 服务模式、`ENABLE_MCP_SERVER=True`、安装 `mcpserver` 可选依赖 | 调用结构化的播放及资源工具 |

服务默认绑定 `127.0.0.1`，`ALLOW_LAN_CONNECT=True` 时改为 `0.0.0.0`。控制服务面向受信任的客户端，TCP 和常规 Web 路由共享应用状态，当前接口层无统一登录和授权机制。Provider 账号认证由相应插件处理。

配置与启动见 [服务配置](../feeluown/app/config.py)、[监听地址](../feeluown/app/app.py) 和 [服务模式](../feeluown/app/server_app.py)。

## 2. TCP RPC

### 2.1 帧格式

| 项目 | 字段和格式 |
| --- | --- |
| 握手 | 服务端先发送 `OK rpc 2.0\r\n`。以下示例使用默认的 v2 请求语法。 |
| 请求 | UTF-8 文本，`<command> [位置参数] [命令选项] [--format=plain&#124;json]`，以 LF 或 CRLF 结束。含空格的字符串使用引号。空行被忽略。 |
| 响应 | `ACK <code> <length>\r\n<body>\r\n`。客户端按 `length` 读取正文的 UTF-8 字节数，再消费末尾 CRLF。 |
| `code` | `OK` 表示已处理到成功分支，`Oops` 表示协议或命令失败。 |
| `body` | 默认 `plain` 文本，使用 `--format=json` 时业务结果按 JSON 序列化。解析阶段的错误消息仍为文本。 |

无参数暂停命令的完整交互如下。反斜杠转义用于展示换行字节。

```text
服务端 → OK rpc 2.0\r\n
客户端 → pause\r\n
服务端 → ACK OK 0\r\n\r\n
```

### 2.2 命令与请求／响应字段

响应正文以 `--format=json` 为例。无业务返回值时，默认文本正文为空，JSON 格式正文为 `""`。

| 命令 | 请求字段 | 成功响应正文 | 业务失败或特殊行为 |
| --- | --- | --- | --- |
| `status` | 无 | 播放状态对象，字段见 2.3。 | 内部异常按 2.4 返回。 |
| `search <keyword>` | `keyword` 为必填字符串。可重复传 `-s <source>`／`--source <source>` 和 `--type <type>`。类型接受 `song`、`album`、`artist`、`video`、`playlist`，默认搜索歌曲。 | 搜索结果对象数组。每项可有非空的 `songs`、`albums`、`artists`、`playlists`，数组元素为资源模型。 | 无结果可得到空数组或单结果项为空对象。单来源搜索异常可能只写日志。当前 JSON 序列化没有输出 `videos`、`source`、`q` 或 `err_msg` 字段。 |
| `show <uri>` | `uri` 为必填字符串。用 `fuo://` 查询来源，用完整 FUO URI 查询资源。歌曲可加 `/lyric`，歌单可加 `/songs`。 | 来源对象数组（`identifier`、`uri`、`name`）、资源模型对象、歌词字符串或歌曲模型数组，取决于 URI。 | 路径、来源、资源不存在或能力缺失时可返回 `Oops`。未提供歌词时可返回空字符串。 |
| `play <uri>` | `uri` 为必填字符串，接受歌曲、视频或歌单 FUO URI、HTTP(S) 媒体地址或搜索关键词。 | 无正文，或包含匹配提示的字符串。歌单 URI 可替换播放队列。 | 不支持的模型类型或歌单能力缺失可返回 `Oops`。部分无结果分支返回 `OK` 并带 `Invalid fuo uri.` 或 `No song has been found.`。异步点播进度以状态查询、界面或订阅事件为准。 |
| `pause`、`resume`、`stop`、`toggle` | 无 | 无业务正文。 | 处理异常按 2.4 返回。 |
| `list` | 无 | 当前播放队列的歌曲模型数组。 | 队列为空时返回 `[]`。 |
| `add <uri>` | `uri` 为歌曲 URI 或具备曲目读取能力的歌单 URI。命令实际使用时须传入字符串。 | 无业务正文。歌曲加入队列，支持的歌单会迭代加入曲目。 | 缺少参数或解析异常可返回 `Oops`。部分无法使用的资源会得到空的 `OK`。 |
| `remove <uri>` | `uri` 为必填歌曲 URI。 | 无业务正文。按资源 URI 匹配待删除项。 | 未匹配到时仍可返回空的 `OK`。 |
| `clear`、`next`、`previous` | 无 | 无业务正文。 | 处理异常按 2.4 返回。 |
| `help <cmdname>` | `cmdname` 为命令名。 | 帮助文本。 | 未知命令可返回 `Oops`。 |
| `set` | 可选 `--rpc-version`、`--pubsub-version`，取值 `1.0` 或 `2.0`。 | 无业务正文。后续消息按连接选项处理。 | 版本参数非法时返回 `Oops`。 |
| `quit` | 无 | 服务端关闭该 TCP 连接。 | 连接关闭前无 ACK。 |

### 2.3 响应对象

| 对象 | 字段 | 类型与说明 |
| --- | --- | --- |
| 播放状态 | `state` | 字符串，`stopped`、`paused`、`playing`。 |
| 播放状态 | `volume` | 整数，播放器音量 0 至 100。 |
| 播放状态 | `repeat`、`random` | 布尔值。前者在列表循环或单曲循环时为真，后者在随机模式时为真。 |
| 播放状态 | `duration`、`position`、`song`、`lyric-s` | 播放或暂停且有当前歌曲时附带。时长及位置以秒计，未取得时可为 `null`；`song` 为资源模型，`lyric-s` 为当前歌词文本，可为空。 |
| 资源模型 | `identifier`、`source`、`provider`、`uri`、`__type__` | 字符串，分别为来源内标识、来源标识、展示来源名、资源 URI 和序列化类型名。 |
| 歌曲模型 | `title`、`artists_name`、`album_name`、`duration_ms` | 字符串，用于列表展示。完整歌曲可能附带 `duration`（整数毫秒）、`album`、`artists` 等详情。 |

`status` 在停止状态下的业务字段示例为 `{"repeat":true,"random":false,"volume":70,"state":"stopped"}`。序列化器还可能加入类型元字段 `__type__`。

### 2.4 状态码与错误正文

| 状态码或行为 | 触发位置 | 正文示例或处理 |
| --- | --- | --- |
| `OK` | 命令处理器正常返回 | 按命令返回数据、文本提示或空正文。播放器后续加载仍可能失败。 |
| `Oops` | 请求语法错误、请求行或 heredoc 过长 | `bad reqeust!` 开头的文本并附解析详情。拼写为实际协议输出，请以帧状态码判定。 |
| `Oops` | 命令在分发时没有处理器 | `handler for cmd:<command> not found`。未知命令通常先被解析器判为语法错误。 |
| `Oops` | 业务处理器显式拒绝 | `HandlerException` 的文本，例如 `provider:<source> not found`。 |
| `Oops` | 处理器抛出未预期异常 | `internal server error` 和异常详情。 |
| `Oops` | 已解析请求在外层分发时报错 | `server error!` 和异常详情。 |
| EOF | 客户端断开或发送 `quit` | 结束当前会话。 |

普通文本和 JSON 回复中的身份字段、媒体时间单位和错误语义应按各自接口解释。TCP 的 `Oops` 为统一失败码，错误正文不是细分枚举。

实现依据为 [参数定义](../feeluown/argparser.py)、[DSL v2](../feeluown/server/dslv2.py)、[协议帧](../feeluown/server/protocol.py)、[命令分发](../feeluown/server/handlers/handle.py)、[资源查询](../feeluown/server/handlers/show.py)、[播放](../feeluown/server/handlers/player.py)、[队列](../feeluown/server/handlers/playlist.py) 和 [序列化](../feeluown/serializers/objs.py)。

## 3. 信号订阅

| 项目 | 请求字段 | 成功响应或推送 | 错误语义 |
| --- | --- | --- | --- |
| TCP 连接 | 连接默认 23334。 | 初始握手 `OK pubsub 1.0\r\n`。请求仍默认采用 RPC v2 语法。 | 连接失败或断开由 TCP 报告。 |
| `sub <topic>` | `topic` 为主题名或用于完整主题名匹配的正则表达式。 | 成功后接收主题事件，命令 ACK 正文为空。 | 主题不存在等处理失败返回 `Oops`。 |
| `set --pubsub-version=2.0` | `pubsub-version` 为字符串 `2.0`。 | 后续事件采用 `MSG <topic> <length>\r\n<body>\r\n`，`length` 为 UTF-8 字节数。 | 非法版本返回 `Oops`。 |
| WebSocket `/signal/v1` | 发起 WebSocket 握手，无订阅请求体。 | 自动关联现有主题，推送对象 `{topic, data, format}`。三个字段均为字符串，`format` 固定为 `json`。 | 握手或连接失败使用框架和 WebSocket 层结果。当前路由没有业务错误码。 |

常规主题包括 `player.metadata_changed`、`player.seeked`、`player.state_changed`、`player.duration_changed`、`live_lyric.sentence_changed`，事件正文为相应信号参数的 JSON 文本。兼容主题 `live_lyric` 的正文为带换行的歌词文本。TCP 推送 v1 直接发送正文，因此正文边界取决于该主题格式。WebSocket 的 `data` 保留正文字符串，调用方可根据主题决定是否再次解析。

实现依据为 [主题注册](../feeluown/app/server_app.py)、[订阅处理](../feeluown/server/handlers/sub.py)、[发布器](../feeluown/server/pubsub/publishers.py)、[消息帧](../feeluown/server/protocol.py) 和 [WebSocket 路由](../feeluown/webserver/server.py)。

## 4. 可选 HTTP、JSON-RPC 与 MCP

### 4.1 Web 控制接口

| 方法与路径 | 请求字段 | 成功响应 | 错误码或边界 |
| --- | --- | --- | --- |
| `GET /api/v1/status` | 无 | HTTP 200，`{"code":200,"msg":"ok","data":{...}}`。 `data` 使用 2.3 的播放状态字段。 | 失败由 HTTP／Sanic 错误处理报告。 |
| `POST /api/v1/player/pause` | 无 | HTTP 200，`code=200`、`msg="ok"`、`data=null`。 | 失败由 HTTP／Sanic 错误处理报告。 |
| `POST /api/v1/player/resume` | 无 | HTTP 200，字段同暂停接口。 | 失败由 HTTP／Sanic 错误处理报告。 |
| `POST /api/v1/player/play` | JSON 对象，必填 `uri:string`。 | HTTP 200，`code=200`、`msg="ok"`，`data` 为 `null` 或点播提示字符串。 | 控制路由未统一映射请求字段错误。缺失 `uri` 或未捕获的业务异常进入框架错误处理。无匹配的普通提示仍可能随 HTTP 200 返回。 |
| `POST /rpc/v1` | JSON-RPC 请求对象，通常包含 `jsonrpc:"2.0"`、`method:string`、`id` 和可选的 `params`（数组或对象）。 | JSON-RPC 响应对象，含 `jsonrpc`、`id`、`result`。 | 协议错误使用 `error:{code,message,data?}`，区别于 HTTP 状态和 TCP ACK。 |

路由不存在或方法不匹配由 Sanic 负责，分别使用 HTTP 404 和 405。常规路由的 `code`、`msg`、`data` 封装只在成功路径构建，未捕获异常通常由框架返回 HTTP 500。

JSON-RPC 典型请求为 `{"jsonrpc":"2.0","method":"ping","id":1}`，响应为 `{"jsonrpc":"2.0","result":"pong","id":1}`。响应管理器使用 `-32700` 表示无效 JSON，`-32600` 表示无效请求，`-32602` 表示参数与方法签名不匹配，`-32000` 表示方法执行异常。分发器查找方法时抛出 `KeyError` 对应 `-32601`，动态分发中的其他异常可进入外层错误处理。TCP 命令 `jsonrpc` 在依赖可用时也调用同一处理器，返回正文内的 JSON-RPC 错误码与外层 ACK 分别解释。实现见 [JSON-RPC 响应管理器](https://github.com/pavlov99/json-rpc/blob/master/jsonrpc/manager.py)。

### 4.2 MCP 工具节选

| 工具 | 请求字段 | 业务返回 | 错误语义 |
| --- | --- | --- | --- |
| `player_status` | 无 | 对象含 `state`、`position`、`duration`、`volume`、`playback_mode`、`nowplaying`，时间字段按秒解释。 | 调用异常由 MCP SDK 处理。 |
| `player_seek` | `position:float`，目标位置，单位为秒。 | 工具函数无业务返回值。 | 调用异常由 MCP SDK 处理。 |
| `provider_search` | `provider_id:string`、`keyword:string`、可选 `type_in:string`、`limit:int`。 | 结果数组，项含 `type`、`source`、`result`。 | 来源不存在或类型无效时可返回 `null`，单类型搜索异常可跳过。 |
| `playlist_add_model_json`、`playlist_play_model_json` | `model:object`，由资源模型序列化获得。 | `bool`，表示请求处理结果。 | 反序列化失败或模型类型不受支持时返回 `false`。 |

MCP 工具的校验与传输错误由 SDK 封装，项目未为这些工具另设数值错误码。工具函数的返回值与 MCP 外层消息字段各有用途。

实现依据为 [Web 路由](../feeluown/webserver/server.py)、[JSON-RPC 分发](../feeluown/server/handlers/jsonrpc_.py)、[MCP 工具](../feeluown/mcpserver.py) 和 [可选依赖](../pyproject.toml)。

## 5. 插件与领域接口

插件接口在同一 Python 进程中使用参数、返回值和异常传达结果。网络错误由相应适配层映射。

| 接口 | 输入 | 输出 | 失败语义 |
| --- | --- | --- | --- |
| `Library.register(provider)` | `provider`，Provider 实例。 | 注册后可按来源标识查询，发出 `provider_added` 信号。 | 对象类型错误为 `ValueError`，标识重复为 `ProviderAlreadyExists`。 |
| `Provider.search(keyword, type_, **kwargs)` | 关键词、资源类型、来源自定义选项。 | `SimpleSearchResult` 或无结果。 | 来源异常由 Library 搜索逻辑记录或汇报，独立于其他来源。 |
| `SupportsSongGet.song_get(identifier)` | 来源内资源标识。 | `SongModel`。 | 资源不可用时可抛出 `ModelNotFound` 等资源异常。 |
| `Library.song_prepare_media(song, policy)` | 简要或完整歌曲对象、音质策略。 | `Media`。 | 来源找不到可播放媒体时可抛出 `MediaNotFound`；调用方也须处理 Provider I/O 异常。 |
| `SupportsPlaylistSongsReader.playlist_create_songs_rd(playlist)` | 平台歌单模型。 | 用于批量读取曲目的 Reader。 | 缺少能力时由调用方选择回退或返回错误；实际 I/O 异常由 Provider 抛出。 |
| `resolve(line)`、`reverse(model, as_line=False)` | FUO URI／资源行，或资源模型。 | 资源模型或 URI 字符串。 | URI 不可识别时可抛出 `ResolverNotFound`，其他解析失败可抛出 `ResolveFailed`。 |

实现依据为 [Library](../feeluown/library/library.py)、[Provider 能力协议](../feeluown/library/provider_protocol.py)、[URI 解析](../feeluown/library/uri.py) 和 [项目异常](../feeluown/excs.py)。
