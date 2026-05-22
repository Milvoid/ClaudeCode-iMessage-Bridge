#!/usr/bin/env python3
import os
import sys
import json
import shutil
import logging
import subprocess
import threading
import time
from typing import Dict, Any, List
from pathlib import Path
from gateway import gateway_router
from config import ALLOWED_SENDERS, ATTACHMENT_DIR, WHISPER_MODEL, FORCE_WHISPER_TRANSCRIBE
from schedule_manager import schedule_manager
from state_manager import state_manager

# 确保附件目录存在
os.makedirs(ATTACHMENT_DIR, exist_ok=True)

# 日志配置
LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "log")
os.makedirs(LOG_DIR, exist_ok=True)
LOG_FILE = os.path.join(LOG_DIR, "bridge.log")

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler(sys.stdout)
    ],
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

TEXT_SANITIZE_TRANSLATION = str.maketrans({
    "\x00": "",
    "\ufffd": "",
})

def sanitize_text(text: Any) -> str:
    """Remove invalid text artifacts from imsg output."""
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    return text.translate(TEXT_SANITIZE_TRANSLATION)

def send_imessage(chat_id: str, text: str) -> None:
    """发送iMessage消息"""
    text = sanitize_text(text)
    # 处理长文本，超过2000字符分块发送
    chunks = [text[i:i+2000] for i in range(0, len(text), 2000)]
    for idx, chunk in enumerate(chunks):
        cmd = [
            "imsg", "send",
            "--chat-id", str(chat_id),  # 使用chat-id参数传递对话ID
            "--text", chunk
        ]
        try:
            result = subprocess.run(cmd, check=True, capture_output=True, text=True)
            preview = chunk[:200] + "..." if len(chunk) > 200 else chunk
            logger.info(f"[Sent Message] chunk {idx+1}/{len(chunks)} to chat_id={chat_id}, length={len(chunk)}, content={preview}")
        except Exception as e:
            logger.error(f"[Send Failed] Error: {str(e)}, stderr: {e.stderr if hasattr(e, 'stderr') else 'N/A'}")

def convert_heic_to_jpg(heic_path: str) -> str:
    """将HEIC/HEIF图片转换为JPG格式"""
    jpg_path = os.path.splitext(heic_path)[0] + ".jpg"
    try:
        subprocess.run(
            ["heif-convert", heic_path, jpg_path],
            check=True,
            capture_output=True,
            text=True
        )
        return jpg_path
    except Exception as e:
        logger.error(f"[HEIC Convert Failed] {e}")
        return heic_path

def transcribe_voice(audio_path: str) -> str:
    """使用Whisper转录语音文件"""
    try:
        result = subprocess.run(
            ["whisper", audio_path, "--model", WHISPER_MODEL, "--output_format", "txt"],
            capture_output=True,
            text=True
        )
        return result.stdout.strip()
    except Exception as e:
        logger.error(f"[Voice Transcribe Failed] {e}")
        return "[Transcription failed]"

