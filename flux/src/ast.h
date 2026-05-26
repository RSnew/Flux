#pragma once
#include <string>
#include <vector>
#include <memory>

// ── 基类 ──────────────────────────────────────────────────
struct ASTNode { virtual ~ASTNode() = default; };
using NodePtr = std::unique_ptr<ASTNode>;

// ── 表达式节点 ────────────────────────────────────────────
struct NumberLit : ASTNode {
    double value;
    explicit NumberLit(double v) : value(v) {}
};

struct StringLit : ASTNode {
    std::string value;
    explicit StringLit(std::string v) : value(std::move(v)) {}
};

struct BoolLit : ASTNode {
    bool value;
    explicit BoolLit(bool v) : value(v) {}
};

struct NilLit : ASTNode {};

struct Identifier : ASTNode {
    std::string name;
    explicit Identifier(std::string n) : name(std::move(n)) {}
};

struct BinaryExpr : ASTNode {
    std::string op;
    NodePtr     left, right;
    BinaryExpr(std::string op, NodePtr l, NodePtr r)
        : op(std::move(op)), left(std::move(l)), right(std::move(r)) {}
};

struct UnaryExpr : ASTNode {
    std::string op;
    NodePtr     operand;
    UnaryExpr(std::string op, NodePtr o)
        : op(std::move(op)), operand(std::move(o)) {}
};

struct TernaryExpr : ASTNode {
    NodePtr condition, trueExpr, falseExpr;
    TernaryExpr(NodePtr c, NodePtr t, NodePtr f)
        : condition(std::move(c)), trueExpr(std::move(t)), falseExpr(std::move(f)) {}
};

struct CallExpr : ASTNode {
    std::string          name;
    std::vector<NodePtr> args;
    // 具名参数：.paramName: value（用于带默认值的命名参数调用）
    std::vector<std::pair<std::string, NodePtr>> namedArgs;
    CallExpr(std::string n, std::vector<NodePtr> a)
        : name(std::move(n)), args(std::move(a)) {}
};

// ── 语句节点 ──────────────────────────────────────────────
struct VarDecl : ASTNode {
    bool        isInterface   = false;  // var S: interface = { ... }
    std::string name;
    std::string typeAnnotation; // 可选，如 "Int" "String"
    NodePtr     initializer;
    VarDecl(std::string n, std::string ta, NodePtr init,
            bool iface = false)
        : isInterface(iface)
        , name(std::move(n))
        , typeAnnotation(std::move(ta)), initializer(std::move(init)) {}
};

// ── lock TypeName varName { expr }（交互锁变量，AI 保护）──────────
// 状态机运行期间任何对该变量的赋值均被拒绝。
// 必须停机（--stopped 模式）才可修改。热重载保留旧值。
struct LockVarDecl : ASTNode {
    std::string name;
    std::string typeAnnotation; // 类型注解（可选）
    NodePtr     initializer;
    LockVarDecl(std::string n, std::string ta, NodePtr init)
        : name(std::move(n)), typeAnnotation(std::move(ta)), initializer(std::move(init)) {}
};

// ── conf MAX = 100（常量声明，运行时只读）──────────────────
struct ConfDecl : ASTNode {
    std::string name;
    std::string typeAnnotation;
    NodePtr     initializer;
    ConfDecl(std::string n, std::string ta, NodePtr init)
        : name(std::move(n)), typeAnnotation(std::move(ta)), initializer(std::move(init)) {}
};

struct Assign : ASTNode {
    std::string name;
    NodePtr     value;
    Assign(std::string n, NodePtr v)
        : name(std::move(n)), value(std::move(v)) {}
};

struct ReturnStmt : ASTNode {
    NodePtr value;
    explicit ReturnStmt(NodePtr v) : value(std::move(v)) {}
};

struct IfStmt : ASTNode {
    NodePtr              condition;
    std::vector<NodePtr> thenBlock;
    std::vector<NodePtr> elseBlock;
    IfStmt(NodePtr cond, std::vector<NodePtr> th, std::vector<NodePtr> el)
        : condition(std::move(cond)), thenBlock(std::move(th)), elseBlock(std::move(el)) {}
};

