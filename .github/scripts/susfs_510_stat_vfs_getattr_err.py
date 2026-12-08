#!/usr/bin/env python3
"""Adapt the SUSFS 5.10 fs/stat.c hunk to kernels that check vfs_getattr().

5.10.276 (backport of fe7a451081, "fs/stat.c: avoid harmless garbage value
problem in vfs_statx_path()") inserted an error check between the vfs_getattr()
call and the stat->mnt_id assignment:

	error = vfs_getattr(&path, stat, request_mask, flags);
+	if (error)
+		goto out_path;
	stat->mnt_id = real_mount(path.mnt)->mnt_id;

The SUSFS patch's fs/stat.c hunk #6 anchors on that assignment directly after
the vfs_getattr() line, so on 5.10.276+ the context no longer matches:

	patching file fs/stat.c
	Hunk #6 FAILED at 254.
	1 out of 6 hunks FAILED -- saving rejects to file fs/stat.c.rej

Rewriting the hunk's pre-image to the shape the tree actually has (instead of
hard-coding the new context) keeps every sublevel that still matches the old
shape working, and leaves the patch untouched when the check is absent.

Usage: susfs_510_stat_vfs_getattr_err.py <kernel/common> <patch-file>
"""
import re
import sys
from pathlib import Path
from typing import NoReturn

VFS_GETATTR = "\terror = vfs_getattr(&path, stat, request_mask, flags);"
ERR_CHECK = ("\tif (error)", "\t\tgoto out_path;")
MNT_ID = "\tstat->mnt_id = real_mount(path.mnt)->mnt_id;"


def die(msg: str) -> NoReturn:
    sys.stderr.write(f"error: {msg}\n")
    sys.exit(1)


def vfs_statx_body(source: str) -> str:
    start = source.find("static int vfs_statx(")
    if start < 0:
        die("fs/stat.c: vfs_statx() not found")
    brace = source.find("{", start)
    depth = 0
    for i in range(brace, len(source)):
        if source[i] == "{":
            depth += 1
        elif source[i] == "}":
            depth -= 1
            if depth == 0:
                return source[start:i]
    die("fs/stat.c: vfs_statx() body did not terminate")


def main() -> None:
    if len(sys.argv) != 3:
        die("usage: susfs_510_stat_vfs_getattr_err.py <kernel/common> <patch-file>")
    tree, patch_path = Path(sys.argv[1]), Path(sys.argv[2])

    stat_c = tree / "fs/stat.c"
    if not stat_c.is_file():
        die(f"{stat_c}: not found")

    body = vfs_statx_body(stat_c.read_text(errors="surrogateescape"))
    if VFS_GETATTR + "\n" + "\n".join(ERR_CHECK) not in body:
        print("fs/stat.c: vfs_statx() has no vfs_getattr() error check, patch left as-is")
        return

    text = patch_path.read_text()
    sections = re.split(r"(?m)^(?=diff --git )", text)
    changed = False
    for si, sec in enumerate(sections):
        if not sec.startswith("diff --git a/fs/stat.c "):
            continue
        hunks = re.split(r"(?m)^(?=@@ )", sec)
        for hi, hunk in enumerate(hunks):
            if not hunk.startswith("@@ "):
                continue
            lines = hunk.splitlines()[1:]
            if " " + VFS_GETATTR not in lines:
                continue
            if " " + MNT_ID not in lines:
                continue
            anchor = lines.index(" " + VFS_GETATTR)
            if lines[anchor + 1:anchor + 3] == [" " + extra for extra in ERR_CHECK]:
                print("patch already carries the vfs_getattr() error check context")
                return
            out = lines[:anchor + 1] + [" " + extra for extra in ERR_CHECK] + lines[anchor + 1:]
            m = re.match(r"@@ -(\d+),(\d+) \+(\d+),(\d+) @@(.*)$", hunk.splitlines()[0])
            if m is None:
                die("patch: unexpected hunk header shape")
            old_start, old_len, new_start, new_len = (int(g) for g in m.groups()[:4])
            header = "@@ -%d,%d +%d,%d @@%s" % (
                old_start, old_len + 2, new_start, new_len + 2, m.group(5))
            hunks[hi] = "\n".join([header] + out) + "\n"
            sections[si] = "".join(hunks)
            changed = True
            print(f"adapted vfs_statx hunk: pre-image {old_len} -> {old_len + 2} lines")
    if not changed:
        die("patch: no vfs_statx hunk for fs/stat.c")

    patch_path.write_text("".join(sections))


if __name__ == "__main__":
    main()
