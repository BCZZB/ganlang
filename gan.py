#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
甘语命令行工具 (gan)

用法：
  gan build 你好.gan          # 只翻译，生成 你好.php
  gan run   你好.gan          # 翻译并交给 PHP 运行
  gan build-py 你好.gan       # 只翻译，生成 你好.py（可运行）
  gan run-py   你好.gan       # 翻译并用 python3 运行
  gan build 你好.gan --python # 等价 build-py
  gan init                    # 生成自定义映射配置模板
  gan export-config           # 导出当前生效的全部映射
  gan maps                    # 查看映射统计
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

from gan_compiler import GanCompiler, MAP_FILES
from php2gan import PhpToGanCompiler, ReverseResult
from gan2py import GanToPythonCompiler, PyResult

VERSION = "1.1.0"


def _make_compiler(args: argparse.Namespace) -> GanCompiler:
    config_path = getattr(args, "config", None)
    warn = getattr(args, "warn", False)
    if config_path:
        return GanCompiler.load_config_file(config_path, warn_unknown=warn)
    return GanCompiler(warn_unknown=warn)


def _default_output(input_path: str, target: str = "php") -> str:
    root, _ = os.path.splitext(input_path)
    return root + (".py" if target == "python" else ".php")


def _compile_to_py(args: argparse.Namespace):
    """把甘语源文件编译为 Python 结果"""
    compiler = GanToPythonCompiler()
    result = compiler.compile_file(args.input)
    for warning in result.warnings:
        print(f"警告：{warning}", file=sys.stderr)
    return result


def _print_stats(stats: dict) -> None:
    parts = []
    labels = {
        "keyword": "关键字",
        "function": "内置函数",
        "superglobal": "超全局",
        "constant": "魔幻常量",
        "symbol": "符号",
        "string": "字符串",
    }
    for key, label in labels.items():
        if stats.get(key):
            parts.append(f"{label} {stats[key]}")
    print("  替换统计：" + "、".join(parts) if parts else "  替换统计：无")


def cmd_build(args: argparse.Namespace) -> int:
    if not os.path.isfile(args.input):
        print(f"错误：找不到文件 {args.input}", file=sys.stderr)
        return 2

    # --python 参数：复用 build-py 逻辑
    if getattr(args, "python", False):
        return cmd_build_py(args)

    compiler = _make_compiler(args)
    result = compiler.compile_file(args.input)

    for warning in result.warnings:
        print(f"警告：{warning}", file=sys.stderr)

    output = args.output or _default_output(args.input)
    with open(output, "w", encoding="utf-8") as f:
        f.write(result.code)

    print(f"编译成功：{args.input} -> {output}")
    _print_stats(result.stats)
    return 0


def cmd_build_py(args: argparse.Namespace) -> int:
    if not os.path.isfile(args.input):
        print(f"错误：找不到文件 {args.input}", file=sys.stderr)
        return 2

    result = _compile_to_py(args)
    output = args.output or _default_output(args.input, "python")
    with open(output, "w", encoding="utf-8") as f:
        f.write(result.code)

    print(f"编译成功（Python）：{args.input} -> {output}")
    print(f"  运行方式：python3 {output}")
    _print_stats(result.stats)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    if not os.path.isfile(args.input):
        print(f"错误：找不到文件 {args.input}", file=sys.stderr)
        return 2

    if getattr(args, "python", False):
        return cmd_run_py(args)

    php = args.php or shutil.which("php")
    if not php:
        print("错误：未找到 PHP，请安装 php-cli 或用 --php 指定路径", file=sys.stderr)
        return 3

    compiler = _make_compiler(args)
    result = compiler.compile_file(args.input)

    for warning in result.warnings:
        print(f"警告：{warning}", file=sys.stderr)

    if args.tmp:
        fd, tmp_path = tempfile.mkstemp(suffix=".php", prefix="gan_", dir=os.path.dirname(os.path.abspath(args.input)))
        os.close(fd)
    else:
        tmp_path = _default_output(args.input)

    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(result.code)
        print(f"运行：{tmp_path}")
        proc = subprocess.run([php, tmp_path])
        return proc.returncode
    finally:
        if not args.keep:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)