struct WhileStmt : ASTNode {
    NodePtr              condition;
    std::vector<NodePtr> body;
    WhileStmt(NodePtr cond, std::vector<NodePtr> b)
        : condition(std::move(cond)), body(std::move(b)) {}
};

struct BreakStmt : ASTNode {};
struct ContinueStmt : ASTNode {};

struct ExprStmt : ASTNode {
    NodePtr expr;
    explicit ExprStmt(NodePtr e) : expr(std::move(e)) {}
};

// ── 顶层节点 ──────────────────────────────────────────────
struct Param {
    std::string name;
    std::string type; // 暂时存为字符串，类型系统后续扩展
    NodePtr defaultValue; // .name: default 语法的默认值（仅在原 FnDecl 中有效，可为 null）

    Param() = default;
    Param(Param&&) = default;
    Param& operator=(Param&&) = default;
    // 复制时只拷贝 name/type，不转移 defaultValue（unique_ptr 不可复制）
    // 调用方通过原始 FnDecl* 访问默认值即可
    Param(const Param& o) : name(o.name), type(o.type) {}
    Param& operator=(const Param& o) {
        name = o.name; type = o.type; defaultValue = nullptr; return *this;
    }
};

struct FnDecl : ASTNode {
    std::string          name;
    std::vector<Param>   params;
    std::string          returnType;
    std::vector<NodePtr> body;
    // 合约（Design by Contract）
    std::vector<NodePtr> preconditions_;   // requires { ... }
    std::vector<NodePtr> postconditions_;  // ensures { ... }
    // @sanitize — taint clearing (APC Phase 2)
    bool isSanitize = false;
    FnDecl(std::string n, std::vector<Param> p, std::string rt, std::vector<NodePtr> b)
        : name(std::move(n)), params(std::move(p)), returnType(std::move(rt)), body(std::move(b)) {}
};

struct Program : ASTNode {
    std::vector<NodePtr> statements;
};

// ── persistent { name: defaultValue, ... } ───────────────
struct PersistentField {
    std::string name;
    NodePtr     defaultValue;   // 仅首次运行时使用
};

struct PersistentBlock : ASTNode {
    std::vector<PersistentField> fields;
};

// ── state.fieldName（读取持久状态）────────────────────────
struct StateAccess : ASTNode {
    std::string field;
    explicit StateAccess(std::string f) : field(std::move(f)) {}
};

// ── state.fieldName = value（写入持久状态）────────────────
struct StateAssign : ASTNode {
    std::string field;
    NodePtr     value;
    StateAssign(std::string f, NodePtr v)
        : field(std::move(f)), value(std::move(v)) {}
};

// ── 监督策略 ──────────────────────────────────────────────
enum class RestartPolicy {
    None,       // 无监督（默认）
    Always,     // 崩溃后总是重启
    Never,      // 崩溃后停止，不重启
};

// ── @threadpool(name: "io-pool", size: 4) 声明 ───────────
struct ThreadPoolDecl : ASTNode {
    std::string name;   // pool 名称
    int         size;   // worker 线程数
    explicit ThreadPoolDecl(std::string n, int s) : name(std::move(n)), size(s) {}
};

// ── @requires 能力声明（APC — Agent Permission Contract）───
struct CapabilityDecl {
    std::string module;      // "File" / "Http" / "Asm" / "Env" / "Net"
    std::string permission;  // "read" / "write" / "none" / "all" / "allow"
    std::string scope;       // "/tmp/**" or empty
};

// ── module MyModule { ... } ───────────────────────────────
// 可附加 @concurrent(pool: ..., queue: ..., overflow: ...)
struct ModuleDecl : ASTNode {
    std::string          name;
    std::vector<NodePtr> body;
    RestartPolicy        restartPolicy = RestartPolicy::None;
    int                  maxRetries    = 3;
    // @concurrent 注解（空 poolName = 无绑定）
    std::string          poolName;
    int                  poolQueue    = 100;
    std::string          poolOverflow = "block";   // "block" | "drop" | "error"
    // @requires 能力声明（APC）
    std::vector<CapabilityDecl> capabilities;

