# iMessage ↔ Claude Code 桥接器

一个后台守护进程，让你可以通过iMessage短信远程控制你的Mac运行Claude Code，执行命令、写代码、查资料等。

## 功能特性
✅ 核心功能全部完成
- ✅ 完整的Claude事件流解析，自动提取最终回答、工具调用、执行结果
- ✅ 自动屏蔽Claude的思考过程，防止iMessage刷屏
- ✅ 会话持久化，重启守护进程不会丢失上下文
- ✅ 支持三个输出详细程度级别：`off`/`standard`/`full`
- ✅ 内置指令支持：`/clear`、`/verbose`、`/status`
- ✅ 白名单鉴权，只有你自己的手机号可以触发
- ✅ 长文本自动分块发送，避免超出iMessage长度限制
- ✅ 上下文自动注入，Claude知道请求来自iMessage

## 配置方法
1. 复制示例配置：
```bash
cp config.example.py config.py
```

2. 编辑 `config.py`，修改 `ALLOWED_SENDERS` 为你自己的手机号和Apple ID邮箱：
```python
ALLOWED_SENDERS = [
    "+8613800138000",  # 你的手机号
    "your@email.com"   # 你的Apple ID邮箱
]
```

## 使用方法
### 1. 启动守护进程
```bash
python3 main.py
```

### 2. iMessage端发送指令
给你的Mac对应的Apple ID/手机号发送消息即可：
- 普通文本：直接交给Claude处理，比如"帮我查一下当前目录有什么文件"
- `/clear` 或 `/reset`：清空当前会话上下文，开启新对话
- `/verbose off`：只返回最终结果，最简洁
- `/verbose standard`：显示工具调用提示 + 最终结果（默认）
- `/verbose full`：显示完整交互过程，包括工具调用参数和执行结果
- `/status`：查看当前会话状态
- `/schedule`：查看当前未执行的活跃计划任务

### 3. 添加 Schedule
```bash
python3 scripts/add_schedule.py \
  --title "每日检查" \
  --description "检查本地服务状态" \
  --prompt "检查一下本地服务状态并报告异常" \
  --run-at "2026-05-04 22:30"
```

循环任务：
```bash
python3 scripts/add_schedule.py \
  --title "每日检查" \
  --prompt "检查一下本地服务状态并报告异常" \
  --run-at "2026-05-04 22:30" \
  --recurring daily
```

Schedule 存在 `schedules/active.json` 和 `schedules/executed.json`，运行中的守护进程会每分钟热加载一次。非循环任务执行后会移入 executed，循环任务会自动更新到下一次执行时间。

详细说明见 [SCHEDULE.md](SCHEDULE.md)。

### 4. 调试测试
如果想在本地调试解析逻辑，可以运行cli版本：
```bash
python3 claude_session.py
```

## 项目结构
```
.
├── TODO.md               # 项目开发清单
├── config.py             # 配置文件（白名单等）
├── config.example.py     # 示例配置文件
├── claude_session.py     # Claude会话封装，核心解析逻辑
├── state_manager.py      # 状态持久化管理器
├── gateway.py            # 网关路由，指令拦截
├── main.py               # 主守护进程，iMessage监听和发送
├── state.json            # 自动生成的状态存储文件
└── claude_chat_cli.py    # 旧的调试版本，可保留参考
```

## 注意事项
- 首次运行需要给iMessage权限，确保Mac的iMessage已经登录并能正常收发短信
- 守护进程需要保持运行才能接收消息，可以配合`nohup`后台运行：`nohup python3 main.py &`
- 所有会话状态会自动保存在`state.json`中，重启进程不会丢失
