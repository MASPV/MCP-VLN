# Town10HD VLN

用中文描述在 Town10HD 搜索地标，识别后用 RGB-D 定位并连续接近。CLI 和 MCP 共用同一个任务入口。相关设计见 [VLN 技术路线](Town10HD-VLN技术路线.md)。

## 与 HUTB 集成

本仓库可单独运行，也可以作为 HUTB MCP 的 Git 子模块。使用 Town10HD 的 AIR 模式，启动时可附加 `--settings "<绝对路径>\settings-vln-camera.json"`，使用 SimpleFlight 和 1280 × 960 相机。请安装与仿真器匹配的 CARLA 客户端。可以设置 `VLN_MODELS_DIR` 指向现有模型目录，`CARLA_CACHE_DIR` 指向可写缓存。权重、密钥、仿真器和飞行记录均不随源码发布。

## 运行环境

在 PowerShell 中进入 `D:\Data\OpenHUTB\MCP-VLN`。专用虚拟环境复用已有的 CarlaAir 客户端、PyTorch CUDA、OpenCV、OpenAI SDK 和 Ultralytics。

```powershell
Set-Location 'D:\Data\OpenHUTB\MCP-VLN'
& 'E:\OpenHUTB\MyPython\python.exe' -m venv --system-site-packages .venv
& '.\.venv\Scripts\python.exe' -m pip install -r requirements-mcp.txt
& '.\.venv\Scripts\python.exe' -m pip install 'git+https://github.com/ultralytics/CLIP.git'
```

