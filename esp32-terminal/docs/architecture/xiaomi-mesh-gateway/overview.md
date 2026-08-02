| 文档状态 | 更新时间 | Decision |
|---|---|---|
| 进行中 | 2026-07-14 | Pending（等待 `0x40` 探针） |

# Xiaomi Mesh Gateway Architecture

**[HWPR]** 架构方向
> 我们优先把 ESP32 做成真正的本地 Provisioner 和网关。HomePod 不承载自定义 BLE Mesh 协议，只消费 ESP32 暴露的 HomeKit/Matter 配件。私有认证与标准 Mesh 栈必须分层，避免把已证伪的 MiBLE 登录流程继续混入首次入网。

**[AWOR]** 目标结构

```mermaid
flowchart LR
    UI["FluxOS 添加设备"] --> XAUTH["Xiaomi Mesh Registration<br/>0xFE95 GATT"]
    XAUTH --> PROV["Mesh Provisioner<br/>keys + addresses"]
    PROV --> CTRL["SIG / Xiaomi Vendor Models"]
    CTRL --> DEV["xiaomi.diffuser.02wh"]
    CTRL --> BRIDGE["HomeKit / Matter Bridge"]
    BRIDGE --> HP["HomePod / Apple Home"]
```

| 组件 | 职责 | 当前状态 |
|---|---|---|
| Xiaomi Registration Adapter | 私有证书交换、ECDH/ECDSA、注册状态机 | 缺协议；先验证 `MESH_REG_START=0x40` |
| Mesh Provisioner Core | NetKey/AppKey、IV、地址、节点配置 | ESP-IDF 可复用 |
| Xiaomi Vendor Model Adapter | Company ID `0x038F` 消息与 MIoT 属性映射 | Telink 公开头文件可作为契约 |
| Apple Home Bridge | 将本地设备映射为 Home 配件 | 后续阶段 |

## ADR-001 私有注册与标准 Mesh 分层

### Context

目标设备未暴露标准 `0x1827` 或 Unprovisioned Device Beacon，不能直接交给 ESP-IDF PB-GATT/PB-ADV Provisioner。

### Options

1. 直接启动 ESP-IDF 标准 Provisioner。
2. 在现有 NimBLE GATT 探索器上实现小米私有注册，成功后把配置交给标准 Mesh Core。
3. 复用米家 App/官方网关配网后只做控制。

### Trade-off

- 方案 1 实现快，但当前无线入口与设备不匹配。
- 方案 2 满足自有网关目标，但需要还原证书交换和注册状态机。
- 方案 3 可快速控制，却保留官方依赖，不满足目标。

### Decision

Pending。先执行 `0x40` 只读探针；设备若进入证书流则选择方案 2。

### Consequences

标准 Mesh 栈引入推迟到私有注册边界确认后。所有协议探针必须保留原始帧、阶段和断开原因，但不得输出密钥材料。

## 可证伪实验

| 假设 | 预期 | 证伪条件 |
|---|---|---|
| H1 `0x40` 是该设备的私有 Mesh 注册入口 | `0x0010/0x0016` 返回非空注册/证书流，连接不在入口处立即拒绝 | 写入成功后只返回无关 A2 状态，或立即用明确“不支持”状态拒绝 |
| H2 设备要求米家云签发的动态材料后才响应 | `0x40` 被接受，但后续停在服务端证书/签名校验阶段 | 设备在没有云材料时仍返回完整证书和公钥流程 |
| H3 标准 PB-GATT 可直接使用 | 出现服务 `0x1827` 或标准 Mesh Provisioning 广播 | 当前完整 GATT 与广播均缺失该入口，已证伪 |
