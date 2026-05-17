# Supermosh Python

基于 Python + PySide6 的 datamosh 视频编辑器，复刻 [Supermosh](https://supermosh.github.io/) 浏览器端工具。

## 原理

Datamosh 效果来自 **跨视频帧间预测**：

1. 将多个视频重编码为 Xvid AVI，GOP 设为极大值（`-g 99999`），确保每个视频只有第一帧是 I 帧，其余全是 P 帧
2. 按时间线拼接不同视频的 P 帧
3. 解码器在帧间预测时跨越视频边界，产生画面撕裂、色彩漂移等 glitch 效果

## 依赖

| 组件 | 说明 |
|------|------|
| Python 3.10+ | |
| PySide6 ≥ 6.5 | GUI 框架 |
| FFmpeg + ffprobe | 所有视频操作（编码、帧提取、I 帧检测、渲染） |

FFmpeg 默认路径 `C:\Program Files\FFmpeg\bin\`，可通过环境变量 `FFMPEG_DIR` 自定义。

## 安装

```bash
pip install -r requirements.txt
```

确保 FFmpeg 在 PATH 中或设置了 `FFMPEG_DIR` 环境变量。

## 运行

```bash
python main.py
```

## 使用流程

1. **上传视频** — 点击 "Upload Videos" 或菜单 File → Upload Videos
2. **等待预处理** — 视频被重编码为 Xvid AVI、提取原始帧、检测 I 帧。进度条显示状态
3. **编辑时间线** — 添加 Segment，设置起始帧、结束帧、重复次数。可拖拽排序或删除
4. **（可选）勾选 Remove I-frames** — 将片段内的 I 帧替换为下一帧，减少画面跳变
5. **设置输出参数** — 分辨率（支持 480p / 720p / 1080p 预设）、帧率
6. **渲染** — 点击 Render，选择输出路径

## 项目结构

```
supermosh-python/
├── main.py                          # 入口
├── requirements.txt
└── supermosh/
    ├── models.py                    # VideoInfo, Segment, Settings 数据类
    ├── preprocessor.py              # ffmpeg 预处理（Xvid 编码 + I 帧检测 + 帧提取）
    ├── renderer.py                  # 时间线展开 + raw 帧拼接 + 序列头注入 + mp4 编码
    ├── logging_setup.py             # 日志配置（stderr + 文件）
    └── gui/
        ├── main_window.py           # QMainWindow，三面板布局
        ├── files_panel.py           # 文件管理（上传、删除、预处理进度）
        ├── timeline_panel.py        # Segment 表格编辑器
        └── render_panel.py          # 输出设置与渲染
```

## 日志

日志输出到 stderr（INFO 级别）和 `%TEMP%\supermosh\supermosh.log`（DEBUG 级别，完整记录）。

设置 `SUPERMOSH_LOG_LEVEL=DEBUG` 可将控制台也提升至 DEBUG 级别。

## 技术要点

- **中间格式**：libxvid + AVI（非 h264），帧结构简单，`-vcodec copy` 即可提取原始编码帧
- **帧拼接**：直接二进制拼接 `.raw` 文件，无需解析容器格式
- **序列头注入**：拼接时自动提取每个视频的 VOS/VOL 头（frame 0 中 VOP 之前的部分），在视频切换点预置，确保解码器有正确的上下文
- **零 Python 视频库依赖**：所有操作通过 ffmpeg/ffprobe subprocess 完成
- **后台线程**：预处理和渲染均在 QThread 中执行，GUI 不阻塞
