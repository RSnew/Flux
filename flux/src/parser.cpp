#include "parser.h"
#include <sstream>

Parser::Parser(std::vector<Token> tokens) : tokens_(std::move(tokens)) {}

Token& Parser::current() { return tokens_[pos_]; }
Token& Parser::peek(int offset) {
    size_t idx = pos_ + offset;
    return tokens_[idx < tokens_.size() ? idx : tokens_.size() - 1];
}
Token Parser::consume() { return tokens_[pos_++]; }

Token Parser::expect(TokenType type, const std::string& msg) {
    if (!check(type)) throw ParseError(msg + " (got '" + current().value + "')", current().line);
    return consume();
}

bool Parser::check(TokenType type) const { return tokens_[pos_].type == type; }
bool Parser::match(TokenType type) { if (check(type)) { consume(); return true; } return false; }
void Parser::skipNewlines() { while (check(TokenType::NEWLINE)) consume(); }

// ── 顶层 ──────────────────────────────────────────────────
std::unique_ptr<Program> Parser::parse() {
    auto prog = std::make_unique<Program>();
    skipNewlines();
    while (!check(TokenType::EOF_TOKEN)) {
        prog->statements.push_back(parseTopLevel());
        skipNewlines();
    }
    return prog;
}

// ── 解析 @threadpool(name: "io-pool", size: 4) ───────────
NodePtr Parser::parseThreadPoolDecl() {
    expect(TokenType::LPAREN, "expected '(' after @threadpool");
    std::string poolName;
    int         poolSize = 4;
    while (!check(TokenType::RPAREN) && !check(TokenType::EOF_TOKEN)) {
        std::string key = expect(TokenType::IDENTIFIER, "expected key in @threadpool").value;
        expect(TokenType::COLON, "expected ':'");
        if (key == "name") {
            poolName = expect(TokenType::STRING, "expected string for pool name").value;
        } else if (key == "size") {
            poolSize = (int)std::stod(expect(TokenType::NUMBER, "expected number for pool size").value);
        } else {
            consume(); // 跳过未知键
        }
        if (!match(TokenType::COMMA)) break;
    }
    expect(TokenType::RPAREN, "expected ')'");
    while (match(TokenType::NEWLINE)) {}
    return std::make_unique<ThreadPoolDecl>(poolName, poolSize);
}

NodePtr Parser::parseTopLevel() {
    // @annotation 处理
    if (check(TokenType::AT)) {
        // ── @requires 可以出现多次，收集到 capabilities 列表 ──
        std::vector<CapabilityDecl> capabilities;
        while (check(TokenType::AT)) {
            // 预读：AT + REQUIRES → 解析 @requires 声明
            if (peek(1).type == TokenType::REQUIRES ||
                (peek(1).type == TokenType::IDENTIFIER && peek(1).value == "requires")) {
                consume(); // @
                consume(); // requires
                expect(TokenType::LPAREN, "expected '(' after @requires");
                // 解析 Module.permission: "scope" 或 Module: level
                std::string capModule = expect(TokenType::IDENTIFIER, "expected module name in @requires").value;
                std::string capPerm;
                std::string capScope;
                if (match(TokenType::DOT)) {
                    // Module.permission form
                    capPerm = expect(TokenType::IDENTIFIER, "expected permission after '.'").value;
                } else {
                    // Module: level form (shorthand)
                    capPerm = "";  // filled from colon value below
                }
                if (match(TokenType::COLON)) {
                    // scope string or level keyword
                    if (check(TokenType::STRING)) {
                        capScope = consume().value;
                    } else if (check(TokenType::IDENTIFIER)) {
                        std::string level = consume().value;
                        if (capPerm.empty()) capPerm = level;  // Module: none/all/allow
                        else capScope = level;
                    } else {
                        // no scope
                    }
                }
                // If permission still empty after Module: form, default to "all"
                if (capPerm.empty()) capPerm = "all";
                expect(TokenType::RPAREN, "expected ')' after @requires");
                capabilities.push_back({capModule, capPerm, capScope});
                skipNewlines();
                continue;
            }
            break;  // Not a @requires, proceed to other annotation parsing
        }

        // If we collected capabilities but next token is not @, parse the module
        if (!capabilities.empty()) {
            // After @requires, expect either another @annotation or module
            if (check(TokenType::AT)) {
                consume(); // @
            } else if (check(TokenType::MODULE)) {
                return parseModuleDecl(RestartPolicy::None, 3, "", 100, "block", std::move(capabilities));
            } else {
                throw ParseError("@requires must be followed by module declaration or another annotation", current().line);
            }
        } else {
            consume(); // @
        }

        // @threadpool(name: "io-pool", size: 4)
        if (check(TokenType::THREADPOOL)) {
            consume();
            return parseThreadPoolDecl();
        }

        // @concurrent(pool: "io-pool", queue: 100, overflow: .block)
        if (check(TokenType::CONCURRENT)) {
            consume();
            std::string poolName;
            int         poolQueue    = 100;
            std::string poolOverflow = "block";

            if (match(TokenType::LPAREN)) {
                while (!check(TokenType::RPAREN) && !check(TokenType::EOF_TOKEN)) {
                    std::string key = expect(TokenType::IDENTIFIER, "expected key in @concurrent").value;
                    expect(TokenType::COLON, "expected ':'");
                    if (key == "pool") {
                        poolName = expect(TokenType::STRING, "expected string for pool").value;
                    } else if (key == "queue") {
                        poolQueue = (int)std::stod(expect(TokenType::NUMBER, "expected number").value);
                    } else if (key == "overflow") {
                        if      (check(TokenType::DOT_BLOCK)) { consume(); poolOverflow = "block"; }
                        else if (check(TokenType::DOT_DROP))  { consume(); poolOverflow = "drop";  }
                        else if (check(TokenType::DOT_ERROR)) { consume(); poolOverflow = "error"; }
                        else throw ParseError("expected .block, .drop, or .error", current().line);
                    } else {
                        consume();
                    }
                    if (!match(TokenType::COMMA)) break;
                }
                expect(TokenType::RPAREN, "expected ')'");
            }
            skipNewlines();

            if (!check(TokenType::MODULE))
                throw ParseError("@concurrent must be followed by module declaration", current().line);
            return parseModuleDecl(RestartPolicy::None, 3, poolName, poolQueue, poolOverflow, std::move(capabilities));
        }

        // @supervised(restart: .always, maxRetries: 3)
        if (check(TokenType::SUPERVISED)) {
            consume();
            RestartPolicy rp = RestartPolicy::Always;
            int maxRetries = 3;

            if (match(TokenType::LPAREN)) {
                while (!check(TokenType::RPAREN) && !check(TokenType::EOF_TOKEN)) {
                    std::string key = expect(TokenType::IDENTIFIER, "expected key").value;
                    expect(TokenType::COLON, "expected ':'");
                    if (key == "restart") {
                        if      (check(TokenType::DOT_ALWAYS)) { consume(); rp = RestartPolicy::Always; }
                        else if (check(TokenType::DOT_NEVER))  { consume(); rp = RestartPolicy::Never; }
                        else throw ParseError("expected .always or .never", current().line);
                    } else if (key == "maxRetries") {
                        maxRetries = (int)std::stod(expect(TokenType::NUMBER, "expected number").value);
                    } else {
                        consume();
                    }
                    if (!match(TokenType::COMMA)) break;
                }
                expect(TokenType::RPAREN, "expected ')'");
            }
            skipNewlines();

            if (!check(TokenType::MODULE))
                throw ParseError("@supervised must be followed by module declaration", current().line);
            return parseModuleDecl(rp, maxRetries, "", 100, "block", std::move(capabilities));
        }

        // @profile fn/func — 性能分析装饰器
        if (check(TokenType::PROFILE)) {
            consume();
            skipNewlines();
            if (!check(TokenType::FUNC))
                throw ParseError("@profile must be followed by func declaration", current().line);
            auto fn = parseFnDecl();
            return std::make_unique<ProfiledFnDecl>(std::move(fn));
        }

        // @sanitize func — taint clearing (APC Phase 2)
        if (check(TokenType::SANITIZE) ||
            (check(TokenType::IDENTIFIER) && current().value == "sanitize")) {
            consume();
            skipNewlines();
            if (!check(TokenType::FUNC))
                throw ParseError("@sanitize must be followed by func declaration", current().line);
            auto fn = parseFnDecl();
            // Set isSanitize flag on the FnDecl
            if (auto* fd = dynamic_cast<FnDecl*>(fn.get()))
                fd->isSanitize = true;
            return fn;
        }

        // @platform("arm64") { ... }
        if (check(TokenType::PLATFORM)) {
            consume();
            return parsePlatformDecl();
        }

        throw ParseError("unknown annotation (expected requires, supervised, concurrent, threadpool, profile, or platform)", current().line);
    }

    // func (function declaration)
    if (check(TokenType::FUNC))  return parseFnDecl();
    if (check(TokenType::VAR))        return parseVarDecl();
    if (check(TokenType::LOCK))       return parseLockVarDecl();
    if (check(TokenType::CONF))       return parseConfDecl();
    if (check(TokenType::ENUM))       return parseEnumDecl();
    if (check(TokenType::PERSISTENT)) return parsePersistentBlock();
    if (check(TokenType::MODULE))     return parseModuleDecl();
    // exception — 顶层错误描述声明
    if (check(TokenType::EXCEPTION))  return parseExceptionDecl();
    // enum — 枚举声明
    if (check(TokenType::ENUM))       return parseEnumDecl();
    // append — 类型扩展
    if (check(TokenType::APPEND))     return parseAppendDecl();
    // asm — 内联汇编
    if (check(TokenType::ASM))        return parseAsmBlock();
    // test — 测试覆盖声明
    if (check(TokenType::TEST)) {
        consume();
        skipNewlines();
        NodePtr inner;
        if (check(TokenType::FUNC))       inner = parseFnDecl();
        else if (check(TokenType::VAR))   inner = parseVarDecl();
        else throw ParseError("expected 'func' or 'var' after 'test'", current().line);
        return std::make_unique<TestDecl>(std::move(inner));
    }
    // bench — 基准测试声明
    if (check(TokenType::BENCH)) {
        consume();
        skipNewlines();
        if (!check(TokenType::FUNC))
            throw ParseError("expected 'func' after 'bench'", current().line);
        NodePtr inner = parseFnDecl();
        return std::make_unique<BenchDecl>(std::move(inner));
    }
    return parseStatement();
}

