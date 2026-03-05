# 三猫识别自动喂食器 MVP

该仓库实现了软件侧 MVP：

- 本地状态机（定时/靠近触发、会话管理、按猫累计日摄入）
- 纯视觉识别流程（每秒抓图 + 5 秒窗口多数投票）
- 达标回粮、无猫超时回粮
- 云端中断保底策略（仅定时最小份额，不做身份相关回粮）
- 卡粮检测与停机告警

## 目录

- `src/cat_feeder/controller.py`: 核心规则状态机
- `src/cat_feeder/hardware.py`: 设备/传感器抽象与模拟实现
- `src/cat_feeder/cloud.py`: 云端识别与日志 API 客户端
- `configs/default_config.json`: 默认参数
- `tests/test_controller.py`: 规则测试
- `tools/mock_cloud_server.py`: 本地联调用的云端模拟服务

## 硬件对接建议（v1）

本项目默认使用模拟设备。部署到香橙派/树莓派时，按以下接口替换：

- `DeviceController`: 绑定 `TB6612FNG` + 电机驱动，维护碗重状态
- `PresenceSensor`: 绑定红外对射 GPIO
- `Camera`: 绑定 UVC 摄像头采集

保持 `dispense(g) / retract(g_or_timeout) / stop_all() / get_state()` 四个方法签名不变。

## 云端 API 约定

### `POST /identify`

请求：

```json
{
  "device_id": "feeder-home-001",
  "image_base64": "..."
}
```

响应：

```json
{
  "cat_id": "cow",
  "confidence": 0.93,
  "model_version": "v1"
}
```

### `POST /session/log`

请求：`FeedingSession` 序列化对象（见 `models.py`）

## 本地运行

```bash
python -m venv .venv
. .venv/Scripts/activate
pip install -e .
python -m cat_feeder.main --config configs/default_config.json --dry-run
```

先启动云端模拟服务：

```bash
python tools/mock_cloud_server.py
```

持续运行：

```bash
python -m cat_feeder.main --config configs/default_config.json --cloud-url http://127.0.0.1:8000
```

## 测试

```bash
python -m unittest discover -s tests -v
```

## 预算说明（首版）

软件已按以下策略预留：

- 纯低压 `12V/5V`
- 回粮模式 `return_mode = hopper|recovery_bin`
- 三猫默认目标摄入量（奶牛 45g、三花 55g、蓝猫 50g）

机械和电气 BOM 采购时优先控制在：`680-820 RMB`。
