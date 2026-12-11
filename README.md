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

## HTTP

`python3 -m replayloom --db replay.sqlite serve --port 8080` 在本地启动回放台。`GET /healthz` 检查服务。`GET /routes` 返回操作名。业务命令使用 `POST /v1/<操作名>` 和 `Content-Type: application/json`。CLI 和 HTTP 使用相同 JSON 字段和 SQLite 数据库。

## 诊断命令

```sh
python3 -m replayloom --db replay.sqlite demo
python3 -m replayloom bench --population 48 --rounds 1000
python3 -m replayloom fuzz --seed 17 --rounds 1000
```

`demo` 使用自带分片完成领取与核对。`bench` 测量按票号查组和按组反查的吞吐、P95 和峰值内存。`fuzz` 对照穷举参考验证票号、组合和反查一致。

## 可选容器运行

```sh
docker compose up --build
```

Compose 对外端口为 `23040`，重启服务可复用命名数据卷。