// migrate { version: 1, errors: 0 }
NodePtr Parser::parseMigrateBlock() {
    expect(TokenType::MIGRATE, "expected 'migrate'");
    skipNewlines();
    expect(TokenType::LBRACE, "expected '{' after migrate");
    skipNewlines();

    auto block = std::make_unique<MigrateBlock>();

    while (!check(TokenType::RBRACE) && !check(TokenType::EOF_TOKEN)) {
        MigrateField field;
        field.name  = expect(TokenType::IDENTIFIER, "expected field name").value;
        expect(TokenType::COLON, "expected ':' after field name");
        field.value = parseExpr();
        block->fields.push_back(std::move(field));
        match(TokenType::COMMA);
        while (match(TokenType::NEWLINE)) {}
    }

    expect(TokenType::RBRACE, "expected '}' to close migrate block");
    while (match(TokenType::NEWLINE)) {}
    return block;
}

NodePtr Parser::parseModuleDecl(RestartPolicy rp, int maxRetries,
                                  std::string poolName, int poolQueue,
                                  std::string poolOverflow,
                                  std::vector<CapabilityDecl> caps) {
    expect(TokenType::MODULE, "expected 'module'");
    std::string name = expect(TokenType::IDENTIFIER, "expected module name").value;
    skipNewlines();
    expect(TokenType::LBRACE, "expected '{' after module name");
    skipNewlines();

    std::vector<NodePtr> body;
    while (!check(TokenType::RBRACE) && !check(TokenType::EOF_TOKEN)) {
        if      (check(TokenType::FUNC)) body.push_back(parseFnDecl());
        else if (check(TokenType::PERSISTENT)) body.push_back(parsePersistentBlock());
        else if (check(TokenType::MIGRATE))    body.push_back(parseMigrateBlock());
        else if (check(TokenType::VAR))        body.push_back(parseVarDecl());
        else                                   body.push_back(parseStatement());
        skipNewlines();
    }
    expect(TokenType::RBRACE, "expected '}' to close module");
    while (match(TokenType::NEWLINE)) {}
    return std::make_unique<ModuleDecl>(name, std::move(body), rp, maxRetries,
                                        poolName, poolQueue, poolOverflow, std::move(caps));
}

// persistent { visits: 0, errors: 0 }
NodePtr Parser::parsePersistentBlock() {
    expect(TokenType::PERSISTENT, "expected 'persistent'");
    skipNewlines();
    expect(TokenType::LBRACE, "expected '{' after persistent");
    skipNewlines();

    auto block = std::make_unique<PersistentBlock>();

    while (!check(TokenType::RBRACE) && !check(TokenType::EOF_TOKEN)) {
        PersistentField field;
        field.name = expect(TokenType::IDENTIFIER, "expected field name").value;
        expect(TokenType::COLON, "expected ':' after field name");
        field.defaultValue = parseExpr();
        block->fields.push_back(std::move(field));
        // 可选逗号或换行
        match(TokenType::COMMA);
        while (match(TokenType::NEWLINE)) {}
    }

    expect(TokenType::RBRACE, "expected '}' to close persistent block");
    while (match(TokenType::NEWLINE)) {}
    return block;
}