    ModuleDecl(std::string n, std::vector<NodePtr> b,
               RestartPolicy rp = RestartPolicy::None, int mr = 3,
               std::string pn = "", int pq = 100, std::string po = "block",
               std::vector<CapabilityDecl> caps = {})
        : name(std::move(n)), body(std::move(b))
        , restartPolicy(rp), maxRetries(mr)
        , poolName(std::move(pn)), poolQueue(pq), poolOverflow(std::move(po))
        , capabilities(std::move(caps)) {}
};

// ── ModuleName.functionName(args) ─────────────────────────
struct ModuleCall : ASTNode {
    std::string          module;
    std::string          fn;
    std::vector<NodePtr> args;
    // 具名参数：.paramName: value
    std::vector<std::pair<std::string, NodePtr>> namedArgs;
    ModuleCall(std::string m, std::string f, std::vector<NodePtr> a)
        : module(std::move(m)), fn(std::move(f)), args(std::move(a)) {}
};

// ── migrate { field: value, ... } ────────────────────────
// 当 persistent 新增字段时，必须提供此块，否则热更新被阻断
struct MigrateField {
    std::string name;
    NodePtr     value;
};

struct MigrateBlock : ASTNode {
    std::vector<MigrateField> fields;
};

// ── [1, 2, 3] 数组字面量 ─────────────────────────────────
struct ArrayLit : ASTNode {
    std::vector<NodePtr> elements;
    explicit ArrayLit(std::vector<NodePtr> elems)
        : elements(std::move(elems)) {}
};

// ── arr[i] 下标访问 ──────────────────────────────────────
struct IndexExpr : ASTNode {
    NodePtr object;
    NodePtr index;
    IndexExpr(NodePtr obj, NodePtr idx)
        : object(std::move(obj)), index(std::move(idx)) {}
};

// ── arr[i] = value 下标赋值 ──────────────────────────────
struct IndexAssign : ASTNode {
    NodePtr object;
    NodePtr index;
    NodePtr value;
    IndexAssign(NodePtr obj, NodePtr idx, NodePtr val)
        : object(std::move(obj)), index(std::move(idx)), value(std::move(val)) {}
};

// ── obj.field = value 字段赋值（struct 方法内 self.x = ...）──
struct FieldAssign : ASTNode {
    NodePtr     object;   // 对象表达式（通常是 Identifier "self"）
    std::string field;    // 字段名
    NodePtr     value;
    FieldAssign(NodePtr obj, std::string f, NodePtr val)
        : object(std::move(obj)), field(std::move(f)), value(std::move(val)) {}
};

// ── arr.push(x) / arr.len() 方法调用 ────────────────────
struct MethodCall : ASTNode {
    NodePtr              object;
    std::string          method;
    std::vector<NodePtr> args;
    MethodCall(NodePtr obj, std::string m, std::vector<NodePtr> a)
        : object(std::move(obj)), method(std::move(m)), args(std::move(a)) {}
};

// ── for item in collection { } ───────────────────────────
struct ForIn : ASTNode {
    std::string          var;       // 迭代变量名
    NodePtr              iterable;  // 被迭代的表达式
    std::vector<NodePtr> body;
    ForIn(std::string v, NodePtr it, std::vector<NodePtr> b)
        : var(std::move(v)), iterable(std::move(it)), body(std::move(b)) {}
};

// ── Module.fn.async(args) — 跨 pool 异步调用（Feature K v2）
struct AsyncCall : ASTNode {
    std::string          module;  // 目标模块名
    std::string          fn;      // 函数名
    std::vector<NodePtr> args;    // 实参
    AsyncCall(std::string mod, std::string f, std::vector<NodePtr> a)
        : module(std::move(mod)), fn(std::move(f)), args(std::move(a)) {}
};

// ── async call(args) — 返回 Future 值（Feature K 向后兼容）
struct AsyncExpr : ASTNode {
    NodePtr call;   // CallExpr 或 ModuleCall（被异步执行的调用）
    explicit AsyncExpr(NodePtr c) : call(std::move(c)) {}
};