def process_attachments(attachments: List[Dict[str, Any]], chat_id: str, send_callback: callable, text: str = "") -> tuple[str, List[str], bool]:
    """处理所有附件，返回附加的prompt前缀和要附加的文件路径列表"""
    prompt_prefix = ""
    attach_paths = []
    voice_pending = False

    for idx, att in enumerate(attachments):
        att_path = att.get("original_path", "") or att.get("path", "")
        att_name = att.get("transfer_name", att.get("filename", f"attachment_{idx}"))
        # 从mime_type提取类型
        mime_type = att.get("mime_type", "").lower()
        att_type = mime_type.split("/")[0] if "/" in mime_type else mime_type
        # 从文件名后缀补充判断
        if not att_type:
            ext = os.path.splitext(att_name)[1].lower().lstrip(".")
            if ext in ["jpg", "jpeg", "png", "gif", "heic", "heif"]:
                att_type = "image"
            elif ext in ["caf", "m4a", "mp3", "wav", "flac"]:
                att_type = "audio"

        if not att_path or not os.path.exists(att_path):
            continue

        # 处理图片：转换格式、拷贝到附件目录、返回绝对路径
        if att_type in ["image", "jpg", "jpeg", "png", "gif", "heic", "heif"]:
            # 先处理HEIC转换
            if att_path.lower().endswith((".heic", ".heif")):
                temp_jpg = convert_heic_to_jpg(att_path)
                src_path = temp_jpg
                target_name = os.path.splitext(att_name)[0] + ".jpg"
            else:
                src_path = att_path
                target_name = att_name

            # 拷贝到附件目录，避免原路径权限问题
            target_path = os.path.join(ATTACHMENT_DIR, target_name)
            # 重名处理
            counter = 1
            while os.path.exists(target_path):
                name, ext = os.path.splitext(target_name)
                target_path = os.path.join(ATTACHMENT_DIR, f"{name}_{counter}{ext}")
                counter += 1

            shutil.copy2(src_path, target_path)
            absolute_path = os.path.abspath(target_path)

            # 只把绝对路径放到提示词里，不使用--attach参数
            prompt_prefix += f"[Image] {att_name} (absolute path: {absolute_path})\n"
            logger.info(f"[Image Saved] copied to {absolute_path}")

        # 处理语音
        elif att_type in ["audio", "caf", "m4a", "mp3", "wav"]:
            # 所有语音都加识别提示
            if text.strip():
                # 系统自带转写结果
                prompt_prefix += f"[Voice Transcript] {text}\n"
                logger.info(f"[Voice STT] system transcript: {text[:100]}...")
            # 强制转写或无系统转写结果时触发本地转写
            if FORCE_WHISPER_TRANSCRIBE or not text.strip():
                send_callback("Voice transcibing...")
                voice_pending = True
                transcript = transcribe_voice(att_path)
                prompt_prefix += f"[Voice Transcript] {transcript}\n"
                logger.info(f"[Voice STT] local transcript: {transcript[:100]}...")
                # 覆盖text内容
                text = transcript

        # 处理其他文件
        else:
            target_path = os.path.join(ATTACHMENT_DIR, os.path.basename(att_path))
            shutil.copy2(att_path, target_path)
            prompt_prefix += f"[File Attachment] {att_name} saved to -> {target_path}\n"

    if prompt_prefix:
        prompt_prefix = "--- Attachments ---\n" + prompt_prefix + "-----------------\n\n"

    return prompt_prefix, attach_paths, voice_pending

def process_incoming_message(message: Dict[str, Any]) -> None:
    """处理接收到的iMessage消息"""
    sender = message.get("sender", "")
    chat_id = message.get("chat_id", "")
    raw_text = message.get("text", "")
    nul_count = raw_text.count("\x00") if isinstance(raw_text, str) else 0
    replacement_count = raw_text.count("\ufffd") if isinstance(raw_text, str) else 0
    text = sanitize_text(raw_text).strip()
    if nul_count or replacement_count:
        logger.warning(f"[Message Sanitized] removed_null_bytes={nul_count}, removed_replacement_chars={replacement_count}, original_length={len(raw_text)}, cleaned_length={len(text)}")
    attachments = message.get("attachments", [])

    if not sender or not chat_id:
        return

    # 打印附件信息
    if attachments:
        file_list = [att.get("transfer_name", att.get("filename", "unknown")) for att in attachments]
        logger.info(f"[Received Attachments] count={len(attachments)}, files={file_list}")

    # 白名单鉴权
    if sender not in ALLOWED_SENDERS:
        logger.warning(f"[Unauthorized] Rejected message from sender={sender}")
        return

    # 打印收到的消息
    preview = text[:100] + "..." if len(text) > 100 else text
    logger.info(f"[Received Message] from={sender}, chat_id={chat_id}, content={preview}")

    try:
        # 创建实时发送回调
        def send_real_time(msg: str):
            send_imessage(chat_id, msg)

        # 处理附件
        attach_prefix = ""
        attach_paths = []
        voice_pending = False
        if attachments:
            attach_prefix, attach_paths, voice_pending = process_attachments(attachments, chat_id, send_real_time, text)
            logger.info(f"[Attach Processed] prefix_length={len(attach_prefix)}, attach_paths={attach_paths}")

        # 构建最终提示词
        final_prompt = attach_prefix + text

        # 如果只有附件没有文本，添加默认提示
        if not final_prompt.strip():
            final_prompt = "请查看提供的附件内容并说明"

        logger.info(f"[Final Prompt] length={len(final_prompt)}, content={final_prompt[:200]}...")

        is_command, response = gateway_router.process_message(chat_id, sender, final_prompt, send_real_time)
        logger.info(f"[Gateway Return] is_command={is_command}, response_length={len(response)}")
        logger.info(f"[Reply Generated] length={len(response)}, is_command={is_command}")
        if response:  # 只有非空回复才发送
            send_imessage(chat_id, response)
    except Exception as e:
        error_msg = f"Request processing failed: {str(e)}"
        logger.error(f"[Processing Error] {error_msg}", exc_info=True)
        send_imessage(chat_id, error_msg)