std::unique_ptr<FnDecl> Parser::parseFnDecl() {
    if (check(TokenType::FUNC)) consume();
    else throw ParseError("expected 'func'", current().line);
    std::string name = expect(TokenType::IDENTIFIER, "expected function name").value;
    expect(TokenType::LPAREN, "expected '('");

    std::vector<Param> params;
    while (!check(TokenType::RPAREN) && !check(TokenType::EOF_TOKEN)) {
        Param p;
        if (check(TokenType::DOT)) {
            // .paramName: defaultExpr — 带默认值的具名参数
            consume(); // .
            p.name = expect(TokenType::IDENTIFIER, "expected parameter name after '.'").value;
            expect(TokenType::COLON, "expected ':' after named parameter");
            p.defaultValue = parseExpr();
        } else {
            p.name = expect(TokenType::IDENTIFIER, "expected parameter name").value;
            if (match(TokenType::COLON))
                p.type = expect(TokenType::IDENTIFIER, "expected type").value;
        }
        params.push_back(std::move(p));
        if (!match(TokenType::COMMA)) break;
    }
    expect(TokenType::RPAREN, "expected ')'");

    std::string retType;
    if (match(TokenType::ARROW))
        retType = expect(TokenType::IDENTIFIER, "expected return type").value;

    // 合约检查：requires { ... } ensures { ... }（在函数体 { 之前）
    skipNewlines();
    std::vector<NodePtr> preconditions;
    std::vector<NodePtr> postconditions;
    if (check(TokenType::REQUIRES)) {
        consume();
        preconditions = parseContractBlock();
        skipNewlines();
    }
    if (check(TokenType::ENSURES)) {
        consume();
        postconditions = parseContractBlock();
        skipNewlines();
    }

    auto body = parseBlock();
    auto fn = std::make_unique<FnDecl>(name, std::move(params), retType, std::move(body));

    // 如果有合约，包装为 ContractFnDecl
    if (!preconditions.empty() || !postconditions.empty()) {
        // 把 FnDecl 包装在 ContractFnDecl 中（调用方检测 ContractFnDecl 即可）
        // 注意：返回类型仍然是 unique_ptr<FnDecl>，但实际上 parseTopLevel 会处理
        // 这里我们直接在 FnDecl 中嵌入合约（存在外部包装）
        // 将合约信息存入一个全局表，在 parseTopLevel 中包装
        // 简化方案：返回 FnDecl，由 parseTopLevel 检查
        fn->preconditions_ = std::move(preconditions);
        fn->postconditions_ = std::move(postconditions);
    }

    return fn;
}

// ── 语句 ──────────────────────────────────────────────────
NodePtr Parser::parseStatement() {
    skipNewlines();
    if (check(TokenType::VAR))    return parseVarDecl();
    if (check(TokenType::CONF))   return parseConfDecl();
    if (check(TokenType::ENUM))   return parseEnumDecl();
    if (check(TokenType::FUNC)) return parseFnDecl();
    if (check(TokenType::IF))     return parseIf();
    if (check(TokenType::WHILE))  return parseWhile();
    if (check(TokenType::FOR))    return parseForIn();
    if (check(TokenType::RETURN)) return parseReturn();
    if (check(TokenType::BREAK))    { consume(); return std::make_unique<BreakStmt>(); }
    if (check(TokenType::CONTINUE)) { consume(); return std::make_unique<ContinueStmt>(); }
    if (check(TokenType::SPAWN))  return parseSpawn();
    // inline exception { "..." }
    if (check(TokenType::EXCEPTION)) return parseExceptionDecl();
    // free(ptr) 语句（向后兼容，已废弃）
    if (check(TokenType::FREE)) {
        consume();
        expect(TokenType::LPAREN, "expected '(' after free");
        auto ptr = parseExpr();
        expect(TokenType::RPAREN, "expected ')'");
        return std::make_unique<FreeStmt>(std::move(ptr));
    }
    // del 统一删除/释放语句
    // del ptr       → 释放 Addr 内存
    // del arr[i]    → 删除数组元素
    // del map[key]  → 删除 Map 键值对
    if (check(TokenType::DEL)) {
        consume();
        auto target = parseExpr();
        return std::make_unique<DelStmt>(std::move(target));
    }
    // default — 全局声明 or 语句级默认值
    if (check(TokenType::DEFAULT)) {
        consume(); // default
        skipNewlines();
        // default funcName { ... } 或 default Type:method { ... }
        if (check(TokenType::IDENTIFIER)) {
            std::string target = current().value;
            consume();
            // Type:method 形式
            if (check(TokenType::COLON)) {
                consume();
                if (!check(TokenType::IDENTIFIER))
                    throw std::runtime_error("expected method name after ':'");
                target += ":" + current().value;
                consume();
            }
            skipNewlines();
            auto body = parseBlock();
            return std::make_unique<DefaultDecl>(target, std::move(body));
        }
        // default { value } — 语句级内联
        auto body = parseBlock();
        return std::make_unique<DefaultStmt>(std::move(body));
    }

    // 赋值 or 表达式语句
    auto expr = parseExpr();

    // 检查是否是赋值：x = ... 或 state.field = ... 或 arr[i] = ...
    if (check(TokenType::ASSIGN)) {
        consume(); // =
        auto val = parseExpr();

        if (auto* sa = dynamic_cast<StateAccess*>(expr.get())) {
            std::string field = sa->field;
            expr = std::make_unique<StateAssign>(field, std::move(val));
        } else if (auto* ie = dynamic_cast<IndexExpr*>(expr.get())) {
            auto obj = std::move(ie->object);
            auto idx = std::move(ie->index);
            expr = std::make_unique<IndexAssign>(std::move(obj), std::move(idx), std::move(val));
        } else if (auto* mc = dynamic_cast<ModuleCall*>(expr.get())) {
            // obj.field = value — struct field assignment (e.g. self.x = ...)
            // ModuleCall with no args represents a zero-arg field/method access
            auto objExpr = std::make_unique<Identifier>(mc->module);
            expr = std::make_unique<FieldAssign>(std::move(objExpr), mc->fn, std::move(val));
        } else if (auto* id = dynamic_cast<Identifier*>(expr.get())) {
            expr = std::make_unique<Assign>(id->name, std::move(val));
        } else {
            throw ParseError("invalid assignment target", current().line);
        }
    }

    // 跳过换行
    while (match(TokenType::NEWLINE)) {}
    return std::make_unique<ExprStmt>(std::move(expr));
}

