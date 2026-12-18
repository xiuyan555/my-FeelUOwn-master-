# 附录 A　接口速查

| 接口名称 | 协议和入口 | 默认端口 | 用途 | 认证 |
| --- | --- | --- | --- | --- |
| FUO 命令 | TCP RPC | 23333 | 发送 `status`、`search`、`play` 等命令 | 项目未设置登录 |
| FUO 事件订阅 | TCP Pub/Sub | 23334 | 接收切歌、进度跳转和歌词更新 | 项目未设置登录 |
| Web 状态接口 | HTTP `GET /api/v1/status` | 23332 | 查询音量、播放状态和当前歌曲 | 项目未设置登录 |
| Web 点播接口 | HTTP `POST /api/v1/player/play` | 23332 | 按资源地址点播 | 项目未设置登录 |
| Web 暂停接口 | HTTP `POST /api/v1/player/pause` | 23332 | 暂停当前播放 | 项目未设置登录 |
| Web 继续接口 | HTTP `POST /api/v1/player/resume` | 23332 | 继续播放 | 项目未设置登录 |
| Web 事件接口 | WebSocket `/signal/v1` | 23332 | 保持连接，接收播放器推送 | 项目未设置登录 |
| JSON-RPC 的 Web 入口 | HTTP `POST /rpc/v1` | 23332 | 提交带方法名和参数的 JSON 请求 | 项目未设置登录 |
| JSON-RPC 的 TCP 入口 | TCP RPC 的 `jsonrpc` 命令 | 23333 | 通过已有 TCP 连接调用同一组 JSON-RPC 方法 | 沿用 TCP 连接 |
| MCP 工具 | MCP Streamable HTTP | 23335 | 让 MCP 客户端调用查状态、搜索、跳转等工具 | 项目未配置 MCP 用户认证 |
| Python 插件接口 | 进程内方法调用 | 不占端口 | 让音乐来源插件提供搜索、歌曲详情或媒体地址 | 由已加载插件调用，平台账号由来源插件管理 |

**先选入口。** 想知道“现在播的是什么”，就用状态查询。想让程序在切歌时自动收到通知，就用事件订阅。两者操作的是同一个播放器，也就是界面上能看到的那一套队列和播放状态。

**再确认功能已开启。** TCP 两个端口随服务模式启动。端口可理解为电脑上一个程序供外部连接的编号。Web 接口需要安装 `webserver` 可选依赖并设置 `ENABLE_WEB_SERVER=True`，MCP 需要安装 `mcpserver` 可选依赖并设置 `ENABLE_MCP_SERVER=True`，两者默认关闭。直接从 TCP 调用 `jsonrpc` 还需要 JSON-RPC 依赖。服务默认监听 `127.0.0.1`，即只供本机连接。设置 `ALLOW_LAN_CONNECT=True` 会改为监听 `0.0.0.0`，局域网内能否连接还取决于网络和防火墙。控制接口设计给受信任的客户端使用。见 [运行配置](../../feeluown/app/config.py)、[服务启动](../../feeluown/app/server_app.py)、[监听地址](../../feeluown/app/app.py)和[可选依赖](../../pyproject.toml)。

## A.1　查状态、搜索和播放

### 先看一个最小例子

连接到 TCP 23333 后，可以发一行 `status --format=json` 查询状态。用命令行时，对应写法是 `fuo status --format=json`。一次停止状态的业务字段示例如下，实际返回还可能附带 `__type__`。

```json
{"repeat":true,"random":false,"volume":70,"state":"stopped"}
```

读这条结果时，先看 `state`（播放状态），再看 `volume`（音量）。状态有 `stopped`、`paused` 和 `playing`，对应停止、暂停和正在播放。音量是 0 到 100 的整数。两个开关字段使用 `true` 或 `false`。其中 `repeat` 表示列表循环或单曲循环，`random` 表示随机播放。

正在播放或暂停且有当前歌曲时，还会返回 `duration`（总时长）、`position`（播到哪里）、`song`（歌曲对象）和 `lyric-s`（当前歌词）。两个时间字段在这里用秒，拿不到时可为 `null`，歌词可能为空。

### 按用途找命令

