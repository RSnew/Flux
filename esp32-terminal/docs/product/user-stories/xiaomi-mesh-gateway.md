| 文档状态 | 更新时间 |
|---|---|
| 进行中 | 2026-07-14 |

# Xiaomi Mesh Gateway User Stories

## US-XMG-01 自有网关首次添加设备

**背景**：用户不希望购买或依赖米家 Mesh 网关。

**用户故事**：作为家庭用户，我希望由 FluxOS ESP32 网关发现并添加未绑定的小米 BLE Mesh 设备，以便设备能在本地使用。

**AC**：

- Given 设备处于未绑定可配网状态
- When 用户从 FluxOS 发起添加
- Then 网关完成身份验证和 Mesh 入网，并明确显示成功或可诊断的失败阶段
- Then 敏感密钥不会出现在 HTTP 响应、日志或源码中

## US-XMG-02 Apple Home 控制

**用户故事**：作为 Apple Home 用户，我希望加入 FluxOS Mesh 的设备显示为 Home 配件，并可在没有米家云或米家网关时本地控制。

**AC**：

- Given 设备已加入 FluxOS 管理的 Mesh 网络
- When 用户在 Apple Home 控制配件
- Then ESP32 将命令转换为对应 SIG/Vendor Mesh 消息并返回实际设备状态