NodePtr Parser::parseVarDecl() {
    consume(); // var
    std::string name = expect(TokenType::IDENTIFIER, "expected variable name").value;
    std::string typeAnnotation;
    bool        isInterface = false;
    if (match(TokenType::COLON)) {
        // Check for `interface` type annotation
        if (check(TokenType::INTERFACE)) {
            isInterface = true;
            consume(); // interface
        } else {
            typeAnnotation = expect(TokenType::IDENTIFIER, "expected type").value;
        }
    }
    expect(TokenType::ASSIGN, "expected '=' in variable declaration");
    // var name = specify { ... } — 规格声明
    if (check(TokenType::SPECIFY)) {
        return parseSpecifyDecl(name);
    }
    NodePtr init;
    if (isInterface && check(TokenType::LBRACE)) {
        // var Shape: interface = { func area() ... }
        init = parseInterfaceLit();
    } else if (!isInterface && check(TokenType::IDENTIFIER) && peek().type == TokenType::LBRACE) {
        // var Circle = Shape { ... } — struct implementing interface
        std::string ifaceName = consume().value;
        init = parseStructLit(ifaceName);
    } else {
        init = parseExpr();
    }
    while (match(TokenType::NEWLINE)) {}
    return std::make_unique<VarDecl>(name, typeAnnotation, std::move(init),
                                     isInterface);
}

// lock TypeName varName { expr } — 交互锁变量（AI 保护，停机才可修改）
NodePtr Parser::parseLockVarDecl() {
    consume(); // lock
    // 可选类型注解（类型名 变量名）
    std::string typeAnnotation;
    std::string name;
    // 第一个 IDENTIFIER：如果后面还跟着 IDENTIFIER，则第一个是类型，第二个是变量名
    std::string first = expect(TokenType::IDENTIFIER, "expected type or variable name after 'lock'").value;
    if (check(TokenType::IDENTIFIER)) {
        typeAnnotation = first;
        name = consume().value;
    } else {
        name = first;
    }
    // 初始化块：{ expr } 或直接 = expr
    NodePtr init;
    if (check(TokenType::LBRACE)) {
        consume(); // {
        while (match(TokenType::NEWLINE)) {}
        init = parseExpr();
        while (match(TokenType::NEWLINE)) {}
        expect(TokenType::RBRACE, "expected '}' closing lock initializer");
    } else if (match(TokenType::ASSIGN)) {
        init = parseExpr();
    } else {
        // 无初始值，默认 null
        init = std::make_unique<NilLit>();
    }
    while (match(TokenType::NEWLINE)) {}
    return std::make_unique<LockVarDecl>(name, typeAnnotation, std::move(init));
}

// conf MAX = 100 — 常量声明（运行时只读）
NodePtr Parser::parseConfDecl() {
    consume(); // conf
    std::string name = expect(TokenType::IDENTIFIER, "expected constant name").value;
    std::string typeAnnotation;
    if (match(TokenType::COLON))
        typeAnnotation = expect(TokenType::IDENTIFIER, "expected type").value;
    expect(TokenType::ASSIGN, "expected '=' in conf declaration");
    auto init = parseExpr();
    while (match(TokenType::NEWLINE)) {}
    return std::make_unique<ConfDecl>(name, typeAnnotation, std::move(init));
}

// enum Direction { North = 0, South = 1 }
// parseEnumDecl — PR 版本已合并到下方 main 版本

NodePtr Parser::parseIf() {
    consume(); // if
    auto cond = parseExpr();
    auto thenBlock = parseBlock();
    std::vector<NodePtr> elseBlock;
    skipNewlines();
    if (match(TokenType::ELSE)) {
        skipNewlines();
        if (check(TokenType::IF)) {
            // else if → parse as single if statement in else block
            elseBlock.push_back(parseIf());
        } else {
            elseBlock = parseBlock();
        }
    }
    return std::make_unique<IfStmt>(std::move(cond), std::move(thenBlock), std::move(elseBlock));
}

NodePtr Parser::parseWhile() {
    consume(); // while
    auto cond = parseExpr();
    auto body = parseBlock();
    return std::make_unique<WhileStmt>(std::move(cond), std::move(body));
}

NodePtr Parser::parseForIn() {
    consume(); // for
    std::string var = expect(TokenType::IDENTIFIER, "expected variable name").value;
    expect(TokenType::IN, "expected 'in' after variable");

    NodePtr iterable;
    // 尝试解析区间范围 [start, end] 或 [start, end)
    if (check(TokenType::LBRACKET)) {
        size_t savedPos = pos_;
        try {
            consume(); // [
            auto start = parseExpr();
            expect(TokenType::COMMA, "expected ','");
            auto end   = parseExpr();
            bool inclusive = false;
            if (check(TokenType::RBRACKET)) { consume(); inclusive = true;  }  // [a, b]
            else if (check(TokenType::RPAREN)) { consume(); inclusive = false; }  // [a, b)
            else throw ParseError("expected ']' or ')' after interval end", current().line);
            iterable = std::make_unique<IntervalRange>(std::move(start), std::move(end), inclusive);
        } catch (...) {
            pos_ = savedPos;
            iterable = parseExpr();  // 普通数组
        }
    } else {
        iterable = parseExpr();
    }

    auto body = parseBlock();
    return std::make_unique<ForIn>(var, std::move(iterable), std::move(body));
}

NodePtr Parser::parseReturn() {
    consume(); // return
    if (check(TokenType::NEWLINE) || check(TokenType::RBRACE)) {
        while (match(TokenType::NEWLINE)) {}
        return std::make_unique<ReturnStmt>(nullptr);
    }
    auto val = parseExpr();
    while (match(TokenType::NEWLINE)) {}
    return std::make_unique<ReturnStmt>(std::move(val));
}

std::vector<NodePtr> Parser::parseBlock() {
    skipNewlines();
    expect(TokenType::LBRACE, "expected '{'");
    skipNewlines();
    std::vector<NodePtr> stmts;
    while (!check(TokenType::RBRACE) && !check(TokenType::EOF_TOKEN)) {
        stmts.push_back(parseStatement());
        skipNewlines();
    }
    expect(TokenType::RBRACE, "expected '}'");
    return stmts;
}

// spawn { ... } — 启动独立的并发任务（fire-and-forget）
NodePtr Parser::parseSpawn() {
    consume(); // spawn
    auto body = parseBlock();
    while (match(TokenType::NEWLINE)) {}
    return std::make_unique<SpawnStmt>(std::move(body));
}

// ── 表达式（递归下降）─────────────────────────────────────
// parseExpr → parseTernary → parseOr → ... → parsePrimary
NodePtr Parser::parseExpr() {
    auto expr = parseOr();
    if (check(TokenType::QUESTION)) {
        consume();
        auto trueExpr = parseExpr();
        expect(TokenType::COLON, "expected ':' in ternary expression");
        auto falseExpr = parseExpr();
        return std::make_unique<TernaryExpr>(std::move(expr), std::move(trueExpr), std::move(falseExpr));
    }
    return expr;
}