- **查找音乐。** `search <keyword>` 要带关键词，例如 `search "晴天" --type song --format=json`。可以多次填 `-s <source>` 或 `--source <source>` 指定来源，也可以多次填 `--type` 指定类型。类型有 `song`、`album`、`artist`、`video`、`playlist`，默认查歌曲。JSON 输出是一组结果对象，每个对象可带非空的 `songs`、`albums`、`artists` 或 `playlists` 数组。当前 TCP JSON 格式省略 `videos`、`source`、`q` 和 `err_msg`。没有结果时整组可以为空数组，有些结果项也可以是空对象。个别来源的错误可能只写日志。
- **查看详情。** `show <uri>` 要带地址。传 `fuo://` 可列出来源，返回 `identifier`、`uri`、`name`。传完整 FUO 资源地址可返回资源详情。歌曲地址后加 `/lyric` 可返回歌词字符串。歌单地址后加 `/songs` 可返回歌曲数组。缺少歌词时可得到空字符串，来源、路径或能力有问题时可收到 `Oops`。
- **立即播放。** `play <uri>` 的参数可以是歌曲、视频或歌单的 FUO 地址、HTTP(S) 媒体地址或搜索词。传平台歌单时可能替换播放队列。成功回复可能为空，也可能是匹配提示。找不到匹配时也可能收到 `OK`，正文是 `Invalid fuo uri.` 或 `No song has been found.`。确定实际播放结果时可再查 `status`。
- **操作播放队列。** `list` 不用传参，返回歌曲数组，空队列就是 `[]`。`add <uri>` 要传歌曲 URI 或支持读取曲目的平台歌单 URI，缺少参数或解析出错可能得到 `Oops`，部分无法使用的资源仍可能得到空的 `OK`。`remove <uri>` 按歌曲 URI 删除条目，未找到也可能回复空的 `OK`。`clear`、`next`、`previous` 分别是清空、下一首和上一首，都不用传参。
- **暂停或停止。** `pause`、`resume`、`stop`、`toggle` 分别暂停、继续、停止和切换播放状态，都不用传参，成功时没有业务返回值。
- **帮助和连接设置。** `help <cmdname>` 返回该命令的帮助。通过 `set --rpc-version` 或 `set --pubsub-version` 可对当前连接选择 `1.0` 或 `2.0`。未知命令名、非法版本可触发 `Oops`。发送无参数的 `quit` 后服务器关连接，关闭前不回 ACK。

资源对象中的 `identifier` 是来源内部编号，`source` 是来源标识，`provider` 是显示给用户的来源名，`uri` 是资源地址，`__type__` 是序列化后的类型名，以上均为字符串。歌曲的 `title`、`artists_name`、`album_name`、`duration_ms` 也是字符串，用于列表显示。完整歌曲还可能包含 `duration`、`album` 和 `artists`。歌曲对象中的整数 `duration` 用毫秒，外层播放状态中的 `duration` 用秒。

### 直接写 TCP 客户端时要读懂的格式

服务器连接后会先发 `OK rpc 2.0\r\n`，表示使用默认命令语法 2.0。客户端按 UTF-8 发一行命令，以 LF 或 CRLF 结束。带空格的参数用引号括起来，空行会被忽略。结果默认用普通文本（`--format=plain`），可通过 `--format=json` 改为 JSON。命令解析失败时仍返回普通文本。

```text
服务端 → OK rpc 2.0\r\n
客户端 → pause\r\n
服务端 → ACK OK 0\r\n\r\n
```

这里的 `\r\n` 表示换行字节。回复格式为 `ACK <code> <length>\r\n<body>\r\n`。先读 `code` 判断处理结果，再按 `length` 读指定数量的 UTF-8 字节，最后读掉一个 CRLF。中文字符会占多个字节。例子中的 `0` 说明暂停回复没有正文。请求指定 JSON 且没有业务返回值时，正文为 JSON 空字符串 `""`。见[命令参数](../../feeluown/argparser.py)、[TCP 协议](../../feeluown/server/protocol.py)、[命令处理](../../feeluown/server/handlers/handle.py)和[返回字段](../../feeluown/serializers/objs.py)。

## A.2　接收播放器主动发来的变化

**TCP 订阅。** 连到 23334 时会收到 `OK pubsub 1.0\r\n`。这个版本号说的是推送格式，发送命令仍默认用 RPC 2.0。发 `sub player.state_changed` 可订阅播放状态变化，成功时先收到空正文的 ACK。订阅参数可以是一个主题名，也可以是匹配完整主题名的正则表达式。找不到主题会收到 `Oops`。

