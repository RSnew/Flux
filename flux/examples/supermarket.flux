// ══════════════════════════════════════════════════════════════
// Flux 超市购物系统
// flux run examples/supermarket.flux
//
// specify 意图声明供 AI 子代理（shop-agent）理解 API
// ══════════════════════════════════════════════════════════════

enum Category { Fresh, Beverage, Snack, Dairy, Bakery, Household }
enum OrderStatus { Pending, Confirmed, Cancelled }

// ── AI 意图声明 ───────────────────────────────────────────────
var searchSpec = specify {
    intent:      "在商品目录中按关键词搜索商品",
    input:       "keyword: String",
    output:      "Array<Product>",
    constraints: ["keyword 不为空"],
    examples:    ["search('可乐') → [{id:1,name:'可口可乐',...}]"]
}

var addToCartSpec = specify {
    intent:      "把指定商品加入当前购物车",
    input:       "productId: Int, qty: Int",
    output:      "Bool",
    constraints: ["qty > 0", "库存充足"],
    examples:    ["addToCart(1, 2) → true"]
}

var checkoutSpec = specify {
    intent:      "对购物车结算，可选应用优惠码",
    input:       "coupon: String（可选）",
    output:      "Order",
    constraints: ["购物车不为空"],
    examples:    ["checkout() → {total:49.8,...}", "checkout(.coupon:'SAVE10') → {total:44.82,...}"]
}

var listCartSpec = specify {
    intent:      "查看当前购物车内容和合计金额",
    input:       "（无参数）",
    output:      "Array<CartItem> + total",
    constraints: [],
    examples:    ["listCart() → [{name:'可乐', qty:2, price:3.5},...] total:7.0"]
}

// ── 商品目录模块 ──────────────────────────────────────────────
module Catalog {
    persistent {
        products: [],
        nextId:   1
    }

    func _seed() {
        if state.products.len() > 0 { return }
        var items = [
            ["可口可乐 330ml",     3.5,  200, Category.Beverage],
            ["百事可乐 330ml",     3.2,  180, Category.Beverage],
            ["农夫山泉 550ml",     2.0,  500, Category.Beverage],
            ["伊利纯牛奶 250ml",   4.5,   80, Category.Dairy],
            ["蒙牛酸奶 200g",      5.8,   60, Category.Dairy],
            ["好利来草莓蛋糕",    38.0,   15, Category.Bakery],
            ["旺旺雪饼 70g",       4.9,  120, Category.Snack],
            ["乐事薯片 75g",       7.5,  100, Category.Snack],
            ["有机西红柿 500g",    8.9,   40, Category.Fresh],
            ["鸡蛋 10枚",         12.8,   50, Category.Fresh],
            ["洗洁精 500ml",       9.9,   80, Category.Household],
            ["卫生纸 4卷装",      12.5,   90, Category.Household]
        ]
        for item in items {
            var p = Map()
            p["id"]       = state.nextId
            p["name"]     = item[0]
            p["price"]    = item[1]
            p["stock"]    = item[2]
            p["category"] = item[3]
            p["sold"]     = 0
            state.products.push(p)
            state.nextId = state.nextId + 1
        }
    }

    func search(keyword) {
        _seed()
        var result = []
        for p in state.products {
            if p["name"].contains(keyword) {
                result.push(p)
            }
        }
        return result
    }

    func listByCategory(category) {
        _seed()
        var result = []
        for p in state.products {
            if p["category"] == category { result.push(p) }
        }
        return result
    }

    func getById(id) {
        _seed()
        for p in state.products {
            if p["id"] == id { return p }
        }
        return null
    }

    func listAll() {
        _seed()
        print("── 商品目录 ─────────────────────────────────")
        for p in state.products {
            var warn = p["stock"] <= 10 ? " ⚠️低库存" : ""
            var line = "  [" + str(p["id"]) + "] " + p["name"] + "  ¥" + fmt(p["price"], 2) + "  库存:" + str(p["stock"]) + warn
            print(line)
        }
    }

    func deductStock(id, qty) {
        for p in state.products {
            if p["id"] == id {
                if p["stock"] < qty {
                    panic("库存不足: " + p["name"] + " 仅余 " + str(p["stock"]) + " 件")
                }
                p["stock"] = p["stock"] - qty
                p["sold"]  = p["sold"]  + qty
                return true
            }
        }
        return false
    }
}

