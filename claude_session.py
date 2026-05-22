#!/usr/bin/env python3
import os
import sys
import json
import logging
import subprocess
from typing import List, Dict, Any, Optional, Callable
from dataclasses import dataclass, field
from enum import Enum
from config import WORK_DIR

logger = logging.getLogger(__name__)

PROMPT_SANITIZE_TRANSLATION = str.maketrans({
    "\x00": "",
    "\ufffd": "",
})

def sanitize_subprocess_arg(value: str) -> str:
    """Remove invalid prompt characters before building subprocess argv."""
    return value.translate(PROMPT_SANITIZE_TRANSLATION)

class VerboseLevel(str, Enum):
    OFF = "off"
    STANDARD = "standard"
    FULL = "full"

@dataclass
class TurnState:
    """单轮会话的状态存储"""
    assistant_texts: List[str] = field(default_factory=list)
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)
    tool_results: List[Dict[str, Any]] = field(default_factory=list)
    final_result: Optional[str] = None
    is_complete: bool = False

class ClaudeSession:
    """Claude Code 会话封装类，处理CLI调用、事件解析、状态管理"""

    def __init__(self, session_id: Optional[str] = None, verbose_level: VerboseLevel = VerboseLevel.STANDARD):
        self.session_id: Optional[str] = session_id
        self.model: str = "unknown"
        self.verbose_level = verbose_level
        self.current_turn: Optional[TurnState] = None
        self._current_tool_call: Optional[Dict[str, Any]] = None
        self._full_text_buffer: str = ""
        self.WORK_DIR = os.path.expanduser(WORK_DIR)

        # 事件回调钩子
        self.on_turn_complete: Optional[Callable[[TurnState], None]] = None
        self.on_session_created: Optional[Callable[[str], None]] = None
        self.on_tool_call: Optional[Callable[[str, dict], None]] = None  # 工具调用开始回调
        self.on_tool_result: Optional[Callable[[str, bool, str], None]] = None  # 工具结果回调

    def _parse_event(self, event: Dict[str, Any]) -> None:
        """解析单个JSON事件，更新状态"""
        event_type = event.get("type", "unknown")

        # 处理system事件，提取session_id
        if event_type == "system":
            subtype = event.get("subtype", "unknown")
            if subtype == "init":
                session_id = event.get("session_id")
                model = event.get("model", "unknown")
                self.model = model
                if not self.session_id:
                    logger.info(f"[Session Init] new session_id={session_id}, model={model}")
                else:
                    logger.info(f"[Session Reuse] existing session_id={session_id}, model={model}")
                if session_id and not self.session_id:
                    self.session_id = session_id
                    if self.on_session_created:
                        self.on_session_created(session_id)

        # 处理stream_event事件，过滤思考过程，提取内容
        elif event_type == "stream_event":
            stream_event = event.get("event", {})
            stream_event_type = stream_event.get("type", "unknown")

            # 过滤思考过程相关事件，完全不处理
            if stream_event_type == "content_block_start":
                content_block = stream_event.get("content_block", {})
                block_type = content_block.get("type")
                if block_type == "thinking":
                    return
                elif block_type == "tool_use":
                    tool_name = content_block.get("name")
                    logger.info(f"[Tool Call] start tool={tool_name}")

            elif stream_event_type == "content_block_delta":
                delta = stream_event.get("delta", {})
                delta_type = delta.get("type", "unknown")
                if delta_type == "thinking_delta":
                    return
                elif delta_type == "text_delta":
                    self._full_text_buffer += delta.get("text", "")
                elif delta_type == "input_json_delta" and self._current_tool_call:
                    self._current_tool_call["input"] += delta.get("partial_json", "")
                return

            elif stream_event_type == "content_block_stop":
                if self._current_tool_call:
                    try:
                        self._current_tool_call["input"] = json.loads(self._current_tool_call["input"])
                        self.current_turn.tool_calls.append(self._current_tool_call)
                        logger.info(f"[Tool Call] complete tool={self._current_tool_call['name']}")
                        # 触发工具调用回调
                        if self.on_tool_call:
                            self.on_tool_call(self._current_tool_call["name"], self._current_tool_call["input"])
                    except json.JSONDecodeError:
                        logger.error(f"[Tool Call] failed to parse input for tool={self._current_tool_call['name']}")
                    self._current_tool_call = None
                return

            elif stream_event_type == "message_delta":
                delta = stream_event.get("delta", {})
                if delta.get("stop_reason") == "end_turn":
                    self._finalize_turn()
                return

        # 处理assistant事件，提取完整快照
        elif event_type == "assistant":
            message = event.get("message", {})
            content = message.get("content", [])
            for block in content:
                block_type = block.get("type")
                if block_type == "text":
                    self.current_turn.assistant_texts.append(block.get("text", ""))
                elif block_type == "tool_use":
                    self.current_turn.tool_calls.append(block)
                    # 触发工具调用回调（双重保险，确保不会漏发）
                    if self.on_tool_call:
                        logger.info(f"[Tool Call] trigger callback for tool={block['name']}")
                        self.on_tool_call(block["name"], block["input"])

        # 处理user事件，提取工具结果
        elif event_type == "user":
            message = event.get("message", {})
            content = message.get("content", [])
            for block in content:
                # 兼容content元素可能是字符串的情况
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_result":
                    tool_result = {
                        "tool_use_id": block.get("tool_use_id"),
                        "content": block.get("content"),
                        "is_error": block.get("is_error", False)
                    }
                    if "tool_use_result" in event and isinstance(event["tool_use_result"], dict):
                        tool_result.update(event["tool_use_result"])
                    self.current_turn.tool_results.append(tool_result)
                    status = "success" if not tool_result["is_error"] else "failed"
                    tool_name = "unknown"
                    # 找到对应的工具名
                    for call in self.current_turn.tool_calls:
                        if call.get("id") == tool_result["tool_use_id"]:
                            tool_name = call.get("name", "unknown")
                            break
                    logger.info(f"[Tool Result] tool={tool_name}, status={status}, length={len(str(tool_result['content']))}")
                    # 触发工具结果回调
                    if self.on_tool_result:
                        self.on_tool_result(tool_name, not tool_result["is_error"], str(tool_result["content"]))

        # 处理result事件，提取最终回答并结束回合
        elif event_type == "result":
            subtype = event.get("subtype", "unknown")
            if subtype == "success":
                self.current_turn.final_result = event.get("result", "")
                cost = event.get("total_cost_usd", 0)
                logger.info(f"[Turn Complete] result received, cost=${cost:.6f}, length={len(self.current_turn.final_result)}")
            self._finalize_turn()

    def _finalize_turn(self) -> None:
        """结束当前回合，触发回调"""
        if not self.current_turn or self.current_turn.is_complete:
            return

        self.current_turn.is_complete = True
        # 多重fallback确保结果不为空
        if not self.current_turn.final_result:
            if self._full_text_buffer:
                self.current_turn.final_result = self._full_text_buffer
            elif self.current_turn.assistant_texts:
                self.current_turn.final_result = "\n".join(self.current_turn.assistant_texts)

        if self.on_turn_complete:
            self.on_turn_complete(self.current_turn)

    def send_prompt(self, user_input: str) -> TurnState:
        """发送提示词给Claude，执行并返回回合结果"""
        cleaned_input = sanitize_subprocess_arg(user_input)
        if cleaned_input != user_input:
            logger.warning(f"[Prompt Sanitized] removed_null_bytes={user_input.count(chr(0))}, removed_replacement_chars={user_input.count(chr(0xfffd))}, original_length={len(user_input)}, cleaned_length={len(cleaned_input)}")
            user_input = cleaned_input

        # 重置状态
        self.current_turn = TurnState()
        self._current_tool_call = None
        self._full_text_buffer = ""

        # 构建命令
        cmd = [
            "claude",
            "--output-format", "stream-json",
            "--verbose",
            "--include-partial-messages",
            "-p", user_input
        ]
        if self.session_id:
            cmd.extend(["--resume", self.session_id])

        # 调试：打印完整命令（隐去长提示词）
        logger.info(f"[Claude Command] claude --output-format stream-json --verbose --include-partial-messages -p [prompt length={len(user_input)}] {'--resume ' + self.session_id if self.session_id else ''}")

        # Execute Claude in the configured working directory.
        process = subprocess.Popen(
            cmd,
            cwd=self.WORK_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            universal_newlines=True
        )

        # 处理输出流
        for line in iter(process.stdout.readline, ''):
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
                self._parse_event(event)
            except json.JSONDecodeError:
                continue

        process.wait()
        return self.current_turn

    def format_output(self, turn: TurnState) -> str:
        """根据verbose级别格式化输出"""
        if self.verbose_level == VerboseLevel.OFF:
            return turn.final_result or ""

        elif self.verbose_level == VerboseLevel.STANDARD:
            return turn.final_result or ""

        elif self.verbose_level == VerboseLevel.FULL:
            output = []
            if turn.assistant_texts:
                output.append("--- Assistant 文本 ---\n" + "\n".join(turn.assistant_texts))

            if turn.tool_calls:
                output.append("\n--- 工具调用 ---\n")
                for i, tool in enumerate(turn.tool_calls):
                    output.append(f"[{i+1}] {tool['name']}: {json.dumps(tool['input'], ensure_ascii=False)}")

            if turn.tool_results:
                output.append("\n--- 工具执行结果 ---\n")
                for i, result in enumerate(turn.tool_results):
                    status = "❌ 失败" if result.get("is_error") else "✅ 成功"
                    output.append(f"[{i+1}] {status}: {result.get('content', '')[:500]}..." if len(str(result.get('content', ''))) > 500 else f"[{i+1}] {status}: {result.get('content', '')}")

            if turn.final_result:
                output.append("\n--- 最终回答 ---\n" + turn.final_result)

            return "\n".join(output)

        return turn.final_result or ""