1.0 的推送直接发主题正文。发 `set --pubsub-version=2.0` 后，格式为 `MSG <topic> <length>\r\n<body>\r\n`。例如 `topic` 告诉客户端这是哪类变化，`length` 告诉客户端应该读几个 UTF-8 字节。

**WebSocket 订阅。** 连到 `/signal/v1` 后自动接收现有主题，无需提交订阅请求体。每条消息有 `topic`、`data` 和 `format` 三个字符串字段。其中 `format` 固定为 `json`，`data` 保存主题原有的正文。客户端看过 `topic` 后再决定是否将 `data` 解析成 JSON。

常见主题有 `player.metadata_changed`（曲目信息变化）、`player.seeked`（跳转位置）、`player.state_changed`（播放状态变化）、`player.duration_changed`（时长变化）和 `live_lyric.sentence_changed`（歌词变化）。它们的正文是信号参数的 JSON 文本。兼容主题 `live_lyric` 则发送带换行的歌词正文。连接错误由 TCP 或 WebSocket 层处理。见[主题注册](../../feeluown/app/server_app.py)、[订阅命令](../../feeluown/server/handlers/sub.py)、[发布器](../../feeluown/server/pubsub/publishers.py)和[WebSocket 路由](../../feeluown/webserver/server.py)。

## A.3　用可选的 Web、JSON-RPC 和 MCP 接口

### 普通 HTTP

HTTP 的方法表示想进行哪类操作，路径说明找哪个接口。查状态使用 `GET /api/v1/status`，无请求正文。成功时 HTTP 状态为 200，正文有 `code`、`msg` 和 `data`，其中 `data` 是 A.1 的播放状态对象。暂停使用 `POST /api/v1/player/pause`，继续使用 `POST /api/v1/player/resume`，都无请求正文。成功时 `code=200`、`msg="ok"`、`data=null`。

点播使用 `POST /api/v1/player/play`。请求 JSON 必须填写字符串 `uri`。下面两行分别是请求正文和一种成功响应正文的示例。地址要换成自己的资源。

```text
请求正文  {"uri":"fuo://local/songs/123"}
回复正文  {"code":200,"msg":"ok","data":null}
```

点播回复中的 `data` 也可能是提示字符串，包括没有找到匹配歌曲的提示。缺少 `uri` 或触发未捕获的业务异常时，由 Web 框架处理。见 [HTTP 路由及响应封装](../../feeluown/webserver/server.py)。

### JSON-RPC

JSON-RPC 让客户端把“调用哪个方法”和“这个方法需要什么参数”写在 JSON 里。通过 Web 调用时，把请求正文发给 `POST /rpc/v1`。通过 TCP 调用时，可将同一份正文作为 `jsonrpc` 命令的参数。常用字段是版本 `jsonrpc`、方法名 `method`、用来配对请求和回复的 `id`，以及可选的 `params` 数组或对象。

```text
请求  {"jsonrpc":"2.0","method":"ping","id":1}
回复  {"jsonrpc":"2.0","id":1,"result":"pong"}
```

