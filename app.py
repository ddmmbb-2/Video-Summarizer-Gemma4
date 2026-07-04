import os
import cv2
import base64
import time
import re
import urllib.request
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, filedialog, scrolledtext

# 導入新增的套件
import whisper
import imageio_ffmpeg
from ollama import Client

# ================== 預設配置區 ==================
OUTPUT_DIR = "./analysis_output"
SEGMENT_DURATION = 50       # 每段秒數
OVERLAP = 2                 # 重疊秒數
FRAME_INTERVAL = 2.0        # 每秒抽幀間隔
OLLAMA_HOST = "http://localhost:11434"
DEFAULT_MODEL = "gemma4:e4b"
WHISPER_MODEL_SIZE = "small" # 建議用 small (中文辨識率不錯且速度快)，記憶體夠可用 medium
YT_DLP_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
# ===============================================

client = Client(host=OLLAMA_HOST)
ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe() # 自動獲取內建的 ffmpeg 路徑

def ensure_dir(path):
    if not os.path.exists(path):
        os.makedirs(path)

def ensure_ytdlp(log_callback):
    """檢查並自動下載 yt-dlp.exe"""
    if not os.path.exists("yt-dlp.exe"):
        log_callback("⚙️ 找不到 yt-dlp.exe，正在從 GitHub 下載...\n")
        try:
            urllib.request.urlretrieve(YT_DLP_URL, "yt-dlp.exe")
            log_callback("✅ yt-dlp.exe 下載完成！\n")
        except Exception as e:
            log_callback(f"❌ 下載 yt-dlp.exe 失敗: {e}\n")
            return False
    return True

# --- 核心分析邏輯 ---
def clean_gemma_output(text):
    return re.sub(r'<\|channel>thought.*?<channel\|>', '', text, flags=re.DOTALL).strip()

def extract_summary(text):
    patterns = [
        r'###\s*更新后的总摘要\s*[：:]\s*(.+?)(?=###|$)',
        r'更新后的总摘要[：:]\s*(.+?)(?=###|$)',
        r'总摘要[：:]\s*(.+?)(?=###|$)'
    ]
    for pat in patterns:
        match = re.search(pat, text, re.DOTALL | re.IGNORECASE)
        if match:
            return match.group(1).strip()
    
    if '总摘要' in text:
        parts = text.split('总摘要')
        if len(parts) > 1:
            return parts[-1].strip()
    return None

def extract_frames_for_segment(video_path, start_time, duration, interval=FRAME_INTERVAL):
    cap = cv2.VideoCapture(video_path)
    frames_b64 = []
    current_time = start_time
    end_time = start_time + duration
    max_frames = 20
    
    while current_time < end_time and len(frames_b64) < max_frames:
        cap.set(cv2.CAP_PROP_POS_MSEC, current_time * 1000)
        ret, frame = cap.read()
        if not ret: break
        h, w = frame.shape[:2]
        new_w = 640
        new_h = int(h * (new_w / w))
        frame_resized = cv2.resize(frame, (new_w, new_h))
        _, buffer = cv2.imencode('.jpg', frame_resized, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
        frames_b64.append(base64.b64encode(buffer).decode('utf-8'))
        current_time += interval
        
    cap.release()
    return frames_b64

def extract_audio_segment(video_path, start_time, duration, output_audio_path):
    """使用 FFmpeg 裁切影片對應時間的音訊"""
    cmd = [
        ffmpeg_exe, "-y", 
        "-i", video_path, 
        "-ss", str(start_time), 
        "-t", str(duration), 
        "-q:a", "0", 
        "-map", "a", 
        output_audio_path
    ]
    # 隱藏彈出視窗
    startupinfo = None
    if os.name == 'nt':
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, startupinfo=startupinfo)
    return os.path.exists(output_audio_path)