// ── await future — 等待 Future 完成，返回实际值 ───────────
struct AwaitExpr : ASTNode {
    NodePtr expr;   // Future 类型的表达式
    explicit AwaitExpr(NodePtr e) : expr(std::move(e)) {}
};

// ── spawn { ... } — 后台执行（fire-and-forget）───────────
struct SpawnStmt : ASTNode {
    std::vector<NodePtr> body;
    explicit SpawnStmt(std::vector<NodePtr> b) : body(std::move(b)) {}
};

// ══════════════════════════════════════════════════════════
// Spec v1.0 新节点
// ══════════════════════════════════════════════════════════

// ── 结构体字段定义 { x: 0 } ──────────────────────────────
struct StructFieldDef {
    std::string name;
    NodePtr     defaultValue;  // 可为 null（无默认值）
};

// ── 结构体方法定义 { func distance() { ... } } ────────────
struct StructMethodDef {
    std::string          name;
    std::vector<Param>   params;
    std::string          returnType;
    std::vector<NodePtr> body;
};

// ── 结构体字面量 { field: val, ..., func method() {} } ────
// interfaceName 不为空 → var Circle = Shape { ... }（实现接口）
struct StructLit : ASTNode {
    std::string                  interfaceName;  // 实现的接口名，"" = 匿名
    std::vector<StructFieldDef>  fields;
    std::vector<StructMethodDef> methods;
};

// ── 接口方法签名（只有名称和参数，无函数体）────────────────
struct InterfaceMethodSig {
    std::string        name;
    std::vector<Param> params;
    std::string        returnType;
};

// ── 接口字面量 { func area() func perimeter() } ──────────
struct InterfaceLit : ASTNode {
    std::string                      name;  // 保存到变量的名称（后填充）
    std::vector<InterfaceMethodSig>  methods;
};

// ── 结构体具名参数构造 Point(x: 3, y: 4) ──────────────────
struct StructFieldInit {
    std::string name;
    NodePtr     value;
};

struct StructCreate : ASTNode {
    std::string                   typeName;
    std::vector<StructFieldInit>  fields;
};

// ── 区间范围 [1, 5] / [1, 5) ─────────────────────────────
struct IntervalRange : ASTNode {
    NodePtr start, end;
    bool    inclusive;  // true = [a,b]（闭区间），false = [a,b)（半开区间）
    IntervalRange(NodePtr s, NodePtr e, bool inc)
        : start(std::move(s)), end(std::move(e)), inclusive(inc) {}
};

// ── 匿名函数表达式 func(params) { body } ─────────────────
struct FuncExpr : ASTNode {
    std::vector<Param>   params;
    std::string          returnType;
    std::vector<NodePtr> body;
    FuncExpr(std::vector<Param> p, std::string rt, std::vector<NodePtr> b)
        : params(std::move(p)), returnType(std::move(rt)), body(std::move(b)) {}
};

// ── exception 错误描述 ────────────────────────────────────
// 顶层：exception divide { "描述" }   target = "divide"
// 方法：exception Point:move { "描述" } target = "Point:move"
// 内联：exception { "描述" }           target = ""（函数体内部）
struct ExceptionDecl : ASTNode {
    std::string              target;    // "" = 内联, "func" = 全局, "Type:method" = 方法
    std::vector<std::string> messages;
};

// ══════════════════════════════════════════════════════════
// Phase 5-7 新节点
// ══════════════════════════════════════════════════════════

// ── @profile 装饰的函数声明 ─────────────────────────────
struct ProfiledFnDecl : ASTNode {
    NodePtr fnDecl;   // 包装的 FnDecl
    explicit ProfiledFnDecl(NodePtr fn) : fnDecl(std::move(fn)) {}
};

// ── @platform(target) 声明 ──────────────────────────────
struct PlatformDecl : ASTNode {
    std::string target;     // "arm64" | "riscv64" | "esp32" | "generic" ...
    std::vector<NodePtr> body;
    PlatformDecl(std::string t, std::vector<NodePtr> b)
        : target(std::move(t)), body(std::move(b)) {}
};

