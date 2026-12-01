# 运行与诊断模型

| 文件 | 用途 |
|---|---|
| [left_arm.urdf](left_arm.urdf)、[right_arm.urdf](right_arm.urdf) | 双臂独立模型验证 |
| [whole_body_20260731.urdf](whole_body_20260731.urdf) | 胸部安装与折叠机构模型依据 |
| [base_link.STL](meshes/base_link.STL) | 底盘/雷达机械位置分析 |
| [wrist1_Link.STL](meshes/wrist1_Link.STL)、[wrist2_Link.STL](meshes/wrist2_Link.STL) | 腕心和法兰偏移绘图 |
| [manifest.json](manifest.json) | 大小与 SHA-256 |
| [whole_body_meshes/](whole_body_meshes/) | 20260731 网格，供旧版几何分析及腕部保护边界溯源 |
| [RD53 整机模型](../third_party/fairino_ik/src/fairino_ik/assets/fairino/) | 工作台与 Fairino QP 使用的 20261030 URDF 和同版网格；校验值见 [rd53_meshes.json](rd53_meshes.json) |

URDF 保持原始字节以支持哈希校验。全身控制编号、物理限位与动力学仍须结合实际设备确认。见 [雷达与模型](../docs/雷达与模型.md)。

工作台直接从固定版本的 `third_party/fairino_ik` 读取 RD53 资源。外观网格按 URDF 的 visual origin 和 mesh scale 放置，关节角使用与 Fairino QP 相同的 RD53 坐标约定。旧版网格的来源和校验值保存在 [20260731 网格清单](whole_body_meshes/manifest.json)。