NodePtr Parser::parseOr() {
    auto left = parseAnd();
    while (check(TokenType::OR)) {
        consume();
        left = std::make_unique<BinaryExpr>("||", std::move(left), parseAnd());
    }
    return left;
}

NodePtr Parser::parseAnd() {
    auto left = parseEquality();
    while (check(TokenType::AND)) {
        consume();
        left = std::make_unique<BinaryExpr>("&&", std::move(left), parseEquality());
    }
    return left;
}

NodePtr Parser::parseEquality() {
    auto left = parseComparison();
    while (check(TokenType::EQ) || check(TokenType::NEQ)) {
        std::string op = consume().value;
        left = std::make_unique<BinaryExpr>(op, std::move(left), parseComparison()); // op is now "==" or "!=" directly
    }
    return left;
}

NodePtr Parser::parseComparison() {
    auto left = parseAddSub();
    while (check(TokenType::LT) || check(TokenType::GT) ||
           check(TokenType::LEQ) || check(TokenType::GEQ)) {
        std::string op = consume().value;
        left = std::make_unique<BinaryExpr>(op, std::move(left), parseAddSub());
    }
    return left;
}

NodePtr Parser::parseAddSub() {
    auto left = parseMulDiv();
    while (check(TokenType::PLUS) || check(TokenType::MINUS)) {
        std::string op = consume().value;
        left = std::make_unique<BinaryExpr>(op, std::move(left), parseMulDiv());
    }
    return left;
}

NodePtr Parser::parseMulDiv() {
    auto left = parseUnary();
    while (check(TokenType::STAR) || check(TokenType::SLASH) || check(TokenType::PERCENT)) {
        std::string op = consume().value;
        left = std::make_unique<BinaryExpr>(op, std::move(left), parseUnary());
    }
    return left;
}

NodePtr Parser::parseUnary() {
    if (check(TokenType::NOT))   { consume(); return std::make_unique<UnaryExpr>("!", parseUnary()); }
    if (check(TokenType::MINUS)) { consume(); return std::make_unique<UnaryExpr>("-", parseUnary()); }
    // async <call> — 异步执行函数调用，返回 Future 值
    if (check(TokenType::ASYNC)) {
        consume();
        auto call = parsePrimary();   // 解析被调用的函数（CallExpr 或 ModuleCall）
        return std::make_unique<AsyncExpr>(std::move(call));
    }
    // await <expr> — 等待 Future，返回其结果值
    if (check(TokenType::AWAIT)) {
        consume();
        auto expr = parseUnary();
        return std::make_unique<AwaitExpr>(std::move(expr));
    }
    return parsePrimary();
}

