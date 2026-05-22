#!/usr/bin/env python3
import json
import logging
from typing import Optional, Tuple, List
from claude_session import ClaudeSession, VerboseLevel, TurnState
from schedule_manager import schedule_manager
from state_manager import state_manager

logger = logging.getLogger(__name__)

class GatewayRouter:
    """网关路由层，处理指令拦截，调度Claude会话"""

    def __init__(self):
        self.sessions: dict[str, ClaudeSession] = {}

    def _get_or_create_session(self, chat_id: str, send_message_callback: callable) -> ClaudeSession:
        """获取或创建聊天对应的会话实例"""
        chat_id_str = str(chat_id)  # 统一转成字符串，避免int/str类型不一致导致重复key
        if chat_id_str not in self.sessions:
            session_id = state_manager.get_chat_session(chat_id_str)
            verbose_level = state_manager.get_verbose_level(chat_id_str)
            session = ClaudeSession(session_id=session_id, verbose_level=verbose_level)

            # 注册会话创建回调，自动保存session_id
            def on_session_created(new_session_id: str):
                state_manager.set_chat_session(chat_id_str, new_session_id)
                logger.info(f"[Session Saved] chat_id={chat_id_str} -> session_id={new_session_id}")

            # 注册工具调用回调，实时发送反馈
            def on_tool_call(tool_name: str, tool_input: dict):
                param_str = json.dumps(tool_input, indent=2, ensure_ascii=False)
                msg = f"[Tool Call] {tool_name}\n{param_str}"
                logger.info(f"[Tool Param] {tool_name} params={param_str}")
                send_message_callback(msg)

            # 工具结果只记录日志，不发送
            def on_tool_result(tool_name: str, is_success: bool, content: str):
                status = "success" if is_success else "failed"
                logger.info(f"[Tool Result] {tool_name} status={status}, length={len(str(content))}")

            session.on_session_created = on_session_created
            session.on_tool_call = on_tool_call
            session.on_tool_result = on_tool_result
            self.sessions[chat_id_str] = session
        return self.sessions[chat_id_str]

    def process_message(self, chat_id: str, sender: str, message: str, send_message_callback: callable) -> Tuple[bool, str]:
        """
        处理来自iMessage的消息
        返回：(是否是指令, 处理结果/格式化后的回答)
        """
        chat_id_str = str(chat_id)  # 统一转成字符串
        # 1. 先处理内置指令
        message_lower = message.strip().lower()

        if message_lower == "/clear" or message_lower == "/reset":
            state_manager.clear_chat_session(chat_id_str)
            if chat_id_str in self.sessions:
                self.sessions[chat_id_str].session_id = None
            return (True, "Context cleared, new session will start")

        elif message_lower.startswith("/verbose"):
            parts = message.strip().split()
            if len(parts) == 2 and parts[1] in [v.value for v in VerboseLevel]:
                level = VerboseLevel(parts[1])
                state_manager.set_verbose_level(chat_id_str, level)
                if chat_id_str in self.sessions:
                    self.sessions[chat_id_str].verbose_level = level
                return (True, f"Verbose level set to: {level.value}")
            else:
                return (True, "Invalid parameter, usage: /verbose <off|standard|full>")

        elif message_lower == "/status":
            status = state_manager.get_chat_status(chat_id_str)
            session_id = status.get("session_id", "not created")
            verbose = status.get("verbose", "standard")
            session = self._get_or_create_session(chat_id_str, send_message_callback)
            return (True, f"Current status:\n- Session ID: {session_id}\n- Verbose level: {verbose}\n- Work directory: {session.WORK_DIR}\n- Model: {session.model}")

        elif message_lower == "/help":
            help_text = """Available commands:
/clear | /reset   Clear current session context
/verbose <level>  Set output level (off/standard/full)
/status           Show current session status
/compact          Compress current context
/context          Show context usage
/schedule         Show active schedules
/help             Show this help message"""
            return (True, help_text)

        elif message_lower == "/schedule":
            schedules = schedule_manager.list_active()
            if not schedules:
                return (True, "No active schedules.")

            lines = ["Active schedules:"]
            for idx, schedule in enumerate(schedules, start=1):
                recurrence = schedule.get("recurrence") if schedule.get("recurring") else "no"
                title = schedule.get("title", "Untitled")
                run_at = schedule.get("run_at", "unknown")
                description = schedule.get("description", "")
                lines.append(f"[{idx}] {title}")
                lines.append(f"- ID: {schedule.get('id', 'unknown')}")
                lines.append(f"- Time: {run_at}")
                lines.append(f"- Recurring: {recurrence}")
                if description:
                    lines.append(f"- Description: {description}")
            return (True, "\n".join(lines))

        elif message_lower == "/compact":
            send_message_callback("Compacting context...")
            session = self._get_or_create_session(chat_id_str, send_message_callback)
            turn = session.send_prompt("/compact")
            return (False, session.format_output(turn))

        elif message_lower == "/context":
            session = self._get_or_create_session(chat_id_str, send_message_callback)
            turn = session.send_prompt("/context")
            return (False, session.format_output(turn))

        # 2. 不是指令，交给Claude处理
        session = self._get_or_create_session(chat_id_str, send_message_callback)

        # 上下文注入：可以在这里添加额外的上下文信息
        enhanced_prompt = f"*当前指令来自 iMessage，发送者：{sender}*\n{message}"

        turn = session.send_prompt(enhanced_prompt)
        return (False, session.format_output(turn))

# 全局单例
gateway_router = GatewayRouter()
