# Infrared Camera Drive

PeriScan 的 MindVision 和 Basler 相机接口。主程序为每台设备创建一个 `Camera`，预览和自动对焦共享同一条采集流。

## 运行

使用 Python 3.12 或更高版本，在项目根目录执行以下命令。

```powershell
uv sync --locked
uv run ui.py
```

选择品牌后点击 **Open Camera**。MindVision 需要安装厂商 SDK，64 位 Windows 需能加载 `MVCAMSDK_X64.dll`。使用 GigE 相机时，请确认相机与直连网卡位于同一子网。

## 在应用中读取图像

当项目目录名为 `infrared_camera` 且其父目录在 Python 搜索路径中时，可使用以下写法。在项目根目录运行独立脚本时也可以用 `from camera import Camera`。

```python
from infrared_camera import Camera

camera = Camera("MindVision", model_name="MV-GEF401GM")
camera.open()
try:
    camera.start()
    image = camera.get_image(timeout=1.5)
    if image is not None:
        print(image.shape, image.dtype)
finally:
    camera.close()
```

- `get_latest_image()` 立即返回最新帧的副本，适合预览。
- `get_image(timeout=1.5)` 等待调用后发布的新帧，超时或停止时返回 `None`。在工作线程中使用，避免阻塞界面。
- `get_latest_frame(after_id)` 返回带帧号、采集代次、主机时间戳和像素格式的帧。没有更新时返回 `None`。
- `configure()` 批量设置参数，返回被拒绝的字段名。曝光时间以微秒为单位。MV-GEF401GM 的增益使用 SDK 整数步进，目标 FPS 为 0 时自由采集，正值使用软件触发。`camera.fps` 显示实际采集速率。

## 文件导航

| 路径 | 用途 |
| --- | --- |
| `camera.py`、`__init__.py` | 公共接口与包入口 |
| `camera_basler.py`、`camera_mindvision.py` | 厂商驱动 |
| `acquisition_worker.py`、`frame_buffer.py` | 在采集线程中串行执行 SDK 操作，向多个读取者提供最新帧 |
| `ui.py` | PySide6 测试界面 |
| `mvsdk.py` | MindVision Python 绑定，厂商说明见 SDK 安装目录下的 `Document/MVSDK_API_CHS.chm` |
| `docs/` | 千兆网口相机手册 |
| `examples/` | MindVision SDK 示例，`grab.py` 保存单帧到当前目录的 `grab.bmp`，`cv_grab.py` 轮询预览，`cv_grab_callback.py` 回调预览 |
| `tests/` | 相机生命周期、并发采集与帧缓存的离线测试 |

在根目录运行 `uv run python -m unittest discover -s tests -v` 执行离线测试。运行 SDK 示例前先关闭占用相机的程序，例如用 `uv run examples/cv_grab.py` 启动预览，按 Q 退出。
