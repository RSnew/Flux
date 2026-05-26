#include "interpreter.h"
#include "profiler.h"
#include <iostream>
#include <sstream>
#include <iomanip>
#include <cmath>
#include <cstdlib>
#include <algorithm>
#if defined(__x86_64__) && defined(__GNUC__)
#include <sys/mman.h>   // mmap, munmap
#include <unistd.h>     // write, close, unlink
#endif

// ── ChanVal 方法实现 ──────────────────────────────────────
// 锁顺序约束：先释放 GIL，再持有 channel 锁。
// 不允许同时持有 GIL + channel 锁（防止死锁）。

bool ChanVal::send(Value v) {
    GILRelease release;                          // 先释放 GIL
    std::unique_lock<std::mutex> lk(mu);         // 再持有 channel 锁
    if (cap > 0) {                               // 有界通道满时等待
        cv_send.wait(lk, [this] {
            return q.size() < cap || closed_;
        });
    }
    if (closed_) return false;
    q.push_back(std::move(v));
    cv_recv.notify_one();
    return true;
    // 析构顺序：lk 先释放，再 GILRelease 恢复 GIL（无死锁）
}

std::optional<Value> ChanVal::recv() {
    GILRelease release;                          // 先释放 GIL
    std::unique_lock<std::mutex> lk(mu);         // 再持有 channel 锁
    cv_recv.wait(lk, [this] {
        return !q.empty() || closed_;
    });
    if (q.empty()) return std::nullopt;          // 通道已关闭且空
    Value v = std::move(q.front());
    q.pop_front();
    cv_send.notify_one();
    return v;
}

std::optional<Value> ChanVal::tryRecv() {
    std::unique_lock<std::mutex> lk(mu);
    if (q.empty()) return std::nullopt;
    Value v = std::move(q.front());
    q.pop_front();
    cv_send.notify_one();
    return v;
}

void ChanVal::close() {
    std::unique_lock<std::mutex> lk(mu);
    closed_ = true;
    cv_recv.notify_all();
    cv_send.notify_all();
}

// ── Specify toString（在 SpecifyTypeInfo 完整定义之后）──────────────
std::string Value::toStringSpecify() const {
    if (specify) return "<Specify:" + specify->name + " intent=\"" + specify->intent + "\">";
    return "<Specify>";
}

// ── StructInst toString（在 StructInstInfo 完整定义之后）──────────
std::string Value::toStringFull() const {
    if (!structInst) return "<StructInst>";
    std::string s = "{";
    bool first = true;
    for (auto& [k, v] : structInst->fields) {
        if (!first) s += ", ";
        s += k + ": " + v.toString();
        first = false;
    }
    return s + "}";
}

// ── 构造 & 析构 ───────────────────────────────────────────
Interpreter::Interpreter() {
    globalEnv_ = std::make_shared<Environment>();
    registerBuiltins();
    registerStdlib();
}

// 等待所有 async/spawn 任务完成，防止悬空引用
Interpreter::~Interpreter() {
    // 通知所有线程池停止（pool 析构会 join workers）
    pools_.clear();
    for (auto& f : pendingTasks_) {
        if (f.valid()) {
            GILRelease release;
            try { f.wait(); } catch (...) {}
        }
    }
}

Value Interpreter::evalExpression(ASTNode* node) {
    return evalNode(node, globalEnv_);
}

// 获取模块绑定的线程池（nullptr = 无绑定或 pool 未声明）
ThreadPool* Interpreter::getModulePool(const std::string& moduleName) {
    auto it = modulePools_.find(moduleName);
    if (it == modulePools_.end()) return nullptr;
    auto pit = pools_.find(it->second);
    if (pit == pools_.end()) return nullptr;
    return pit->second.get();
}

void Interpreter::registerBuiltins() {
    registerBuiltin("print", [](std::vector<Value> args) -> Value {
        for (size_t i = 0; i < args.size(); i++) {
            if (i > 0) std::cout << " ";
            std::cout << args[i].toString();
        }
        std::cout << "\n";
        return Value::Nil();
    });
    registerBuiltin("str", [](std::vector<Value> args) -> Value {
        return args.empty() ? Value::Str("") : Value::Str(args[0].toString());
    });
    registerBuiltin("num", [](std::vector<Value> args) -> Value {
        if (args.empty()) return Value::Num(0);
        if (args[0].type == Value::Type::Number) return args[0];
        try { return Value::Num(std::stod(args[0].string)); } catch (...) { return Value::Num(0); }
    });
    registerBuiltin("sqrt", [](std::vector<Value> args) -> Value {
        if (args.empty() || args[0].type != Value::Type::Number) return Value::Num(0);
        return Value::Num(std::sqrt(args[0].number));
    });
    registerBuiltin("panic", [](std::vector<Value> args) -> Value {
        std::string msg = args.empty() ? "explicit panic" : args[0].toString();
        throw PanicSignal{msg};
        return Value::Nil();
    });
    registerBuiltin("assert", [](std::vector<Value> args) -> Value {
        if (args.empty() || !args[0].isTruthy()) {
            std::string msg = args.size() > 1 ? args[1].toString() : "assertion failed";
            throw PanicSignal{msg};
        }
        return Value::Nil();
    });
    // range(n) → [0, 1, ..., n-1],  range(start, end) → [start, ..., end-1]
    registerBuiltin("range", [](std::vector<Value> args) -> Value {
        if (args.empty() || args[0].type != Value::Type::Number)
            return Value::Array();
        auto arr = std::make_shared<std::vector<Value>>();
        if (args.size() >= 2 && args[1].type == Value::Type::Number) {
            int start = (int)args[0].number;
            int end   = (int)args[1].number;
            for (int i = start; i < end; i++) arr->push_back(Value::Num(i));
        } else {
            int n = (int)args[0].number;
            for (int i = 0; i < n; i++) arr->push_back(Value::Num(i));
        }
        return Value::Arr(arr);
    });
    // len(x) → number (string/array/map length)
    registerBuiltin("len", [](std::vector<Value> args) -> Value {
        if (args.empty()) return Value::Num(0);
        if (args[0].type == Value::Type::String)
            return Value::Num((double)args[0].string.size());
        if (args[0].type == Value::Type::Array && args[0].array)
            return Value::Num((double)args[0].array->size());
        if (args[0].type == Value::Type::Map && args[0].map)
            return Value::Num((double)args[0].map->size());
        return Value::Num(0);
    });
    registerBuiltin("type", [](std::vector<Value> args) -> Value {
        if (args.empty()) return Value::Str("null");
        switch (args[0].type) {
            case Value::Type::Number: return Value::Str("Number");
            case Value::Type::String: return Value::Str("String");
            case Value::Type::Bool:   return Value::Str("Bool");
            case Value::Type::Array:  return Value::Str("Array");
            case Value::Type::Map:    return Value::Str("Map");
            case Value::Type::Addr:   return Value::Str("Addr");
            case Value::Type::Specify: return Value::Str("Specify");
            default:                  return Value::Str("Nil");
        }
    });
    // Map() → 创建空 Map
    registerBuiltin("Map", [](std::vector<Value>) -> Value {
        return Value::MapVal();
    });

    // fmt(n, digits) → String — 货币/固定小数位格式化，toFixed 语义
    // fmt(9.0, 2) → "9.00"   fmt(44.82, 2) → "44.82"
    registerBuiltin("fmt", [](std::vector<Value> args) -> Value {
        if (args.empty() || args[0].type != Value::Type::Number)
            throw std::runtime_error("fmt(n, digits) — 第一个参数必须是 Number");
        int digits = 2;
        if (args.size() >= 2 && args[1].type == Value::Type::Number)
            digits = std::max(0, (int)args[1].number);
        std::ostringstream oss;
        oss << std::fixed << std::setprecision(digits) << args[0].number;
        return Value::Str(oss.str());
    });

    // struct(s) — 迭代结构体字段名（Spec v1.0）
    registerBuiltin("struct", [](std::vector<Value> args) -> Value {
        if (args.empty()) throw std::runtime_error("struct() requires one argument");
        auto& v = args[0];
        if (v.type == Value::Type::StructInst && v.structInst) {
            auto arr = std::make_shared<std::vector<Value>>();
            for (auto& f : v.structInst->type->fields)
                arr->push_back(Value::Str(f.name));
            return Value::Arr(arr);
        }
        throw std::runtime_error("struct() requires a struct instance");
    });

    // __func_iter__(s) — 迭代结构体方法名 via func(s) syntax（Spec v1.0）
    registerBuiltin("__func_iter__", [](std::vector<Value> args) -> Value {
        if (args.empty()) throw std::runtime_error("func() requires one argument");
        auto& v = args[0];
        if (v.type == Value::Type::StructInst && v.structInst) {
            auto arr = std::make_shared<std::vector<Value>>();
            for (auto& m : v.structInst->type->methods)
                arr->push_back(Value::Str(m.name));
            return Value::Arr(arr);
        }
        throw std::runtime_error("func() requires a struct instance");
    });
}

void Interpreter::registerBuiltin(const std::string& name, BuiltinFn fn) {
    builtins_[name] = std::move(fn);
}

void Interpreter::registerStdlibModule(const std::string& name,
                                        std::unordered_map<std::string, StdlibFn> fns) {
    stdlibModules_[name] = std::move(fns);
}

// ── VM 模式初始化（仅注册，不执行普通语句）────────────────
void Interpreter::initProgram(Program* program) {
    globalEnv_ = std::make_shared<Environment>();
    functions_.clear();

    // 第一遍：注册全局函数 + 初始化 persistent
    for (auto& stmt : program->statements) {
        if (auto* fn = dynamic_cast<FnDecl*>(stmt.get())) {
            functions_[fn->name] = fn;
        } else if (auto* pb = dynamic_cast<PersistentBlock*>(stmt.get())) {
            for (auto& field : pb->fields) {
                if (!persistentStore_.count(field.name)) {
                    persistentStore_[field.name] =
                        field.defaultValue
                            ? evalNode(field.defaultValue.get(), globalEnv_)
                            : Value::Nil();
                }
            }
        }
    }

    // 第二遍：执行模块声明（模块仍用树遍历解释器）
    for (auto& stmt : program->statements) {
        if (auto* md = dynamic_cast<ModuleDecl*>(stmt.get())) {
            try { executeModule(md, globalEnv_); }
            catch (ReturnSignal&) {}
        }
    }
}

// ── 主执行入口 ────────────────────────────────────────────
void Interpreter::execute(Program* program) {
    // 热更新：重建全局环境（普通变量重置），持久化存储保留
    globalEnv_ = std::make_shared<Environment>();

    // 第一遍：注册全局函数 + 初始化全局 persistent
    functions_.clear();
    for (auto& stmt : program->statements) {
        if (auto* pfn = dynamic_cast<ProfiledFnDecl*>(stmt.get())) {
            auto* fn = dynamic_cast<FnDecl*>(pfn->fnDecl.get());
            if (fn) {
                functions_[fn->name] = fn;
                Profiler::instance().markFunction(fn->name);
            }
        } else if (auto* fn = dynamic_cast<FnDecl*>(stmt.get())) {
            functions_[fn->name] = fn;
        } else if (auto* td = dynamic_cast<TestDecl*>(stmt.get())) {
            // test func: 在非 --no-test 模式下覆盖已有函数
            if (!noTest_) {
                if (auto* fn = dynamic_cast<FnDecl*>(td->inner.get())) {
                    functions_[fn->name] = fn;
                }
            }
        } else if (dynamic_cast<BenchDecl*>(stmt.get())) {
            // bench func: 仅在 flux bench 模式下使用，普通执行时跳过
        } else if (auto* pb = dynamic_cast<PersistentBlock*>(stmt.get())) {
            for (auto& field : pb->fields) {
                if (!persistentStore_.count(field.name)) {
                    persistentStore_[field.name] =
                        field.defaultValue
                            ? evalNode(field.defaultValue.get(), globalEnv_)
                            : Value::Nil();
                }
            }
        }
    }

    // 第二遍：执行顶层语句（模块声明 + 普通语句）
    for (auto& stmt : program->statements) {
        if (dynamic_cast<FnDecl*>(stmt.get()))          continue;
        if (dynamic_cast<ProfiledFnDecl*>(stmt.get()))  continue;
        if (dynamic_cast<PersistentBlock*>(stmt.get())) continue;
        if (dynamic_cast<BenchDecl*>(stmt.get()))       continue;  // bench: 跳过
        // test 包装的函数已在第一遍处理，跳过含 FnDecl 的 TestDecl
        if (auto* td = dynamic_cast<TestDecl*>(stmt.get())) {
            if (noTest_) continue;  // --no-test: 跳过所有 test 声明
            if (dynamic_cast<FnDecl*>(td->inner.get())) continue;  // 函数已注册
        }
        try {
            evalNode(stmt.get(), globalEnv_);
        } catch (ReturnSignal&) {
        } catch (PanicSignal& p) {
            throw std::runtime_error(p.message);
        }
    }

    // 输出 @profile 性能报告
    Profiler::instance().report();
}

// ── REPL 增量执行（保留 globalEnv_ + functions_）──────────
// 不重置环境：变量和函数定义在 REPL 会话中持续积累。
void Interpreter::executeRepl(Program* program) {
    // 第一遍：仅注册新函数 + 初始化尚未存在的 persistent 字段
    for (auto& stmt : program->statements) {
        if (auto* fn = dynamic_cast<FnDecl*>(stmt.get())) {
            functions_[fn->name] = fn;  // REPL: 立即覆盖（交互模式无需灰度切换）
        } else if (auto* pb = dynamic_cast<PersistentBlock*>(stmt.get())) {
            for (auto& field : pb->fields) {
                if (!persistentStore_.count(field.name)) {
                    persistentStore_[field.name] =
                        field.defaultValue
                            ? evalNode(field.defaultValue.get(), globalEnv_)
                            : Value::Nil();
                }
            }
        }
    }
    // 第二遍：执行非声明语句
    for (auto& stmt : program->statements) {
        if (dynamic_cast<FnDecl*>(stmt.get()))          continue;
        if (dynamic_cast<PersistentBlock*>(stmt.get())) continue;
        try {
            evalNode(stmt.get(), globalEnv_);
        } catch (ReturnSignal&) {
        } catch (PanicSignal& p) {
            throw std::runtime_error(p.message);
        }
    }
}

