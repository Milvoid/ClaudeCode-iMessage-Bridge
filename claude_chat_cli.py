#!/usr/bin/env python3
import os
import sys
import json
import subprocess
from typing import List, Dict, Any, Optional

def print_separator(title: str):
    """打印分隔线和标题"""
    print("\n" + "-"*80)
    print(f"[Info] {title}")
    print("-"*80)

def print_json(data: Any, title: str = "JSON 数据"):
    """格式化打印JSON数据"""
    print_separator(title)
    print(json.dumps(data, indent=2, ensure_ascii=False))

def main():
    print("[CLI] Claude Code CLI 桥接工具 - DEBUG 版本")
    print("[Info] 模式：原生Claude Code CLI桥接，完整事件结构解析")
    print("-"*80)

    # 保存会话ID
    session_id: Optional[str] = None

    while True:
        # 获取用户输入
        try:
            user_input = input("\n[User] 你：").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n[Exit] 再见！")
            break

        # 处理命令
        if user_input.lower() == "/exit":
            print("[Exit] 再见！")
            break
        if user_input.lower() == "/clear":
            session_id = None
            print("[Success] 上下文已清空")
            continue
        if not user_input:
            continue

        # 构建claude命令参数
        cmd = [
            "claude",
            "--output-format", "stream-json",
            "--verbose",
            "--include-partial-messages",
            "-p", user_input
        ]

        # 如果有会话ID，继续上一个会话
        if session_id:
            cmd.extend(["--resume", session_id])

        # 打印命令信息
        print_separator("执行的Claude命令")
        print(f"命令：{' '.join(cmd)}")

        try:
            # 启动Claude进程，流式读取输出
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                universal_newlines=True
            )

            print_separator("Claude Code 事件流（DEBUG模式）")

            # 状态缓存
            current_session_id = None
            full_response_from_delta = ""
            final_result = None
            current_tool_call: Optional[Dict[str, Any]] = None
            tool_calls: List[Dict[str, Any]] = []
            tool_results: List[Dict[str, Any]] = []
            last_top_event_type = None  # 记录上一次打印的顶层事件类型，避免重复打印

            for line in iter(process.stdout.readline, ''):
                line = line.strip()
                if not line:
                    continue

                # 尝试解析JSON事件
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    # 非JSON行直接打印
                    print(f"[Info] 非结构化输出：{line}")
                    continue

                event_type = event.get("type", "unknown")
                # 相同的顶层事件类型不重复打印
                if event_type != last_top_event_type:
                    print(f"\n[Event] 【顶层事件】type = {event_type}")
                    last_top_event_type = event_type

                # ==============================================
                # 1. 处理 system 事件（初始化元信息）
                # ==============================================
                if event_type == "system":
                    subtype = event.get("subtype", "unknown")
                    print(f"   ↳ subtype = {subtype}")

                    if subtype == "init":
                        # 提取session_id
                        current_session_id = event.get("session_id")
                        if current_session_id and not session_id:
                            session_id = current_session_id
                        print(f"   ↳ session_id = {current_session_id}")
                        print(f"   ↳ model = {event.get('model', 'unknown')}")
                        print(f"   ↳ permission_mode = {event.get('permissionMode', 'unknown')}")
                        print(f"   ↳ 已加载插件数量：{len(event.get('plugins', []))}")
                        print(f"   ↳ 已加载工具数量：{len(event.get('tools', []))}")

                # ==============================================
                # 2. 处理 stream_event 事件（核心流式内容）
                # ==============================================
                elif event_type == "stream_event":
                    stream_event = event.get("event", {})
                    stream_event_type = stream_event.get("type", "unknown")

                    # 先判断是不是要跳过的content_block_delta类型
                    skip_event = False
                    if stream_event_type == "content_block_delta":
                        delta = stream_event.get("delta", {})
                        delta_type = delta.get("type", "unknown")
                        # 处理逻辑，但跳过所有content_block_delta的打印
                        if delta_type == "text_delta":
                            text = delta.get("text", "")
                            full_response_from_delta += text
                        elif delta_type == "input_json_delta":
                            partial_json = delta.get("partial_json", "")
                            if current_tool_call:
                                current_tool_call["input"] += partial_json
                        skip_event = True  # 所有content_block_delta都跳过打印

                    if skip_event:
                        continue

                    # 不是跳过的事件，正常打印
                    print(f"   ↳ 流事件类型 = {stream_event_type}")

                    # 2.1 内容块开始
                    if stream_event_type == "content_block_start":
                        content_block = stream_event.get("content_block", {})
                        block_type = content_block.get("type", "unknown")
                        block_index = stream_event.get("index", 0)
                        print(f"   ↳ 内容块[{block_index}] 类型 = {block_type}")

                        if block_type == "tool_use":
                            # 新的工具调用开始
                            current_tool_call = {
                                "id": content_block.get("id"),
                                "name": content_block.get("name"),
                                "input": ""
                            }
                            print(f"   ↳ [Tool] 调用开始：{current_tool_call['name']} (id={current_tool_call['id']})")

                        elif block_type == "text":
                            print("   ↳ 文本块开始")

                        elif block_type == "thinking":
                            print("   ↳ 思考块开始（跳过打印内容）")

                    # 2.2 内容块增量（只剩input_json_delta了）
                    elif stream_event_type == "content_block_delta":
                        delta = stream_event.get("delta", {})
                        delta_type = delta.get("type", "unknown")
                        block_index = stream_event.get("index", 0)
                        print(f"   ↳ 内容块[{block_index}] 增量类型 = {delta_type}")

                    # 2.3 内容块结束
                    elif stream_event_type == "content_block_stop":
                        block_index = stream_event.get("index", 0)
                        print(f"   ↳ 内容块[{block_index}] 结束")

                        if current_tool_call:
                            # 工具调用参数接收完成，解析JSON
                            try:
                                current_tool_call["input"] = json.loads(current_tool_call["input"])
                                tool_calls.append(current_tool_call)
                                print_json(current_tool_call, f"   ↳ [Tool] 完整调用[{current_tool_call['name']}]")
                            except json.JSONDecodeError:
                                print(f"   ↳ [Error] 工具参数解析失败：{current_tool_call['input']}")
                            current_tool_call = None

                    # 2.4 消息增量
                    elif stream_event_type == "message_delta":
                        delta = stream_event.get("delta", {})
                        stop_reason = delta.get("stop_reason")
                        if stop_reason:
                            print(f"   ↳ 消息停止原因：{stop_reason}")

                    # 2.5 其他流事件完整打印
                    else:
                        print_json(stream_event, f"   ↳ 其他流事件内容")

                # ==============================================
                # 3. 处理 assistant 事件（消息聚合快照）
                # ==============================================
                elif event_type == "assistant":
                    message = event.get("message", {})
                    content = message.get("content", [])
                    print(f"   ↳ Assistant消息快照，内容块数量：{len(content)}")

                    for idx, block in enumerate(content):
                        block_type = block.get("type")
                        print(f"   ↳ 内容块[{idx}] 类型：{block_type}")

                        if block_type == "text":
                            print(f"   ↳ 文本内容：{repr(block.get('text', ''))[:200]}..." if len(block.get('text', '')) > 200 else f"   ↳ 文本内容：{repr(block.get('text', ''))}")

                        elif block_type == "tool_use":
                            print_json(block, f"   ↳ [Tool] 调用快照")

                # ==============================================
                # 4. 处理 user 事件（包括工具结果）
                # ==============================================
                elif event_type == "user":
                    message = event.get("message", {})
                    content = message.get("content", [])
                    print(f"   ↳ User事件，内容块数量：{len(content)}")

                    for idx, block in enumerate(content):
                        block_type = block.get("type")
                        print(f"   ↳ 内容块[{idx}] 类型：{block_type}")

                        if block_type == "tool_result":
                            tool_result = {
                                "tool_use_id": block.get("tool_use_id"),
                                "content": block.get("content"),
                                "is_error": block.get("is_error", False)
                            }
                            # 补充stdout/stderr如果有
                            if "tool_use_result" in event:
                                tool_result.update(event["tool_use_result"])
                            tool_results.append(tool_result)
                            print_json(tool_result, f"   ↳ [Tool] 执行结果")

                # ==============================================
                # 5. 处理 result 事件（最终结果）
                # ==============================================
                elif event_type == "result":
                    subtype = event.get("subtype", "unknown")
                    final_result = event.get("result", "")
                    stop_reason = event.get("stop_reason", "unknown")
                    print(f"   ↳ 结果类型：{subtype}")
                    print(f"   ↳ 停止原因：{stop_reason}")
                    print(f"   ↳ 最终结果长度：{len(final_result)}字符")

                # ==============================================
                # 6. 其他未知事件完整打印
                # ==============================================
                else:
                    print_json(event, "   ↳ 未知事件完整结构")

            # 等待进程结束
            process.wait()

            # ==============================================
            # 本轮结束，打印汇总信息
            # ==============================================
            print_separator("本轮执行汇总")

            if session_id:
                print(f"[Session] 会话ID：{session_id}")

            print(f"\n[Tool] 本轮调用工具数量：{len(tool_calls)}")
            for i, tool in enumerate(tool_calls):
                print(f"  [{i+1}] {tool['name']}: {json.dumps(tool['input'], ensure_ascii=False)}")

            print(f"\n[Result] 工具执行结果数量：{len(tool_results)}")
            for i, result in enumerate(tool_results):
                status = "[Error] 失败" if result.get("is_error") else "[Success] 成功"
                print(f"  [{i+1}] {status}: {result.get('content', '')[:200]}..." if len(str(result.get('content', ''))) > 200 else f"  [{i+1}] {status}: {result.get('content', '')}")

            print_separator("最终回答")
            if final_result:
                print(f"[Text] 来自result事件（最可靠）：\n{final_result}")
            else:
                print(f"[Text] 来自delta拼接：\n{full_response_from_delta}")

        except Exception as e:
            print_separator("错误信息")
            print(f"[Error] 错误类型：{type(e).__name__}")
            print(f"[Error] 错误详情：{str(e)}")
            import traceback
            traceback.print_exc()

if __name__ == "__main__":
    main()