将官方 `yoloe-26s-seg.pt` 放入 `Models`，文本编码器 `mobileclip2_b.ts` 放在权重同目录。也可以用 `--weights` 指定兼容的 YOLOE 文本提示权重。 [YOLOE 官方说明](https://docs.ultralytics.com/models/yoloe/#available-models)

## Town10HD 专项检测

`Models/town10hd-yolo26n-14class.pt` 来自 `P1YOLO/Town10HD_细分类_20261209/YOLO_OUT/YOLO26n_14class_20261209/weights/best.pt`。喷泉、栈桥和明确要求篮球场的任务优先使用专项检测，未检出时使用 YOLOE 补漏。需要确认视觉属性时，可使用 YOLOE 分割或云端复核。检测框和掩膜仍须结合机载深度才能生成靠近位置。可用 `--no-specialist` 做仅 YOLOE 的对照。

长青里球场（`T10-P19`）在这批训练数据中标为篮球场。明确搜索足球场时使用 YOLOE，并要求视觉复核确认球门或足球场专属标线。这类任务不会仅凭通用球场类别优先搜索长青里，也不会仅凭绿色和浅色线条锁定目标。

长青里篮球场任务可以在一次清晰观测后开始靠近。专项检测须与场内标线、同帧深度定位和地点坐标一致。较早的云端不确定结果只影响仍然难判的观测。`result.json` 的 `first_detection.confirmation` 会记录锁定依据。

验证使用同一 Town10HD 场景的 85 张验证图。按 IoU ≥ 0.50 比对，置信度 0.55 时喷泉正确检出 6/6，未匹配框 0 个，篮球场正确检出 2/10，未匹配框 1 个。栈桥在置信度 0.25 时正确检出 5/12，未匹配框 1 个。专项框为篮球场和栈桥提供候选，后续仍要进行视觉复核。

## 命令行

在 CarlaAir 的 Town10HD 异步模式启动仿真。CARLA 默认监听 2000，AirSim 默认监听 41451，车辆名为 `SimpleFlight`。

命令行默认使用 `open` 模式。需要直接飞往地图地点时，使用 `--mode map_only`。

```powershell
# 默认模式，解析中文描述并按需复核
& '.\.venv\Scripts\python.exe' Main\main.py --instruction '找一个带浅色边线的绿色球场，在距目标表面30米处悬停'

# 固定测试描述，纯本地。提前停止观察时会返回 search_incomplete
& '.\.venv\Scripts\python.exe' Main\main.py --mode open --target court --instruction '测试绿色球场' --cloud-budget 0 --max-viewpoints 2 --no-preview

# 按地图坐标直达文化中心正门
& '.\.venv\Scripts\python.exe' Main\main.py --mode map_only --map-prior T10-P11 --standoff 30
```

`--target court|pier|fountain` 用固定视觉描述做可复现实验，自然语言入口会提取目标和属性。无有效百炼配置时可用固定描述和 `--cloud-budget 0` 运行本地测试。自然语言与云端复核读取 `DASHSCOPE_API_KEY`，或沿用现有 Windows 用户加密配置。云端不确定和失败的候选记入报告，搜索继续。

## 使用 Town10HD 地点数据

项目内的 `map_data` 有 96 条地点记录。开放搜索先在本地匹配指令中的地名、别名、地址、编号或目标类别。例如「带浅色边线的绿色球场」会匹配到长青里球场。本地没有唯一结果时，再用百炼文本模型判断同音错字、俗称或地址描述。模型只接收地点文本和编号，候选必须来自地图目录，程序根据编号读取本地坐标。模型也无法确定时，继续按几何网格搜索。 [地图数据说明](map_data/地图数据使用说明.md)

唯一匹配时优先飞往附近观察点并朝地点取景。目标锁定和悬停由机载视觉及深度测量决定。

```powershell
& '.\.venv\Scripts\python.exe' Main\main.py --mode open --instruction '找一个带浅色边线的绿色球场，在距目标表面30米处悬停'
```

可以用 `--map-prior '长青里球场'` 手动指定，或用 `--no-map-prior` 关闭地图地点检索。`--cloud-budget 0` 同时关闭文本模型地图兜底和云端视觉复核。任务 `result.json` 的 `map_lookup` 记录命中、匹配原因和候选编号，`map_prior` 保存所用地点。

「文化馆」和「文化中心」都指向澄湾文化中心（`T10-B07`）。输入「文化馆正门」时则优先观察正门（`T10-P11`）。

对于能落实到地图坐标、没有对应视觉识别流程的地点，程序直接规划航线并在地图点附近悬停。例如「前往文化馆大门」使用正门的独立坐标。指定停距时，按无人机到地图点的三维距离计算。日志记录 `arrival_method: map_coordinates`、计划悬停点和 `final_map_distance_m`。喷泉、球场、栈桥等视觉任务仍按目标识别与深度复核流程执行。

## MCP

在支持 stdio 的 MCP 客户端里添加一个本地服务。例子以项目虚拟环境为准：

```json
{
  "mcpServers": {
    "town10hd-vln": {
      "command": "D:/Data/OpenHUTB/MCP-VLN/.venv/Scripts/python.exe",
      "args": ["-X", "utf8", "D:/Data/OpenHUTB/MCP-VLN/Main/mcp_server.py"]
    }
  }
}
```

先调用 `start_vln_task` 并保留任务 ID，再用 `get_vln_task_status` 查看进度和最终结果。`start_vln_task` 默认启用地点检索，`map_prior` 可手动指定地名、地址或编号，`auto_map_prior: false` 可关闭地图地点检索。调用 `cancel_vln_task` 后继续查询状态，直到程序处理刹停和悬停。同一架无人机一次只允许运行一个由本项目启动的任务。

### 地图直达模式

`start_vln_task` 传入 `navigation_mode: "map_only"`，按地图坐标直接规划航线。连已训练的地标也走坐标，飞行过程省去视觉识别、云端视觉复核和观察网格。匹配不到唯一可用地点时，任务直接结束并返回原因。可以只写地点指令，也可以用 `map_prior` 明确指定地名、地址或编号。`standoff_m` 是距地图点的悬停距离，默认 30 米。对地图名称匹配禁用云端文本兜底时传 `cloud_budget: 0`。

```json
{
  "instruction": "前往文化馆大门",
  "navigation_mode": "map_only",
  "map_prior": "T10-P11",
  "standoff_m": 30
}
```

终端等价命令：

```powershell
& '.\.venv\Scripts\python.exe' Main\main.py --mode map_only --map-prior T10-P11 --standoff 30
```

## 日志与验证

每次任务在 `MainLOG/<任务ID>/` 留下 `run.log`、`result.json` 和可用的目标或候选截图。开放地标任务另存 `status.json`，MCP Worker 另有启动输出 `worker.log`。历史运行目录可用于对照。日志不作为算法输入。

开放任务的 `result.json` 记录专项权重和首次锁定图像的检测来源。专项验证和对照回放记录在 `MainLOG/town10hd-specialist-validation.log` 与 `MainLOG/town10hd-specialist-replay.log`。

```powershell
& '.\.venv\Scripts\python.exe' -X utf8 -m unittest TestSrc.test_vln_runtime
```

当前首版按场景几何生成 Town10HD 观察网格。视觉确认来自航拍图和深度。未完整观察计划点时，记录不可达或部分观测，返回 `search_incomplete`。RGB-D 空白建图和新地图的严格验收属于后续版本。

本机已验证 Town10HD 生成 100 个观察点并完成四向扫描，以及通过 MCP 提交、查询和取消任务。从喷泉附近起飞的命令行试验由程序生成观察点和扫描方向，凭机载 RGB-D 锁定喷泉，短暂丢失后重新捕获，最终在距目标表面 30.37 米处复核并悬停。球场和栈桥的机载识别、从通用起点进行的完整地图搜索和真实云端请求仍待验收。
