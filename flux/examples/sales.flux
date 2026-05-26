// ══════════════════════════════════════════════════
// Flux 小型销售管理系统
// flux run examples/sales.flux
// ══════════════════════════════════════════════════

conf TAX_RATE  = 0.08
conf MAX_DISC  = 0.3
conf LOW_STOCK = 5

// ── 枚举 ────────────────────────────────────────
enum OrderStatus { Pending, Paid, Shipped, Cancelled }
enum Category    { Electronics, Clothing, Food, Other }

// ── 产品目录模块 ────────────────────────────────
module Catalog {
    persistent {
        products: [],
        nextId:   1
    }

    func addProduct(name, price, stock, category) {
        var p = Map()
        p["id"]       = state.nextId
        p["name"]     = name
        p["price"]    = price
        p["stock"]    = stock
        p["category"] = category
        p["sold"]     = 0
        state.products.push(p)
        state.nextId = state.nextId + 1
        return p["id"]
    }

    func findById(id) {
        for p in state.products {
            if p["id"] == id { return p }
        }
        return null
    }

    func deductStock(id, qty) {
        for p in state.products {
            if p["id"] == id {
                if p["stock"] < qty {
                    panic("库存不足: " + p["name"] + " 只剩 " + str(p["stock"]) + " 件")
                }
                p["stock"] = p["stock"] - qty
                p["sold"]  = p["sold"]  + qty
                return true
            }
        }
        return false
    }

    func listAll() {
        print("── 产品目录 ─────────────────────")
        for p in state.products {
            var warn = p["stock"] <= LOW_STOCK ? " ⚠低库存" : ""
            var line = "  [" + str(p["id"]) + "] " + p["name"] + "  ¥" + str(p["price"]) + "  库存:" + str(p["stock"]) + "  已售:" + str(p["sold"]) + warn
            print(line)
        }
    }

    func topSellers(n) {
        var arr = []
        for p in state.products { arr.push(p) }
        var i = 0
        while i < arr.len() {
            var j = i + 1
            while j < arr.len() {
                if arr[j]["sold"] > arr[i]["sold"] {
                    var tmp = arr[i]
                    arr[i] = arr[j]
                    arr[j] = tmp
                }
                j = j + 1
            }
            i = i + 1
        }
        var result = []
        var k = 0
        while k < n && k < arr.len() {
            result.push(arr[k])
            k = k + 1
        }
        return result
    }
}

// ── 客户模块 ────────────────────────────────────
module Customers {
    persistent {
        list:   [],
        nextId: 1
    }

    func add(name, phone) {
        var c = Map()
        c["id"]     = state.nextId
        c["name"]   = name
        c["phone"]  = phone
        c["orders"] = []
        c["total"]  = 0.0
        state.list.push(c)
        state.nextId = state.nextId + 1
        return c["id"]
    }

    func findById(id) {
        for c in state.list {
            if c["id"] == id { return c }
        }
        return null
    }

    func recordOrder(customerId, orderId, amount) {
        for c in state.list {
            if c["id"] == customerId {
                c["orders"].push(orderId)
                c["total"] = c["total"] + amount
                return true
            }
        }
        return false
    }

    func vipDiscount(customerId) {
        var c = findById(customerId)
        if c == null { return 0.0 }
        var t = c["total"]
        if t > 10000 { return 0.2 }
        if t > 5000  { return 0.1 }
        if t > 1000  { return 0.05 }
        return 0.0
    }

    func listAll() {
        print("── 客户列表 ─────────────────────")
        for c in state.list {
            var tag = c["total"] > 5000 ? " ⭐VIP" : ""
            var line = "  [" + str(c["id"]) + "] " + c["name"] + "  " + c["phone"] + "  累计:¥" + str(c["total"]) + tag
            print(line)
        }
    }
}

// ── 订单模块 ────────────────────────────────────
module Orders {
    persistent {
        list:    [],
        nextId:  1,
        revenue: 0.0
    }

