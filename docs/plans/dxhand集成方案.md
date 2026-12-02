# 达显灵巧手集成方案（PICO 遥操末端选择）

分支：`feat/dx-hand`（基于 `ec52e81`）。2026-11-19 制定分阶段方案。现已接入 PICO 客户端和工作台，子模块及模拟测试结果见文末。

## 目标

PICO 遥操界面可选末端：**法兰 / TacCap 夹爪 / 达显灵巧手**。选灵巧手时，手臂仍由 PICO 驱动（IK 可选，后续用 `feat/pink-ik` 的 `fairino_qp`），手指由 Manus 手套经达显 retargeting 驱动。灵巧手 USB 直连上位机。

与 TacCap 的区别：TacCap SDK 在法奥控制器上，通过 SSH 会话控制；达显手的 SDK 与 retargeting 在**上位机本地**运行，不经过机器人端代码。

## 已确认的决定

1. **上游使用 `05_DXHand/TsenseIV2C-main`（`83e2d43`）**。其右手真机日志使用 `TsenseI_v3_2`、输入 `manus`（`manus_sdk`）和 `manus_metric` 深度。左右手使用同一型号各自的 profile 资源。保留上游的 retarget、Manus 绑定、A3 C++ SDK 1.1.15 原始限位和 Linux 原生驱动。

2. **TCP**：灵巧手不加 TCP，也不标定，遥操控制法兰（`--tcp-tool flange`）。
3. **跟随方式（仅 `dxhand` 末端）**：启动遥操后，双臂和手指自动同时跟随，不用握 Grip，也不受 Trigger 控制。自动 Home 完成且 PICO 数据新鲜时，双臂以当时的手柄位姿和 TCP 对齐后开始跟随。暂停（界面按钮或空格）、Home、退出、断流时，双臂按现有逻辑保持，手指同时保持；恢复时重新对齐。Manus 数据过期只影响手指。**法兰 / TacCap 末端（单独双臂遥操）的行为完全不变**，仍是握 Grip 跟随、松开保持。
4. **操作方式**：PICO 手柄固定在 Manus 手套上，操作者不握手柄；操作者站立；另一人在界面点「启动遥操 · 使能上半身」，同时启动双臂和双手。手腕位姿来自 PICO 手柄，属于 IK 部分，与本方案无关。

## 上游引入

| 内容 | 来源 | 处理 |
|---|---|---|
| Retargeting + Manus 绑定 + 驱动 + SDK 1.1.15 | `TsenseIV2C-main` | 以固定提交的 Git 子模块接入 `third_party/tsensei_retarget/`，保持原目录结构，**不修改上游源码** |
| Manus SDK 3.1.1 运行库 | `TsenseIV2C-main/vendor/manussdk/` | 专有运行库由子模块的 Git LFS 提供；setup 按 `tools/dxhand/manus-runtime.json` 校验库、链接和头文件，在 `.local/dxhand/vendor/manussdk/` 编译绑定 |

- 运行链路：`online_motion_track/manus_source.py`（Manus → 21 点）→ `pipeline_v3_2` / `src/hand_profiles.HandModelSession`（retarget）→ `a32/control.py`（`A32Control`，Ruckig 500 Hz）→ `src/a32_driver`（`A32Device` + `liba32_native`）。
- 服务不加载的部分：Web 服务与浏览器 UI、mediapipe/相机、mink/mujoco 碰撞、录制与动作回放、日志，以及预编译的 `bin/` 和 `build-linux/`。
- `THIRD_PARTY_NOTICES.md` 记录：来源目录、日期、所含 SDK 版本 1.1.15 （未打 CAD 限位补丁）和上游真机记录及运行依赖。

## 架构

```
PICO ──> vr_client（现有 450–500 Hz 主循环，不做 I/O）
            │ stdin/stdout JSON 行（启动、follow on/off、心跳；状态 10 Hz 回传）
            ▼
         dxhand_service（独立进程，.local/dxhand/env，Py3.12）
            Manus Integrated（进程内）→ 21 点 → retarget（20 关节）
            → A32Control（Ruckig 500 Hz）→ A32Device（liba32_native）──USB CDC──> 左/右手
```

