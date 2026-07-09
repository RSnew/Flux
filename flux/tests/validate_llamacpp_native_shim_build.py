#!/usr/bin/env python3
"""Build and run the Phase 10 native llama.cpp C API shim probe."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "flux" / "runtime" / "llamacpp_native_shim_probe.c"
CMAKE = ROOT / "flux" / "CMakeLists.txt"
GATE = ROOT / "scripts" / "validate_2t_adapter_runtime.sh"
BUILD_DIR_ENV = "LLAMACPP_NATIVE_SHIM_BUILD_DIR"
BIN_NAME = "llamacpp_native_shim_probe"


def check_output(args: list[str]) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.STDOUT).strip()


def git_status_snapshot() -> str:
    return check_output(["git", "status", "--short", "--ignored", "--untracked-files=all"])


def validate_source() -> None:
    text = SOURCE.read_text(encoding="utf-8")
    required = (
        "#include <llama.h>",
        "#include <ggml.h>",
        "llama_backend_init();",
        "llama_backend_free();",
        "llama_supports_mmap()",
        "LLAMACPP_NATIVE_SHIM_LLAMA_PKG_VERSION",
        "LLAMACPP_NATIVE_SHIM_GGML_PKG_VERSION",
        "model_loaded=0",
        "lora_loaded=0",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"native shim source missing required text: {missing}")

    forbidden = (
        "llama_model_load_from_file",
        "llama_adapter_lora_init",
        "fopen(",
        ".gguf",
    )
    present = [item for item in forbidden if item in text]
    if present:
        raise AssertionError(f"native shim probe must not load model or LoRA artifacts: {present}")


def validate_cmake_target() -> None:
    text = CMAKE.read_text(encoding="utf-8")
    required = (
        "pkg-config --cflags --libs llama ggml",
        "pkg_check_modules(LLAMACPP_NATIVE_SHIM QUIET llama ggml)",
        "add_executable(llamacpp_native_shim_probe EXCLUDE_FROM_ALL",
        "runtime/llamacpp_native_shim_probe.c",
        "target_link_libraries(llamacpp_native_shim_probe PRIVATE",
        "LLAMACPP_NATIVE_SHIM_LLAMA_PKG_VERSION",
        "LLAMACPP_NATIVE_SHIM_GGML_PKG_VERSION",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"CMake native shim target missing required text: {missing}")


def validate_gate_entry() -> None:
    text = GATE.read_text(encoding="utf-8")
    required = (
        "validate_llamacpp_c_api_runtime_contract.py",
        "validate_llamacpp_native_shim_build.py",
    )
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"regression gate missing Phase 10 validators: {missing}")


def resolve_build_dir() -> tuple[Path, tempfile.TemporaryDirectory[str] | None]:
    override = os.environ.get(BUILD_DIR_ENV)
    if override:
        build_dir = Path(override).expanduser()
        if not build_dir.is_absolute():
            build_dir = (ROOT / build_dir).resolve()
        return build_dir, None
    tmp = tempfile.TemporaryDirectory(prefix="flux-llamacpp-native-shim-")
    return Path(tmp.name), tmp


def compile_probe(
    *,
    flags: str,
    llama_version: str,
    ggml_version: str,
    llama_prefix: str,
    ggml_prefix: str,
    build_dir: Path,
) -> str:
    build_dir.mkdir(parents=True, exist_ok=True)
    binary = build_dir / BIN_NAME
    cmd = [
        os.environ.get("CC", "cc"),
        "-std=c11",
        "-Wall",
        "-Wextra",
        "-Werror",
        f'-DLLAMACPP_NATIVE_SHIM_LLAMA_PKG_VERSION="{llama_version}"',
        f'-DLLAMACPP_NATIVE_SHIM_GGML_PKG_VERSION="{ggml_version}"',
        str(SOURCE),
        *shlex.split(flags),
        "-o",
        str(binary),
    ]
    subprocess.check_call(cmd, cwd=ROOT)

    env = os.environ.copy()
    lib_dirs = [str(Path(llama_prefix) / "lib"), str(Path(ggml_prefix) / "lib")]
    existing = env.get("DYLD_LIBRARY_PATH")
    env["DYLD_LIBRARY_PATH"] = ":".join(lib_dirs + ([existing] if existing else []))
    return subprocess.check_output([str(binary)], cwd=ROOT, text=True, env=env)


def cmake_build_and_run(
    *,
    build_dir: Path,
    llama_prefix: str,
    ggml_prefix: str,
) -> str:
    cmake_dir = build_dir / "cmake-target"
    subprocess.check_call(["cmake", "-S", "flux", "-B", str(cmake_dir)], cwd=ROOT)
    subprocess.check_call(
        ["cmake", "--build", str(cmake_dir), "--target", BIN_NAME],
        cwd=ROOT,
    )

    binary = cmake_dir / BIN_NAME
    if not binary.exists():
        raise AssertionError(f"CMake native shim binary was not created: {binary}")

    env = os.environ.copy()
    lib_dirs = [str(Path(llama_prefix) / "lib"), str(Path(ggml_prefix) / "lib")]
    existing = env.get("DYLD_LIBRARY_PATH")
    env["DYLD_LIBRARY_PATH"] = ":".join(lib_dirs + ([existing] if existing else []))
    return subprocess.check_output([str(binary)], cwd=ROOT, text=True, env=env)


def parse_probe_output(output: str) -> dict[str, str]:
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines or lines[0] != "llamacpp_native_shim_probe ok":
        raise AssertionError(f"unexpected native shim probe header: {output}")
    parsed: dict[str, str] = {}
    for line in lines[1:]:
        if "=" not in line:
            raise AssertionError(f"unexpected native shim probe line: {line}")
        key, value = line.split("=", 1)
        parsed[key] = value
    return parsed


def validate_probe_output(parsed: dict[str, str], llama_version: str, ggml_version: str) -> None:
    required = {
        "operation": "backend_init_free_probe",
        "backend": "llama.cpp-c-api",
        "llama_pkg_config_version": llama_version,
        "ggml_pkg_config_version": ggml_version,
        "pkg_config_modules": "llama ggml",
        "source": "flux/runtime/llamacpp_native_shim_probe.c",
        "backend_initialized": "1",
        "backend_freed": "1",
        "model_loaded": "0",
        "lora_loaded": "0",
    }
    wrong = {
        key: (parsed.get(key), expected)
        for key, expected in required.items()
        if parsed.get(key) != expected
    }
    if wrong:
        raise AssertionError(f"native shim probe output mismatch: {wrong}")

    for bool_key in ("supports_mmap", "supports_mlock", "supports_gpu_offload"):
        if parsed.get(bool_key) not in {"0", "1"}:
            raise AssertionError(f"{bool_key} must be 0 or 1: {parsed}")
    for numeric_key in ("llama_max_devices", "ggml_max_dims", "init_us", "free_us"):
        value = parsed.get(numeric_key)
        if value is None or int(value) < 0:
            raise AssertionError(f"{numeric_key} must be a non-negative integer: {parsed}")


def main() -> int:
    before = git_status_snapshot()
    build_dir, temp_build_dir = resolve_build_dir()
    llama_version = check_output(["pkg-config", "--modversion", "llama"])
    ggml_version = check_output(["pkg-config", "--modversion", "ggml"])
    flags = check_output(["pkg-config", "--cflags", "--libs", "llama", "ggml"])
    llama_prefix = check_output(["pkg-config", "--variable=prefix", "llama"])
    ggml_prefix = check_output(["pkg-config", "--variable=prefix", "ggml"])

    validate_source()
    validate_cmake_target()
    validate_gate_entry()
    try:
        output = compile_probe(
            flags=flags,
            llama_version=llama_version,
            ggml_version=ggml_version,
            llama_prefix=llama_prefix,
            ggml_prefix=ggml_prefix,
            build_dir=build_dir,
        )
        validate_probe_output(parse_probe_output(output), llama_version, ggml_version)
        cmake_output = cmake_build_and_run(
            build_dir=build_dir,
            llama_prefix=llama_prefix,
            ggml_prefix=ggml_prefix,
        )
        validate_probe_output(parse_probe_output(cmake_output), llama_version, ggml_version)
    finally:
        if temp_build_dir is not None:
            temp_build_dir.cleanup()

    after = git_status_snapshot()
    if after != before:
        raise AssertionError("native shim build validator changed repo status")

    print("llama.cpp native shim build validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"llama.cpp native shim build validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
