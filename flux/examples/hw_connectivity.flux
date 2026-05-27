// ══════════════════════════════════════════════════════════════
// Flux 硬件联通性测试套件
// flux run examples/hw_connectivity.flux
//
// 覆盖：
//   1. 系统平台探测
//   2. 网络 TCP 连通性（Socket）
//   3. HTTP / HTTPS 探针
//   4. GPIO 自检（write-read 回环）
//   5. UART 端口扫描
//   6. DNS 解析探针
//   7. 汇总报告
// ══════════════════════════════════════════════════════════════

// ── 颜色常量 ─────────────────────────────────────────────────
conf PASS = "✅ PASS"
conf FAIL = "❌ FAIL"
conf SKIP = "⚠️  SKIP"
conf SEP  = "────────────────────────────────────────────────────"

// ── 测试结果收集 ──────────────────────────────────────────────
module Results {
    persistent {
        passed:  0,
        failed:  0,
        skipped: 0,
        items:   []
    }

    func record(label, result, detail) {
        var entry = Map()
        entry["label"]  = label
        entry["result"] = result
        entry["detail"] = detail
        state.items.push(entry)
        if result == "PASS"  { state.passed  = state.passed  + 1 }
        if result == "FAIL"  { state.failed  = state.failed  + 1 }
        if result == "SKIP"  { state.skipped = state.skipped + 1 }
    }

    func printSummary() {
        print("\n══════════════════════════════════════════════════")
        print("   📋 测试汇总")
        print("══════════════════════════════════════════════════")
        for item in state.items {
            var icon = item["result"] == "PASS" ? "✅" : (item["result"] == "FAIL" ? "❌" : "⚠️ ")
            print("  " + icon + " " + item["label"] + "  " + item["detail"])
        }
        print(SEP)
        var line = "  通过: " + str(state.passed) + "  失败: " + str(state.failed) + "  跳过: " + str(state.skipped)
        print(line)
        var total = state.passed + state.failed + state.skipped
        print("  总计: " + str(total) + " 项")
        if state.failed == 0 {
            print("\n  🎉 所有必需项目全部通过！")
        } else {
            print("\n  ⚠️  有 " + str(state.failed) + " 项失败，请检查硬件/网络配置。")
        }
        print("══════════════════════════════════════════════════")
    }
}

// ── 辅助：安全 TCP 探针 ────────────────────────────────────────
exception _tcpProbe { "TCP 连接失败" }
default _tcpProbe { -1.0 }

func _tcpProbe(host, port) {
    var fd = Socket.connect(host, port)
    return fd
}

// ── 辅助：安全 HTTP GET ───────────────────────────────────────
exception _httpGet { "HTTP 请求失败" }
default _httpGet { "" }

func _httpGet(url) {
    return Http.get(url)
}

// ══════════════════════════════════════════════════════════════
//  1. 系统平台探测
// ══════════════════════════════════════════════════════════════
func testPlatform() {
    print("\n【1】系统平台探测")
    print(SEP)

    var plat   = OS.platform()
    var arch   = OS.arch()
    var host   = OS.hostname()
    var hwPlat = hw.platform_name()

    print("  OS 平台:     " + plat)
    print("  CPU 架构:    " + arch)
    print("  主机名:      " + host)
    print("  hw 驱动:     " + hwPlat)

    var isGeneric = hw.platform_isGeneric()
    if isGeneric {
        print("  硬件驱动:    Generic（模拟模式）")
    } else {
        print("  硬件驱动:    真实硬件驱动")
    }

    Results.record("系统平台", "PASS", plat + "/" + arch)
}

// ══════════════════════════════════════════════════════════════
//  2. 网络 TCP 连通性
// ══════════════════════════════════════════════════════════════
func testTCP(label, host, port) {
    var t0 = Time.millis()
    var fd = _tcpProbe(host, port)
    var elapsed = Time.millis() - t0

    if fd >= 0.0 {
        Socket.close(fd)
        var ms = fmt(elapsed, 0) + "ms"
        print("  " + PASS + "  " + label + " (" + host + ":" + str(port) + ")  " + ms)
        Results.record("TCP:" + label, "PASS", ms)
    } else {
        print("  " + FAIL + "  " + label + " (" + host + ":" + str(port) + ")  连接被拒绝/超时")
        Results.record("TCP:" + label, "FAIL", "unreachable")
    }
}

func testNetworkTCP() {
    print("\n【2】网络 TCP 连通性")
    print(SEP)
    testTCP("Google DNS",   "8.8.8.8",         53)
    testTCP("Cloudflare",   "1.1.1.1",          53)
    testTCP("GitHub HTTPS", "github.com",       443)
    testTCP("HTTP 明文",    "httpbin.org",       80)
}

// ══════════════════════════════════════════════════════════════
//  3. HTTP / HTTPS 探针
// ══════════════════════════════════════════════════════════════
func testHTTP(label, url, expectContains) {
    var t0   = Time.millis()
    var body = _httpGet(url)
    var elapsed = Time.millis() - t0

    if body == "" {
        print("  " + FAIL + "  " + label + "  无响应")
        Results.record("HTTP:" + label, "FAIL", "no response")
        return
    }

    var ms = fmt(elapsed, 0) + "ms"
    if expectContains == "" {
        print("  " + PASS + "  " + label + "  " + str(body.len()) + " bytes  " + ms)
        Results.record("HTTP:" + label, "PASS", str(body.len()) + "B " + ms)
    } else {
        if body.contains(expectContains) {
            print("  " + PASS + "  " + label + "  含 \"" + expectContains + "\"  " + ms)
            Results.record("HTTP:" + label, "PASS", ms)
        } else {
            print("  " + FAIL + "  " + label + "  响应中未找到 \"" + expectContains + "\"")
            Results.record("HTTP:" + label, "FAIL", "content mismatch")
        }
    }
}