// ── enum 枚举定义 ───────────────────────────────────────
// enum Color { Red, Green, Blue }
// enum Status { Ok = 0, Error = 1 }
struct EnumVariant {
    std::string name;
    NodePtr     value;    // 可为 null（自动递增）
};

struct EnumDecl : ASTNode {
    std::string name;
    std::vector<EnumVariant> variants;
};

// ── append 扩展 ─────────────────────────────────────────
// append Array { func sum() { ... } }
struct AppendDecl : ASTNode {
    std::string typeName;       // 被扩展的类型名
    std::vector<StructMethodDef> methods;
};

// ── alloc(size) 表达式 ──────────────────────────────────
struct AllocExpr : ASTNode {
    NodePtr size;
    explicit AllocExpr(NodePtr s) : size(std::move(s)) {}
};

// ── free(ptr) 语句（已废弃，由 del 替代）─────────────────
struct FreeStmt : ASTNode {
    NodePtr ptr;
    explicit FreeStmt(NodePtr p) : ptr(std::move(p)) {}
};

// ── del 统一删除/释放语句 ─────────────────────────────────
// del ptr         → Addr 类型：释放内存（等价于 free）
// del arr[i]      → Array 类型：删除第 i 个元素
// del map[key]    → Map 类型：删除键值对
struct DelStmt : ASTNode {
    NodePtr target;    // 简单表达式（Addr 释放）或 IndexExpr（数组/Map 删除）
    explicit DelStmt(NodePtr t) : target(std::move(t)) {}
};

// ── asm { "指令" } 内联汇编 ─────────────────────────────
struct AsmBlock : ASTNode {
    std::vector<std::string> instructions;
};

// ── default { value } 语句级默认值返回 ──────────────────
// 写在 if 条件分支中，与 exception {} 配合使用
// 语义：评估块中最后一个表达式，作为函数返回值
struct DefaultStmt : ASTNode {
    std::vector<NodePtr> body;   // 默认值块
    explicit DefaultStmt(std::vector<NodePtr> b) : body(std::move(b)) {}
};

// ── default funcName { value } 全局默认值声明 ───────────
// 写在函数外面，为函数附加默认返回值
// 函数出错时自动返回此默认值而非 panic
struct DefaultDecl : ASTNode {
    std::string          target;  // 函数名 或 "Type:method"
    std::vector<NodePtr> body;    // 默认值块
    DefaultDecl(std::string t, std::vector<NodePtr> b)
        : target(std::move(t)), body(std::move(b)) {}
};

// ── test 测试覆盖声明 ────────────────────────────────────
// test func add(a, b) { ... }  → 替换已有的 add 函数
// test var x = 99              → 替换已有的 x 变量
// --no-test 模式下自动跳过所有 TestDecl
struct TestDecl : ASTNode {
    NodePtr inner;   // 被包装的声明（FnDecl / VarDecl）
    explicit TestDecl(NodePtr n) : inner(std::move(n)) {}
};

// ── bench 基准测试声明 ─────────────────────────────────────
// bench func bench_name() { ... }  → 基准测试函数（仅 flux bench 时执行）
struct BenchDecl : ASTNode {
    NodePtr inner;   // 被包装的 FnDecl
    explicit BenchDecl(NodePtr n) : inner(std::move(n)) {}
};

// ══════════════════════════════════════════════════════════
// 规格声明节点 (specify)
// ══════════════════════════════════════════════════════════

// ── Specify 字段定义（intent / input / output / constraints / examples）──
struct SpecifyFieldDef {
    std::string key;       // "intent" / "input" / "output" / "constraints" / "examples"
    NodePtr     value;     // 表达式值
};

// ── specify { intent: "...", input: {...}, output: Type, constraints: [...], examples: [...] }
// 规格声明：向工具暴露意图、约束和示例
struct SpecifyDecl : ASTNode {
    std::string                   name;    // 变量名（来自 var name = specify { ... }）
    std::vector<SpecifyFieldDef>  fields;  // 元数据字段
    SpecifyDecl(std::string n, std::vector<SpecifyFieldDef> f)
        : name(std::move(n)), fields(std::move(f)) {}
};

// 注：合约（requires/ensures）直接嵌入 FnDecl 的 preconditions_/postconditions_ 字段
