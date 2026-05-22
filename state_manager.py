#!/usr/bin/env python3
import os
import json
from typing import Dict, Any, Optional
from claude_session import VerboseLevel

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")

class StateManager:
    """会话状态持久化管理器"""

    def __init__(self):
        self.state: Dict[str, Any] = self._load_state()

    def _load_state(self) -> Dict[str, Any]:
        """从文件加载状态"""
        if os.path.exists(STATE_FILE):
            try:
                with open(STATE_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except:
                pass
        return {"chats": {}}

    def _save_state(self) -> None:
        """保存状态到文件"""
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=2, ensure_ascii=False)

    def get_chat_session(self, chat_id: str) -> Optional[str]:
        """获取聊天对应的会话ID"""
        return self.state["chats"].get(chat_id, {}).get("session_id")

    def set_chat_session(self, chat_id: str, session_id: str) -> None:
        """设置聊天对应的会话ID"""
        if chat_id not in self.state["chats"]:
            self.state["chats"][chat_id] = {
                "verbose": VerboseLevel.STANDARD.value,
                "status": "active"
            }
        self.state["chats"][chat_id]["session_id"] = session_id
        self._save_state()

    def get_verbose_level(self, chat_id: str) -> VerboseLevel:
        """获取聊天的verbose级别"""
        level = self.state["chats"].get(chat_id, {}).get("verbose", VerboseLevel.STANDARD.value)
        return VerboseLevel(level)

    def set_verbose_level(self, chat_id: str, level: VerboseLevel) -> None:
        """设置聊天的verbose级别"""
        if chat_id not in self.state["chats"]:
            self.state["chats"][chat_id] = {
                "session_id": None,
                "status": "active"
            }
        self.state["chats"][chat_id]["verbose"] = level.value
        self._save_state()

    def clear_chat_session(self, chat_id: str) -> None:
        """清除聊天对应的会话ID"""
        if chat_id in self.state["chats"]:
            self.state["chats"][chat_id]["session_id"] = None
            self._save_state()

    def get_chat_status(self, chat_id: str) -> Dict[str, Any]:
        """获取聊天的状态信息"""
        return self.state["chats"].get(chat_id, {
            "session_id": None,
            "verbose": VerboseLevel.STANDARD.value,
            "status": "active"
        })

    def get_active_chat_id(self) -> Optional[str]:
        """获取当前活跃聊天ID，用于后台任务推送"""
        for chat_id, chat_state in self.state.get("chats", {}).items():
            if chat_state.get("status", "active") == "active" and chat_state.get("session_id"):
                return chat_id
        for chat_id, chat_state in self.state.get("chats", {}).items():
            if chat_state.get("status", "active") == "active":
                return chat_id
        return None

# 全局单例
state_manager = StateManager()