// ── 购物车模块 ────────────────────────────────────────────────
module Cart {
    persistent {
        items: []
    }

    func add(productId, qty) {
        var prod = Catalog.getById(productId)
        if prod == null {
            panic("商品不存在: id=" + str(productId))
        }

        // 检查是否已在购物车
        for item in state.items {
            if item["productId"] == productId {
                var newQty = item["qty"] + qty
                if prod["stock"] < newQty {
                    panic("库存不足，最多可加 " + str(prod["stock"]) + " 件")
                }
                item["qty"] = newQty
                return true
            }
        }

        if prod["stock"] < qty {
            panic("库存不足: " + prod["name"])
        }

        var entry = Map()
        entry["productId"] = productId
        entry["name"]      = prod["name"]
        entry["price"]     = prod["price"]
        entry["qty"]       = qty
        state.items.push(entry)
        return true
    }

    func remove(productId) {
        var newItems = []
        var found = false
        for item in state.items {
            if item["productId"] == productId {
                found = true
            } else {
                newItems.push(item)
            }
        }
        state.items = newItems
        return found
    }

    func updateQty(productId, qty) {
        if qty <= 0 { return remove(productId) }
        for item in state.items {
            if item["productId"] == productId {
                item["qty"] = qty
                return true
            }
        }
        return false
    }

    func total() {
        var sum = 0.0
        for item in state.items {
            sum = sum + item["price"] * item["qty"]
        }
        return sum
    }

    func list() {
        if state.items.len() == 0 {
            print("  购物车为空")
            return
        }
        print("── 购物车 ────────────────────────────────────")
        for item in state.items {
            var subtotal = item["price"] * item["qty"]
            var line = "  " + item["name"] + "  ¥" + fmt(item["price"], 2) + " × " + str(item["qty"]) + " = ¥" + fmt(subtotal, 2)
            print(line)
        }
        print("  合计: ¥" + fmt(total(), 2))
    }

    func clear() {
        state.items = []
    }

    func isEmpty() {
        return state.items.len() == 0
    }

    func getItems() {
        return state.items
    }
}

// ── 促销模块 ──────────────────────────────────────────────────
module Promotions {
    persistent {
        coupons: []
    }

    func _initCoupons() {
        if state.coupons.len() > 0 { return }
        var c1 = Map()
        c1["code"]    = "SAVE10"
        c1["desc"]    = "全单九折"
        c1["type"]    = "percent"
        c1["value"]   = 0.1
        c1["minOrder"] = 20.0
        state.coupons.push(c1)

        var c2 = Map()
        c2["code"]    = "FRESH5"
        c2["desc"]    = "生鲜立减5元"
        c2["type"]    = "fixed"
        c2["value"]   = 5.0
        c2["minOrder"] = 30.0
        state.coupons.push(c2)
    }

    func listCoupons() {
        _initCoupons()
        print("── 可用优惠券 ────────────────────────────────")
        for c in state.coupons {
            print("  [" + c["code"] + "] " + c["desc"] + "  满" + str(c["minOrder"]) + "元可用")
        }
    }

    func applyCoupon(code, orderTotal) {
        _initCoupons()
        for c in state.coupons {
            if c["code"] == code {
                if orderTotal < c["minOrder"] {
                    panic("订单未达到优惠门槛 ¥" + str(c["minOrder"]))
                }
                if c["type"] == "percent" {
                    return orderTotal * (1.0 - c["value"])
                }
                if c["type"] == "fixed" {
                    var discounted = orderTotal - c["value"]
                    if discounted < 0.0 { return 0.0 }
                    return discounted
                }
            }
        }
        panic("优惠券不存在: " + code)
    }
}

// ── 优惠券安全包装（捕获 panic → 返回原价）────────────────────
exception _safeApplyCoupon { "优惠码无效或未达门槛，按原价结算" }
default _safeApplyCoupon { -1.0 }

func _safeApplyCoupon(code, total) {
    return Promotions.applyCoupon(code, total)
}

// ── 结算模块 ──────────────────────────────────────────────────
module Checkout {
    persistent {
        orders:  [],
        nextId:  1
    }

