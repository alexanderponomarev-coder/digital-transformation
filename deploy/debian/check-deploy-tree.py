#!/usr/bin/env python3
"""Reject privileged deployments from a writable checkout."""
import argparse
import os
from pathlib import Path


def check_entry(path: Path, allow_missing: bool = False) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        if allow_missing:
            return
        raise
    if info.st_uid != 0 or (not path.is_symlink() and info.st_mode & 0o022):
        raise ValueError(f"not root-owned and write-protected: {path}")


def check_tree(tree: Path, *, allow_missing: bool = False, runtime_data: bool = False) -> None:
    if not tree.is_absolute() or tree == tree.parent or tree.resolve() != tree:
        raise ValueError(f"use a canonical absolute deployment path: {tree}")
    for parent in reversed(tree.parents):
        check_entry(parent)
    check_entry(tree, allow_missing)
    if not tree.exists():
        return
    if not tree.is_dir():
        raise ValueError(f"not a directory: {tree}")

    def fail(error: OSError) -> None:
        raise error

    for directory, folders, files in os.walk(tree, onerror=fail):
        current = Path(directory)
        if runtime_data and current == tree and "data" in folders:
            if (tree / "data").is_symlink():
                raise ValueError("runtime data must be a real directory")
            folders.remove("data")
        for name in folders + files:
            path = current / name
            check_entry(path)
            if path.is_symlink():
                target = path.resolve()
                if runtime_data and target.is_relative_to(tree / "data"):
                    raise ValueError(f"deployment symlink points into runtime data: {path}")
                for parent in reversed(target.parents):
                    check_entry(parent, allow_missing=True)
                check_entry(target, allow_missing=True)
            elif not (path.is_dir() or path.is_file()):
                raise ValueError(f"unexpected deployment file type: {path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tree", type=Path)
    parser.add_argument("--allow-missing", action="store_true")
    parser.add_argument("--runtime-data", action="store_true")
    args = parser.parse_args()
    try:
        check_tree(args.tree, allow_missing=args.allow_missing, runtime_data=args.runtime_data)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f"Unsafe deployment path: {exc}\n")


if __name__ == "__main__":
    main()