NodePtr Parser::parsePrimary() {
    // 数字
    if (check(TokenType::NUMBER)) {
        double v = std::stod(current().value);
        consume();
        return std::make_unique<NumberLit>(v);
    }
    // 字符串
    if (check(TokenType::STRING)) {
        std::string v = current().value;
        consume();
        return std::make_unique<StringLit>(v);
    }
    // null 字面量
    if (check(TokenType::NULL_TOKEN))   { consume(); return std::make_unique<NilLit>(); }
    // alloc(size) 表达式
    if (check(TokenType::ALLOC)) {
        consume();
        expect(TokenType::LPAREN, "expected '(' after alloc");
        auto sz = parseExpr();
        expect(TokenType::RPAREN, "expected ')'");
        return std::make_unique<AllocExpr>(std::move(sz));
    }
    // bool
    if (check(TokenType::TRUE))  { consume(); return std::make_unique<BoolLit>(true); }
    if (check(TokenType::FALSE)) { consume(); return std::make_unique<BoolLit>(false); }

    // 数组字面量 [1, 2, 3]
    if (check(TokenType::LBRACKET)) {
        consume(); // [
        std::vector<NodePtr> elems;
        skipNewlines();
        while (!check(TokenType::RBRACKET) && !check(TokenType::EOF_TOKEN)) {
            elems.push_back(parseExpr());
            skipNewlines();
            if (!match(TokenType::COMMA)) break;
            skipNewlines();
        }
        expect(TokenType::RBRACKET, "expected ']'");
        NodePtr arr = std::make_unique<ArrayLit>(std::move(elems));
        // 支持立即访问 [1,2,3][0]
        while (check(TokenType::LBRACKET)) {
            consume();
            auto idx = parseExpr();
            expect(TokenType::RBRACKET, "expected ']'");
            arr = std::make_unique<IndexExpr>(std::move(arr), std::move(idx));
        }
        return arr;
    }

    // struct literal { field: val, func method() {} }
    if (check(TokenType::LBRACE)) {
        return parseStructLit("");
    }

    // func — 匿名函数 func(params) { body } 或 func(s) 迭代器
    if (check(TokenType::FUNC) && peek().type == TokenType::LPAREN) {
        // 向前扫描：找到匹配的 ) 后如果紧跟 { 或 ->，就是匿名函数
        size_t savedPos = pos_;
        consume(); // func
        consume(); // (
        int depth = 1;
        while (depth > 0 && !check(TokenType::EOF_TOKEN)) {
            if (check(TokenType::LPAREN)) depth++;
            if (check(TokenType::RPAREN)) depth--;
            if (depth > 0) consume();
        }
        // 现在 current() 应该是 )
        bool isAnonFunc = false;
        if (check(TokenType::RPAREN)) {
            // 看 ) 后面是不是 { 或 ->
            auto& after = peek();
            if (after.type == TokenType::LBRACE || after.type == TokenType::ARROW)
                isAnonFunc = true;
        }
        pos_ = savedPos;  // 回退

        if (isAnonFunc) {
            // 匿名函数：func(params) { body }
            consume(); // func
            expect(TokenType::LPAREN, "expected '('");
            std::vector<Param> params;
            while (!check(TokenType::RPAREN) && !check(TokenType::EOF_TOKEN)) {
                Param p;
                p.name = expect(TokenType::IDENTIFIER, "expected parameter name").value;
                if (match(TokenType::COLON))
                    p.type = expect(TokenType::IDENTIFIER, "expected type").value;
                params.push_back(std::move(p));
                if (!match(TokenType::COMMA)) break;
            }
            expect(TokenType::RPAREN, "expected ')'");
            std::string retType;
            if (match(TokenType::ARROW))
                retType = expect(TokenType::IDENTIFIER, "expected return type").value;
            auto body = parseBlock();
            return std::make_unique<FuncExpr>(std::move(params), retType, std::move(body));
        } else {
            // func(s) — 迭代结构体方法
            consume(); // func
            consume(); // (
            std::vector<NodePtr> args;
            auto arg = parseExpr();
            args.push_back(std::move(arg));
            expect(TokenType::RPAREN, "expected ')'");
            return std::make_unique<CallExpr>("__func_iter__", std::move(args));
        }
    }

    // 标识符 or 函数调用 or state.field or Module.fn() or arr[i] or arr.method()
    if (check(TokenType::IDENTIFIER) || check(TokenType::STATE)) {
        std::string name = consume().value;

        // state.field 访问（支持后续链式调用 state.titles.push() 等）
        if (name == "state" && check(TokenType::DOT)) {
            consume(); // .
            std::string field = expect(TokenType::IDENTIFIER, "expected field name after 'state.'").value;
            NodePtr node = std::make_unique<StateAccess>(field);
            // 进入后缀链循环，支持 state.xxx[i] / state.xxx.method() 等
            while (true) {
                bool isDotEnum = check(TokenType::DOT_ERROR)  || check(TokenType::DOT_BLOCK)
                              || check(TokenType::DOT_DROP)   || check(TokenType::DOT_ALWAYS)
                              || check(TokenType::DOT_NEVER);
                if (check(TokenType::LBRACKET)) {
                    consume();
                    auto idx = parseExpr();
                    expect(TokenType::RBRACKET, "expected ']'");
                    node = std::make_unique<IndexExpr>(std::move(node), std::move(idx));
                } else if (check(TokenType::DOT) || isDotEnum) {
                    std::string member;
                    if (isDotEnum) {
                        auto tok = consume();
                        member = tok.value.substr(1);
                    } else {
                        consume(); // .
                        if      (check(TokenType::IDENTIFIER)) member = consume().value;
                        else if (check(TokenType::ASYNC))      { consume(); member = "async"; }
                        else if (check(TokenType::AWAIT))      { consume(); member = "await"; }
                        else if (check(TokenType::FUNC))       { consume(); member = "func"; }
                        else if (check(TokenType::APPEND))     { consume(); member = "append"; }
                        else throw ParseError("expected member name after '.'", current().line);
                    }
                    if (check(TokenType::LPAREN)) {
                        consume();
                        std::vector<NodePtr> args;
                        while (!check(TokenType::RPAREN) && !check(TokenType::EOF_TOKEN)) {
                            if (check(TokenType::IDENTIFIER) && peek().type == TokenType::COLON) {
                                consume(); consume();
                            }
                            args.push_back(parseExpr());
                            if (!match(TokenType::COMMA)) break;
                        }
                        expect(TokenType::RPAREN, "expected ')'");
                        node = std::make_unique<MethodCall>(std::move(node), member, std::move(args));
                    } else {
                        node = std::make_unique<MethodCall>(std::move(node), member, std::vector<NodePtr>{});
                    }
                } else {
                    break;
                }
            }
            return node;
        }

        NodePtr node;

        // 函数调用（检测具名参数 name: val 格式 → 结构体构造）
        if (match(TokenType::LPAREN)) {
            // Peek: if first arg looks like "IDENTIFIER COLON", it's named (struct construction)
            bool isNamed = (check(TokenType::IDENTIFIER) && peek().type == TokenType::COLON);
            if (isNamed) {
                // 解析具名参数 → StructCreate
                auto sc = std::make_unique<StructCreate>();
                sc->typeName = name;
                while (!check(TokenType::RPAREN) && !check(TokenType::EOF_TOKEN)) {
                    StructFieldInit fi;
                    fi.name  = expect(TokenType::IDENTIFIER, "expected field name").value;
                    expect(TokenType::COLON, "expected ':'");
                    fi.value = parseExpr();
                    sc->fields.push_back(std::move(fi));
                    if (!match(TokenType::COMMA)) break;
                }
                expect(TokenType::RPAREN, "expected ')'");
                return sc;
            }
            std::vector<NodePtr> args;
            std::vector<std::pair<std::string, NodePtr>> namedArgs;
            skipNewlines(); // 允许跨行调用
            while (!check(TokenType::RPAREN) && !check(TokenType::EOF_TOKEN)) {
                if (check(TokenType::DOT) && peek(1).type == TokenType::IDENTIFIER
                    && peek(2).type == TokenType::COLON) {
                    // .paramName: value — 具名参数
                    consume(); // .
                    std::string pname = consume().value; // paramName
                    consume(); // :
                    namedArgs.push_back({pname, parseExpr()});
                } else {
                    args.push_back(parseExpr());
                }
                if (!match(TokenType::COMMA)) break;
                skipNewlines(); // 允许参数之间换行
            }
            skipNewlines();
            expect(TokenType::RPAREN, "expected ')'");
            auto callNode = std::make_unique<CallExpr>(name, std::move(args));
            callNode->namedArgs = std::move(namedArgs);
            node = std::move(callNode);
        } else {
            node = std::make_unique<Identifier>(name);
        }

        // 后缀链：arr[i]、arr.method()、Module.fn()
        while (true) {
            // 处理 DOT_* 枚举 token 作为成员访问 (.error, .block, .drop, .always, .never)
            // 这允许 log.error(...) 等语法正常工作
            bool isDotEnum = check(TokenType::DOT_ERROR)  || check(TokenType::DOT_BLOCK)
                          || check(TokenType::DOT_DROP)   || check(TokenType::DOT_ALWAYS)
                          || check(TokenType::DOT_NEVER);
            if (check(TokenType::LBRACKET)) {
                // arr[i] 下标访问
                consume();
                auto idx = parseExpr();
                expect(TokenType::RBRACKET, "expected ']'");
                node = std::make_unique<IndexExpr>(std::move(node), std::move(idx));
            } else if (check(TokenType::DOT) || isDotEnum) {
                std::string member;
                if (isDotEnum) {
                    // DOT_ERROR → member = "error" etc
                    auto tok = consume();
                    member = tok.value.substr(1); // strip leading '.'
                } else {
                    consume(); // .
                    // DOT 后可跟标识符或部分关键字（async/await/func）作为成员名
                    if      (check(TokenType::IDENTIFIER)) member = consume().value;
                    else if (check(TokenType::ASYNC))      { consume(); member = "async"; }
                    else if (check(TokenType::AWAIT))      { consume(); member = "await"; }
                    else if (check(TokenType::FUNC))
                                                           { consume(); member = "func"; }
                    else if (check(TokenType::PLATFORM))   { consume(); member = "platform"; }
                    else if (check(TokenType::APPEND))     { consume(); member = "append"; }
                    else throw ParseError("expected member name after '.'", current().line);
                }

                if (check(TokenType::LPAREN)) {
                    // .method(...) 调用
                    // 支持：具名参数 name: value、.paramName: value（默认参数）
                    consume();
                    std::vector<NodePtr> args;
                    std::vector<std::pair<std::string, NodePtr>> namedArgs;
                    skipNewlines(); // 允许跨行调用
                    while (!check(TokenType::RPAREN) && !check(TokenType::EOF_TOKEN)) {
                        if (check(TokenType::DOT) && peek(1).type == TokenType::IDENTIFIER
                            && peek(2).type == TokenType::COLON) {
                            // .paramName: value — 具名默认参数
                            consume(); // .
                            std::string pname = consume().value;
                            consume(); // :
                            namedArgs.push_back({pname, parseExpr()});
                        } else if (check(TokenType::IDENTIFIER) && peek().type == TokenType::COLON) {
                            // name: value — 旧式具名参数，跳过名字仅取值（位置参数）
                            consume(); // name
                            consume(); // :
                            args.push_back(parseExpr());
                        } else {
                            args.push_back(parseExpr());
                        }
                        if (!match(TokenType::COMMA)) break;
                        skipNewlines(); // 允许参数之间换行
                    }
                    skipNewlines();
                    expect(TokenType::RPAREN, "expected ')'");

                    if (member == "async") {
                        // Module.fn.async(args) → AsyncCall（跨 pool 调用）
                        auto* mc = dynamic_cast<ModuleCall*>(node.get());
                        if (mc && mc->args.empty()) {
                            node = std::make_unique<AsyncCall>(mc->module, mc->fn, std::move(args));
                        } else {
                            throw ParseError(".async() must follow a Module.fn reference (no preceding args)", current().line);
                        }
                    } else if (auto* id = dynamic_cast<Identifier*>(node.get())) {
                        // 判断是否是 Module.fn（对象是纯标识符）
                        auto mc = std::make_unique<ModuleCall>(id->name, member, std::move(args));
                        mc->namedArgs = std::move(namedArgs);
                        node = std::move(mc);
                    } else {
                        node = std::make_unique<MethodCall>(std::move(node), member, std::move(args));
                    }
                } else {
                    // 无括号：字段访问 / Module.fn 函数引用（为后续 .async() 做准备）
                    if (auto* id = dynamic_cast<Identifier*>(node.get())) {
                        node = std::make_unique<ModuleCall>(id->name, member, std::vector<NodePtr>{});
                    } else {
                        node = std::make_unique<MethodCall>(std::move(node), member, std::vector<NodePtr>{});
                    }
                }
            } else {
                break;
            }
        }
        return node;
    }

    // 括号表达式
    if (match(TokenType::LPAREN)) {
        auto expr = parseExpr();
        expect(TokenType::RPAREN, "expected ')'");
        return expr;
    }

    throw ParseError("unexpected token '" + current().value + "'", current().line);
}

