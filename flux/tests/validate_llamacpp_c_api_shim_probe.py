#!/usr/bin/env python3
"""Compile and validate the llama.cpp C API shim feasibility probe."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "llamacpp-c-api-shim-status.md"
PROBE = ROOT / "flux" / "runtime" / "llamacpp_c_api_probe.c"
BUILD_DIR_ENV = "LLAMACPP_C_API_PROBE_BUILD_DIR"
PROBE_BIN_NAME = "llamacpp_c_api_probe"

REQUIRED_SYMBOLS = (
    "llama_backend_init",
    "llama_backend_free",
    "llama_model_default_params",
    "llama_model_load_from_file",
    "llama_context_default_params",
    "llama_init_from_model",
    "llama_free",
    "llama_model_free",
    "llama_adapter_lora_init",
    "llama_set_adapters_lora",
    "llama_adapter_lora_free",
)


def check_output(args: list[str]) -> str:
    return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.STDOUT).strip()


def validate_pkg_config() -> tuple[str, str, str, str]:
    version = check_output(["pkg-config", "--modversion", "llama"])
    ggml_version = check_output(["pkg-config", "--modversion", "ggml"])
    flags = check_output(["pkg-config", "--cflags", "--libs", "llama", "ggml"])
    prefix = check_output(["pkg-config", "--variable=prefix", "llama"])
    ggml_prefix = check_output(["pkg-config", "--variable=prefix", "ggml"])
    include = Path(prefix) / "include" / "llama.h"
    lib = Path(prefix) / "lib" / "libllama.dylib"
    pc = Path(prefix) / "lib" / "pkgconfig" / "llama.pc"
    ggml_include = Path(ggml_prefix) / "include" / "ggml.h"
    ggml_lib = Path(ggml_prefix) / "lib" / "libggml.dylib"
    for path in (include, lib, pc, ggml_include, ggml_lib):
        if not path.exists():
            raise AssertionError(f"missing llama.cpp probe dependency: {path}")
    if version != "0.0.9010":
        raise AssertionError(f"unexpected llama.cpp pkg-config version: {version}")
    if ggml_version != "0.10.2":
        raise AssertionError(f"unexpected ggml pkg-config version: {ggml_version}")
    return version, flags, prefix, ggml_prefix


def validate_doc(version: str, prefix: str, ggml_prefix: str) -> None:
    text = DOC.read_text(encoding="utf-8")
    required = [
        "Task id: 9.5 llama.cpp C API Shim Feasibility Probe.",
        "Feasible on this machine",
        version,
        str(Path(prefix) / "include" / "llama.h"),
        str(Path(prefix) / "lib" / "libllama.dylib"),
        str(Path(prefix) / "lib" / "pkgconfig" / "llama.pc"),
        str(Path(ggml_prefix) / "include" / "ggml.h"),
        str(Path(ggml_prefix) / "lib" / "libggml.dylib"),
        "$(pkg-config --cflags --libs llama ggml)",
        "system temporary directory",
        "mutating tracked, untracked, or ignored repo files",
        "LLAMACPP_C_API_PROBE_BUILD_DIR=/path/to/build-dir",
        "does not provide the transitive `ggml.h` include path",
        "flux/runtime/llamacpp_c_api_probe.c",
        "does not open the TinyLlama fixture",
    ]
    required.extend(REQUIRED_SYMBOLS)
    missing = [item for item in required if item not in text]
    if missing:
        raise AssertionError(f"C API shim status doc missing required text: {missing}")


def validate_probe_source() -> None:
    text = PROBE.read_text(encoding="utf-8")
    if "#include <llama.h>" not in text:
        raise AssertionError("probe must include llama.h")
    missing = [symbol for symbol in REQUIRED_SYMBOLS if symbol not in text]
    if missing:
        raise AssertionError(f"probe source missing required symbols: {missing}")
    if "llama_model_load_from_file(" in text or "llama_adapter_lora_init(" in text:
        raise AssertionError("probe should reference symbols without loading a model or LoRA")


def resolve_build_dir() -> tuple[Path, tempfile.TemporaryDirectory[str] | None]:
    override = os.environ.get(BUILD_DIR_ENV)
    if override:
        build_dir = Path(override).expanduser()
        if not build_dir.is_absolute():
            build_dir = (ROOT / build_dir).resolve()
        return build_dir, None
    tmp = tempfile.TemporaryDirectory(prefix="flux-llamacpp-c-api-probe-")
    return Path(tmp.name), tmp


def compile_probe(flags: str, prefix: str, ggml_prefix: str, build_dir: Path) -> str:
    build_dir.mkdir(parents=True, exist_ok=True)
    probe_bin = build_dir / PROBE_BIN_NAME
    cmd = [
        os.environ.get("CC", "cc"),
        "-std=c11",
        "-Wall",
        "-Wextra",
        "-Werror",
        str(PROBE),
        *shlex.split(flags),
        "-o",
        str(probe_bin),
    ]
    subprocess.check_call(cmd, cwd=ROOT)
    env = os.environ.copy()
    lib_dirs = [str(Path(prefix) / "lib"), str(Path(ggml_prefix) / "lib")]
    existing = env.get("DYLD_LIBRARY_PATH")
    env["DYLD_LIBRARY_PATH"] = ":".join(lib_dirs + ([existing] if existing else []))
    return subprocess.check_output([str(probe_bin)], cwd=ROOT, text=True, env=env)


def validate_probe_output(output: str) -> None:
    required = (
        "llamacpp_c_api_probe ok",
        "model_use_mmap=1",
        "model_use_mlock=0",
        "context_n_ctx_default=",
        "symbols=",
    )
    missing = [item for item in required if item not in output]
    if missing:
        raise AssertionError(f"probe output missing required text: {missing}")
    missing_symbols = [symbol for symbol in REQUIRED_SYMBOLS if symbol not in output]
    if missing_symbols:
        raise AssertionError(f"probe output missing symbols: {missing_symbols}")


def main() -> int:
    build_dir, temp_build_dir = resolve_build_dir()
    version, flags, prefix, ggml_prefix = validate_pkg_config()
    validate_doc(version, prefix, ggml_prefix)
    validate_probe_source()
    try:
        output = compile_probe(flags, prefix, ggml_prefix, build_dir)
        validate_probe_output(output)
    finally:
        if temp_build_dir is not None:
            temp_build_dir.cleanup()
    print("llama.cpp C API shim probe validation ok")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, OSError, subprocess.SubprocessError) as exc:
        print(f"llama.cpp C API shim probe validation failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
