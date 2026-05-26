#!/usr/bin/env python3
"""
Flux 自我训练学习机
────────────────────
每轮：生成任务 → LLM 写 Flux 代码 → 解释器运行 → 对比期望输出 → 反馈重试 → 记录进度
"""
import subprocess, tempfile, os, json, time, re
from pathlib import Path
from zhipuai import ZhipuAI

FLUX_BIN  = Path(__file__).parent.parent / "flux/build/flux"
LOG_FILE  = Path(__file__).parent / "progress.json"
MAX_TRIES = 4   # 每道题最多重试次数

client = ZhipuAI(api_key=os.environ.get("ZHIPUAI_API_KEY", ""))

# ──────────────────────── 课程 ────────────────────────
CURRICULUM = [
    # (id, 描述, 期望stdout, 提示)
    ("var_basic",
     "声明变量 x=10, y=20，打印它们的和",
     "30",
     "用 var 声明变量，print() 输出"),

    ("string_interpolation",
     '声明 name="Flux"，用字符串插值打印 "Hello, Flux!"',
     "Hello, Flux!",
     r'Flux 用 \(expr) 做字符串插值'),

    ("func_add",
     "定义函数 add(a, b) 返回 a+b，调用 add(3, 7) 并打印结果",
     "10",
     "用 func 关键字定义函数，return 返回值"),

    ("if_else",
     "打印 10 是否大于 5：大于打印 yes，否则打印 no",
     "yes",
     "if / else 控制流"),

    ("for_range",
     "用 for-in range(5) 打印 0 到 4，每个数字一行",
     "0\n1\n2\n3\n4",
     "for i in range(5) { ... }"),

    ("array_sum",
     "声明数组 [1,2,3,4,5]，用 for-in 累加，打印总和 15",
     "15",
     "var arr = [1,2,3,4,5]，for x in arr 遍历"),

    ("array_methods",
     "声明数组 [10,20,30]，push(40)，pop()，打印最终长度 3",
     "3",
     "arr.push(v), arr.pop(), arr.len()"),

    ("string_methods",
     '声明 s="  hello flux  "，打印 trim 后的 upper 版本',
     "HELLO FLUX",
     "s.trim().upper()"),

    ("func_recursive",
     "用递归函数计算 factorial(6)，打印结果 720",
     "720",
     "在函数体内调用自身"),

    ("module_basic",
     "定义 module Counter，含 persistent count:0，func inc() 让 count+1，调用两次 inc()，打印 count",
     "2",
     "module内访问persistent字段用 state.count，不是self。示例：state.count = state.count + 1。调用：Counter.inc()，读取：Counter.count"),
]

# ──────────────────────── Flux 运行器 ────────────────────────
def run_flux(code: str, timeout: int = 8) -> tuple[str, str]:
    """运行 Flux 代码，返回 (stdout, stderr)"""
    with tempfile.NamedTemporaryFile(suffix=".flux", mode="w",
                                     delete=False, encoding="utf-8") as f:
        f.write(code); tmp = f.name
    try:
        r = subprocess.run([str(FLUX_BIN), "run", tmp],
                           capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip(), r.stderr.strip()
    except subprocess.TimeoutExpired:
        return "", "TIMEOUT"
    finally:
        os.unlink(tmp)

# ──────────────────────── LLM ────────────────────────
SYSTEM = """你是 Flux 编程语言专家。Flux 语法要点：
- 变量：var x = value
- 函数：func name(a, b) { return a + b }
- 字符串插值："\(expr)"
- 数组：var arr = [1,2,3]  arr.push(v)  arr.pop()  arr.len()  arr.join(",")  arr.contains(v)
- for-in：for i in range(n) { }  /  for x in arr { }
- 条件：if cond { } else { }
- 模块：module Name { persistent { field: 0 }  func method() { self.field = self.field + 1 } }
- print() 输出，str() 转字符串，int() 转整数
- 注释：// 单行

要求：只输出 Flux 代码，不要加 markdown 代码块，不要解释。"""

def llm_write(task: str, hint: str, error_feedback: str = "") -> str:
    prompt = f"任务：{task}\n提示：{hint}"
    if error_feedback:
        prompt += f"\n\n上次的错误：\n{error_feedback}\n请修正后重新输出完整代码。"
    r = client.chat.completions.create(
        model="glm-4-flash",
        messages=[
            {"role": "system",  "content": SYSTEM},
            {"role": "user",    "content": prompt},
        ],
        max_tokens=400,
    )
    code = r.choices[0].message.content.strip()
    # Strip markdown fences if LLM adds them
    code = re.sub(r"```(?:flux)?\s*", "", code).strip("`").strip()
    return code

# ──────────────────────── 进度 ────────────────────────
def load_progress() -> dict:
    if LOG_FILE.exists():
        return json.loads(LOG_FILE.read_text())
    return {}

def save_progress(p: dict):
    LOG_FILE.write_text(json.dumps(p, ensure_ascii=False, indent=2))

# ──────────────────────── 主循环 ────────────────────────
def run_lesson(task_id, desc, expected, hint, progress):
    if progress.get(task_id, {}).get("passed"):
        print(f"  ✅ {task_id} 已通过，跳过")
        return True

    print(f"\n{'─'*52}")
    print(f"  📚 任务：{desc}")
    print(f"  期望输出：{repr(expected)}")
    print(f"{'─'*52}")

    feedback = ""
    for attempt in range(1, MAX_TRIES + 1):
        print(f"\n  [第{attempt}次] LLM 生成代码...")
        code = llm_write(desc, hint, feedback)
        print(f"  代码：\n{'    '+chr(10)+'    '.join(code.splitlines())}")

        stdout, stderr = run_flux(code)
        passed = stdout == expected

        print(f"  输出：{repr(stdout)}")
        if stderr:
            print(f"  错误：{stderr[:200]}")

        if passed:
            print(f"  ✅ 通过！")
            progress[task_id] = {"passed": True, "attempts": attempt,
                                 "code": code, "ts": time.strftime("%Y-%m-%d %H:%M")}
            save_progress(progress)
            return True
        else:
            feedback = (f"输出了 {repr(stdout)} 但期望 {repr(expected)}。"
                        + (f"错误信息：{stderr}" if stderr else ""))
            print(f"  ❌ 不对，第{attempt}次失败")
            if attempt < MAX_TRIES:
                print("     反馈给 LLM 重试...")

    progress[task_id] = {"passed": False, "attempts": MAX_TRIES, "ts": time.strftime("%Y-%m-%d %H:%M")}
    save_progress(progress)
    print(f"  ❌ 超过 {MAX_TRIES} 次仍未通过")
    return False


def main():
    print("🚀 Flux 自我训练学习机")
    print(f"   共 {len(CURRICULUM)} 道题，解释器：{FLUX_BIN}")

    progress = load_progress()
    passed_total = sum(1 for v in progress.values() if v.get("passed"))
    print(f"   当前进度：{passed_total}/{len(CURRICULUM)} 已通过\n")

    for tid, desc, expected, hint in CURRICULUM:
        success = run_lesson(tid, desc, expected, hint, progress)
        time.sleep(0.5)  # rate limit

    # 总结
    progress = load_progress()
    passed = [k for k, v in progress.items() if v.get("passed")]
    failed = [k for k, v in progress.items() if not v.get("passed")]
    print(f"\n{'═'*52}")
    print(f"  最终成绩：{len(passed)}/{len(CURRICULUM)} 通过")
    if failed:
        print(f"  待改进：{', '.join(failed)}")
    print(f"  进度文件：{LOG_FILE}")


if __name__ == "__main__":
    main()