def main():
    """CLI调试入口"""
    print("[CLI] Claude Code Session 封装测试")
    print("-"*80)

    session = ClaudeSession()

    def on_session_created(session_id: str):
        print(f"[Session] 新会话创建：{session_id}")

    def on_turn_complete(turn: TurnState):
        print("\n" + "-"*80)
        print("回合完成，格式化输出:")
        print("-"*80)
        print(session.format_output(turn))

    session.on_session_created = on_session_created
    session.on_turn_complete = on_turn_complete

    while True:
        try:
            user_input = input("\n[User] > ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n[Exit] 再见！")
            break

        if user_input.lower() == "/exit":
            break
        if user_input.lower() == "/clear":
            session.session_id = None
            print("[Success] 上下文已清空")
            continue
        if user_input.startswith("/verbose"):
            parts = user_input.split()
            if len(parts) == 2 and parts[1] in [v.value for v in VerboseLevel]:
                session.verbose_level = VerboseLevel(parts[1])
                print(f"[Success] Verbose级别已设置为：{session.verbose_level.value}")
            else:
                print(f"[Error] 级别无效，可选值：off/standard/full")
            continue
        if user_input == "/status":
            print(f"[Status] 会话ID：{session.session_id or '未创建'}")
            print(f"[Status] Verbose级别：{session.verbose_level.value}")
            continue
        if not user_input:
            continue

        print("\n[Info] 正在处理请求...")
        turn = session.send_prompt(user_input)

if __name__ == "__main__":
    main()
