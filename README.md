# Town10HD VLN

用中文描述在 Town10HD 搜索地标，识别后用 RGB-D 定位并连续接近。CLI 和 MCP 共用同一个任务入口。相关设计见 [VLN 技术路线](Town10HD-VLN技术路线.md)。

## 与 HUTB 集成

本仓库可单独运行，也可以作为 HUTB MCP 的 Git 子模块。使用 Town10HD 的 AIR 模式，启动时可附加 `--settings "<绝对路径>\settings-vln-camera.json"`，使用 SimpleFlight 和 1280 × 960 相机。请安装与仿真器匹配的 CARLA 客户端。可以设置 `VLN_MODELS_DIR` 指向现有模型目录，`CARLA_CACHE_DIR` 指向可写缓存。权重、密钥、仿真器和飞行记录均不随源码发布。

## 安装与检查

使用 Windows x64、Python 3.10 和 Git。在 VLN 仓库根目录运行。安装脚本在本项目创建隔离的 `.venv`，默认从同级 `hutb/PythonAPI/carla/dist` 安装配套的 HUTB wheel（内含 CARLA 和 AirSim），不会下载仿真器。独立使用时用 `--hutb "实际的仿真器根目录"` 指定位置。需要特定 CUDA 版本时用 `--torch-index-url` 指定对应的 PyTorch 软件源。安装旧版 msgpack 依赖时可能需要 MSVC C++ 构建工具。

```powershell
py -3.10 install.py
py -3.10 install.py --check
```

只用地图直达时，两条命令均可加 `--skip-models`。已有环境可用 `--check --venv "已有环境目录"`。检查会验证包导入、地图文件和模型校验值，不启动仿真器。用 `VLN_CARLA_PORT` 指定非默认 CARLA 端口。多个 MCP 进程应使用同一份 VLN 检出目录，才能共享任务锁和日志。请勿同时用独立 CLI 控制同一架无人机。

### 地图和模型

[地名详图](map_data/Town10HD_澄湾城区地名详图.png) 和 [建筑门牌图](map_data/Town10HD_澄湾城区建筑门牌图.png) 与 [地点目录](map_data/Town10HD.json) 直接随仓库提供。

脚本从 [Ultralytics v8.4.0](https://github.com/ultralytics/assets/releases/tag/v8.4.0) 获取 `yoloe-26s-seg.pt` 和 `mobileclip2_b.ts`，从 [Town10HD v1](https://github.com/MASPV/MCP-VLN/releases/tag/town10hd-v1) 获取可选的 14 类专项权重。总计约 290 MB，默认存入 `Models`。支持 `VLN_MODELS_DIR` 或 `--dir`。已有文件校验通过后跳过，校验失败时保留原文件，显式加 `--repair` 才会在新文件校验成功后替换。

```powershell
py -3.10 download_models.py
py -3.10 download_models.py --check
# 离线导入，路径替换为存放三个文件的目录
py -3.10 download_models.py --source-dir ".\offline"
```

仅使用通用模型时给下载和检查命令加 `--no-specialist`，运行任务时加 `--no-specialist`。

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

在支持 stdio 的 MCP 客户端里添加一个本地服务。请将下方 C:/path/to/MCP-VLN 替换为项目绝对路径。

```json
{
  "mcpServers": {
    "town10hd-vln": {
      "command": "C:/path/to/MCP-VLN/.venv/Scripts/python.exe",
      "args": ["-X", "utf8", "C:/path/to/MCP-VLN/Main/mcp_server.py"]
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