// ── 模块执行（含迁移检测）────────────────────────────────
void Interpreter::executeModule(ModuleDecl* decl, std::shared_ptr<Environment> env) {
    auto& mod = modules_[decl->name];
    mod.name          = decl->name;
    mod.restartPolicy = decl->restartPolicy;
    mod.maxRetries    = decl->maxRetries;
    mod.decl          = decl;   // 保存 AST 指针供重启使用
    mod.functions.clear();

    // APC Phase 2: enable taint tracking when modules declare capabilities
    if (!decl->capabilities.empty()) {
        taintTracker_.enable();
    }

    // @concurrent 绑定：注册 module → pool 映射
    if (!decl->poolName.empty()) {
        modulePools_[decl->name] = decl->poolName;
    }

    // ── 收集本次声明的 persistent 字段 ──
    std::vector<PersistentField*> persistFields;
    MigrateBlock*                 migrateBlock = nullptr;

    for (auto& item : decl->body) {
        if (auto* pb = dynamic_cast<PersistentBlock*>(item.get()))
            for (auto& f : pb->fields) persistFields.push_back(&f);
        if (auto* mb = dynamic_cast<MigrateBlock*>(item.get()))
            migrateBlock = mb;
        if (auto* fn = dynamic_cast<FnDecl*>(item.get()))
            mod.functions[fn->name] = fn;
    }

    // ── 检测新增字段（只在热更新时检测，首次运行直接初始化）──
    // 判断依据：persistentStore 中已有任意字段 = 曾经运行过
    bool isHotReload = !mod.persistentStore.empty() || !mod.knownFields.empty();

    std::vector<std::string> newFields;
    if (isHotReload) {
        for (auto* f : persistFields) {
            if (!mod.knownFields.count(f->name))
                newFields.push_back(f->name);
        }
    }

    if (!newFields.empty()) {
        // ── 这是一次有结构变更的热更新 ──

        // 构建 migrate 提供的字段集合
        std::unordered_map<std::string, NodePtr*> migrateValues;
        if (migrateBlock) {
            for (auto& mf : migrateBlock->fields)
                migrateValues[mf.name] = &mf.value;
        }

        // 检查是否所有新字段都被 migrate 覆盖
        std::vector<std::string> uncovered;
        for (auto& fname : newFields)
            if (!migrateValues.count(fname))
                uncovered.push_back(fname);

        if (!uncovered.empty()) {
            // ❌ 阻断热更新，给出清晰错误信息
            std::string fieldList;
            for (size_t i = 0; i < uncovered.size(); i++) {
                if (i > 0) fieldList += ", ";
                fieldList += uncovered[i];
            }
            std::string hint = "\n\n  Add to module '" + decl->name + "':\n"
                               "  migrate {\n";
            for (auto& f : uncovered)
                hint += "      " + f + ": <default_value>,\n";
            hint += "  }";

            throw std::runtime_error(
                "\033[1;31m\n"
                "❌ Hot reload blocked! Persistent state schema changed.\n"
                "   Module      : " + decl->name + "\n"
                "   New fields  : [" + fieldList + "]\n"
                "   Problem     : No migrate { } block covers these fields."
                "\033[0m" + hint
            );
        }

        // ✅ migrate 覆盖完整，执行迁移：写入新字段的默认值
        auto migrateEnv = std::make_shared<Environment>(env);
        for (auto& fname : newFields) {
            Value val = evalNode((*migrateValues[fname]).get(), migrateEnv, &mod);
            mod.persistentStore[fname] = val;
            mod.knownFields.insert(fname);

            std::cout << "\033[32m"
                      << "   ✓ migrate: " << decl->name
                      << ".state." << fname
                      << " = " << val.toString()
                      << "\033[0m\n";
        }

    } else {
        // ── 无结构变更，正常初始化未知字段（首次运行）──
        for (auto* f : persistFields) {
            if (!mod.persistentStore.count(f->name)) {
                mod.persistentStore[f->name] =
                    f->defaultValue
                        ? evalNode(f->defaultValue.get(), env, &mod)
                        : Value::Nil();
                mod.knownFields.insert(f->name);
            }
        }
    }

    // ── 执行模块顶层语句（初始化逻辑，热更新时重跑）──
    auto modEnv = std::make_shared<Environment>(env);
    for (auto& item : decl->body) {
        if (dynamic_cast<FnDecl*>(item.get()))          continue;
        if (dynamic_cast<PersistentBlock*>(item.get())) continue;
        if (dynamic_cast<MigrateBlock*>(item.get()))    continue;
        try {
            evalNode(item.get(), modEnv, &mod);
        } catch (ReturnSignal&) {}
    }
}

// ── 模块函数调用（含崩溃隔离）────────────────────────────
Value Interpreter::callModuleFunction(const std::string& modName,
                                       const std::string& fnName,
                                       std::vector<Value> args) {
    // ── 标准库模块优先 ──────────────────────────────────
    auto sit = stdlibModules_.find(modName);
    if (sit != stdlibModules_.end()) {
        auto fit = sit->second.find(fnName);
        if (fit == sit->second.end())
            throw std::runtime_error("undefined stdlib function: " + modName + "." + fnName);

        // ── APC Phase 2: Taint sink check (before call) ──
        if (taintTracker_.isEnabled() && TaintTracker::isSink(modName, fnName)) {
            // Collect arg hints for taint checking — check all tainted vars
            // We check the taint registry for any argument that looks tainted
            // by scanning arg string values against known tainted vars
            std::vector<std::string> argVarNames;
            // Check all tracked vars — if any arg string matches a tainted value
            // this is a conservative check: scan all tainted vars
            for (size_t i = 0; i < args.size(); ++i) {
                std::string argKey = "__arg_" + std::to_string(i);
                auto* taint = taintTracker_.getTaint(argKey);
                if (taint) {
                    argVarNames.push_back(argKey);
                }
            }
            taintTracker_.checkSink(modName, fnName, argVarNames);
        }

        // ── Collect arg hints (string values for source analysis) ──
        std::vector<std::string> argHints;
        for (auto& a : args) {
            if (a.type == Value::Type::String) argHints.push_back(a.string);
            else argHints.push_back("");
        }

        Value result = fit->second(std::move(args));

        // ── APC Phase 2: Taint source check (after call) ──
        if (taintTracker_.isEnabled()) {
            auto taintInfo = TaintTracker::checkSource(modName, fnName, argHints);
            if (taintInfo.has_value()) {
                taintTracker_.setReturnTaint(std::move(taintInfo.value()));
            } else {
                taintTracker_.clearReturnTaint();
            }
        }

        return result;
    }

    auto mit = modules_.find(modName);
    if (mit == modules_.end())
        throw std::runtime_error("undefined module: " + modName);

    ModuleRuntime& mod = mit->second;

    // ── 检查模块是否已永久崩溃（.never 策略）──
    if (mod.crashed) {
        std::cerr << "\033[33m"
                  << "⚠️  [" << modName << "] module is crashed and will not restart"
                  << "\033[0m\n";
        return Value::Nil();
    }

    auto fit = mod.functions.find(fnName);
    if (fit == mod.functions.end())
        throw std::runtime_error("undefined function: " + modName + "." + fnName);

    FnDecl* fn = fit->second;
    auto fnEnv = std::make_shared<Environment>(globalEnv_);
    for (size_t i = 0; i < fn->params.size(); i++) {
        Value val;
        if (i < args.size()) {
            val = args[i];
        } else if (fn->params[i].defaultValue) {
            // 使用 .name: default 语法的默认值
            val = evalNode(fn->params[i].defaultValue.get(), globalEnv_, &mod);
        } else {
            val = Value::Nil();
        }
        fnEnv->set(fn->params[i].name, val);
    }

    // ── APC Phase 2: propagate taint from call args to param names ──
    std::optional<TaintInfo> modArgTaint;
    // Save old param taint to restore after call (scope isolation)
    std::vector<std::pair<std::string, std::optional<TaintInfo>>> savedParamTaints;
    if (taintTracker_.isEnabled()) {
        for (size_t i = 0; i < fn->params.size(); ++i) {
            auto& pname = fn->params[i].name;
            // Save current taint for this param name
            auto* existing = taintTracker_.getTaint(pname);
            savedParamTaints.push_back({pname, existing ? std::optional<TaintInfo>(*existing) : std::nullopt});

            std::string argKey = "__arg_" + std::to_string(i);
            auto* taint = taintTracker_.getTaint(argKey);
            if (taint) {
                taintTracker_.markTainted(pname, *taint);
                if (!modArgTaint.has_value()) modArgTaint = *taint;
            } else {
                taintTracker_.clearTaint(pname);
            }
        }
    }

    auto restoreParamTaints = [&]() {
        for (auto& [pname, oldTaint] : savedParamTaints) {
            if (oldTaint.has_value()) taintTracker_.markTainted(pname, oldTaint.value());
            else taintTracker_.clearTaint(pname);
        }
    };

    try {
        for (auto& stmt : fn->body)
            evalNode(stmt.get(), fnEnv, &mod);

        // ── APC Phase 2: propagate taint for implicit nil return ──
        if (taintTracker_.isEnabled() && modArgTaint.has_value()) {
            taintTracker_.setReturnTaint(modArgTaint.value());
        }
        restoreParamTaints();

        return Value::Nil();
    } catch (ReturnSignal& ret) {
        // ── APC Phase 2: propagate taint through return value ──
        if (taintTracker_.isEnabled() && modArgTaint.has_value()) {
            taintTracker_.setReturnTaint(modArgTaint.value());
        }
        restoreParamTaints();
        return ret.value;

    } catch (PanicSignal& p) {
        // ── 模块崩溃，交给监督器处理 ──
        // 非监督模块（None 策略）：静默向上传播，由 default 或顶层捕获并报错
        if (mod.restartPolicy == RestartPolicy::None) {
            restoreParamTaints();
            throw; // 原样抛出 PanicSignal，不打印，让外层 default 处理
        }

        mod.crashCount++;
        std::cerr << "\033[1;31m"
                  << "\n💥 Module '" << modName << "' panicked: " << p.message
                  << "\033[0m\n";
        std::cerr << "\033[90m"
                  << "   crash #" << mod.crashCount
                  << "  policy=" << (mod.restartPolicy == RestartPolicy::Always ? "always" : "never")
                  << "\033[0m\n";

        if (mod.restartPolicy == RestartPolicy::Always) {
            if (mod.crashCount <= mod.maxRetries) {
                std::cerr << "\033[33m"
                          << "🔄 Restarting module '" << modName << "'..."
                          << "\033[0m\n";
                if (mod.decl) executeModule(mod.decl, globalEnv_);
                std::cerr << "\033[32m"
                          << "✅ Module '" << modName << "' restarted"
                          << "\033[0m\n";
                restoreParamTaints();
                return callModuleFunction(modName, fnName, std::move(args));
            } else {
                mod.crashed = true;
                std::cerr << "\033[1;31m"
                          << "❌ Module '" << modName
                          << "' exceeded maxRetries (" << mod.maxRetries
                          << "), giving up\033[0m\n";
            }
        } else if (mod.restartPolicy == RestartPolicy::Never) {
            mod.crashed = true;
            std::cerr << "\033[1;31m"
                      << "❌ Module '" << modName
                      << "' crashed with .never policy, permanently stopped\033[0m\n";
        }

        restoreParamTaints();
        return Value::Nil();

    } catch (std::exception& e) {
        // 普通运行时错误也按同样策略处理
        // 非监督模块：静默传播
        if (mod.restartPolicy == RestartPolicy::None) {
            restoreParamTaints();
            throw;
        }
        mod.crashCount++;
        std::cerr << "\033[1;31m"
                  << "\n💥 Module '" << modName << "' error: " << e.what()
                  << "\033[0m\n";

        if (mod.restartPolicy == RestartPolicy::Always && mod.crashCount <= mod.maxRetries) {
            std::cerr << "\033[33m🔄 Restarting '" << modName << "'...\033[0m\n";
            if (mod.decl) executeModule(mod.decl, globalEnv_);
            std::cerr << "\033[32m✅ '" << modName << "' restarted\033[0m\n";
            restoreParamTaints();
            return callModuleFunction(modName, fnName, std::move(args));
        } else if (mod.restartPolicy != RestartPolicy::None) {
            mod.crashed = true;
        } else {
            restoreParamTaints();
            throw;
        }
        restoreParamTaints();
        return Value::Nil();
    }
}