def cmd_run_py(args: argparse.Namespace) -> int:
    if not os.path.isfile(args.input):
        print(f"错误：找不到文件 {args.input}", file=sys.stderr)
        return 2

    python = args.python_bin or shutil.which("python3") or shutil.which("python")
    if not python:
        print("错误：未找到 python3，请安装 Python 3 或用 --python-bin 指定路径", file=sys.stderr)
        return 3

    result = _compile_to_py(args)

    if getattr(args, "tmp", False):
        fd, tmp_path = tempfile.mkstemp(suffix=".py", prefix="gan_", dir=os.path.dirname(os.path.abspath(args.input)))
        os.close(fd)
    else:
        tmp_path = _default_output(args.input, "python")

    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(result.code)
        print(f"运行（Python）：{tmp_path}")
        proc = subprocess.run([python, tmp_path] + list(getattr(args, "argv", []) or []))
        return proc.returncode
    finally:
        if not getattr(args, "keep", False):
            if os.path.exists(tmp_path):
                os.remove(tmp_path)


def cmd_init(args: argparse.Namespace) -> int:
    output = args.output or "gan.config.json"
    compiler = GanCompiler()
    config = compiler.export_config()
    # 模板只保留少量示意项，避免生成超大文件
    template = {
        "extend": True,
        "_comment": (
            "甘语自定义映射配置。extend=true 表示在内置映射上增量覆盖；"
            "设为 false 则完全以此配置为准（需自行写全符号映射）。"
        ),
        "keywords": {"我的如果": "if", "我的输出": "echo"},
        "functions": {"我的函数": "my_func"},
        "superglobals": {},
        "constants": {},
        "symbols": {},
    }
    with open(output, "w", encoding="utf-8") as f:
        json.dump(template, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"已生成配置模板：{output}")
    print("提示：可用 gan export-config 导出当前全部内置映射作为完整底稿。")
    return 0


def cmd_export_config(args: argparse.Namespace) -> int:
    compiler = _make_compiler(args)
    config = compiler.export_config()
    output = args.output or "gan.maps.json"
    with open(output, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"已导出映射配置：{output}")
    return 0


def cmd_maps(args: argparse.Namespace) -> int:
    compiler = GanCompiler()
    print("甘语映射统计：")
    for name in MAP_FILES:
        mapping = getattr(compiler, name)
        count = sum(1 for k in mapping if not k.startswith("_"))
        print(f"  {name:14s} {count:4d} 条")
    return 0


