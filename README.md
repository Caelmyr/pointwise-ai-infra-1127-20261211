# ReplayLoom 训练回放台

## 本机运行

使用 Python 3.11 和标准库。在工程根目录执行：

```sh
export PYTHONPATH=src
python3 -m unittest discover -s tests
python3 -m replayloom --db replay.sqlite open --input examples/cycle.json
python3 -m replayloom --db replay.sqlite ingest --input examples/part.json
python3 -m replayloom --db replay.sqlite seal --json '{"cycle":"voice-001"}'
python3 -m replayloom --db replay.sqlite preview --json '{"cycle":"voice-001","ordinal":"1"}'
```

示例共有三张票。第 `1` 张对应 `A,C`，使用同一数据库继续领取首条和训练清单：

```sh
python3 -m replayloom --db replay.sqlite claim --json '{"cycle":"voice-001","ordinal":"1","request":"job-1","trainer":"rig-9"}'
```

随后将返回的 `receipt` 原样填入 `pickup` 请求，与 `cycle`、`request`、`trainer` 一起提交。成功清单列出组内原有顺序、源帧坐标和组内帧范围。用 `check` 传入 `cycle`、`request` 和清单 `checksum` 可核对凭证。

## 复本权重

`clips` 的每项可以带 `weight`（1 至 10^12 的整数），省略时为 1。一个组合的票数等于组内权重的乘积，组合仍按候选键字典序依次占连续票号。`seal` 的 `total` 是精确总票数，`preview` 给出所在组合的半开票段 `group_first`/`group_stop`、组内各键的 `replicas` 和从 0 开始的 `replica_offset`。目录是紧凑的：封签只存有序候选表和一个总票数，查询用权重向量即时递推，不为复本票建表。

带权重的例子（两份分片，`A..E` 权重 2、3、5、7、11，每组 3 条）可以一键复跑：

```sh
PYTHONPATH=src python3 scripts/weighted_acceptance.py
```

它封签得到 1358 张票，用票 150 和票 50 各领一张首条凭证，下架 `B` 后重开进程用原凭证续领：票 150（组 `A,C,D`）照常交付，票 50（组 `A,B,D`）得到保留首条的阻断记录；另有一个不下架的正常交付对照。

## HTTP

`python3 -m replayloom --db replay.sqlite serve --port 8080` 在本地启动回放台。`GET /healthz` 检查服务。`GET /routes` 返回操作名。业务命令使用 `POST /v1/<操作名>` 和 `Content-Type: application/json`。CLI 和 HTTP 使用相同 JSON 字段和 SQLite 数据库。

## 诊断命令

```sh
python3 -m replayloom --db replay.sqlite demo
python3 -m replayloom bench --population 48 --rounds 1000
python3 -m replayloom fuzz --seed 17 --rounds 1000
python3 -m replayloom bench-weighted --population 36 --rounds 1000
python3 -m replayloom fuzz-weighted --seed 17 --rounds 1000
```

`demo` 使用自带分片完成领取与核对。`bench` 测量按票号查组和按组反查的吞吐、P95 和峰值内存。`fuzz` 对照穷举参考验证票号、组合和反查一致。`bench-weighted` 在全权重 10^12 的封签上测同一对操作，并报告票量位数与目录大整数个数。`fuzz-weighted` 用穷举复本枚举校验带权重的组序、票号与反查。

## 可选容器运行

```sh
docker compose up --build
```

Compose 对外端口为 `23040`，重启服务可复用命名数据卷。