func testNetworkHTTP() {
    print("\n【3】HTTP / HTTPS 探针")
    print(SEP)
    testHTTP("httpbin /get",       "http://httpbin.org/get",          "origin")
    testHTTP("httpbin IP echo",    "http://httpbin.org/ip",           "origin")
    testHTTP("httpbin HTTPS /get", "https://httpbin.org/get",         "origin")
}

// ══════════════════════════════════════════════════════════════
//  4. GPIO 自检（write-read 回环）
// ══════════════════════════════════════════════════════════════
func testGPIO() {
    print("\n【4】GPIO 自检（write-read 回环）")
    print(SEP)

    var testPins = [2, 3, 4, 17, 27]   // BCM 编号（树莓派常用引脚）

    for pin in testPins {
        hw.gpio_pinMode(pin, "output")

        hw.gpio_write(pin, true)
        var hi = hw.gpio_read(pin)

        hw.gpio_write(pin, false)
        var lo = hw.gpio_read(pin)

        if hi == 1 && lo == 0 {
            print("  " + PASS + "  GPIO" + str(pin) + "  HIGH=" + str(hi) + " LOW=" + str(lo))
            Results.record("GPIO:" + str(pin), "PASS", "HIGH/LOW 回环正常")
        } else {
            // 在 Generic 平台上 read 永远返回 0（桩实现），标记为 SKIP
            if hw.platform_isGeneric() {
                print("  " + SKIP + "  GPIO" + str(pin) + "  Generic平台（桩驱动，跳过真实校验）")
                Results.record("GPIO:" + str(pin), "SKIP", "generic stub")
            } else {
                print("  " + FAIL + "  GPIO" + str(pin) + "  回环校验失败 HIGH=" + str(hi) + " LOW=" + str(lo))
                Results.record("GPIO:" + str(pin), "FAIL", "回环不符")
            }
        }
    }
}

// ══════════════════════════════════════════════════════════════
//  5. UART 端口扫描
// ══════════════════════════════════════════════════════════════
exception _uartOpen { "UART 无法打开" }
default _uartOpen { -1.0 }

func _uartOpen(port, baud) {
    return hw.uart_open(port, baud)
}

func testUART() {
    print("\n【5】UART 端口扫描")
    print(SEP)

    var ports = []

    // macOS 串口路径
    var plat = OS.platform()
    if plat == "darwin" {
        // 通过 OS.exec 枚举 /dev/tty.*
        var found = OS.exec("ls /dev/tty.* 2>/dev/null || true")
        if found != "" {
            ports = found.split("\n")
        }
    }

    // Linux 常见路径
    if plat == "linux" {
        ports = ["/dev/ttyUSB0", "/dev/ttyUSB1",
                 "/dev/ttyACM0", "/dev/ttyACM1",
                 "/dev/ttyS0",   "/dev/ttyAMA0"]
    }

    if ports.len() == 0 {
        print("  " + SKIP + "  未找到串口候选路径（平台: " + plat + "）")
        Results.record("UART扫描", "SKIP", "no candidates")
        return
    }

    var found = false
    for p in ports {
        if p == "" { continue }
        var fd = _uartOpen(p, 115200)
        if fd >= 0.0 {
            hw.uart_close(fd)
            print("  " + PASS + "  UART 端口开启成功: " + p + " @115200")
            Results.record("UART:" + p, "PASS", "115200 baud")
            found = true
        } else {
            print("  ·  " + p + "  不可用")
        }
    }

    if !found {
        print("  " + SKIP + "  当前没有可用的 UART 设备")
        Results.record("UART扫描", "SKIP", "no device open")
    }
}

// ══════════════════════════════════════════════════════════════
//  6. DNS 解析探针（OS.exec）
// ══════════════════════════════════════════════════════════════
func testDNS() {
    print("\n【6】DNS 解析探针")
    print(SEP)

    var hosts = ["github.com", "google.com", "cloudflare.com"]

    for h in hosts {
        var cmd = "nslookup " + h + " 2>/dev/null | grep -i 'address' | tail -1 || true"
        var res = OS.exec(cmd)
        if res != "" {
            print("  " + PASS + "  " + h + "  →  " + res)
            Results.record("DNS:" + h, "PASS", res)
        } else {
            // fallback：用 Socket.connect 隐式触发 DNS
            var fd = _tcpProbe(h, 443)
            if fd >= 0.0 {
                Socket.close(fd)
                print("  " + PASS + "  " + h + "  （DNS+TCP 隐式验证通过）")
                Results.record("DNS:" + h, "PASS", "implicit via TCP")
            } else {
                print("  " + FAIL + "  " + h + "  DNS 解析失败")
                Results.record("DNS:" + h, "FAIL", "resolve failed")
            }
        }
    }
}

// ══════════════════════════════════════════════════════════════
//  主流程
// ══════════════════════════════════════════════════════════════
print("══════════════════════════════════════════════════")
print("   🔌 Flux 硬件联通性测试套件")
print("   platform: " + OS.platform() + "  arch: " + OS.arch())
print("══════════════════════════════════════════════════")

var t_start = Time.millis()

testPlatform()
testNetworkTCP()
testNetworkHTTP()
testGPIO()
testUART()
testDNS()

var t_total = Time.millis() - t_start
print("\n  总耗时: " + fmt(t_total / 1000.0, 2) + "s")

Results.printSummary()