def imsg_listener() -> None:
    """imsg监听线程"""
    logger.info("[Listener] Starting iMessage watcher...")
    cmd = ["imsg", "watch", "--json"]
    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        universal_newlines=True
    )

    for line in iter(process.stdout.readline, ''):
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
            # 只处理收到的消息，跳过自己发送的
            if not message.get("is_from_me", True):
                threading.Thread(
                    target=process_incoming_message,
                    args=(message,),
                    daemon=True
                ).start()
        except json.JSONDecodeError:
            continue

def execute_schedule(schedule: Dict[str, Any]) -> None:
    """执行到期的Schedule，行为等价于向当前聊天发送一条prompt"""
    chat_id = state_manager.get_active_chat_id()
    if not chat_id:
        return

    title = schedule.get("title", "Untitled")
    prompt = schedule.get("prompt", "")
    if not prompt:
        schedule_manager.mark_executed(str(schedule.get("id")))
        return

    logger.info(f"[Schedule Execute] id={schedule.get('id')}, title={title}, chat_id={chat_id}")
    try:
        send_imessage(chat_id, f"正在执行 Schedule：[{title}]")

        def send_real_time(msg: str):
            send_imessage(chat_id, msg)

        is_command, response = gateway_router.process_message(chat_id, "Schedule", prompt, send_real_time)
        logger.info(f"[Schedule Complete] id={schedule.get('id')}, title={title}, is_command={is_command}, response_length={len(response)}")
        if response:
            send_imessage(chat_id, response)
    except Exception as e:
        error_msg = f"Schedule failed: {str(e)}"
        logger.error(f"[Schedule Error] id={schedule.get('id')}, title={title}, error={str(e)}", exc_info=True)
        send_imessage(chat_id, error_msg)
    finally:
        schedule_manager.mark_executed(str(schedule.get("id")))

def schedule_loop() -> None:
    """每分钟热加载并执行到期Schedule"""
    while True:
        try:
            for schedule in schedule_manager.due_schedules():
                execute_schedule(schedule)
        except Exception as e:
            logger.error(f"[Schedule Loop Error] {str(e)}", exc_info=True)
        time.sleep(60)

def main():
    """主函数"""
    print("-"*80)
    print("iMessage ↔ Claude Code Bridge Daemon")
    print("-"*80)
    logger.info(f"[Config] Allowed senders: {ALLOWED_SENDERS}")
    logger.info("[Info] Starting service...")

    try:
        # 启动监听线程
        listener_thread = threading.Thread(target=imsg_listener, daemon=True)
        listener_thread.start()
        schedule_thread = threading.Thread(target=schedule_loop, daemon=True)
        schedule_thread.start()
        logger.info("[Success] Daemon started successfully, waiting for iMessage messages...")
        print("-"*80)

        # 主线程保持运行
        while True:
            listener_thread.join(1)
    except KeyboardInterrupt:
        logger.info("\n[Exit] Daemon stopped")
        sys.exit(0)

if __name__ == "__main__":
    main()
