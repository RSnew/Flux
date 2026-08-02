| 文档状态 | 更新时间 |
|---|---|
| 进行中 | 2026-07-14 |

# Domain Model

| 业务术语 | 技术术语 | 定义 |
|---|---|---|
| 自有网关 | FluxOS Mesh Gateway | 运行在 ESP32 上、管理本地 Mesh 网络并向 Apple Home 桥接的组件 |
| 首次注册 | Xiaomi Mesh Registration | 通过 MiBLE GATT 完成证书验证并取得私有 Mesh 配置的流程 |
| 标准入网 | Bluetooth Mesh Provisioning | 分配 DevKey、NetKey、IV Index 和单播地址的 SIG 标准流程 |
| 登录 | Xiaomi Mesh Login | 已注册设备使用 LTMK 建立 GATT 安全会话的流程 |
| Provisioner | Mesh Provisioner | 管理 Mesh 网络密钥、地址和节点配置的角色 |
| 长期主密钥 | LTMK | 小米 GATT 登录使用的长期密钥，不等同于 Mesh NetKey |
| 网络密钥 | NetKey | Bluetooth Mesh 子网密钥 |
| 应用密钥 | AppKey | Bluetooth Mesh Model 消息密钥 |
| 私有配置 | Xiaomi Vendor Config | Company ID `0x038F` 的设备发现与参数配置消息 |
