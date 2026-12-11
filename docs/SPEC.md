# 回放台契约

`open` 接收 `cycle`、`size`（1 至 8）、`epoch` 和 `profile`。封签需要至少有 `size` 条候选。`browse` 支持 `profile`、`earliest` 和 `limit`。`describe` 显示各 worker 帧数及当前封签状态。

`ingest` 接收 `cycle`、`worker`、`clips`。每项为 `key`、`store`、`offset`、`frames`，可选 `weight`（1 至 10^12 的整数，省略为 1）。相邻区域可以共边，同一存储位置的帧范围必须互不重叠。候选键整周期唯一。网络重试可重发同一分片，记录相同的回执摘要；权重属于分片内容，重发必须一致。`inventory` 可按 worker 或源文件查询范围。

`seal` 接收 `cycle`。封签是不可变目录，`total` 是精确整数票量。每个按 clip 键字典序排列的无放回组合占连续一段票，段宽为组内各候选权重的乘积；全部组合依次排布。票号从 0 起，用规范十进制字符串表示。`preview` 按 `cycle` 和 `ordinal` 返回组合键、组内各键的复本序号 `replicas`、所在组合的半开票段 `group_first`/`group_stop`，以及从 0 开始的组内复本偏移 `replica_offset`。`directory` 支持 `start`、`limit` 并给出续页位置与每页的绝对票号。`lookup` 反查组合票号，可带 `replicas` 精确定位某个复本；传 `prefix: true` 可查以指定键列表开始的整段范围。

目录组织为紧凑目录：封签只保存有序候选表和总票数，其余数字由权重向量按对称多项式递推在查询时求出。一次精确兑票查询的代价是随候选数线性、随组大小线性的大整数运算，与票量无关，也不写入或读取任何按票、按组的数据行。同一批次上目录大小即候选表本身加一个整数；分页查询按页内票数重复同样代价。

`claim` 使用 `cycle`、`request`、`trainer`、`ordinal` 领取首条，凭证固定原票、首条与组内复本偏移。`recover` 根据同一周期、请求和训练者恢复凭证，`verify` 使用 `observed` 对照已登记凭证，`queue` 分页列出训练员的领取记录。

`withdraw` 以 `cycle`、`key`、`reason` 下架一个候选。合法原因是 `missing`、`integrity`、`retention`、`operator`。发给训练员且尚未续领的首条处于占用状态。`availability` 读取实际可取范围，可用 `store` 和 `window: {start, stop}` 对照帧范围。

`pickup` 使用 `cycle`、`request`、`trainer`、`receipt`。清单交付后可以用同一凭证取回。续领时必须取回原票承诺的组合与复本：若原组内有候选已下架，返回 `state: "blocked"`、`unavailable` 原因、`retained_lead` 保留的首条及 `replica_offset`，且不产生成功清单；若下架在原组之外则照常交付。成功清单带 `replicas` 与 `replica_offset`，并列出组内原有顺序、源帧坐标和组内帧范围。`check` 使用 `cycle`、`request`、`checksum` 核对成功清单。`window` 另接收 `start` 和 `stop`，只返回这个训练帧窗口所需的源数据范围。

`deliveries` 可以按 `trainer` 和 `state` 查询。`reconcile` 可按 `request` 核对凭证与清单的一致性。`account` 汇总可用帧和交付帧。`trace` 给出同一 `ordinal` 的历次请求状态。所有区间均用左闭右开边界。
