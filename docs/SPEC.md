# 回放台契约

`open` 接收 `cycle`、`size`（1 至 8）、`epoch` 和 `profile`。封签需要至少有 `size` 条候选。`browse` 支持 `profile`、`earliest` 和 `limit`。`describe` 显示各 worker 帧数及当前封签状态。

`ingest` 接收 `cycle`、`worker`、`clips`。每项为 `key`、`store`、`offset`、`frames`。相邻区域可以共边，同一存储位置的帧范围必须互不重叠。候选键整周期唯一。网络重试可重发同一分片，记录相同的回执摘要。`inventory` 可按 worker 或源文件查询范围。

`seal` 接收 `cycle`。封签是不可变目录。`preview` 按 `cycle` 和 `ordinal` 返回第几张票指向的组合。当前版每个按 clip 键字典序排列的组合占一张票。票号从 0 起，用规范十进制字符串表示。`directory` 支持 `start`、`limit` 并给出续页位置。`lookup` 反查组合票号，传 `prefix: true` 可查以指定键列表开始的整段范围。

`claim` 使用 `cycle`、`request`、`trainer`、`ordinal` 领取首条。`recover` 根据同一周期、请求和训练者恢复凭证，`verify` 使用 `observed` 对照已登记凭证，`queue` 分页列出训练员的领取记录。

`withdraw` 以 `cycle`、`key`、`reason` 下架一个候选。合法原因是 `missing`、`integrity`、`retention`、`operator`。发给训练员且尚未续领的首条处于占用状态。`availability` 读取实际可取范围，可用 `store` 和 `window: {start, stop}` 对照帧范围。

`pickup` 使用 `cycle`、`request`、`trainer`、`receipt`。清单交付后可以用同一凭证取回。交付时遇到已下架片段会返回 `blocked` 及原因。`check` 使用 `cycle`、`request`、`checksum` 核对成功清单。`window` 另接收 `start` 和 `stop`，只返回这个训练帧窗口所需的源数据范围。

`deliveries` 可以按 `trainer` 和 `state` 查询。`reconcile` 可按 `request` 核对凭证与清单的一致性。`account` 汇总可用帧和交付帧。`trace` 给出同一 `ordinal` 的历次请求状态。所有区间均用左闭右开边界。