// ══════════════════════════════════════════════════════════
// Spec v1.0 新解析方法
// ══════════════════════════════════════════════════════════

// ── 结构体字面量解析 ──────────────────────────────────────
// { field: val, ..., func method(params) { body } }
// interfaceName 不为空时：var Circle = Shape { ... }
NodePtr Parser::parseStructLit(std::string interfaceName) {
    expect(TokenType::LBRACE, "expected '{' for struct literal");
    skipNewlines();

    auto s = std::make_unique<StructLit>();
    s->interfaceName = std::move(interfaceName);

    while (!check(TokenType::RBRACE) && !check(TokenType::EOF_TOKEN)) {
        skipNewlines();
        if (check(TokenType::RBRACE)) break;

        if (check(TokenType::FUNC)) {
            // struct method: func name(params) { body }
            consume(); // fn / func
            StructMethodDef m;
            m.name = expect(TokenType::IDENTIFIER, "expected method name").value;
            expect(TokenType::LPAREN, "expected '('");
            while (!check(TokenType::RPAREN) && !check(TokenType::EOF_TOKEN)) {
                Param p;
                p.name = expect(TokenType::IDENTIFIER, "expected parameter name").value;
                if (match(TokenType::COLON))
                    p.type = expect(TokenType::IDENTIFIER, "expected type").value;
                m.params.push_back(std::move(p));
                if (!match(TokenType::COMMA)) break;
            }
            expect(TokenType::RPAREN, "expected ')'");
            if (match(TokenType::ARROW))
                m.returnType = expect(TokenType::IDENTIFIER, "expected return type").value;
            // 方法体可选：有 { → 完整方法, 无 → 纯签名（接口自动推断）
            if (check(TokenType::LBRACE))
                m.body = parseBlock();
            s->methods.push_back(std::move(m));
        } else if (check(TokenType::IDENTIFIER)) {
            // struct field: name: default_value
            StructFieldDef f;
            f.name         = consume().value;
            expect(TokenType::COLON, "expected ':' after field name");
            f.defaultValue = parseExpr();
            s->fields.push_back(std::move(f));
        } else {
            throw ParseError("expected field or method in struct literal", current().line);
        }

        match(TokenType::COMMA);
        skipNewlines();
    }
    expect(TokenType::RBRACE, "expected '}' to close struct literal");
    while (match(TokenType::NEWLINE)) {}
    return s;
}

// ── 接口字面量解析 ────────────────────────────────────────
// { func area() func perimeter() }
NodePtr Parser::parseInterfaceLit() {
    expect(TokenType::LBRACE, "expected '{' for interface literal");
    skipNewlines();

    auto iface = std::make_unique<InterfaceLit>();

    while (!check(TokenType::RBRACE) && !check(TokenType::EOF_TOKEN)) {
        skipNewlines();
        if (check(TokenType::RBRACE)) break;

        if (check(TokenType::FUNC)) {
            consume(); // fn / func
            InterfaceMethodSig sig;
            sig.name = expect(TokenType::IDENTIFIER, "expected method name").value;
            expect(TokenType::LPAREN, "expected '('");
            while (!check(TokenType::RPAREN) && !check(TokenType::EOF_TOKEN)) {
                Param p;
                p.name = expect(TokenType::IDENTIFIER, "expected parameter name").value;
                if (match(TokenType::COLON))
                    p.type = expect(TokenType::IDENTIFIER, "expected type").value;
                sig.params.push_back(std::move(p));
                if (!match(TokenType::COMMA)) break;
            }
            expect(TokenType::RPAREN, "expected ')'");
            if (match(TokenType::ARROW))
                sig.returnType = expect(TokenType::IDENTIFIER, "expected return type").value;
            iface->methods.push_back(std::move(sig));
        } else {
            throw ParseError("expected method signature in interface literal", current().line);
        }

        match(TokenType::COMMA);
        skipNewlines();
    }
    expect(TokenType::RBRACE, "expected '}' to close interface literal");
    while (match(TokenType::NEWLINE)) {}
    return iface;
}