// ── 普通函数调用 ──────────────────────────────────────────
Value Interpreter::callFunction(const std::string& name,
                                 std::vector<Value> args,
                                 ModuleRuntime* mod) {
    if (++callDepth_ > kMaxCallDepth) {
        callDepth_ = 0;
        throw std::runtime_error("stack overflow: recursion depth exceeded " +
                                 std::to_string(kMaxCallDepth));
    }
    struct DepthGuard { int& d; ~DepthGuard() { --d; } } guard{callDepth_};

    // 内置函数
    auto bit = builtins_.find(name);
    if (bit != builtins_.end()) return bit->second(std::move(args));

    // 用户定义函数（模块内优先，再查全局）
    FnDecl* fn = nullptr;
    if (mod) {
        auto fit = mod->functions.find(name);
        if (fit != mod->functions.end()) fn = fit->second;
    }
    if (!fn) {
        auto fit = functions_.find(name);
        if (fit != functions_.end()) fn = fit->second;
    }
    if (!fn) {
        // Check if name resolves to a value (struct type or function value)
        try {
            Value v = globalEnv_->get(name);
            if (v.type == Value::Type::StructType && v.structType) {
                // Create instance with positional args filling fields in order
                std::vector<std::pair<std::string, Value>> initFields;
                for (size_t i = 0; i < args.size() && i < v.structType->fields.size(); ++i)
                    initFields.push_back({v.structType->fields[i].name, args[i]});
                return createStructInst(v.structType, initFields, globalEnv_, mod);
            }
            if (v.type == Value::Type::Function && v.func)
                return callFuncVal(v.func, std::move(args), mod);
        } catch (...) {}
        throw std::runtime_error("undefined function: " + name);
    }

    auto fnEnv = std::make_shared<Environment>(globalEnv_);
    for (size_t i = 0; i < fn->params.size(); i++) {
        Value val;
        if (i < args.size()) {
            val = args[i];
        } else if (fn->params[i].defaultValue) {
            // 使用 .name: default 语法的默认值
            val = evalNode(fn->params[i].defaultValue.get(), globalEnv_, mod);
        } else {
            val = Value::Nil();
        }
        fnEnv->set(fn->params[i].name, val);
    }

    // ── APC Phase 2: propagate taint from call args to param names ──
    std::optional<TaintInfo> argTaint;
    std::vector<std::pair<std::string, std::optional<TaintInfo>>> savedParamTaints2;
    if (taintTracker_.isEnabled()) {
        for (size_t i = 0; i < fn->params.size(); ++i) {
            auto& pname = fn->params[i].name;
            auto* existing = taintTracker_.getTaint(pname);
            savedParamTaints2.push_back({pname, existing ? std::optional<TaintInfo>(*existing) : std::nullopt});

            std::string argKey = "__arg_" + std::to_string(i);
            auto* taint = taintTracker_.getTaint(argKey);
            if (taint) {
                taintTracker_.markTainted(pname, *taint);
                if (!argTaint.has_value()) argTaint = *taint;
            } else {
                taintTracker_.clearTaint(pname);
            }
        }
    }

    auto restoreParamTaints2 = [&]() {
        for (auto& [pname, oldTaint] : savedParamTaints2) {
            if (oldTaint.has_value()) taintTracker_.markTainted(pname, oldTaint.value());
            else taintTracker_.clearTaint(pname);
        }
    };

    // 合约检查：requires（前置条件）
    for (auto& pre : fn->preconditions_) {
        Value cond = evalNode(pre.get(), fnEnv, mod);
        if (!cond.isTruthy())
            throw std::runtime_error("contract violation: requires condition failed in " + name);
    }

    // @profile: 自动计时
    std::unique_ptr<ProfileScope> profileScope;
    if (Profiler::instance().isProfiled(name))
        profileScope = std::make_unique<ProfileScope>(Profiler::instance(), name);

    try {
        for (auto& stmt : fn->body)
            evalNode(stmt.get(), fnEnv, mod);
    } catch (ReturnSignal& ret) {
        // 合约检查：ensures（后置条件）
        if (!fn->postconditions_.empty()) {
            fnEnv->set("result", ret.value);
            for (auto& post : fn->postconditions_) {
                Value cond = evalNode(post.get(), fnEnv, mod);
                if (!cond.isTruthy())
                    throw std::runtime_error("contract violation: ensures condition failed in " + name);
            }
        }
        // ── APC Phase 2: propagate taint through return value ──
        if (taintTracker_.isEnabled() && argTaint.has_value()) {
            if (fn->isSanitize) {
                // @sanitize clears taint — do not propagate
                taintTracker_.clearReturnTaint();
            } else {
                // Tainted args → tainted return
                taintTracker_.setReturnTaint(argTaint.value());
            }
        }
        restoreParamTaints2();
        return ret.value;
    } catch (PanicSignal& p) {
        lastInlineExceptionDescs_.clear();
        // 有全局 default → 恢复为默认值
        auto dfit = defaultBodies_.find(name);
        if (dfit != defaultBodies_.end()) {
            auto childEnv = std::make_shared<Environment>(globalEnv_);
            Value result = Value::Nil();
            for (auto* stmt : dfit->second)
                result = evalNode(stmt, childEnv, mod);
            return result;
        }
        // 合并 exception 描述到错误信息（全局 + 内联）
        std::string merged = "[自动] " + p.message;
        bool hasDesc = false;
        auto dit = exceptionDescs_.find(name);
        if (dit != exceptionDescs_.end())
            for (auto& d : dit->second) { merged += "\n[描述] " + d; hasDesc = true; }
        if (hasDesc) throw PanicSignal{merged};
        throw;
    } catch (std::runtime_error& e) {
        lastInlineExceptionDescs_.clear();
        // 有全局 default → 恢复为默认值
        auto dfit = defaultBodies_.find(name);
        if (dfit != defaultBodies_.end()) {
            auto childEnv = std::make_shared<Environment>(globalEnv_);
            Value result = Value::Nil();
            for (auto* stmt : dfit->second)
                result = evalNode(stmt, childEnv, mod);
            return result;
        }
        std::string merged = "[自动] " + std::string(e.what());
        bool hasDesc = false;
        auto dit = exceptionDescs_.find(name);
        if (dit != exceptionDescs_.end())
            for (auto& d : dit->second) { merged += "\n[描述] " + d; hasDesc = true; }
        if (hasDesc) throw std::runtime_error(merged);
        throw;
    }
    restoreParamTaints2();
    return Value::Nil();
}

// ── 调用函数值（匿名函数 / 闭包 / 具名函数引用）──────────
Value Interpreter::callFuncVal(std::shared_ptr<FuncVal> fv, std::vector<Value> args,
                                ModuleRuntime* mod) {
    // 具名函数引用：委托回 callFunction
    if (fv->fnDecl) {
        auto fnEnv = std::make_shared<Environment>(fv->closure ? fv->closure : globalEnv_);
        for (size_t i = 0; i < fv->fnDecl->params.size(); i++)
            fnEnv->set(fv->fnDecl->params[i].name, i < args.size() ? args[i] : Value::Nil());
        try {
            for (auto& stmt : fv->fnDecl->body)
                evalNode(stmt.get(), fnEnv, mod);
        } catch (ReturnSignal& ret) {
            return ret.value;
        }
        return Value::Nil();
    }
    // 内置函数引用
    if (!fv->name.empty() && fv->ownedBody.empty()) {
        auto bit = builtins_.find(fv->name);
        if (bit != builtins_.end()) return bit->second(std::move(args));
    }
    // 匿名函数 / 闭包
    auto fnEnv = std::make_shared<Environment>(fv->closure ? fv->closure : globalEnv_);
    for (size_t i = 0; i < fv->params.size(); i++)
        fnEnv->set(fv->params[i].name, i < args.size() ? args[i] : Value::Nil());
    try {
        for (auto& s : fv->ownedBody)
            evalNode(s.get(), fnEnv, mod);
    } catch (ReturnSignal& ret) {
        return ret.value;
    }
    return Value::Nil();
}