- **独立进程**：retarget 每帧要解 QP，依赖（scipy、daqp、ruckig、Manus 绑定）与 PICO 环境不同；放在独立进程里不会抢主循环的 GIL，崩溃也互相隔离。
- **左右手**：每只手一个 USB 口，各对应一个 `A32Device`。读到的 `hand_side` 与预期不一致时拒绝启动。允许只接一只手。
- **保持条件**：以下任一情况出现时手指保持当前位置：
  - Manus 数据超过 200 ms 未更新；
  - vr_client 心跳超过 200 ms；
  - `follow` 为 off。

  原因：SDK 没有主机看门狗，进程停发后电机会保持最后的指令。
- **启动**：先等手的固件完成上电回零。服务检查各手的就绪反馈，超时则退出。所有选中的手通过检查后才接受 follow，收到新鲜输入后才开始下发跟随目标。
- **退出**：服务先停止跟随，再向已接管的手写入下使能广播。每只手的 `driver_off_sent` 记录 USB 写入是否成功，`disable_confirmed` 始终为 false。请在现场确认物理下使能状态，注意手中物体可能掉落。
- **本地锁文件**：防止两个进程同时打开同一只手。灵巧手不申请机器人端租约。

## 阶段 3 接入点

- `scripts/pico4/fairino/vr_dxhand.py` 中的 `DxHandTeleop`，接口与 `GripperTeleop` 相同：`start / update(frame, hands, active) / snapshot / close / finish`。`update()` 只把 follow 状态和心跳写进管道，不等待。
- `vr_client.py`：
  - 新增 `--dxhand` 及其参数，与 `--grippers` 并列，二者互斥；
  - `operate()` 里与 grippers 一样调用；
  - 状态打印和 GUI IPC 增加 `dxhand`。
- `apps/workbench/teleop.py`：
  - 现有「遥操 TCP」下拉框与「TacCap 勾选」合并为「末端」下拉框：`flange / taccap / dxhand`。`dxhand` 固定使用法兰 TCP。
  - 增加达显面板：左手 / 右手启用、USB 口（默认自动）、Manus 校准文件（可选），状态行。
- 模型 Demo：可以选 dxhand，只显示法兰运动，不渲染手指。
- `vr_client.py`：`--dxhand` 时，双臂改为自动接合（替代 Grip 离合），只改 dxhand 分支，不动其他末端的离合逻辑。
- 测试：照 `test_vr_grippers.py`、`test_teleop_options.py` 补测试；flange / taccap 的行为不变（仍按 Grip 离合）。

## 分步

**阶段 1：引入 + 构建 + 离线验证（不连硬件）**
- 新增 `third_party/tsensei_retarget/`，更新 `THIRD_PARTY_NOTICES.md`。
- 新增 `tools/dxhand/setup_dxhand.py`，并在 `setup.sh` 增加 `dxhand` 子命令。setup 负责：
  - 建 `.local/dxhand/env`；
  - 恢复并校验 Manus 运行库；
  - 编译 Manus 绑定；
  - 编译 `liba32_native` 并运行上游协议与 Linux 传输离线测试。

  所有产物都放在 `.local/dxhand/`，不写进 `third_party/`。
- 离线验证：用合成 21 点跑 retarget。我们的入口和 main 的 Manus WebSession 原链路要逐值一致，同时测量单帧耗时。

**阶段 2：`dxhand_service` 独立台架（只连手 + 手套）**
- 新增 `scripts/dxhand/dxhand_service.py`：
  - 实现上面的进程、保持条件、心跳、退出逻辑；
  - 对外提供 JSON 行协议；
  - 提供 `--bench` 模式，不依赖 PICO，用键盘切换 follow。
- `run.sh dxhand` 入口。
- 用假设备和假 Manus 写测试，覆盖：
  - 心跳丢失、Manus 过期、单手；
  - 退出时下使能、`hand_side` 不符；
  - 协议非法输入。