def cmd_reverse(args: argparse.Namespace) -> int:
    """把已有 PHP 项目反向翻译成甘语，支持单文件或整个目录"""
    src = args.input
    if not os.path.exists(src):
        print(f"错误：找不到路径 {src}", file=sys.stderr)
        return 2

    def make_compiler() -> PhpToGanCompiler:
        if getattr(args, "config", None):
            return PhpToGanCompiler.load_config_file(args.config)
        return PhpToGanCompiler()

    def convert_file(path: str, output: str) -> ReverseResult:
        result = make_compiler().compile_file(path)
        for warning in result.warnings:
            print(f"警告：{warning}", file=sys.stderr)
        parent = os.path.dirname(os.path.abspath(output))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(output, "w", encoding="utf-8") as f:
            f.write(result.code)
        return result

    # 单文件
    if os.path.isfile(src):
        output = args.output
        if not output:
            root, _ = os.path.splitext(src)
            output = root + ".gan"
        if os.path.abspath(output) == os.path.abspath(src):
            print("错误：输出路径与源文件相同，拒绝覆盖", file=sys.stderr)
            return 2
        result = convert_file(src, output)
        print(f"反译成功：{src} -> {output}")
        _print_stats(result.stats)
        return 0

    # 目录批量：递归处理所有 .php，保持目录结构
    out_root = args.output or src
    total = 0
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if d not in ("__pycache__", ".git", "vendor", "node_modules")]
        for name in filenames:
            if not name.endswith(".php"):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, src)
            output = os.path.join(out_root, rel[:-4] + ".gan")
            if os.path.abspath(output) == os.path.abspath(path):
                continue
            convert_file(path, output)
            total += 1
    print(f"反译完成：共 {total} 个 PHP 文件 -> {out_root}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gan",
        description="甘语：全中文、兼容 PHP 语法的编程语言（翻译器）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例：
  gan build 你好.gan               只翻译成 PHP
  gan build 你好.gan -o out.php    指定输出文件
  gan run   你好.gan               翻译并运行 PHP
  gan run   你好.gan --keep        运行后保留生成的 .php
  gan build-py 你好.gan            翻译成可运行的 Python
  gan run-py   你好.gan            翻译并用 python3 运行
  gan build 你好.gan --python      等价 build-py
  gan run   你好.gan --python      等价 run-py
  gan init                         生成自定义映射模板
  gan export-config -o my.maps.json 导出完整映射
  gan reverse 旧项目/                把整个 PHP 项目转成甘语
  gan reverse 旧.php -o 新.gan       转换单个文件
        """,
    )
    parser.add_argument("--version", action="version", version=f"甘语 gan {VERSION}")
    sub = parser.add_subparsers(dest="command")

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("input", help="甘语源文件 (.gan)")
        p.add_argument("-c", "--config", help="自定义映射配置 JSON")
        p.add_argument("-w", "--warn", action="store_true", help="对未识别的中文调用给出警告")

    p_build = sub.add_parser("build", help="只翻译，不运行（默认 PHP，--python 转 Python）")
    add_common(p_build)
    p_build.add_argument("-o", "--output", help="输出文件路径")
    p_build.add_argument("--python", action="store_true", help="目标改为可运行的 Python")
    p_build.set_defaults(func=cmd_build)

    p_run = sub.add_parser("run", help="翻译并运行（默认 PHP，--python 用 python3）")
    add_common(p_run)
    p_run.add_argument("--php", help="PHP 可执行文件路径")
    p_run.add_argument("--python", action="store_true", help="用 Python 运行")
    p_run.add_argument("--python-bin", help="Python 可执行文件路径")
    p_run.add_argument("--argv", nargs=argparse.REMAINDER, help="传给程序的参数")
    p_run.add_argument("--keep", action="store_true", help="保留生成的文件")
    p_run.add_argument("--tmp", action="store_true", help="使用临时文件运行")
    p_run.set_defaults(func=cmd_run)

    p_build_py = sub.add_parser("build-py", help="翻译成可运行的 Python，不运行")
    p_build_py.add_argument("input", help="甘语源文件 (.gan)")
    p_build_py.add_argument("-o", "--output", help="输出 .py 文件路径")
    p_build_py.set_defaults(func=cmd_build_py, python=True)

    p_run_py = sub.add_parser("run-py", help="翻译并用 python3 运行")
    p_run_py.add_argument("input", help="甘语源文件 (.gan)")
    p_run_py.add_argument("-o", "--output", help="输出 .py 文件路径")
    p_run_py.add_argument("--python-bin", help="Python 可执行文件路径")
    p_run_py.add_argument("--argv", nargs=argparse.REMAINDER, help="传给程序的参数")
    p_run_py.add_argument("--keep", action="store_true", help="保留生成的 .py 文件")
    p_run_py.add_argument("--tmp", action="store_true", help="使用临时文件运行")
    p_run_py.set_defaults(func=cmd_run_py, python=True)

    p_init = sub.add_parser("init", help="生成自定义映射配置模板")
    p_init.add_argument("-o", "--output", help="配置文件路径（默认 gan.config.json）")
    p_init.set_defaults(func=cmd_init)

    p_export = sub.add_parser("export-config", help="导出当前生效的全部映射")
    p_export.add_argument("-c", "--config", help="基于指定配置导出")
    p_export.add_argument("-o", "--output", help="输出路径（默认 gan.maps.json）")
    p_export.set_defaults(func=cmd_export_config)

    p_maps = sub.add_parser("maps", help="查看内置映射统计")
    p_maps.set_defaults(func=cmd_maps)

    p_reverse = sub.add_parser("reverse", help="PHP -> 甘语（单文件或整个项目目录）")
    p_reverse.add_argument("input", help="PHP 文件或目录")
    p_reverse.add_argument("-o", "--output", help="输出 .gan 文件或目录")
    p_reverse.add_argument("-c", "--config", help="自定义映射配置 JSON")
    p_reverse.set_defaults(func=cmd_reverse)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