// ── 节点求值 ──────────────────────────────────────────────
Value Interpreter::evalNode(ASTNode* node, std::shared_ptr<Environment> env,
                              ModuleRuntime* mod) {

    // ── 数组字面量 ────────────────────────────────────────
    if (auto* n = dynamic_cast<ArrayLit*>(node)) {
        auto arr = std::make_shared<std::vector<Value>>();
        for (auto& e : n->elements)
            arr->push_back(evalNode(e.get(), env, mod));
        return Value::Arr(arr);
    }

    // ── 下标访问 arr[i] ───────────────────────────────────
    if (auto* n = dynamic_cast<IndexExpr*>(node)) {
        Value obj = evalNode(n->object.get(), env, mod);
        Value idx = evalNode(n->index.get(),  env, mod);
        if (obj.type == Value::Type::Array) {
            if (!obj.array) throw std::runtime_error("null array");
            int i = (int)idx.number;
            if (i < 0) i = (int)obj.array->size() + i; // 负索引
            if (i < 0 || i >= (int)obj.array->size())
                throw std::runtime_error("array index out of bounds: " + std::to_string(i));
            return (*obj.array)[i];
        }
        if (obj.type == Value::Type::String) {
            int i = (int)idx.number;
            if (i < 0 || i >= (int)obj.string.size())
                throw std::runtime_error("string index out of bounds");
            return Value::Str(std::string(1, obj.string[i]));
        }
        if (obj.type == Value::Type::Map) {
            if (!obj.map) return Value::Nil();
            auto it = obj.map->find(idx.toString());
            return it != obj.map->end() ? it->second : Value::Nil();
        }
        // ── Addr 指针解引用 ptr[offset] → 读 1 字节 ────────
        if (obj.type == Value::Type::Addr) {
            if (idx.type != Value::Type::Number)
                throw std::runtime_error("ptr[]: index must be a Number");
            uintptr_t target = obj.addr + (uintptr_t)idx.number;
            unsigned char byte = *reinterpret_cast<unsigned char*>(target);
            return Value::Num((double)byte);
        }
        throw std::runtime_error("cannot index into " + obj.toString());
    }

    // ── 字段赋值 obj.field = value（struct 方法内 self.x = ...）──
    if (auto* n = dynamic_cast<FieldAssign*>(node)) {
        Value obj = evalNode(n->object.get(), env, mod);
        Value val = evalNode(n->value.get(),  env, mod);
        if (obj.type == Value::Type::StructInst && obj.structInst) {
            obj.structInst->fields[n->field] = val;
            // Update binding in environment so 'self' reflects mutated instance
            if (auto* id = dynamic_cast<Identifier*>(n->object.get())) {
                env->assign(id->name, obj);
                // Also update direct field local binding if present
                env->assign(n->field, val);
            }
            return val;
        }
        throw std::runtime_error("field assignment on non-struct-instance");
    }

    // ── 下标赋值 arr[i] = value ───────────────────────────
    if (auto* n = dynamic_cast<IndexAssign*>(node)) {
        Value obj = evalNode(n->object.get(), env, mod);
        Value idx = evalNode(n->index.get(),  env, mod);
        Value val = evalNode(n->value.get(),  env, mod);
        if (obj.type == Value::Type::Map) {
            if (!obj.map) throw std::runtime_error("null map");
            (*obj.map)[idx.toString()] = val;
            return val;
        }
        // ── Addr 指针写入 ptr[offset] = byte ────────────────
        if (obj.type == Value::Type::Addr) {
            if (idx.type != Value::Type::Number)
                throw std::runtime_error("ptr[]=: index must be a Number");
            if (val.type != Value::Type::Number)
                throw std::runtime_error("ptr[]=: value must be a Number (byte)");
            uintptr_t target = obj.addr + (uintptr_t)idx.number;
            *reinterpret_cast<unsigned char*>(target) = (unsigned char)(int)val.number;
            return val;
        }
        if (obj.type != Value::Type::Array || !obj.array)
            throw std::runtime_error("cannot index-assign into non-array/addr");
        int i = (int)idx.number;
        if (i < 0) i = (int)obj.array->size() + i;
        if (i < 0 || i >= (int)obj.array->size())
            throw std::runtime_error("array index out of bounds: " + std::to_string(i));
        (*obj.array)[i] = val;
        return val;
    }

    // ── 方法调用 arr.push(x) / arr.len() ─────────────────
    if (auto* n = dynamic_cast<MethodCall*>(node)) {
        Value obj = evalNode(n->object.get(), env, mod);
        std::vector<Value> margs;
        for (auto& a : n->args) margs.push_back(evalNode(a.get(), env, mod));

        if (obj.type == Value::Type::Array && obj.array) {
            if (n->method == "push" || n->method == "append") {
                for (auto& v : margs) obj.array->push_back(v);
                return Value::Num((double)obj.array->size());
            }
            if (n->method == "pop") {
                if (obj.array->empty()) throw std::runtime_error("pop from empty array");
                Value last = obj.array->back();
                obj.array->pop_back();
                return last;
            }
            if (n->method == "len" || n->method == "size") {
                return Value::Num((double)obj.array->size());
            }
            if (n->method == "first") {
                if (obj.array->empty()) return Value::Nil();
                return obj.array->front();
            }
            if (n->method == "last") {
                if (obj.array->empty()) return Value::Nil();
                return obj.array->back();
            }
            if (n->method == "contains") {
                if (margs.empty()) return Value::Bool(false);
                std::string needle = margs[0].toString();
                for (auto& v : *obj.array)
                    if (v.toString() == needle) return Value::Bool(true);
                return Value::Bool(false);
            }
            if (n->method == "join") {
                std::string sep = margs.empty() ? "" : margs[0].toString();
                std::string result;
                for (size_t i = 0; i < obj.array->size(); i++) {
                    if (i > 0) result += sep;
                    result += (*obj.array)[i].toString();
                }
                return Value::Str(result);
            }
            if (n->method == "reverse") {
                std::reverse(obj.array->begin(), obj.array->end());
                return obj;
            }
            if (n->method == "sort") {
                std::sort(obj.array->begin(), obj.array->end(),
                    [](const Value& a, const Value& b) {
                        if (a.type == Value::Type::Number && b.type == Value::Type::Number)
                            return a.number < b.number;
                        return a.toString() < b.toString();
                    });
                return obj;
            }
            if (n->method == "slice") {
                int start = margs.empty() ? 0 : (int)margs[0].number;
                int end = margs.size() > 1 ? (int)margs[1].number : (int)obj.array->size();
                int sz = (int)obj.array->size();
                if (start < 0) start = std::max(0, sz + start);
                if (end < 0) end = std::max(0, sz + end);
                start = std::min(start, sz);
                end = std::min(end, sz);
                auto arr = std::make_shared<std::vector<Value>>(
                    obj.array->begin() + start, obj.array->begin() + end);
                return Value::Arr(arr);
            }
            if (n->method == "indexOf") {
                if (margs.empty()) return Value::Num(-1);
                std::string needle = margs[0].toString();
                for (size_t i = 0; i < obj.array->size(); i++)
                    if ((*obj.array)[i].toString() == needle) return Value::Num((double)i);
                return Value::Num(-1);
            }
            if (n->method == "flat") {
                auto arr = std::make_shared<std::vector<Value>>();
                for (auto& v : *obj.array) {
                    if (v.type == Value::Type::Array && v.array)
                        for (auto& inner : *v.array) arr->push_back(inner);
                    else
                        arr->push_back(v);
                }
                return Value::Arr(arr);
            }
            if (n->method == "clear") {
                obj.array->clear();
                return Value::Nil();
            }
            if (n->method == "insert") {
                if (margs.size() < 2) throw std::runtime_error("array.insert(index, value)");
                int idx = (int)margs[0].number;
                if (idx < 0 || idx > (int)obj.array->size()) idx = (int)obj.array->size();
                obj.array->insert(obj.array->begin() + idx, margs[1]);
                return Value::Num((double)obj.array->size());
            }
            if (n->method == "removeAt") {
                if (margs.empty()) throw std::runtime_error("array.removeAt(index)");
                int idx = (int)margs[0].number;
                if (idx < 0 || idx >= (int)obj.array->size())
                    throw std::runtime_error("array.removeAt: index out of range");
                Value v = (*obj.array)[idx];
                obj.array->erase(obj.array->begin() + idx);
                return v;
            }
        }
        if (obj.type == Value::Type::String) {
            if (n->method == "len" || n->method == "size")
                return Value::Num((double)obj.string.size());
            if (n->method == "upper") {
                std::string s = obj.string;
                for (auto& c : s) c = toupper(c);
                return Value::Str(s);
            }
            if (n->method == "lower") {
                std::string s = obj.string;
                for (auto& c : s) c = tolower(c);
                return Value::Str(s);
            }
            if (n->method == "split") {
                std::string sep = margs.empty() ? " " : margs[0].toString();
                auto arr = std::make_shared<std::vector<Value>>();
                size_t start = 0, pos2 = 0;
                while ((pos2 = obj.string.find(sep, start)) != std::string::npos) {
                    arr->push_back(Value::Str(obj.string.substr(start, pos2 - start)));
                    start = pos2 + sep.size();
                }
                arr->push_back(Value::Str(obj.string.substr(start)));
                return Value::Arr(arr);
            }
            if (n->method == "contains") {
                if (margs.empty()) return Value::Bool(false);
                return Value::Bool(obj.string.find(margs[0].toString()) != std::string::npos);
            }
            if (n->method == "trim") {
                std::string s = obj.string;
                size_t l = s.find_first_not_of(" \t\n\r");
                size_t r = s.find_last_not_of(" \t\n\r");
                return Value::Str(l == std::string::npos ? "" : s.substr(l, r - l + 1));
            }
            if (n->method == "replace") {
                if (margs.size() < 2) throw std::runtime_error("str.replace(old, new)");
                std::string s = obj.string;
                std::string from = margs[0].toString(), to = margs[1].toString();
                if (!from.empty()) {
                    size_t pos = 0;
                    while ((pos = s.find(from, pos)) != std::string::npos) {
                        s.replace(pos, from.length(), to);
                        pos += to.length();
                    }
                }
                return Value::Str(s);
            }
            if (n->method == "startsWith") {
                if (margs.empty()) return Value::Bool(false);
                std::string p = margs[0].toString();
                return Value::Bool(obj.string.size() >= p.size()
                    && obj.string.compare(0, p.size(), p) == 0);
            }
            if (n->method == "endsWith") {
                if (margs.empty()) return Value::Bool(false);
                std::string p = margs[0].toString();
                return Value::Bool(obj.string.size() >= p.size()
                    && obj.string.compare(obj.string.size() - p.size(), p.size(), p) == 0);
            }
            if (n->method == "indexOf") {
                if (margs.empty()) return Value::Num(-1);
                size_t pos = obj.string.find(margs[0].toString());
                return Value::Num(pos == std::string::npos ? -1.0 : (double)pos);
            }
            if (n->method == "slice") {
                int start = margs.empty() ? 0 : (int)margs[0].number;
                int end = margs.size() > 1 ? (int)margs[1].number : (int)obj.string.size();
                int sz = (int)obj.string.size();
                if (start < 0) start = std::max(0, sz + start);
                if (end < 0) end = std::max(0, sz + end);
                start = std::min(start, sz);
                end = std::min(end, sz);
                return Value::Str(start < end ? obj.string.substr(start, end - start) : "");
            }
            if (n->method == "charAt") {
                if (margs.empty()) return Value::Str("");
                int idx = (int)margs[0].number;
                if (idx < 0 || idx >= (int)obj.string.size()) return Value::Str("");
                return Value::Str(std::string(1, obj.string[idx]));
            }
            if (n->method == "repeat") {
                if (margs.empty()) return Value::Str(obj.string);
                int n2 = (int)margs[0].number;
                std::string r;
                r.reserve(obj.string.size() * n2);
                for (int i = 0; i < n2; i++) r += obj.string;
                return Value::Str(r);
            }
            if (n->method == "reverse") {
                std::string s = obj.string;
                std::reverse(s.begin(), s.end());
                return Value::Str(s);
            }
        }
        // ── Map 方法 ──────────────────────────────────────
        if (obj.type == Value::Type::Map && obj.map) {
            if (n->method == "len" || n->method == "size")
                return Value::Num((double)obj.map->size());
            if (n->method == "has")
                return Value::Bool(!margs.empty() && obj.map->count(margs[0].toString()) > 0);
            if (n->method == "get") {
                if (margs.empty()) return Value::Nil();
                auto it = obj.map->find(margs[0].toString());
                return it != obj.map->end() ? it->second
                       : (margs.size() > 1 ? margs[1] : Value::Nil());
            }
            if (n->method == "set") {
                if (margs.size() < 2) return Value::Nil();
                (*obj.map)[margs[0].toString()] = margs[1];
                return margs[1];
            }
            if (n->method == "delete" || n->method == "remove")
                return Value::Bool(!margs.empty() && obj.map->erase(margs[0].toString()) > 0);
            if (n->method == "keys") {
                auto arr = std::make_shared<std::vector<Value>>();
                for (auto& kv : *obj.map) arr->push_back(Value::Str(kv.first));
                return Value::Arr(arr);
            }
            if (n->method == "values") {
                auto arr = std::make_shared<std::vector<Value>>();
                for (auto& kv : *obj.map) arr->push_back(kv.second);
                return Value::Arr(arr);
            }
            if (n->method == "entries") {
                auto arr = std::make_shared<std::vector<Value>>();
                for (auto& kv : *obj.map) {
                    auto pair = std::make_shared<std::vector<Value>>();
                    pair->push_back(Value::Str(kv.first));
                    pair->push_back(kv.second);
                    arr->push_back(Value::Arr(pair));
                }
                return Value::Arr(arr);
            }
        }
        // ── Future 方法：future.await() / future.await(ms) / future.isReady() / future.get()
        if (obj.type == Value::Type::Future && obj.future) {
            if (n->method == "await" || n->method == "get" || n->method == "value") {
                int timeout_ms = margs.empty() ? -1 : (int)margs[0].number;
                return obj.future->getWithTimeout(timeout_ms);
            }
            if (n->method == "isReady") return Value::Bool(obj.future->isReady());
        }
        // ── Chan 方法（与 ModuleCall 路径共享实现）──────────
        if (obj.type == Value::Type::Chan && obj.chan) {
            if (n->method == "send") {
                if (margs.empty()) throw std::runtime_error("chan.send() requires an argument");
                bool ok = obj.chan->send(std::move(margs[0]));
                return Value::Bool(ok);
            }
            if (n->method == "recv") {
                auto val = obj.chan->recv();
                return val.has_value() ? *val : Value::Nil();
            }
            if (n->method == "tryRecv") {
                auto val = obj.chan->tryRecv();
                return val.has_value() ? *val : Value::Nil();
            }
            if (n->method == "close")   { obj.chan->close(); return Value::Nil(); }
            if (n->method == "len" || n->method == "size")
                return Value::Num((double)obj.chan->len());
            if (n->method == "isClosed") return Value::Bool(obj.chan->isClosed());
        }
        // ── 结构体实例 字段访问 / 方法调用 ──────────────────
        if (obj.type == Value::Type::StructInst && obj.structInst) {
            auto& inst = *obj.structInst;
            const auto* method = inst.type->findMethod(n->method);
            if (method) {
                auto methodEnv = std::make_shared<Environment>(env);
                methodEnv->set("self", obj);
                if (margs.size() != method->params.size())
                    throw std::runtime_error("method '" + n->method + "': expected " +
                        std::to_string(method->params.size()) + " args, got " +
                        std::to_string(margs.size()));
                for (size_t i = 0; i < method->params.size(); ++i)
                    methodEnv->set(method->params[i].name, margs[i]);
                for (auto& [fname, fval] : inst.fields)
                    methodEnv->set(fname, fval);
                try {
                    for (auto& s : method->body)
                        evalNode(s.get(), methodEnv, mod);
                } catch (ReturnSignal& rs) {
                    return rs.value;
                }
                return Value::Nil();
            }
            if (margs.empty()) {
                auto fit = inst.fields.find(n->method);
                if (fit != inst.fields.end()) return fit->second;
            }
            throw std::runtime_error("struct '" + inst.type->name + "' has no field/method '" + n->method + "'");
        }
        throw std::runtime_error("unknown method '" + n->method + "' on " + obj.toString());
    }

    // ── for item in iterable { } ──────────────────────────
    if (auto* n = dynamic_cast<ForIn*>(node)) {
        // 区间范围 [a, b] / [a, b)
        if (auto* ir = dynamic_cast<IntervalRange*>(n->iterable.get())) {
            Value sv = evalNode(ir->start.get(), env, mod);
            Value ev = evalNode(ir->end.get(),   env, mod);
            if (sv.type != Value::Type::Number || ev.type != Value::Type::Number)
                throw std::runtime_error("interval range requires numeric start and end");
            long long start = (long long)sv.number;
            long long end   = (long long)ev.number;
            long long limit = ir->inclusive ? end + 1 : end;
            for (long long i = start; i < limit; ++i) {
                auto loopEnv = std::make_shared<Environment>(env);
                loopEnv->set(n->var, Value::Num((double)i));
                try { for (auto& s : n->body) evalNode(s.get(), loopEnv, mod); }
                catch (BreakSignal&) { goto forin_end; }
                catch (ContinueSignal&) { continue; }
                catch (ReturnSignal&) { throw; }
            }
            forin_end:
            return Value::Nil();
        }

        Value iterable = evalNode(n->iterable.get(), env, mod);
        std::vector<Value>* items = nullptr;
        std::vector<Value> strChars; // 字符串/结构体迭代时的临时存储

        if (iterable.type == Value::Type::Array && iterable.array) {
            items = iterable.array.get();
        } else if (iterable.type == Value::Type::String) {
            for (char c : iterable.string)
                strChars.push_back(Value::Str(std::string(1, c)));
            items = &strChars;
        } else if (iterable.type == Value::Type::Map && iterable.map) {
            for (auto& kv : *iterable.map)
                strChars.push_back(Value::Str(kv.first));
            items = &strChars;
        } else if (iterable.type == Value::Type::StructInst && iterable.structInst) {
            // for x in struct_instance → iterate over field names
            for (auto& f : iterable.structInst->type->fields)
                strChars.push_back(Value::Str(f.name));
            items = &strChars;
        } else {
            throw std::runtime_error("'for-in' requires an Array, String, Map, or struct, got " + iterable.toString());
        }

        for (auto& item : *items) {
            auto loopEnv = std::make_shared<Environment>(env);
            loopEnv->set(n->var, item);
            try {
                for (auto& s : n->body) evalNode(s.get(), loopEnv, mod);
            } catch (BreakSignal&) { goto forin_arr_end; }
              catch (ContinueSignal&) { continue; }
              catch (ReturnSignal&) { throw; }
        }
        forin_arr_end:
        return Value::Nil();
    }

    // ── 线程池声明 @threadpool ──
    if (auto* n = dynamic_cast<ThreadPoolDecl*>(node)) {
        if (n->name.empty())
            throw std::runtime_error("@threadpool: name cannot be empty");
        OverflowPolicy ov = OverflowPolicy::Block;
        auto pool = std::make_shared<ThreadPool>(n->name, (size_t)n->size, 0, ov);
        pools_[n->name] = std::move(pool);
        return Value::Nil();
    }

    // ── 模块声明 ──
    if (auto* n = dynamic_cast<ModuleDecl*>(node)) {
        executeModule(n, env);
        return Value::Nil();
    }

    // ── Module.fn.async(args) — 跨 pool 异步调用 ──────────
    if (auto* n = dynamic_cast<AsyncCall*>(node)) {
        std::vector<Value> captArgs;
        for (auto& a : n->args)
            captArgs.push_back(evalNode(a.get(), env, mod));

        auto promise = std::make_shared<std::promise<Value>>();
        auto sfuture = promise->get_future().share();

        ThreadPool* pool = getModulePool(n->module);
        Interpreter* self = this;
        std::string  modName = n->module;
        std::string  fnName  = n->fn;

        if (pool) {
            // 提交到模块绑定的线程池
            bool submitted = pool->submit(
                [self, promise, modName, fnName, captArgs = std::move(captArgs)]() mutable {
                    GILGuard gil;
                    try {
                        promise->set_value(self->callModuleFunction(modName, fnName, std::move(captArgs)));
                    } catch (...) {
                        promise->set_exception(std::current_exception());
                    }
                });
            if (!submitted) {
                // Drop 策略：直接返回 nil Future
                promise->set_value(Value::Nil());
            }
        } else {
            // 无 pool 绑定：退化为普通 detached 线程（向后兼容）
            std::thread t(
                [self, promise, modName, fnName, captArgs = std::move(captArgs)]() mutable {
                    GILGuard gil;
                    try {
                        promise->set_value(self->callModuleFunction(modName, fnName, std::move(captArgs)));
                    } catch (...) {
                        promise->set_exception(std::current_exception());
                    }
                });
            t.detach();
        }

        pendingTasks_.push_back(sfuture);
        return Value::Future(std::make_shared<FutureVal>(std::move(sfuture)));
    }

    // ── 跨模块调用（含回退到变量方法调用）────────────────
    if (auto* n = dynamic_cast<ModuleCall*>(node)) {
        // 先检查标准库模块
        if (stdlibModules_.count(n->module)) {
            std::vector<Value> args;
            for (auto& a : n->args)
                args.push_back(evalNode(a.get(), env, mod));

            // ── APC Phase 2: propagate taint from arg variables to __arg_N ──
            if (taintTracker_.isEnabled()) {
                for (size_t i = 0; i < n->args.size(); ++i) {
                    std::string argKey = "__arg_" + std::to_string(i);
                    taintTracker_.clearTaint(argKey);
                    // Direct identifier → check taint on variable
                    if (auto* id = dynamic_cast<Identifier*>(n->args[i].get())) {
                        auto* taint = taintTracker_.getTaint(id->name);
                        if (taint) taintTracker_.markTainted(argKey, *taint);
                    }
                    // ModuleCall arg → check if return was tainted (recursive)
                    // This is handled via the return taint mechanism
                }
            }

            return callModuleFunction(n->module, n->fn, std::move(args));
        }
        // 再检查用户模块
        auto mit = modules_.find(n->module);
        if (mit != modules_.end()) {
            // 检查是否是 persistent 字段访问（零参，且不是函数）
            if (n->args.empty()) {
                auto& modrt = mit->second;
                auto fit = modrt.functions.find(n->fn);
                if (fit == modrt.functions.end()) {
                    // 不是函数——尝试作为 persistent 字段
                    auto pit = modrt.persistentStore.find(n->fn);
                    if (pit != modrt.persistentStore.end())
                        return pit->second;
                }
            }
            // 是模块调用
            std::vector<Value> args;
            for (auto& a : n->args)
                args.push_back(evalNode(a.get(), env, mod));

            // ── 具名参数 + 默认值解析（ModuleCall）──
            if (!n->namedArgs.empty() || true) {
                FnDecl* fn = nullptr;
                auto fit2 = mit->second.functions.find(n->fn);
                if (fit2 != mit->second.functions.end()) fn = fit2->second;
                if (fn && (!n->namedArgs.empty() || args.size() < fn->params.size())) {
                    std::unordered_map<std::string, Value> namedVals;
                    for (auto& [pname, valNode] : n->namedArgs)
                        namedVals[pname] = evalNode(valNode.get(), env, mod);
                    std::vector<Value> resolved;
                    for (size_t i = 0; i < fn->params.size(); i++) {
                        auto& param = fn->params[i];
                        if (i < args.size()) {
                            resolved.push_back(args[i]);
                        } else {
                            auto nit = namedVals.find(param.name);
                            if (nit != namedVals.end()) {
                                resolved.push_back(nit->second);
                            } else if (param.defaultValue) {
                                resolved.push_back(evalNode(param.defaultValue.get(), env, mod));
                            } else {
                                resolved.push_back(Value::Nil());
                            }
                        }
                    }
                    args = std::move(resolved);
                }
            }

            // ── APC Phase 2: propagate taint from arg variables to __arg_N ──
            if (taintTracker_.isEnabled()) {
                for (size_t i = 0; i < n->args.size(); ++i) {
                    std::string argKey = "__arg_" + std::to_string(i);
                    taintTracker_.clearTaint(argKey);
                    if (auto* id = dynamic_cast<Identifier*>(n->args[i].get())) {
                        auto* taint = taintTracker_.getTaint(id->name);
                        if (taint) taintTracker_.markTainted(argKey, *taint);
                    }
                }
            }

            return callModuleFunction(n->module, n->fn, std::move(args));
        }

        // 不是模块——当作变量的方法调用（arr.push / str.upper 等）
        Value obj = evalNode(std::make_unique<Identifier>(n->module).get(), env, mod);

        // 如果是 Map 且零参数 → 字段访问（支持 enum: Direction.North）
        if (obj.type == Value::Type::Map && obj.map && n->args.empty()) {
            auto it = obj.map->find(n->fn);
            if (it != obj.map->end()) return it->second;
        }
        // 复用 MethodCall 逻辑：构造一个临时 MethodCall 并求值
        std::vector<Value> margs;
        for (auto& a : n->args) margs.push_back(evalNode(a.get(), env, mod));

        // 内联 MethodCall 处理（避免重复代码，直接复用 MethodCall 路径）
        struct TempMethodCall : MethodCall {
            TempMethodCall(Value* obj_ptr, std::string m, std::vector<Value> computed_args)
                : MethodCall(nullptr, std::move(m), {})
                , obj_val(obj_ptr), computed(std::move(computed_args)) {}
            Value* obj_val;
            std::vector<Value> computed;
        };

        // 直接内联 method dispatch
        if (obj.type == Value::Type::Array && obj.array) {
            if (n->fn == "push" || n->fn == "append") {
                for (auto& v : margs) obj.array->push_back(v);
                // 写回变量（数组是 shared_ptr，自动共享）
                return Value::Num((double)obj.array->size());
            }
            if (n->fn == "pop") {
                if (obj.array->empty()) throw std::runtime_error("pop from empty array");
                Value last = obj.array->back();
                obj.array->pop_back();
                return last;
            }
            if (n->fn == "len" || n->fn == "size")
                return Value::Num((double)obj.array->size());
            if (n->fn == "first")
                return obj.array->empty() ? Value::Nil() : obj.array->front();
            if (n->fn == "last")
                return obj.array->empty() ? Value::Nil() : obj.array->back();
            if (n->fn == "contains") {
                if (margs.empty()) return Value::Bool(false);
                std::string needle = margs[0].toString();
                for (auto& v : *obj.array)
                    if (v.toString() == needle) return Value::Bool(true);
                return Value::Bool(false);
            }
            if (n->fn == "join") {
                std::string sep = margs.empty() ? "" : margs[0].toString();
                std::string result;
                for (size_t i = 0; i < obj.array->size(); i++) {
                    if (i > 0) result += sep;
                    result += (*obj.array)[i].toString();
                }
                return Value::Str(result);
            }
            if (n->fn == "reverse") {
                std::reverse(obj.array->begin(), obj.array->end());
                return obj;
            }
            if (n->fn == "sort") {
                std::sort(obj.array->begin(), obj.array->end(),
                    [](const Value& a, const Value& b) {
                        if (a.type == Value::Type::Number && b.type == Value::Type::Number)
                            return a.number < b.number;
                        return a.toString() < b.toString();
                    });
                return obj;
            }
            if (n->fn == "slice") {
                int start2 = margs.empty() ? 0 : (int)margs[0].number;
                int end2 = margs.size() > 1 ? (int)margs[1].number : (int)obj.array->size();
                int sz = (int)obj.array->size();
                if (start2 < 0) start2 = std::max(0, sz + start2);
                if (end2 < 0) end2 = std::max(0, sz + end2);
                start2 = std::min(start2, sz); end2 = std::min(end2, sz);
                auto arr = std::make_shared<std::vector<Value>>(
                    obj.array->begin() + start2, obj.array->begin() + end2);
                return Value::Arr(arr);
            }
            if (n->fn == "indexOf") {
                if (margs.empty()) return Value::Num(-1);
                std::string needle = margs[0].toString();
                for (size_t i = 0; i < obj.array->size(); i++)
                    if ((*obj.array)[i].toString() == needle) return Value::Num((double)i);
                return Value::Num(-1);
            }
            if (n->fn == "flat") {
                auto arr = std::make_shared<std::vector<Value>>();
                for (auto& v : *obj.array) {
                    if (v.type == Value::Type::Array && v.array)
                        for (auto& inner : *v.array) arr->push_back(inner);
                    else arr->push_back(v);
                }
                return Value::Arr(arr);
            }
            if (n->fn == "clear") { obj.array->clear(); return Value::Nil(); }
            if (n->fn == "insert") {
                if (margs.size() < 2) throw std::runtime_error("array.insert(index, value)");
                int idx = (int)margs[0].number;
                if (idx < 0 || idx > (int)obj.array->size()) idx = (int)obj.array->size();
                obj.array->insert(obj.array->begin() + idx, margs[1]);
                return Value::Num((double)obj.array->size());
            }
            if (n->fn == "removeAt") {
                if (margs.empty()) throw std::runtime_error("array.removeAt(index)");
                int idx = (int)margs[0].number;
                if (idx < 0 || idx >= (int)obj.array->size())
                    throw std::runtime_error("array.removeAt: index out of range");
                Value v = (*obj.array)[idx];
                obj.array->erase(obj.array->begin() + idx);
                return v;
            }
        }
        if (obj.type == Value::Type::String) {
            if (n->fn == "len" || n->fn == "size")
                return Value::Num((double)obj.string.size());
            if (n->fn == "upper") {
                std::string s = obj.string;
                for (auto& c : s) c = toupper(c);
                return Value::Str(s);
            }
            if (n->fn == "lower") {
                std::string s = obj.string;
                for (auto& c : s) c = tolower(c);
                return Value::Str(s);
            }
            if (n->fn == "split") {
                std::string sep = margs.empty() ? " " : margs[0].toString();
                auto arr = std::make_shared<std::vector<Value>>();
                size_t start = 0, p2 = 0;
                while ((p2 = obj.string.find(sep, start)) != std::string::npos) {
                    arr->push_back(Value::Str(obj.string.substr(start, p2 - start)));
                    start = p2 + sep.size();
                }
                arr->push_back(Value::Str(obj.string.substr(start)));
                return Value::Arr(arr);
            }
            if (n->fn == "contains") {
                if (margs.empty()) return Value::Bool(false);
                return Value::Bool(obj.string.find(margs[0].toString()) != std::string::npos);
            }
            if (n->fn == "trim") {
                std::string s = obj.string;
                size_t l = s.find_first_not_of(" \t\n\r");
                size_t r = s.find_last_not_of(" \t\n\r");
                return Value::Str(l == std::string::npos ? "" : s.substr(l, r - l + 1));
            }
            if (n->fn == "replace") {
                if (margs.size() < 2) throw std::runtime_error("str.replace(old, new)");
                std::string s = obj.string;
                std::string from = margs[0].toString(), to = margs[1].toString();
                if (!from.empty()) {
                    size_t pos = 0;
                    while ((pos = s.find(from, pos)) != std::string::npos) {
                        s.replace(pos, from.length(), to);
                        pos += to.length();
                    }
                }
                return Value::Str(s);
            }
            if (n->fn == "startsWith") {
                if (margs.empty()) return Value::Bool(false);
                std::string p = margs[0].toString();
                return Value::Bool(obj.string.size() >= p.size()
                    && obj.string.compare(0, p.size(), p) == 0);
            }
            if (n->fn == "endsWith") {
                if (margs.empty()) return Value::Bool(false);
                std::string p = margs[0].toString();
                return Value::Bool(obj.string.size() >= p.size()
                    && obj.string.compare(obj.string.size() - p.size(), p.size(), p) == 0);
            }
            if (n->fn == "indexOf") {
                if (margs.empty()) return Value::Num(-1);
                size_t pos = obj.string.find(margs[0].toString());
                return Value::Num(pos == std::string::npos ? -1.0 : (double)pos);
            }
            if (n->fn == "slice") {
                int start2 = margs.empty() ? 0 : (int)margs[0].number;
                int end2 = margs.size() > 1 ? (int)margs[1].number : (int)obj.string.size();
                int sz = (int)obj.string.size();
                if (start2 < 0) start2 = std::max(0, sz + start2);
                if (end2 < 0) end2 = std::max(0, sz + end2);
                start2 = std::min(start2, sz); end2 = std::min(end2, sz);
                return Value::Str(start2 < end2 ? obj.string.substr(start2, end2 - start2) : "");
            }
            if (n->fn == "charAt") {
                if (margs.empty()) return Value::Str("");
                int idx = (int)margs[0].number;
                if (idx < 0 || idx >= (int)obj.string.size()) return Value::Str("");
                return Value::Str(std::string(1, obj.string[idx]));
            }
            if (n->fn == "repeat") {
                if (margs.empty()) return Value::Str(obj.string);
                int cnt = (int)margs[0].number;
                std::string r;
                r.reserve(obj.string.size() * cnt);
                for (int i = 0; i < cnt; i++) r += obj.string;
                return Value::Str(r);
            }
            if (n->fn == "reverse") {
                std::string s = obj.string;
                std::reverse(s.begin(), s.end());
                return Value::Str(s);
            }
        }
        // ── Map 方法（变量回退路径）──────────────────────
        if (obj.type == Value::Type::Map && obj.map) {
            if (n->fn == "len" || n->fn == "size")
                return Value::Num((double)obj.map->size());
            if (n->fn == "has")
                return Value::Bool(!margs.empty() && obj.map->count(margs[0].toString()) > 0);
            if (n->fn == "get") {
                if (margs.empty()) return Value::Nil();
                auto it = obj.map->find(margs[0].toString());
                return it != obj.map->end() ? it->second
                       : (margs.size() > 1 ? margs[1] : Value::Nil());
            }
            if (n->fn == "set") {
                if (margs.size() < 2) return Value::Nil();
                (*obj.map)[margs[0].toString()] = margs[1];
                return margs[1];
            }
            if (n->fn == "delete" || n->fn == "remove")
                return Value::Bool(!margs.empty() && obj.map->erase(margs[0].toString()) > 0);
            if (n->fn == "keys") {
                auto arr = std::make_shared<std::vector<Value>>();
                for (auto& kv : *obj.map) arr->push_back(Value::Str(kv.first));
                return Value::Arr(arr);
            }
            if (n->fn == "values") {
                auto arr = std::make_shared<std::vector<Value>>();
                for (auto& kv : *obj.map) arr->push_back(kv.second);
                return Value::Arr(arr);
            }
            if (n->fn == "entries") {
                auto arr = std::make_shared<std::vector<Value>>();
                for (auto& kv : *obj.map) {
                    auto pair = std::make_shared<std::vector<Value>>();
                    pair->push_back(Value::Str(kv.first));
                    pair->push_back(kv.second);
                    arr->push_back(Value::Arr(pair));
                }
                return Value::Arr(arr);
            }
        }
        // ── Chan 方法 ─────────────────────────────────────
        if (obj.type == Value::Type::Chan && obj.chan) {
            if (n->fn == "send") {
                if (margs.empty()) throw std::runtime_error("Chan.send requires a value");
                bool ok = obj.chan->send(std::move(margs[0]));
                return Value::Bool(ok);
            }
            if (n->fn == "recv") {
                auto val = obj.chan->recv();
                return val.has_value() ? *val : Value::Nil();
            }
            if (n->fn == "tryRecv") {
                auto val = obj.chan->tryRecv();
                return val.has_value() ? *val : Value::Nil();
            }
            if (n->fn == "close") {
                obj.chan->close();
                return Value::Nil();
            }
            if (n->fn == "len" || n->fn == "size")
                return Value::Num((double)obj.chan->len());
            if (n->fn == "isClosed")
                return Value::Bool(obj.chan->isClosed());
        }
        // ── Future 方法 ───────────────────────────────────
        if (obj.type == Value::Type::Future && obj.future) {
            if (n->fn == "isReady")
                return Value::Bool(obj.future->isReady());
            if (n->fn == "await" || n->fn == "get" || n->fn == "value") {
                // await(timeout_ms?) — 支持可选超时参数
                int timeout_ms = margs.empty() ? -1 : (int)margs[0].number;
                return obj.future->getWithTimeout(timeout_ms);
            }
        }
        // ── 结构体实例 字段访问 / 方法调用 ──────────────────
        if (obj.type == Value::Type::StructInst && obj.structInst) {
            auto& inst = *obj.structInst;
            // Method call
            const auto* method = inst.type->findMethod(n->fn);
            if (method) {
                // Create a new env with 'self' bound to the instance, plus params
                auto methodEnv = std::make_shared<Environment>(env);
                // Bind 'self' so methods can access other methods/fields
                methodEnv->set("self", obj);
                if (margs.size() != method->params.size())
                    throw std::runtime_error("method '" + n->fn + "': expected " +
                        std::to_string(method->params.size()) + " args, got " +
                        std::to_string(margs.size()));
                for (size_t i = 0; i < method->params.size(); ++i)
                    methodEnv->set(method->params[i].name, margs[i]);
                // Bind all fields as locals for easy access
                for (auto& [fname, fval] : inst.fields)
                    methodEnv->set(fname, fval);
                try {
                    for (auto& s : method->body)
                        evalNode(s.get(), methodEnv, mod);
                } catch (ReturnSignal& rs) {
                    return rs.value;
                }
                return Value::Nil();
            }
            // Field access (0-arg)
            if (margs.empty()) {
                auto fit = inst.fields.find(n->fn);
                if (fit != inst.fields.end()) return fit->second;
            }
            throw std::runtime_error("struct '" + inst.type->name + "' has no field/method '" + n->fn + "'");
        }
        // ── 结构体类型 字段/方法名列表 ─────────────────────
        if (obj.type == Value::Type::StructType && obj.structType) {
            if (n->fn == "fields") {
                auto arr = std::make_shared<std::vector<Value>>();
                for (auto& f : obj.structType->fields) arr->push_back(Value::Str(f.name));
                return Value::Arr(arr);
            }
            if (n->fn == "methods") {
                auto arr = std::make_shared<std::vector<Value>>();
                for (auto& m : obj.structType->methods) arr->push_back(Value::Str(m.name));
                return Value::Arr(arr);
            }
        }
        // ── Addr 方法调度（委托到 Server 等 stdlib 模块）────
        if (obj.type == Value::Type::Addr) {
            // 尝试 Server 模块方法：app.get(...) → Server.get(app, ...)
            auto sit = stdlibModules_.find("Server");
            if (sit != stdlibModules_.end()) {
                auto fit = sit->second.find(n->fn);
                if (fit != sit->second.end()) {
                    std::vector<Value> fullArgs;
                    fullArgs.push_back(obj);  // prepend self (Addr)
                    for (auto& a : margs) fullArgs.push_back(std::move(a));
                    return fit->second(std::move(fullArgs));
                }
            }
        }
        throw std::runtime_error("unknown method '" + n->fn + "' on " + obj.toString());
    }

    // ── 持久状态读取（查询当前模块或全局）──
    if (auto* n = dynamic_cast<StateAccess*>(node)) {
        auto& store = mod ? mod->persistentStore : persistentStore_;
        auto it = store.find(n->field);
        if (it == store.end())
            throw std::runtime_error("undefined persistent field: state." + n->field);
        return it->second;
    }

    // ── 持久状态写入 ──
    if (auto* n = dynamic_cast<StateAssign*>(node)) {
        auto& store = mod ? mod->persistentStore : persistentStore_;
        auto it = store.find(n->field);
        if (it == store.end())
            throw std::runtime_error("undefined persistent field: state." + n->field
                + " (declare it in a persistent { } block)");
        it->second = evalNode(n->value.get(), env, mod);
        return it->second;
    }

    // ── 字面量 ──
    if (auto* n = dynamic_cast<NumberLit*>(node))  return Value::Num(n->value);
    if (auto* n = dynamic_cast<StringLit*>(node))  return Value::Str(n->value);
    if (auto* n = dynamic_cast<BoolLit*>(node))    return Value::Bool(n->value);
    if (dynamic_cast<NilLit*>(node))               return Value::Nil();

    // ── 变量（含函数引用）──
    if (auto* n = dynamic_cast<Identifier*>(node)) {
        // 先查环境变量
        if (env->has(n->name)) return env->get(n->name);
        // 再查具名函数表 → 返回函数值
        auto fit = functions_.find(n->name);
        if (fit != functions_.end()) {
            auto fv = std::make_shared<FuncVal>();
            fv->name   = fit->second->name;
            fv->params = fit->second->params;
            fv->fnDecl = fit->second;
            return Value::FuncV(std::move(fv));
        }
        // 再查内置函数
        if (builtins_.count(n->name)) {
            auto fv = std::make_shared<FuncVal>();
            fv->name = n->name;
            return Value::FuncV(std::move(fv));
        }
        return env->get(n->name);  // 抛出 undefined variable
    }

    // ── test 覆盖声明 ──
    if (auto* n = dynamic_cast<TestDecl*>(node)) {
        if (noTest_) return Value::Nil();  // --no-test: 跳过
        // test var: 执行内部声明并强制覆盖
        if (auto* vd = dynamic_cast<VarDecl*>(n->inner.get())) {
            Value v = vd->initializer ? evalNode(vd->initializer.get(), env, mod) : Value::Nil();
            env->set(vd->name, v);  // 强制覆盖
            return v;
        }
        // test func: 已在 execute() 第一遍处理
        return Value::Nil();
    }

    // ── bench 基准测试声明（普通执行时跳过）──
    if (dynamic_cast<BenchDecl*>(node)) {
        return Value::Nil();
    }

    // ── 声明 ──
    // ── 规格声明 (specify) ──
    if (auto* n = dynamic_cast<SpecifyDecl*>(node)) {
        auto info = std::make_shared<SpecifyTypeInfo>();
        info->name = n->name;
        for (auto& field : n->fields) {
            Value val = evalNode(field.value.get(), env, mod);
            if (field.key == "intent")           info->intent = val.toString();
            else if (field.key == "input")       info->input = val;
            else if (field.key == "output")      info->output = val;
            else if (field.key == "constraints") info->constraints = val;
            else if (field.key == "examples")    info->examples = val;
        }
        Value v = Value::SpecifyV(info);
        env->set(n->name, v);
        return v;
    }

    if (auto* n = dynamic_cast<VarDecl*>(node)) {
        Value v = n->initializer ? evalNode(n->initializer.get(), env, mod) : Value::Nil();
        if (n->isInterface && v.type == Value::Type::Interface && v.iface)
            v.iface->name = n->name;

        // var: 热更新时保留当前作用域已有变量值，但允许子作用域遮蔽父变量
        if (env->hasLocal(n->name)) return env->get(n->name);
        env->set(n->name, v);

        // ── APC Phase 2: propagate taint from return to variable ──
        if (taintTracker_.isEnabled()) {
            auto* retTaint = taintTracker_.getReturnTaint();
            if (retTaint) {
                taintTracker_.markTainted(n->name, *retTaint);
                taintTracker_.clearReturnTaint();
            }
        }

        return v;
    }

    // ── conf 常量声明 ──
    if (auto* n = dynamic_cast<ConfDecl*>(node)) {
        Value v = n->initializer ? evalNode(n->initializer.get(), env, mod) : Value::Nil();
        // 热更新时保留旧值（与 var 行为一致）
        if (env->has(n->name)) return env->get(n->name);
        env->set(n->name, v);
        constants_.insert(n->name);
        return v;
    }

    // ── lock 交互锁变量（AI 保护）──
    if (auto* n = dynamic_cast<LockVarDecl*>(node)) {
        // 热更新时保留旧值（lock 变量不随热重载更新）
        if (env->has(n->name)) return env->get(n->name);
        Value v = n->initializer ? evalNode(n->initializer.get(), env, mod) : Value::Nil();
        env->set(n->name, v);
        locked_vars_.insert(n->name);
        return v;
    }

    // ── enum 枚举声明 ──
    if (auto* n = dynamic_cast<EnumDecl*>(node)) {
        // 存储枚举名（字符串）而非序号，确保 str() 输出名称而非数字
        // 例：OrderStatus.Pending → "Pending"，str() 输出 "Pending"
        auto enumMap = std::make_shared<std::unordered_map<std::string, Value>>();
        for (auto& variant : n->variants) {
            (*enumMap)[variant.name] = Value::Str(variant.name);
        }
        Value enumVal = Value::MapOf(enumMap);
        env->set(n->name, enumVal);
        constants_.insert(n->name);
        return enumVal;
    }

    // ── 赋值 ──
    if (auto* n = dynamic_cast<Assign*>(node)) {
        // 检查是否尝试赋值给常量
        if (constants_.count(n->name))
            throw std::runtime_error("cannot assign to constant: " + n->name);
        // 交互锁检查：lock 变量在运行期间不可修改（停机模式除外）
        if (locked_vars_.count(n->name) && !stopped_mode_)
            throw std::runtime_error(
                "🔒 Cannot modify locked variable '" + n->name + "' while state machine is running.\n"
                "   Stop the machine first (run with --stopped to allow modification).");
        Value v = evalNode(n->value.get(), env, mod);
        if (!env->assign(n->name, v))
            throw std::runtime_error("assignment to undefined variable: " + n->name);

        // ── APC Phase 2: propagate taint from return/source to variable ──
        if (taintTracker_.isEnabled()) {
            auto* retTaint = taintTracker_.getReturnTaint();
            if (retTaint) {
                taintTracker_.markTainted(n->name, *retTaint);
                taintTracker_.clearReturnTaint();
            }
            // Also propagate if RHS is a tainted identifier
            if (auto* rhs = dynamic_cast<Identifier*>(n->value.get())) {
                auto* srcTaint = taintTracker_.getTaint(rhs->name);
                if (srcTaint) {
                    taintTracker_.markTainted(n->name, *srcTaint);
                }
            }
        }

        return v;
    }

    // ── 二元表达式 ──
    if (auto* n = dynamic_cast<BinaryExpr*>(node))
        return evalBinary(n, env, mod);

    // ── 三目运算符 a ? b : c ──
    if (auto* n = dynamic_cast<TernaryExpr*>(node)) {
        Value cond = evalNode(n->condition.get(), env, mod);
        return cond.isTruthy()
            ? evalNode(n->trueExpr.get(), env, mod)
            : evalNode(n->falseExpr.get(), env, mod);
    }

    // ── 一元表达式 ──
    if (auto* n = dynamic_cast<UnaryExpr*>(node)) {
        Value v = evalNode(n->operand.get(), env, mod);
        if (n->op == "!") return Value::Bool(!v.isTruthy());
        if (n->op == "-" && v.type == Value::Type::Number) return Value::Num(-v.number);
        throw std::runtime_error("invalid unary op");
    }

    // ── 函数调用 ──
    if (auto* n = dynamic_cast<CallExpr*>(node)) {
        std::vector<Value> args;
        for (auto& a : n->args) args.push_back(evalNode(a.get(), env, mod));

        // ── 具名参数 + 默认值：在调用前完整解析参数列表 ──
        if (!n->namedArgs.empty() || true) {
            // 查找函数定义，用于默认值和具名参数解析
            FnDecl* fn = nullptr;
            if (mod) {
                auto fit = mod->functions.find(n->name);
                if (fit != mod->functions.end()) fn = fit->second;
            }
            if (!fn) {
                auto fit = functions_.find(n->name);
                if (fit != functions_.end()) fn = fit->second;
            }
            if (fn && (!n->namedArgs.empty() || args.size() < fn->params.size())) {
                // 先收集具名参数的值
                std::unordered_map<std::string, Value> namedVals;
                for (auto& [pname, valNode] : n->namedArgs)
                    namedVals[pname] = evalNode(valNode.get(), env, mod);

                // 构建完整解析后的参数列表
                std::vector<Value> resolved;
                for (size_t i = 0; i < fn->params.size(); i++) {
                    auto& param = fn->params[i];
                    if (i < args.size()) {
                        resolved.push_back(args[i]);   // 位置参数优先
                    } else {
                        auto nit = namedVals.find(param.name);
                        if (nit != namedVals.end()) {
                            resolved.push_back(nit->second);   // 具名参数
                        } else if (param.defaultValue) {
                            resolved.push_back(evalNode(param.defaultValue.get(), env, mod)); // 默认值
                        } else {
                            resolved.push_back(Value::Nil());
                        }
                    }
                }
                args = std::move(resolved);
            }
        }

        // ── APC Phase 2: propagate taint from arg identifiers to __arg_N ──
        if (taintTracker_.isEnabled()) {
            for (size_t i = 0; i < n->args.size(); ++i) {
                std::string argKey = "__arg_" + std::to_string(i);
                taintTracker_.clearTaint(argKey);
                if (auto* id = dynamic_cast<Identifier*>(n->args[i].get())) {
                    auto* taint = taintTracker_.getTaint(id->name);
                    if (taint) taintTracker_.markTainted(argKey, *taint);
                }
            }
        }

        // 先检查局部变量中是否存在同名函数值
        if (env->has(n->name)) {
            try {
                Value v = env->get(n->name);
                if (v.type == Value::Type::Function && v.func)
                    return callFuncVal(v.func, std::move(args), mod);
            } catch (...) {}
        }
        return callFunction(n->name, std::move(args), mod);
    }

    // ── if ──
    if (auto* n = dynamic_cast<IfStmt*>(node)) {
        Value cond = evalNode(n->condition.get(), env, mod);
        auto& block = cond.isTruthy() ? n->thenBlock : n->elseBlock;
        auto blockEnv = std::make_shared<Environment>(env);
        for (auto& s : block) evalNode(s.get(), blockEnv, mod);
        return Value::Nil();
    }

    // ── while ──
    if (auto* n = dynamic_cast<WhileStmt*>(node)) {
        while (evalNode(n->condition.get(), env, mod).isTruthy()) {
            auto loopEnv = std::make_shared<Environment>(env);
            try {
                for (auto& s : n->body) evalNode(s.get(), loopEnv, mod);
            } catch (BreakSignal&) { goto while_end; }
              catch (ContinueSignal&) { continue; }
              catch (ReturnSignal&) { throw; }
        }
        while_end:
        return Value::Nil();
    }

    // ── break / continue ──
    if (dynamic_cast<BreakStmt*>(node))    throw BreakSignal{};
    if (dynamic_cast<ContinueStmt*>(node)) throw ContinueSignal{};

    // ── return ──
    if (auto* n = dynamic_cast<ReturnStmt*>(node)) {
        Value v = n->value ? evalNode(n->value.get(), env, mod) : Value::Nil();
        throw ReturnSignal{v};
    }

    // ── 表达式语句 ──
    if (auto* n = dynamic_cast<ExprStmt*>(node))
        return evalNode(n->expr.get(), env, mod);

    // ── 并发节点（Feature K）──────────────────────────────

    // async call(args) — 在新线程中运行函数调用，返回 Future
    if (auto* n = dynamic_cast<AsyncExpr*>(node)) {
        // 提取被调用函数名和已求值的参数
        std::string     funcName, modName;
        std::vector<Value> args;
        bool isModule = false;

        if (auto* call = dynamic_cast<CallExpr*>(n->call.get())) {
            funcName = call->name;
            for (auto& a : call->args) args.push_back(evalNode(a.get(), env, mod));
        } else if (auto* mc = dynamic_cast<ModuleCall*>(n->call.get())) {
            modName  = mc->module;
            funcName = mc->fn;
            isModule = true;
            for (auto& a : mc->args) args.push_back(evalNode(a.get(), env, mod));
        } else {
            throw std::runtime_error("async only supports function calls");
        }

        // 创建 promise/future 对
        auto promise = std::make_shared<std::promise<Value>>();
        auto sfuture = promise->get_future().share();

        Interpreter* self = this;
        std::thread t([self, promise, funcName, modName, isModule,
                        captArgs = std::move(args)]() mutable {
            GILGuard gil;  // 异步线程进入时获取 GIL
            try {
                Value result = isModule
                    ? self->callModuleFunction(modName, funcName, std::move(captArgs))
                    : self->callFunction(funcName, std::move(captArgs));
                promise->set_value(std::move(result));
            } catch (...) {
                promise->set_exception(std::current_exception());
            }
        });
        t.detach();

        pendingTasks_.push_back(sfuture);
        return Value::Future(std::make_shared<FutureVal>(std::move(sfuture)));
    }

    // await expr — 等待 Future 完成，返回结果值（释放 GIL 期间阻塞）
    if (auto* n = dynamic_cast<AwaitExpr*>(node)) {
        Value futVal = evalNode(n->expr.get(), env, mod);
        if (futVal.type != Value::Type::Future || !futVal.future)
            throw std::runtime_error("await requires a Future value");
        return futVal.future->get();  // GILRelease 在 FutureVal::get() 内部
    }

    // spawn { ... } — fire-and-forget 后台任务
    if (auto* n = dynamic_cast<SpawnStmt*>(node)) {
        // 复制 body 的 raw 指针列表（nodes 由 Program 所有，生命周期足够）
        auto promise = std::make_shared<std::promise<Value>>();
        auto sfuture = promise->get_future().share();

        // 捕获 body 节点的原始指针（由 AST 拥有）
        std::vector<ASTNode*> body;
        for (auto& s : n->body) body.push_back(s.get());

        Interpreter* self = this;
        auto spawnEnv = std::make_shared<Environment>(env);  // 快照当前作用域

        std::thread t([self, promise, body, spawnEnv, mod]() mutable {
            GILGuard gil;
            try {
                for (ASTNode* stmt : body)
                    self->evalNode(stmt, spawnEnv, mod);
                promise->set_value(Value::Nil());
            } catch (...) {
                promise->set_exception(std::current_exception());
            }
        });
        t.detach();

        pendingTasks_.push_back(sfuture);
        return Value::Nil();
    }

    // ── 跳过顶层声明节点 ──
    if (dynamic_cast<FnDecl*>(node))          return Value::Nil();
    if (dynamic_cast<PersistentBlock*>(node)) return Value::Nil();
    if (dynamic_cast<MigrateBlock*>(node))    return Value::Nil();

    // ══════════════════════════════════════════════════════
    // Spec v1.0 新节点
    // ══════════════════════════════════════════════════════

    // ── 结构体字面量 { field: val, ..., func method() {} } ──
    // 自动推断：无字段 + 所有方法均无函数体 → 接口
    if (auto* n = dynamic_cast<StructLit*>(node)) {
        if (n->interfaceName.empty() && n->fields.empty() && !n->methods.empty()) {
            bool allSignatures = true;
            for (auto& m : n->methods)
                if (!m.body.empty()) { allSignatures = false; break; }
            if (allSignatures) {
                // 自动推断为接口
                auto iface = std::make_shared<InterfaceInfo>();
                for (auto& m : n->methods) {
                    InterfaceInfo::MethodSig sig;
                    sig.name   = m.name;
                    sig.params = m.params;
                    iface->methods.push_back(std::move(sig));
                }
                return Value::InterfaceV(std::move(iface));
            }
        }

        auto typeInfo = std::make_shared<StructTypeInfo>();
        typeInfo->interfaceName = n->interfaceName;

        // Store fields
        for (auto& f : n->fields) {
            StructTypeInfo::Field fi;
            fi.name = f.name;
            if (f.defaultValue)
                fi.defaultExpr = std::shared_ptr<ASTNode>(f.defaultValue.get(),
                                                          [](ASTNode*){});  // non-owning
            typeInfo->fields.push_back(std::move(fi));
        }
        // Store methods (share body ownership through shared_ptr)
        for (auto& m : n->methods) {
            StructTypeInfo::Method mi;
            mi.name       = m.name;
            mi.params     = m.params;
            mi.returnType = m.returnType;
            for (auto& s : m.body)
                mi.body.push_back(std::shared_ptr<ASTNode>(s.get(), [](ASTNode*){}));
            typeInfo->methods.push_back(std::move(mi));
        }

        // Interface conformance check
        if (!n->interfaceName.empty()) {
            try {
                Value ifaceVal = env->get(n->interfaceName);
                if (ifaceVal.type == Value::Type::Interface && ifaceVal.iface) {
                    for (auto& sig : ifaceVal.iface->methods) {
                        if (!typeInfo->findMethod(sig.name))
                            throw std::runtime_error(
                                "struct missing method '" + sig.name +
                                "' required by interface '" + n->interfaceName + "'");
                    }
                    typeInfo->interfaceName = n->interfaceName;
                }
            } catch (std::runtime_error& e) {
                // Re-throw interface conformance errors
                if (std::string(e.what()).find("missing method") != std::string::npos)
                    throw;
                // "undefined variable" means the interface name wasn't found — ignore
            }
        }
        return Value::StructTypeV(std::move(typeInfo));
    }

    // ── 接口字面量 { func area() } ────────────────────────
    if (auto* n = dynamic_cast<InterfaceLit*>(node)) {
        auto iface = std::make_shared<InterfaceInfo>();
        iface->name = n->name;
        for (auto& m : n->methods) {
            InterfaceInfo::MethodSig sig;
            sig.name   = m.name;
            sig.params = m.params;
            iface->methods.push_back(std::move(sig));
        }
        return Value::InterfaceV(std::move(iface));
    }

    // ── 结构体具名构造 Point(x: 3, y: 4) ─────────────────
    if (auto* n = dynamic_cast<StructCreate*>(node)) {
        Value typeVal = env->get(n->typeName);
        if (typeVal.type != Value::Type::StructType || !typeVal.structType)
            throw std::runtime_error("'" + n->typeName + "' is not a struct type");
        std::vector<std::pair<std::string, Value>> initFields;
        for (auto& fi : n->fields)
            initFields.push_back({fi.name, evalNode(fi.value.get(), env, mod)});
        return createStructInst(typeVal.structType, initFields, env, mod);
    }

    // ── 匿名函数表达式 func(params) { body } ────────────────
    if (auto* n = dynamic_cast<FuncExpr*>(node)) {
        auto fv = std::make_shared<FuncVal>();
        fv->params  = n->params;
        fv->closure = env;  // 捕获当前作用域（闭包）
        for (auto& s : n->body)
            fv->ownedBody.push_back(std::shared_ptr<ASTNode>(s.get(), [](ASTNode*){}));
        return Value::FuncV(std::move(fv));
    }

    // ── exception 描述声明 ─────────────────────────────────
    if (auto* n = dynamic_cast<ExceptionDecl*>(node)) {
        if (!n->target.empty()) {
            // 执行前检查：target 函数/方法必须存在
            auto colonPos = n->target.find(':');
            if (colonPos != std::string::npos) {
                // exception Type:method — 检查结构体类型及方法
                std::string typeName   = n->target.substr(0, colonPos);
                std::string methodName = n->target.substr(colonPos + 1);
                bool found = false;
                if (env->has(typeName)) {
                    try {
                        Value tv = env->get(typeName);
                        if (tv.type == Value::Type::StructType && tv.structType)
                            found = tv.structType->findMethod(methodName) != nullptr;
                    } catch (...) {}
                }
                if (!found)
                    throw std::runtime_error("exception target not found: " + n->target
                        + " (struct type or method does not exist)");
            } else {
                // exception funcName — 检查全局函数或内置函数
                bool found = functions_.count(n->target) || builtins_.count(n->target);
                if (!found && env->has(n->target)) {
                    try {
                        Value tv = env->get(n->target);
                        if (tv.type == Value::Type::Function) found = true;
                    } catch (...) {}
                }
                if (!found)
                    throw std::runtime_error("exception target not found: " + n->target
                        + " (function does not exist)");
            }
            // 全局/方法描述：存入 exceptionDescs_
            auto& descs = exceptionDescs_[n->target];
            descs.insert(descs.end(), n->messages.begin(), n->messages.end());
        } else {
            // 内联 exception：存储当前描述（下次错误时合并输出）
            lastInlineExceptionDescs_ = n->messages;
        }
        return Value::Nil();
    }

    // ── default funcName { value } 全局默认值声明 ────────────
    if (auto* n = dynamic_cast<DefaultDecl*>(node)) {
        // 执行前检查：target 必须存在（同 exception 的检查逻辑）
        auto colonPos = n->target.find(':');
        if (colonPos != std::string::npos) {
            std::string typeName   = n->target.substr(0, colonPos);
            std::string methodName = n->target.substr(colonPos + 1);
            bool found = false;
            if (env->has(typeName)) {
                try {
                    Value tv = env->get(typeName);
                    if (tv.type == Value::Type::StructType && tv.structType)
                        found = tv.structType->findMethod(methodName) != nullptr;
                } catch (...) {}
            }
            if (!found)
                throw std::runtime_error("default target not found: " + n->target
                    + " (struct type or method does not exist)");
        } else {
            bool found = functions_.count(n->target) || builtins_.count(n->target);
            if (!found && env->has(n->target)) {
                try {
                    Value tv = env->get(n->target);
                    if (tv.type == Value::Type::Function) found = true;
                } catch (...) {}
            }
            if (!found)
                throw std::runtime_error("default target not found: " + n->target
                    + " (function does not exist)");
        }
        // 存储 body 的原始 AST 指针，调用出错时 eval
        auto& bodies = defaultBodies_[n->target];
        bodies.clear();
        for (auto& stmt : n->body)
            bodies.push_back(stmt.get());
        return Value::Nil();
    }

    // ══════════════════════════════════════════════════════
    // Phase 5-7 新节点
    // ══════════════════════════════════════════════════════

    // ── @profile 装饰的函数 ─────────────────────────────
    if (auto* n = dynamic_cast<ProfiledFnDecl*>(node)) {
        auto* fn = dynamic_cast<FnDecl*>(n->fnDecl.get());
        if (!fn)
            throw std::runtime_error("@profile: expected function declaration");
        // 注册函数
        functions_[fn->name] = fn;
        // 标记为需要 profile
        Profiler::instance().markFunction(fn->name);
        return Value::Nil();
    }

    // ── @platform 条件编译 ──────────────────────────────
    if (auto* n = dynamic_cast<PlatformDecl*>(node)) {
        // 获取当前平台
#if defined(__aarch64__) || defined(_M_ARM64)
        std::string currentPlatform = "arm64";
#elif defined(__riscv)
        std::string currentPlatform = "riscv64";
#elif defined(__x86_64__) || defined(_M_X64)
        std::string currentPlatform = "x86_64";
#else
        std::string currentPlatform = "generic";
#endif
        // 只在目标平台上执行
        if (n->target == currentPlatform || n->target == "generic"
            || n->target == "any") {
            for (auto& stmt : n->body)
                evalNode(stmt.get(), env, mod);
        }
        return Value::Nil();
    }

    // ── enum 枚举 ───────────────────────────────────────
    if (auto* n = dynamic_cast<EnumDecl*>(node)) {
        // 创建一个 Map，每个变体名 → 值
        auto m = std::make_shared<std::unordered_map<std::string, Value>>();
        for (auto& v : n->variants) {
            Value val = v.value ? evalNode(v.value.get(), env, mod) : Value::Nil();
            (*m)[v.name] = val;
            // 也设置反向映射：值 → 名（方便调试）
            if (val.type == Value::Type::Number) {
                (*m)[std::to_string((int)val.number)] = Value::Str(v.name);
            }
        }
        Value enumVal = Value::MapOf(m);
        env->set(n->name, enumVal);
        return Value::Nil();
    }

    // ── append 扩展 ─────────────────────────────────────
    if (auto* n = dynamic_cast<AppendDecl*>(node)) {
        // 查找目标类型
        if (!env->has(n->typeName))
            throw std::runtime_error("append: type '" + n->typeName + "' not found");
        Value tv = env->get(n->typeName);
        if (tv.type != Value::Type::StructType || !tv.structType)
            throw std::runtime_error("append: '" + n->typeName + "' is not a struct type");

        // 将方法添加到结构体类型
        for (auto& m : n->methods) {
            StructTypeInfo::Method method;
            method.name = m.name;
            method.params = m.params;
            method.returnType = m.returnType;
            for (auto& s : m.body)
                method.body.push_back(std::shared_ptr<ASTNode>(s.get(), [](ASTNode*){}));
            tv.structType->methods.push_back(std::move(method));
        }
        return Value::Nil();
    }

    // ── alloc(size) ─────────────────────────────────────
    if (auto* n = dynamic_cast<AllocExpr*>(node)) {
        Value sz = evalNode(n->size.get(), env, mod);
        if (sz.type != Value::Type::Number)
            throw std::runtime_error("alloc: size must be a Number");
        size_t bytes = (size_t)sz.number;
        void* ptr = std::calloc(1, bytes);
        if (!ptr)
            throw std::runtime_error("alloc: out of memory");
        // 返回 Addr 类型，使用 uintptr_t 存储，无精度损失
        return Value::AddrVal(ptr);
    }

    // ── free(ptr) ───────────────────────────────────────
    if (auto* n = dynamic_cast<FreeStmt*>(node)) {
        Value ptr = evalNode(n->ptr.get(), env, mod);
        if (ptr.type == Value::Type::Addr) {
            std::free(reinterpret_cast<void*>(ptr.addr));
        } else if (ptr.type == Value::Type::Number) {
            // 向后兼容：允许 Number 类型（但会警告精度风险）
            std::free(reinterpret_cast<void*>(static_cast<uintptr_t>(ptr.number)));
        } else {
            throw std::runtime_error("free: argument must be an Addr");
        }
        return Value::Nil();
    }

    // ── del 统一删除/释放 ────────────────────────────────
    if (auto* n = dynamic_cast<DelStmt*>(node)) {
        // del arr[i] / del map[key] — 目标是 IndexExpr
        if (auto* idx = dynamic_cast<IndexExpr*>(n->target.get())) {
            Value obj = evalNode(idx->object.get(), env, mod);
            Value key = evalNode(idx->index.get(), env, mod);
            if (obj.type == Value::Type::Array) {
                if (key.type != Value::Type::Number)
                    throw std::runtime_error("del: array index must be a Number");
                size_t i = (size_t)key.number;
                if (!obj.array || i >= obj.array->size())
                    throw std::runtime_error("del: array index out of range");
                obj.array->erase(obj.array->begin() + i);
            } else if (obj.type == Value::Type::Map) {
                if (key.type != Value::Type::String)
                    throw std::runtime_error("del: map key must be a String");
                if (!obj.map)
                    throw std::runtime_error("del: map is null");
                obj.map->erase(key.string);
            } else {
                throw std::runtime_error("del: subscript target must be an Array or Map");
            }
            return Value::Nil();
        }
        // del ptr — 目标是普通表达式（Addr 释放）
        Value target = evalNode(n->target.get(), env, mod);
        if (target.type == Value::Type::Addr) {
            std::free(reinterpret_cast<void*>(target.addr));
        } else if (target.type == Value::Type::Number) {
            // 向后兼容
            std::free(reinterpret_cast<void*>(static_cast<uintptr_t>(target.number)));
        } else {
            throw std::runtime_error("del: target must be an Addr, or use del arr[i] / del map[key]");
        }
        return Value::Nil();
    }

    // ── asm {} 内联汇编 ─────────────────────────────────
    if (auto* n = dynamic_cast<AsmBlock*>(node)) {
#if defined(__x86_64__) && defined(__GNUC__)
        // 在 x86_64 上真正执行内联汇编
        // 拼接所有指令为单个汇编块
        std::string asmCode;
        for (size_t i = 0; i < n->instructions.size(); i++) {
            if (i > 0) asmCode += "\n";
            asmCode += n->instructions[i];
        }
        if (!asmCode.empty()) {
            __asm__ volatile (".att_syntax prefix\n" : : : "memory");
            // 使用 GCC 扩展在运行时执行汇编字符串：
            // 将指令编码为机器码并通过 mmap+execute 执行
            // 分配可执行内存页
            void* execMem = mmap(nullptr, 4096,
                                 PROT_READ | PROT_WRITE | PROT_EXEC,
                                 MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
            if (execMem == MAP_FAILED)
                throw std::runtime_error("asm: mmap failed for executable memory");

            // 使用内置汇编器：调用 as 将汇编文本编译为机器码
            // 写入临时 .s 文件
            char tmplS[] = "/tmp/flux_asm_XXXXXX.s";
            int fdS = mkstemps(tmplS, 2);
            if (fdS < 0) { munmap(execMem, 4096); throw std::runtime_error("asm: mkstemp failed"); }
            // 添加返回指令（ret）以确保控制流返回
            std::string fullAsm = ".text\n.globl _flux_asm\n_flux_asm:\n" + asmCode + "\nret\n";
            if (write(fdS, fullAsm.c_str(), fullAsm.size()) < 0) {
                close(fdS); unlink(tmplS); munmap(execMem, 4096);
                throw std::runtime_error("asm: write failed");
            }
            close(fdS);

            // 汇编 → .o 文件
            std::string tmplO = std::string(tmplS) + ".o";
            std::string cmd = "as -o " + tmplO + " " + tmplS + " 2>&1";
            FILE* pipe = popen(cmd.c_str(), "r");
            std::string errMsg;
            if (pipe) {
                char buf[256];
                while (fgets(buf, sizeof(buf), pipe)) errMsg += buf;
                int rc = pclose(pipe);
                if (rc != 0) {
                    unlink(tmplS);
                    munmap(execMem, 4096);
                    throw std::runtime_error("asm: assembler error: " + errMsg);
                }
            }

            // 提取 .text 节的机器码
            cmd = "objcopy -O binary -j .text " + tmplO + " " + tmplO + ".bin 2>&1";
            pipe = popen(cmd.c_str(), "r");
            if (pipe) {
                char buf[256];
                errMsg.clear();
                while (fgets(buf, sizeof(buf), pipe)) errMsg += buf;
                int rc = pclose(pipe);
                if (rc != 0) {
                    unlink(tmplS); unlink(tmplO.c_str());
                    munmap(execMem, 4096);
                    throw std::runtime_error("asm: objcopy error: " + errMsg);
                }
            }

            // 读取机器码到可执行内存
            std::string binPath = tmplO + ".bin";
            FILE* binFile = fopen(binPath.c_str(), "rb");
            if (!binFile) {
                unlink(tmplS); unlink(tmplO.c_str()); unlink(binPath.c_str());
                munmap(execMem, 4096);
                throw std::runtime_error("asm: cannot read binary output");
            }
            size_t codeSize = fread(execMem, 1, 4096, binFile);
            fclose(binFile);

            // 清理临时文件
            unlink(tmplS);
            unlink(tmplO.c_str());
            unlink(binPath.c_str());

            if (codeSize == 0) {
                munmap(execMem, 4096);
                throw std::runtime_error("asm: empty machine code output");
            }

            // 执行机器码
            using AsmFunc = void(*)();
            auto fn = reinterpret_cast<AsmFunc>(execMem);
            fn();

            munmap(execMem, 4096);
        }
#else
        // 非 x86_64 平台：仅记录，不执行
        for (auto& inst : n->instructions) {
            std::cerr << "\033[90m[asm] " << inst << "\033[0m\n";
        }
#endif
        return Value::Nil();
    }

    // ── default { value } 语句级默认值返回 ──────────────────
    // 与 exception {} 配合，在错误条件分支中返回默认值
    if (auto* n = dynamic_cast<DefaultStmt*>(node)) {
        auto childEnv = std::make_shared<Environment>(env);
        Value result = Value::Nil();
        for (auto& stmt : n->body) {
            result = evalNode(stmt.get(), childEnv, mod);
        }
        // 像 return 一样退出当前函数
        throw ReturnSignal{result};
    }

    throw std::runtime_error("unknown AST node");
}

// ── 创建结构体实例 ─────────────────────────────────────────
Value Interpreter::createStructInst(std::shared_ptr<StructTypeInfo> type,
                                     const std::vector<std::pair<std::string,Value>>& initFields,
                                     std::shared_ptr<Environment> env, ModuleRuntime* mod) {
    auto inst = std::make_shared<StructInstInfo>();
    inst->type = type;

    // Initialize fields with defaults, then override with provided values
    for (auto& f : type->fields) {
        if (f.defaultExpr)
            inst->fields[f.name] = evalNode(f.defaultExpr.get(), env, mod);
        else
            inst->fields[f.name] = Value::Nil();
    }
    for (auto& [name, val] : initFields) {
        inst->fields[name] = val;  // override with provided value
    }
    return Value::StructInstV(std::move(inst));
}

// ── 二元运算 ──────────────────────────────────────────────
Value Interpreter::evalBinary(BinaryExpr* node, std::shared_ptr<Environment> env,
                               ModuleRuntime* mod) {
    if (node->op == "&&") {
        Value l = evalNode(node->left.get(), env, mod);
        if (!l.isTruthy()) return Value::Bool(false);
        return Value::Bool(evalNode(node->right.get(), env, mod).isTruthy());
    }
    if (node->op == "||") {
        Value l = evalNode(node->left.get(), env, mod);
        if (l.isTruthy()) return Value::Bool(true);
        return Value::Bool(evalNode(node->right.get(), env, mod).isTruthy());
    }
    Value l = evalNode(node->left.get(), env, mod);
    Value r = evalNode(node->right.get(), env, mod);
    const std::string& op = node->op;

    if (op == "+" && (l.type == Value::Type::String || r.type == Value::Type::String))
        return Value::Str(l.toString() + r.toString());

    // 数组拼接：Array + Array → 新 Array（带地址和长度变化警告）
    if (op == "+" && l.type == Value::Type::Array && r.type == Value::Type::Array) {
        size_t lLen = l.array ? l.array->size() : 0;
        size_t rLen = r.array ? r.array->size() : 0;
        auto result = std::make_shared<std::vector<Value>>();
        if (l.array) result->insert(result->end(), l.array->begin(), l.array->end());
        if (r.array) result->insert(result->end(), r.array->begin(), r.array->end());
        std::cerr << "\033[33m[array+] addr " << (void*)l.array.get()
                  << " (len " << lLen << ") + addr " << (void*)r.array.get()
                  << " (len " << rLen << ") → new addr " << (void*)result.get()
                  << " (len " << result->size() << ")\033[0m\n";
        return Value::Arr(result);
    }

    if (l.type == Value::Type::Number && r.type == Value::Type::Number) {
        double a = l.number, b = r.number;
        if (op == "+")  return Value::Num(a + b);
        if (op == "-")  return Value::Num(a - b);
        if (op == "*")  return Value::Num(a * b);
        if (op == "/")  { if (b == 0) throw std::runtime_error("division by zero"); return Value::Num(a / b); }
        if (op == "%")  return Value::Num(std::fmod(a, b));
        if (op == "<")  return Value::Bool(a < b);
        if (op == ">")  return Value::Bool(a > b);
        if (op == "<=") return Value::Bool(a <= b);
        if (op == ">=") return Value::Bool(a >= b);
        if (op == "==") return Value::Bool(a == b);
        if (op == "!=") return Value::Bool(a != b);
    }

    // ── Addr 指针算术 ──────────────────────────────────
    // Addr +/- Number → Addr（指针偏移）
    if (l.type == Value::Type::Addr && r.type == Value::Type::Number) {
        if (op == "+")  return Value::AddrVal(l.addr + (uintptr_t)r.number);
        if (op == "-")  return Value::AddrVal(l.addr - (uintptr_t)r.number);
    }
    if (l.type == Value::Type::Number && r.type == Value::Type::Addr && op == "+") {
        return Value::AddrVal((uintptr_t)l.number + r.addr);
    }
    // Addr - Addr → Number（指针距离）
    if (l.type == Value::Type::Addr && r.type == Value::Type::Addr) {
        if (op == "-")  return Value::Num((double)((ptrdiff_t)(l.addr - r.addr)));
        if (op == "==") return Value::Bool(l.addr == r.addr);
        if (op == "!=") return Value::Bool(l.addr != r.addr);
        if (op == "<")  return Value::Bool(l.addr <  r.addr);
        if (op == ">")  return Value::Bool(l.addr >  r.addr);
        if (op == "<=") return Value::Bool(l.addr <= r.addr);
        if (op == ">=") return Value::Bool(l.addr >= r.addr);
    }

    if (op == "==") return Value::Bool(l.toString() == r.toString());
    if (op == "!=") return Value::Bool(l.toString() != r.toString());

    throw std::runtime_error("invalid binary operation: " + op);
}
