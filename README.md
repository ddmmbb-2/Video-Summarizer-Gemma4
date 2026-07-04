# 🎬 Video-Summarizer-Gemma4

一個基於 **Ollama (Gemma 4)** 與 **OpenAI Whisper** 的本地端雙模態影片分析與滾動摘要工具。

本專案提供了一個「開箱即用」的 GUI 介面，不需要複雜的環境配置或技能設定，只要貼上 YouTube 網址或匯入本地 MP4，就能讓 AI 替你「看」影片並「聽」台詞，自動生成精準的上下文摘要。

## 💡 靈感來源 (Inspiration)

本專案的靈感來自於 [@HUANGCHIHHUNGLeo 的 claude-real-video](https://github.com/HUANGCHIHHUNGLeo/claude-real-video)。
不同於原專案作為一個複雜的技能 (Skill) 系統，**Video-Summarizer-Gemma4** 的目標是打造一個**輕量化、純本地端運行、且開箱即用**的桌面小工具，並將核心引擎替換為更適合離線部署的原生多模態模型 `gemma4:e4b`。

---

## ✨ 核心特色 (Features)

*   **雙模態分析 (Dual-Modal Comprehension)**：結合 `OpenCV` 抽幀與 `Whisper` 語音轉譯，讓模型同時具備「視覺」與「聽覺」。
*   **滾動摘要 (Rolling Summary)**：採用滑動視窗設計，完美避開 LLM 上下文長度限制，支援長篇影片分析且記憶體不溢出。
*   **內建下載器**：程式會自動拉取最新的 `yt-dlp`，貼上 YouTube 網址即可直接下載並分析。
*   **免裝 FFmpeg**：透過 `imageio-ffmpeg` 背景處理音訊裁切，Windows 用戶免除惱人的環境變數設定。
*   **直覺 GUI 介面**：基於 `Tkinter` 開發，支援非同步執行，分析過程中畫面不卡死。

---

## 🛠️ 使用的技術與依賴 (Tech Stack)

*   **Python 3.10+**
*   **[Ollama](https://ollama.com/)**: 負責驅動本地端 LLM 引擎。
*   **[Gemma 4:e4b](https://ollama.com/library/gemma)**: Google 推出的高效能多模態大模型，負責最終的視覺與邏輯推理。
*   **[OpenAI Whisper](https://github.com/openai/whisper)**: 負責將影片台詞轉為高精準度的文字逐字稿。
*   **OpenCV (`cv2`)**: 負責影片影像的關鍵影格擷取與壓縮。
*   **yt-dlp**: 負責高畫質 YouTube 影音下載。

---

## 🚀 快速開始 (Quick Start)

### 1. 系統前置需求

請先確保你的電腦已安裝 **Ollama**，並下載了指定的 Gemma 4 模型：
```bash
# 在終端機執行以下指令拉取模型
ollama run gemma4:e4b