这里 `result` 是方法返回值。如果确认 HTTP 或 TCP 正常接收了请求，仍要看 JSON-RPC 正文里的 `result` 或 `error`。错误对象含 `code`、`message`，还可能有补充字段 `data`。见[项目的 JSON-RPC 分发](../../feeluown/server/handlers/jsonrpc_.py)和[依赖库的响应管理](https://github.com/pavlov99/json-rpc/blob/master/jsonrpc/manager.py)。

### MCP 工具

MCP 客户端通过工具名和字段来调用播放器。例如调用 `player_seek` 并传 `{"position":30.0}`，含义是跳到第 30 秒，工具自身无业务返回值。这是一组代表性工具。

- `player_status` 无参数，返回 `state`、`position`、`duration`、`volume`、`playback_mode`、`nowplaying`。时间按秒读取。
- `provider_search` 需要字符串 `provider_id`（来源）和 `keyword`（关键词），可选字符串 `type_in`（类型）和整数 `limit`（数量限制）。结果列表的每一项有 `type`、`source`、`result`。无效类型或未知来源可得到 `null`，某种类型查询失败时可跳过该类型。
- `playlist_add_model_json` 和 `playlist_play_model_json` 都接收资源模型转换后的 `model` 对象，分别加入队列和开始播放。接口返回布尔值。输入不能还原成模型或模型类型不受支持时会得到 `false`。见 [MCP 工具实现](../../feeluown/mcpserver.py)。

## A.4　把不同接口的出错提示分清楚

| 在哪里看到 | 返回或状态 | 怎么理解 |
| --- | --- | --- |
| TCP ACK | `OK` | 处理器正常返回。点播仍可能要等媒体加载，空队列、无匹配等情况也可能正常返回。 |
| TCP ACK | `Oops` | 协议或命令处理失败。语法不对或请求太长时正文可从 `bad reqeust!` 开始，这是代码中的实际拼写。来源不存在时可见 `provider:<source> not found`。没有命令处理器时可见 `handler for cmd:<command> not found`。处理器内部异常可见 `internal server error`，外层处理异常可见 `server error!`。 |
| TCP 连接 | EOF | 当前连接结束。发送 `quit` 时也会直接结束连接。 |
| HTTP 响应 | 404、405、500 | 分别常见于路径不存在、HTTP 方法不匹配、服务器未捕获异常。常规 Web 接口成功时返回 HTTP 200，另带正文中的 `code`、`msg`、`data`。 |
| WebSocket 连接 | 握手失败或断线 | 由 Web 框架和 WebSocket 层处理，推送路由没有另设业务错误码。 |
| JSON-RPC 正文 | `-32700`、`-32600`、`-32602` | 分别表示 JSON 无法解析、请求不合规、参数和方法要求不匹配。 |
| JSON-RPC 正文 | `-32601`、`-32000` | 前者对应查找方法所触发的 `KeyError`，后者对应方法执行异常。动态找方法时的其他异常可能进入外层错误处理。 |
| MCP 工具 | `null`、`false` 或 SDK 错误 | 某些工具用 `null` 或 `false` 表示此次业务操作未产生结果。参数校验和连接错误由 SDK 处理。项目没有另设数字错误码。 |

例如，通过 HTTP 点播时得到 HTTP 200，说明服务器正常返回了一份 HTTP 回复。接着还要看看 `data` 有没有“找不到歌曲”的提示。直接发 TCP 命令时先看 `ACK`，用 JSON-RPC 时还要读正文里那一层的 `error.code`。

## A.5　播放器内部如何调用音乐插件

这个接口主要给插件开发者使用。播放器和已加载的插件在同一个 Python 进程中运行，函数参数和返回值直接传递，错误会以 Python 异常报告。

- **注册来源。** `Library.register(provider)` 接收一个 Provider 实例，成功后可按来源标识查询，并发出 `provider_added` 信号。对象类型有误会得到 `ValueError`，来源标识重复会得到 `ProviderAlreadyExists`。
- **搜索和查详情。** `Provider.search(keyword, type_, **kwargs)` 接收关键词、类型和来源自定义选项，返回 `SimpleSearchResult` 或无结果。一个来源搜索失败时，Library 可以记录异常，其他来源继续查。`SupportsSongGet.song_get(identifier)` 根据来源内编号返回 `SongModel`，资源不可用时可抛出 `ModelNotFound`。
- **准备媒体和读取歌单。** `Library.song_prepare_media(song, policy)` 接收歌曲模型和音质策略，返回播放器可用的 `Media`。无可用媒体时可抛出 `MediaNotFound`，调用方还需处理来源访问异常。`SupportsPlaylistSongsReader.playlist_create_songs_rd(playlist)` 接收平台歌单模型，返回分批读取曲目的 Reader。来源缺少此能力时，由调用方回退或报错。
- **转换资源地址。** `resolve(line)` 将 FUO 地址或资源行读成模型。`reverse(model, as_line=False)` 将模型转回地址。无法识别地址时可能抛出 `ResolverNotFound`，其他解析失败可能抛出 `ResolveFailed`。

插件和模块的实现见 [Library](../../feeluown/library/library.py)、[Provider 能力定义](../../feeluown/library/provider_protocol.py)、[URI 解析](../../feeluown/library/uri.py)和[业务异常](../../feeluown/excs.py)。