    // Bug 1 修复验证：使用 .coupon: "" 默认参数
    func process(.coupon: "") {
        if Cart.isEmpty() {
            panic("购物车为空，无法结算")
        }

        var subtotal = Cart.total()
        var total    = subtotal

        // 应用优惠券（如果有），_safeApplyCoupon 失败时返回 -1.0（原价）
        if coupon != "" {
            var discounted = _safeApplyCoupon(coupon, subtotal)
            if discounted >= 0.0 { total = discounted }
        }

        // 扣减库存
        var items = Cart.getItems()
        for item in items {
            Catalog.deductStock(item["productId"], item["qty"])
        }

        var order = Map()
        order["id"]       = state.nextId
        order["items"]    = items
        order["subtotal"] = subtotal
        order["coupon"]   = coupon
        order["total"]    = total
        order["status"]   = OrderStatus.Confirmed

        state.orders.push(order)
        state.nextId = state.nextId + 1

        Cart.clear()
        return order
    }

    func printOrder(order) {
        print("══ 订单 #" + str(order["id"]) + " ═══════════════════════════")
        print("  状态: " + str(order["status"]))
        for item in order["items"] {
            print("  " + item["name"] + " × " + str(item["qty"]) + " = ¥" + fmt(item["price"] * item["qty"], 2))
        }
        if order["coupon"] != "" {
            print("  优惠码: " + order["coupon"] + "  小计:¥" + fmt(order["subtotal"], 2))
        }
        print("  实付: ¥" + fmt(order["total"], 2))
    }
}

// ══════════════════════════════════════════════════════════════
// 演示主流程（AI 子代理会调用各模块）
// ══════════════════════════════════════════════════════════════

print("═══════════════════════════════════════════")
print("   Flux 超市购物系统  —  AI 意图能力测试")
print("═══════════════════════════════════════════\n")

// 初始化商品
Catalog._seed()
Promotions._initCoupons()

// 【1】展示商品目录
print("【1】商品目录")
Catalog.listAll()

// 【2】搜索商品
print("\n【2】搜索 '可乐'")
var colas = Catalog.search("可乐")
for p in colas {
    print("  找到: [" + str(p["id"]) + "] " + p["name"] + " ¥" + fmt(p["price"], 2))
}

// 【3】加购物车（测试跨行调用 Bug1 fix）
print("\n【3】加入购物车")
Cart.add(1, 2)   // 可口可乐 × 2
Cart.add(3, 1)   // 农夫山泉 × 1
Cart.add(8, 1)   // 乐事薯片 × 1
Cart.list()

// 【4】查看优惠券
print("\n【4】可用优惠券")
Promotions.listCoupons()

// 【5】结算（不使用优惠券）
print("\n【5】普通结算")
var order1 = Checkout.process()
Checkout.printOrder(order1)

// 【6】再次购物 + 优惠码
print("\n【6】再次购物 + SAVE10")
Cart.add(4, 2)   // 伊利牛奶 × 2
Cart.add(7, 3)   // 旺旺雪饼 × 3
Cart.list()

var order2 = Checkout.process(.coupon: "SAVE10")
Checkout.printOrder(order2)

// 【7】超卖保护
print("\n【7】超卖保护测试")
Cart.add(6, 1)   // 好利来蛋糕

exception _tryAddToCart { "超卖拦截" }
default _tryAddToCart { false }

func _tryAddToCart(productId, qty) {
    return Cart.add(productId, qty)
}

var bigAdd = _tryAddToCart(6, 9999)
if bigAdd == false {
    print("  ✓ 超卖保护生效（default 静默捕获）")
}

// 【8】枚举名称展示（Bug 2 fix 验证）
print("\n【8】枚举名称验证")
print("  订单1状态: " + str(order1["status"]))   // 应显示 Confirmed 而非数字
print("  订单2状态: " + str(order2["status"]))

// 【9】货币格式（fmt 两位小数）
print("\n【9】金额格式验证")
print("  当前购物车合计: ¥" + fmt(Cart.total(), 2))
print("  订单2实付: ¥" + fmt(order2["total"], 2))

print("\n✅ 超市系统演示完成")
print("\n── Specify 意图声明 ──────────────────────────")
print("search 意图:   " + Specify.intent(searchSpec))
print("addToCart 意图: " + Specify.intent(addToCartSpec))
print("checkout 意图:  " + Specify.intent(checkoutSpec))
print("listCart 意图:  " + Specify.intent(listCartSpec))