- 台架实测（用户）：回零、跟随，以及拔 USB 或杀进程时手的行为。

**阶段 3**：PICO 客户端和工作台已按上述接入点完成集成。

**阶段 4：真机（用户在场）**
1. 先用法兰模式，双臂和双手低速试；
2. 再换 `fairino_qp`。

## 子模块迁移验证（2026-12-02）

Fairino `feat/dx-hand` 在 `4a2f020344840980e37e6c944f4b936e507aa563` 将原目录替换为 gitlink。起点 `c62259e` 只有 `third_party/fairino_ik` 一个子模块。其指针仍为 `5b449b167f6752aa03be200bb9e0a1bf11951bc9`。

- **差异审计**。对照旧目录 88 个 Git blob，旧上游 `cf42047` 有 87 个内容和模式均一致，余项为 Fairino 保护换行的 `.gitattributes`。与固定提交 `83e2d43fe1bba281952bdbd420e34ede6dd70507` 比较，80 个内容相同，另有属性文件、Manus 输入、pipeline、hand_profiles、Manus CMake 和三个绑定源文件共 8 处差异。采用固定提交中的实现。原有左右手模型和标定相同，服务继续使用默认重定向器。Fairino 独有的心跳、下行截止、断流保持和右手台架补偿在 `scripts/dxhand/hand.py` 与 `tools/dxhand/transport.cpp` 中由调用者保有。
- **初始化与共享来源**。父库提交 `.gitmodules` 中的路径和 gitlink。无尾缀上游的本地 main 含固定提交，上游尚未配置共享远端。同步 Git 和 LFS 的命令见 [初始化说明](../../README.md#达显灵巧手依赖)。首次克隆和迁移已有克隆时均须显式选择可信来源；共享交付仍需要上游确认可访问的 Git 和 LFS 地址及相应授权。
- **构建与加载**。本机 Linux x86_64 和 Python 3.12 从空的 `.local/dxhand` 执行 `bash setup.sh dxhand`，从包索引安装固定版本的 wheel。A3 协议、伪终端传输、Manus 快照及生命周期共 4 项 CTest 通过。检查 Python 模块的 `__file__` 和 profile 路径，求解器、驱动、控制模块和左右手 URDF 均来自子模块。Manus 扩展及其链接的厂商库从 `.local/dxhand/vendor/manussdk` 加载。
- **调用验证**。`.local/dxhand/env/bin/python tools/dxhand/check_retarget.py` 分别调用服务和独立解释器中的上游 WebSession，双手共 256 帧、每帧 20 关节，最大绝对差为 0 rad。`bash tests/run_tests.sh` 退出 0，1,594 项中 1,441 项通过，153 项按环境条件跳过。DXHand 的 20 项全部通过，包括 PICO 客户端、模拟 Manus 和伪 USB 的端到端链路。未接触实机，真实 USB 时序、载荷和现场手套标定仍需台架验证。

### 独立评审后的修正

1. **默认来源**。复现旧相对 URL 在 Fairino 的 GitHub origin 下解析至未确认的命名空间。采纳评审意见，保留路径和 gitlink，移除默认 URL。新克隆直接定向初始化会以 `No url found` 退出；显式选择本地上游后能取得固定提交及其六个 LFS 对象。
2. **已有克隆换源**。复现只更新父库配置时子库仍使用旧 origin 和旧 LFS 端点。初始化脚本同时处理首次克隆、原地换源和取消初始化后留在 `.git/modules` 的缓存。用两份本地来源交叉验证，历史浅克隆缺固定提交时从新 origin 取到指定 SHA。传入空目录会在配置变更前退出，已有 LFS 端点与选定来源不一致会在 LFS 下载前退出。
3. **回零和下使能**。复核服务的启动检查和退出回执，更新实施方案、台架帮助、PICO 启动提示和工作台状态。伪终端覆盖未完成回零时拒绝跟随、正常退出写入下使能广播及拔线写入失败。服务套件 13 项、PICO 接入 10 项、虚拟显示下工作台选项 46 项均通过。本轮只修改操作提示与来源配置，实机物理状态仍需现场核验。
