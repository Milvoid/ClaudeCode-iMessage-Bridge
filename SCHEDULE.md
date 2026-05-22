# Schedule 使用说明

Schedule 用来让 ClaudeBridge 在指定时间自动向当前活跃会话发送一条 prompt。触发时的行为等价于在 iMessage 里手动发送这条 prompt。

## 文件位置

Schedule 数据保存在项目根目录下的 `schedules/`：

```text
schedules/
├── active.json      # 还没执行的活跃任务
└── executed.json    # 已执行的非循环任务
```

## 数据结构

每条 schedule 是一个 JSON object：

```json
{
  "id": "6b23d2bd-67c2-47b2-a8a8-3f4637cc8f9e",
  "title": "每日检查",
  "description": "检查本地服务状态",
  "prompt": "检查一下本地服务状态并报告异常",
  "run_at": "2026-05-06 22:30",
  "executed": false,
  "recurring": true,
  "recurrence": "daily"
}
```

字段说明：

- `id`：任务 UUID，由添加脚本自动生成，后续修改和删除都用它定位任务。
- `title`：任务标题。执行前会通过 iMessage 发送 `正在执行 Schedule：[标题]`。
- `description`：任务描述，只用于查看和管理。
- `prompt`：到时间后实际发送给 Claude 的 prompt。
- `run_at`：执行时间，支持 `YYYY-MM-DD HH:MM`、`YYYY-MM-DD HH:MM:SS` 和 ISO 格式。
- `executed`：是否已经执行。活跃任务通常是 `false`。
- `recurring`：是否循环执行。
- `recurrence`：循环周期，目前支持 `hourly`、`daily`、`weekly`。

## 添加任务

**必须使用脚本添加，严禁手写 JSON**，避免格式错误：

```bash
python3 scripts/add_schedule.py \
  --title "每日检查" \
  --description "检查本地服务状态" \
  --prompt "检查一下本地服务状态并报告异常" \
  --run-at "2026-05-06 22:30"
```

添加循环任务：

```bash
python3 scripts/add_schedule.py \
  --title "每日检查" \
  --prompt "检查一下本地服务状态并报告异常" \
  --run-at "2026-05-06 22:30" \
  --recurring daily
```

查看脚本参数：

```bash
python3 scripts/add_schedule.py --help
```

添加成功后，脚本会输出完整 schedule JSON，其中的 `id` 就是后续修改和删除要使用的 UUID。

## 查看任务

查看任务可以直接读取 JSON 文件，也可以在 iMessage 里发送：

```text
/schedule
```

返回内容里会包含每个任务的 UUID。

## 执行规则

Gateway 会每分钟扫描一次 `schedules/active.json`。

## 修改和删除

修改任务必须传入 UUID，并且只修改仍在 `active.json` 里的任务。

修改标题、描述、prompt 或时间：

```bash
python3 scripts/update_schedule.py \
  --id "6b23d2bd-67c2-47b2-a8a8-3f4637cc8f9e" \
  --title "新的标题" \
  --description "新的描述" \
  --prompt "新的 prompt" \
  --run-at "2026-05-06 23:00"
```

修改循环周期：

```bash
python3 scripts/update_schedule.py \
  --id "6b23d2bd-67c2-47b2-a8a8-3f4637cc8f9e" \
  --recurring weekly
```

关闭循环：

```bash
python3 scripts/update_schedule.py \
  --id "6b23d2bd-67c2-47b2-a8a8-3f4637cc8f9e" \
  --recurring none
```

删除任务同样通过 UUID 指定：

```bash
python3 scripts/delete_schedule.py \
  --id "6b23d2bd-67c2-47b2-a8a8-3f4637cc8f9e"
```

删除脚本会先查 `active.json`，找不到再查 `executed.json`。删除成功后会输出被删除的 schedule JSON。