    func create(customerId, items, discount) {
        if discount > MAX_DISC { discount = MAX_DISC }

        var subtotal = 0.0
        var lines    = []

        for item in items {
            var prod = Catalog.findById(item["productId"])
            if prod == null {
                panic("产品不存在: " + str(item["productId"]))
            }
            Catalog.deductStock(item["productId"], item["qty"])
            var lineTotal = prod["price"] * item["qty"]
            var line = Map()
            line["productId"] = item["productId"]
            line["name"]      = prod["name"]
            line["qty"]       = item["qty"]
            line["unitPrice"] = prod["price"]
            line["lineTotal"] = lineTotal
            lines.push(line)
            subtotal = subtotal + lineTotal
        }

        var afterDisc = subtotal * (1.0 - discount)
        var tax       = afterDisc * TAX_RATE
        var total     = afterDisc + tax

        var order = Map()
        order["id"]         = state.nextId
        order["customerId"] = customerId
        order["lines"]      = lines
        order["subtotal"]   = subtotal
        order["discount"]   = discount
        order["tax"]        = tax
        order["total"]      = total
        order["status"]     = OrderStatus.Pending
        state.list.push(order)
        state.nextId  = state.nextId + 1
        state.revenue = state.revenue + total

        Customers.recordOrder(customerId, order["id"], total)
        return order["id"]
    }

    func pay(orderId) {
        for o in state.list {
            if o["id"] == orderId {
                if o["status"] != OrderStatus.Pending {
                    panic("订单 " + str(orderId) + " 状态不可支付")
                }
                o["status"] = OrderStatus.Paid
                return true
            }
        }
        return false
    }

    func ship(orderId) {
        for o in state.list {
            if o["id"] == orderId {
                if o["status"] != OrderStatus.Paid {
                    panic("订单 " + str(orderId) + " 未支付，无法发货")
                }
                o["status"] = OrderStatus.Shipped
                return true
            }
        }
        return false
    }

    func canCancel(orderId) {
        for o in state.list {
            if o["id"] == orderId {
                return o["status"] != OrderStatus.Shipped
            }
        }
        return false
    }

    func printOrder(orderId) {
        for o in state.list {
            if o["id"] == orderId {
                var c = Customers.findById(o["customerId"])
                var cname = c != null ? c["name"] : "未知"
                print("── 订单 #" + str(o["id"]) + " ─────────────────────")
                print("  客户: " + cname + "  状态: " + str(o["status"]))
                for line in o["lines"] {
                    var row = "  " + line["name"] + " x" + str(line["qty"]) + " @¥" + str(line["unitPrice"]) + " = ¥" + str(line["lineTotal"])
                    print(row)
                }
                print("  小计:¥" + str(o["subtotal"]) + "  折扣:" + str(o["discount"] * 100) + "%  税:¥" + str(o["tax"]))
                print("  合计:¥" + str(o["total"]))
                return
            }
        }
        print("订单不存在: " + str(orderId))
    }

    func summary() {
        var paid = 0
        var shipped = 0
        var cancelled = 0
        for o in state.list {
            if o["status"] == OrderStatus.Paid      { paid = paid + 1 }
            if o["status"] == OrderStatus.Shipped   { shipped = shipped + 1 }
            if o["status"] == OrderStatus.Cancelled { cancelled = cancelled + 1 }
        }
        print("── 销售汇总 ─────────────────────")
        print("  订单总数:" + str(state.list.len()) + "  总营收:¥" + str(state.revenue))
        print("  已付款:" + str(paid) + "  已发货:" + str(shipped) + "  已取消:" + str(cancelled))
    }
}

// ══════════════════════════════════════════════════
// 演示主流程
// ══════════════════════════════════════════════════

print("═══════════════════════════════════════")
print("   Flux 销售管理系统")
print("═══════════════════════════════════════\n")