# ================== GUI 介面類別 ==================
class VideoAnalyzerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Gemma4 + Whisper 影音雙模態摘要工具")
        self.root.geometry("850x700")
        self.is_analyzing = False
        self.whisper_model = None  # 延遲載入模型
        
        self.setup_ui()
        ensure_dir(OUTPUT_DIR)

    def setup_ui(self):
        control_frame = ttk.LabelFrame(self.root, text="影片輸入與設定", padding=10)
        control_frame.pack(fill=tk.X, padx=10, pady=10)

        ttk.Label(control_frame, text="YouTube 網址:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.yt_url_var = tk.StringVar()
        ttk.Entry(control_frame, textvariable=self.yt_url_var, width=50).grid(row=0, column=1, padx=5, pady=5)
        self.yt_btn = ttk.Button(control_frame, text="下載並分析", command=self.start_yt_analysis)
        self.yt_btn.grid(row=0, column=2, padx=5, pady=5)

        ttk.Label(control_frame, text="或 本地影片:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.local_btn = ttk.Button(control_frame, text="📁 瀏覽並匯入 MP4", command=self.start_local_analysis)
        self.local_btn.grid(row=1, column=1, sticky=tk.W, padx=5, pady=5)

        ttk.Label(control_frame, text="Ollama 模型:").grid(row=2, column=0, sticky=tk.W, pady=5)
        self.model_var = tk.StringVar(value=DEFAULT_MODEL)
        ttk.Entry(control_frame, textvariable=self.model_var, width=20).grid(row=2, column=1, sticky=tk.W, padx=5, pady=5)

        output_frame = ttk.LabelFrame(self.root, text="分析摘要與日誌", padding=10)
        output_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self.log_area = scrolledtext.ScrolledText(output_frame, wrap=tk.WORD, font=("微軟正黑體", 10))
        self.log_area.pack(fill=tk.BOTH, expand=True)

    def log(self, message):
        self.root.after(0, self._append_log, message)

    def _append_log(self, message):
        self.log_area.insert(tk.END, message + "\n")
        self.log_area.see(tk.END)

    def set_buttons_state(self, state):
        self.yt_btn.config(state=state)
        self.local_btn.config(state=state)

    def start_yt_analysis(self):
        url = self.yt_url_var.get().strip()
        if not url: return self.log("⚠️ 請輸入 YouTube 網址！")
        if self.is_analyzing: return
        
        self.is_analyzing = True
        self.set_buttons_state(tk.DISABLED)
        self.log_area.delete(1.0, tk.END)
        threading.Thread(target=self.process_yt_video, args=(url,), daemon=True).start()

    def start_local_analysis(self):
        file_path = filedialog.askopenfilename(filetypes=[("Video files", "*.mp4 *.avi *.mkv")])
        if not file_path: return
        if self.is_analyzing: return

        self.is_analyzing = True
        self.set_buttons_state(tk.DISABLED)
        self.log_area.delete(1.0, tk.END)
        threading.Thread(target=self.run_analysis, args=(file_path,), daemon=True).start()

    def process_yt_video(self, url):
        if not ensure_ytdlp(self.log):
            self.is_analyzing = False
            self.set_buttons_state(tk.NORMAL)
            return

        self.log(f"📥 正在使用 yt-dlp 下載影片...")
        output_filename = "downloaded_yt_video.mp4"
        
        # 加入 --ffmpeg-location 確保影音完美合併
        cmd = [
            "yt-dlp.exe", 
            "--ffmpeg-location", ffmpeg_exe,
            "-f", "bestvideo[ext=mp4][height<=720]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "-o", output_filename, 
            url
        ]
        
        try:
            startupinfo = None
            if os.name == 'nt':
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

            process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, startupinfo=startupinfo)
            for line in process.stdout:
                if "%" in line:
                    self.log(line.strip())
            process.wait()
            
            if process.returncode == 0:
                self.log("✅ 下載成功！準備進入 AI 分析...\n" + "-"*40)
                self.run_analysis(output_filename)
            else:
                self.log("❌ 下載失敗，請檢查網址或網路狀態。")
                self.is_analyzing = False
                self.set_buttons_state(tk.NORMAL)
                
        except Exception as e:
            self.log(f"❌ 執行下載時發生錯誤: {e}")
            self.is_analyzing = False
            self.set_buttons_state(tk.NORMAL)

    def run_analysis(self, video_path):
        try:
            # 1. 載入 Whisper 模型 (只載入一次)
            if self.whisper_model is None:
                self.log(f"🧠 正在載入 Whisper 語音模型 ({WHISPER_MODEL_SIZE})，初次載入需數十秒...")
                # fp16=False 避免在沒有 GPU 的電腦上跳出警告
                self.whisper_model = whisper.load_model(WHISPER_MODEL_SIZE)
                self.log("✅ Whisper 模型載入完成！\n")

            cap = cv2.VideoCapture(video_path)
            fps = cap.get(cv2.CAP_PROP_FPS)
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            duration = total_frames / fps if fps > 0 else 0
            cap.release()
            
            self.log(f"🎬 影片載入成功！總時長: {duration:.1f} 秒")
            
            model_name = self.model_var.get().strip()
            rolling_summary = ""
            segment_index = 1
            current_start = 0.0
            temp_audio_path = os.path.join(OUTPUT_DIR, "temp_audio.mp3")
            
            while current_start < duration:
                remaining = duration - current_start
                seg_dur = min(SEGMENT_DURATION, remaining)
                if seg_dur < 5: break
                
                self.log(f"\n🔄 [第 {segment_index} 段] ({current_start:.1f}s - {current_start+seg_dur:.1f}s)")
                
                # --- 步驟 A: 提取畫面 ---
                frames = extract_frames_for_segment(video_path, current_start, seg_dur)
                
                # --- 步驟 B: 提取音訊並辨識 ---
                self.log("   🎤 正在聽取本段語音...")
                transcript_text = "（本段無語音）"
                if extract_audio_segment(video_path, current_start, seg_dur, temp_audio_path):
                    # 使用 Whisper 進行轉錄
                    result = self.whisper_model.transcribe(temp_audio_path, fp16=False)
                    if result['text'].strip():
                        transcript_text = result['text'].strip()
                self.log(f"   📝 逐字稿: {transcript_text[:50]}...")
                
                # --- 步驟 C: 組合 Prompt 交給 Gemma ---
                self.log("   🧠 Gemma 綜合推論中...")
                context_text = rolling_summary if rolling_summary else "（这是视频开头，暂无前情提要）"
                system_prompt = "<|think|> 你是一個專業的影片邏輯分析助理。請綜合畫面變化與語音台詞，結合前情提要給出客觀事實。"
                prompt = f"""
你正在按顺序分析一段长视频。这是第 {segment_index} 段。
【前情提要】：\n{context_text}\n
【本段語音台詞】：\n{transcript_text}\n
【当前新画面】：接下来提供本段截图。请结合【前情提要】、【本段語音台詞】和【当前新画面】，输出以下两部分内容：
---
### 本段新增关键信息
（结合画面与台词，写出新出现的动作、对话重点、逻辑转折，不要重复前情）

### 更新后的总摘要
（将前情提要 + 本段新信息合并，重写成一个紧凑、连贯的段落。不超过 400 字。）
---
"""
                try:
                    response = client.chat(
                        model=model_name,
                        messages=[
                            {'role': 'system', 'content': system_prompt},
                            {'role': 'user', 'content': prompt, 'images': frames}
                        ]
                    )
                    raw_output = response['message']['content']
                    clean_text = clean_gemma_output(raw_output)
                    new_summary = extract_summary(clean_text)
                    
                    if new_summary:
                        rolling_summary = new_summary
                        self.log(f"   ✅ 摘要更新：\n{rolling_summary}")
                    else:
                        self.log(f"   ⚠️ 無法精確解析摘要格式，保留上一段摘要。")
                        
                except Exception as e:
                    self.log(f"   ❌ Ollama 呼叫失敗: {e}")
                    
                current_start += seg_dur - OVERLAP
                segment_index += 1
                time.sleep(1) # 讓 Ollama 喘口氣
                
            self.log("\n" + "="*40)
            self.log("🎉 分析全部完成！最終影片總摘要如下：\n")
            self.log(rolling_summary)
            
            # 清理暫存音訊檔
            if os.path.exists(temp_audio_path):
                os.remove(temp_audio_path)
            
        except Exception as e:
            self.log(f"❌ 分析過程中發生嚴重錯誤: {e}")
        finally:
            self.is_analyzing = False
            self.set_buttons_state(tk.NORMAL)

if __name__ == "__main__":
    root = tk.Tk()
    app = VideoAnalyzerApp(root)
    root.mainloop()