// ── exception 声明解析 ────────────────────────────────────
// 顶层：exception divide { "..." }
// 方法：exception Point:move { "..." }
// 内联：exception { "..." }
NodePtr Parser::parseExceptionDecl() {
    expect(TokenType::EXCEPTION, "expected 'exception'");

    auto decl = std::make_unique<ExceptionDecl>();

    // 内联：exception { ... }
    if (check(TokenType::LBRACE)) {
        // No target
    } else {
        // 具名：exception funcName { ... } or exception Type:method { ... }
        decl->target = expect(TokenType::IDENTIFIER, "expected function/type name").value;
        if (match(TokenType::COLON)) {
            // exception Type:method { ... }
            std::string method = expect(TokenType::IDENTIFIER, "expected method name").value;
            decl->target += ":" + method;
        }
    }

    expect(TokenType::LBRACE, "expected '{' for exception body");
    skipNewlines();
    while (!check(TokenType::RBRACE) && !check(TokenType::EOF_TOKEN)) {
        skipNewlines();
        if (check(TokenType::STRING)) {
            decl->messages.push_back(current().value);
            consume();
        }
        match(TokenType::COMMA);
        skipNewlines();
    }
    expect(TokenType::RBRACE, "expected '}'");
    while (match(TokenType::NEWLINE)) {}
    return decl;
}

// ══════════════════════════════════════════════════════════
// Phase 5-7: 新语法解析
// ══════════════════════════════════════════════════════════

// enum Color { Red, Green, Blue }
// enum Status { Ok = 0, Error = 1 }
NodePtr Parser::parseEnumDecl() {
    expect(TokenType::ENUM, "expected 'enum'");
    std::string name = expect(TokenType::IDENTIFIER, "expected enum name").value;
    skipNewlines();
    expect(TokenType::LBRACE, "expected '{' after enum name");
    skipNewlines();

    auto decl = std::make_unique<EnumDecl>();
    decl->name = name;
    int autoValue = 0;

    while (!check(TokenType::RBRACE) && !check(TokenType::EOF_TOKEN)) {
        skipNewlines();
        std::string vname = expect(TokenType::IDENTIFIER, "expected variant name").value;
        NodePtr val;
        if (match(TokenType::ASSIGN)) {
            val = parseExpr();
        } else {
            val = std::make_unique<NumberLit>((double)autoValue);
        }
        autoValue++;
        decl->variants.push_back({vname, std::move(val)});
        match(TokenType::COMMA);
        skipNewlines();
    }

    expect(TokenType::RBRACE, "expected '}'");
    while (match(TokenType::NEWLINE)) {}
    return decl;
}

// append Array { func sum() { ... } }
NodePtr Parser::parseAppendDecl() {
    expect(TokenType::APPEND, "expected 'append'");
    std::string typeName = expect(TokenType::IDENTIFIER, "expected type name after append").value;
    skipNewlines();
    expect(TokenType::LBRACE, "expected '{' after type name");
    skipNewlines();

    auto decl = std::make_unique<AppendDecl>();
    decl->typeName = typeName;

    while (!check(TokenType::RBRACE) && !check(TokenType::EOF_TOKEN)) {
        skipNewlines();
        if (check(TokenType::FUNC)) {
            consume();
            std::string mName = expect(TokenType::IDENTIFIER, "expected method name").value;
            expect(TokenType::LPAREN, "expected '('");
            std::vector<Param> params;
            while (!check(TokenType::RPAREN) && !check(TokenType::EOF_TOKEN)) {
                std::string pName = expect(TokenType::IDENTIFIER, "expected param name").value;
                std::string pType;
                if (match(TokenType::COLON))
                    pType = expect(TokenType::IDENTIFIER, "expected type name").value;
                Param pp; pp.name = pName; pp.type = pType;
                params.push_back(std::move(pp));
                if (!match(TokenType::COMMA)) break;
            }
            expect(TokenType::RPAREN, "expected ')'");
            std::string retType;
            if (match(TokenType::ARROW))
                retType = expect(TokenType::IDENTIFIER, "expected return type").value;
            skipNewlines();
            auto body = parseBlock();
            decl->methods.push_back({mName, params, retType, std::move(body)});
        } else {
            consume(); // skip unknown
        }
        skipNewlines();
    }

    expect(TokenType::RBRACE, "expected '}'");
    while (match(TokenType::NEWLINE)) {}
    return decl;
}

// asm { "mov rax, 0" "syscall" }
NodePtr Parser::parseAsmBlock() {
    expect(TokenType::ASM, "expected 'asm'");
    skipNewlines();
    expect(TokenType::LBRACE, "expected '{' after asm");
    skipNewlines();

    auto block = std::make_unique<AsmBlock>();
    while (!check(TokenType::RBRACE) && !check(TokenType::EOF_TOKEN)) {
        skipNewlines();
        if (check(TokenType::STRING)) {
            block->instructions.push_back(current().value);
            consume();
        }
        match(TokenType::COMMA);
        skipNewlines();
    }

    expect(TokenType::RBRACE, "expected '}'");
    while (match(TokenType::NEWLINE)) {}
    return block;
}

// @platform("arm64") { ... }
NodePtr Parser::parsePlatformDecl() {
    expect(TokenType::LPAREN, "expected '(' after @platform");
    std::string target = expect(TokenType::STRING, "expected platform target string").value;
    expect(TokenType::RPAREN, "expected ')'");
    skipNewlines();

    auto body = parseBlock();
    return std::make_unique<PlatformDecl>(target, std::move(body));
}

// ══════════════════════════════════════════════════════════
// 规格声明解析 (specify)
// ══════════════════════════════════════════════════════════

// var name = specify { intent: "...", input: {...}, constraints: [...], examples: [...] }
NodePtr Parser::parseSpecifyDecl(const std::string& varName) {
    consume(); // specify
    skipNewlines();
    expect(TokenType::LBRACE, "expected '{' after 'specify'");
    skipNewlines();

    std::vector<SpecifyFieldDef> fields;
    while (!check(TokenType::RBRACE) && !check(TokenType::EOF_TOKEN)) {
        SpecifyFieldDef field;
        field.key = expect(TokenType::IDENTIFIER, "expected specify field name (intent/input/output/constraints/examples)").value;
        expect(TokenType::COLON, "expected ':' after specify field name");
        field.value = parseExpr();
        fields.push_back(std::move(field));
        match(TokenType::COMMA);
        while (match(TokenType::NEWLINE)) {}
    }
    expect(TokenType::RBRACE, "expected '}' to close specify block");
    while (match(TokenType::NEWLINE)) {}
    return std::make_unique<SpecifyDecl>(varName, std::move(fields));
}

// requires { expr1, expr2, ... } 或 ensures { expr1, expr2, ... }
std::vector<NodePtr> Parser::parseContractBlock() {
    skipNewlines();
    expect(TokenType::LBRACE, "expected '{' after requires/ensures");
    skipNewlines();

    std::vector<NodePtr> conditions;
    while (!check(TokenType::RBRACE) && !check(TokenType::EOF_TOKEN)) {
        conditions.push_back(parseExpr());
        match(TokenType::COMMA);
        while (match(TokenType::NEWLINE)) {}
    }
    expect(TokenType::RBRACE, "expected '}' to close contract block");
    return conditions;
}