// 1. 录入产品
print("【1】录入产品")
var p1 = Catalog.addProduct("iPhone 16",   5999.0, 20, Category.Electronics)
var p2 = Catalog.addProduct("AirPods Pro", 1599.0, 50, Category.Electronics)
var p3 = Catalog.addProduct("T恤",           99.0, 200, Category.Clothing)
var p4 = Catalog.addProduct("运动裤",         149.0, 100, Category.Clothing)
var p5 = Catalog.addProduct("拿铁咖啡",        32.0, 999, Category.Food)
Catalog.listAll()

// 2. 录入客户
print("\n【2】录入客户")
var c1 = Customers.add("张三", "138-0000-0001")
var c2 = Customers.add("李四", "139-0000-0002")
var c3 = Customers.add("王五", "136-0000-0003")
Customers.listAll()

// 3. 创建订单
print("\n【3】创建订单")

var item1a = Map()
item1a["productId"] = p1
item1a["qty"]       = 1
var item1b = Map()
item1b["productId"] = p2
item1b["qty"]       = 2
var items1 = [item1a, item1b]
var o1 = Orders.create(c1, items1, 0.1)
Orders.printOrder(o1)

var item2a = Map()
item2a["productId"] = p3
item2a["qty"]       = 3
var item2b = Map()
item2b["productId"] = p4
item2b["qty"]       = 2
var items2 = [item2a, item2b]
var o2 = Orders.create(c2, items2, 0.0)
Orders.printOrder(o2)

var item3a = Map()
item3a["productId"] = p5
item3a["qty"]       = 10
var items3 = [item3a]
var o3 = Orders.create(c1, items3, 0.05)
Orders.printOrder(o3)

// 4. 支付 + 发货
print("\n【4】支付 & 发货")
Orders.pay(o1)
Orders.pay(o2)
Orders.pay(o3)
Orders.ship(o1)
Orders.ship(o3)
print("  订单 " + str(o1) + " 和 " + str(o3) + " 已发货")

// 5. 取消测试
print("\n【5】取消订单测试")
if Orders.canCancel(o1) {
    print("  订单 " + str(o1) + " 可取消（错误）")
} else {
    print("  ✓ 订单 " + str(o1) + " 已发货，不可取消")
}
if Orders.canCancel(o2) {
    print("  ✓ 订单 " + str(o2) + " 可取消（已付款未发货）")
}

// 6. 汇总
print("\n【6】销售汇总")
Orders.summary()

print("\n【7】客户列表（含消费额）")
Customers.listAll()

print("\n【8】产品目录（当前库存）")
Catalog.listAll()

print("\n【9】畅销 Top 3")
var tops = Catalog.topSellers(3)
var rank = 1
for p in tops {
    print("  #" + str(rank) + " " + p["name"] + "  已售:" + str(p["sold"]))
    rank = rank + 1
}

// 10. VIP 折扣
print("\n【10】VIP 折扣查询")
var d1 = Customers.vipDiscount(c1)
var d2 = Customers.vipDiscount(c2)
var cu1 = Customers.findById(c1)
var cu2 = Customers.findById(c2)
print("  张三 消费¥" + str(cu1["total"]) + "  折扣:" + str(d1 * 100) + "%")
print("  李四 消费¥" + str(cu2["total"]) + "  折扣:" + str(d2 * 100) + "%")

// 11. 超卖保护
print("\n【11】超卖保护测试")
var bigItem = Map()
bigItem["productId"] = p1
bigItem["qty"]       = 9999
var bigItems = [bigItem]

exception overstock { "库存不足时 panic 拦截" }
default overstock { -1 }

func overstock() {
    return Orders.create(c3, bigItems, 0.0)
}

var res = overstock()
if res == -1 {
    print("  ✓ 超卖保护生效，订单被拒")
} else {
    print("  ❌ 超卖没被拦截！订单号:" + str(res))
}

print("\n✅ 演示完成")
