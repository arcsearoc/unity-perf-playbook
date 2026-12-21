#!/usr/bin/env python3
"""unity-perf-playbook — i18n & release QA checks.

Usage:
    python3 tools/qa.py            # check structure/consistency of all locales
    python3 tools/qa.py --zip dist/vX.Y.Z/unity-perf-playbook-X.Y.Z.zip

Checks:
  1. File-set parity: every locale mirrors the EN source (references/*.md).
  2. Heading-count parity per file (locale vs source).
  3. Table-row-count parity per file (locale vs source).
  4. Cross-reference resolution: every `xxx.md §N` points to an existing file
     and (for numeric §) a heading starting with N.
  5. Stale detection: locale entry version marker vs VERSION.
  6. (with --zip) Agensi zip rules: single top-level folder, SKILL.md at its
     root, no hidden files, no binary files, frontmatter valid, name==folder.
"""
import re, sys, os, glob, zipfile, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "unity-perf-playbook"
LOCALES = SKILL / "locales"
SRC_REFS = SKILL / "references"

errors, warnings = [], []

def err(msg): errors.append(msg)
def warn(msg): warnings.append(msg)

def headings(path):
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if re.match(r"^#{2,3} ", line):
            out.append(line)
    return out

def table_rows(path):
    n = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("|"):
            n += 1
    return n

def heading_numbers(path):
    """Numbers/labels of ## headings, e.g. {'1','2','10'} or {'①','②'}."""
    nums = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^## (\d+)\.", line)
        if m:
            nums.add(m.group(1))
            continue
        m = re.match(r"^## ([①②③④⑤⑥⑦⑧⑨⑩])", line)
        if m:
            nums.add(m.group(1))
    return nums

def check_parity():
    src_files = {p.name for p in SRC_REFS.glob("*.md")}
    for loc in sorted(LOCALES.iterdir()):
        if not loc.is_dir():
            continue
        code = loc.name
        if not (loc / "entry.md").exists():
            err(f"[{code}] missing entry.md")
            continue
        # source-version marker
        entry_head = (loc / "entry.md").read_text(encoding="utf-8")[:2000]
        marker = re.search(r"translated from[^\n]*", entry_head)
        if not marker:
            warn(f"[{code}] entry.md has no `translated from vX.Y.Z` marker")
        else:
            # Use the highest version on the marker line: entry may cite both
            # "translated from vX" and "verified in sync with vY"; vY is the truth.
            versions = re.findall(r"v(\d+\.\d+\.\d+)", marker.group(0))
            version = max(versions, key=lambda v: tuple(map(int, v.split("."))))
            cur = (ROOT / "VERSION").read_text().strip()
            if version != cur:
                warn(f"[{code}] stale: locale verified up to v{version}, source is v{cur}")
        loc_refs_dir = loc / "references"
        loc_refs = {p.name for p in loc_refs_dir.glob("*.md")} if loc_refs_dir.is_dir() else set()
        # When the EN source is empty/absent in this tree (e.g. P1 state: source
        # translated later), compare locale against the repo's own source tree.
        repo_src = ROOT / "skills" / "unity-perf-playbook" / "references"
        if not src_files and repo_src.is_dir():
            src_files = {p.name for p in repo_src.glob("*.md")}
        if src_files and loc_refs != src_files:
            err(f"[{code}] file-set mismatch: only-locale={sorted(loc_refs - src_files)} only-src={sorted(src_files - loc_refs)}")
        for name in sorted(loc_refs & src_files):
            lp, sp = loc / "references" / name, SRC_REFS / name
            lh, sh = headings(lp), headings(sp)
            if len(lh) != len(sh):
                err(f"[{code}/{name}] heading count {len(lh)} != source {len(sh)}")
            lr, sr = table_rows(lp), table_rows(sp)
            if lr != sr:
                err(f"[{code}/{name}] table rows {lr} != source {sr}")
            ln, sn = heading_numbers(lp), heading_numbers(sp)
            if ln and sn and ln != sn:
                err(f"[{code}/{name}] heading numbers differ: {sorted(sn - ln)} / {sorted(ln - sn)}")

def check_xrefs(root=SKILL):
    pat = re.compile(r"([a-z-]+\.md) §(\d+(?:\.\d+)?|[①②③④⑤⑥⑦⑧⑨⑩]|误区)")
    codeblock = re.compile(r"^\s*[│├└┌┐┘┌─|]")
    all_mds = list(root.rglob("*.md"))
    for md in all_mds:
        base_dir_candidates = [md.parent, md.parent / "references", root / "references"]
        lines = md.read_text(encoding="utf-8").splitlines()
        if lines and lines[0].strip() == "---":  # strip frontmatter
            try:
                end = lines.index("---", 1)
            except ValueError:
                end = 0
            lines = lines[end + 1:]
        in_code = False
        for i, line in enumerate(lines, 1):
            if line.lstrip().startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                continue  # ASCII decision-tree diagrams: prose, not resolvable refs
            if line.lstrip().startswith("<!-- source:"):
                continue
            for m in pat.finditer(line):
                target_name, sec = m.group(1), m.group(2)
                target = None
                for d in base_dir_candidates:
                    cand = d / target_name
                    if cand.exists():
                        target = cand
                        break
                if target is None:
                    err(f"{md.relative_to(root)}:{i} → {target_name} not found")
                    continue
                if sec == "误区" or sec in "①②③④⑤⑥⑦⑧⑨⑩":
                    continue  # non-numeric sections: existence check only
                nums = heading_numbers(target)
                top = sec.split(".")[0]
                if top not in nums:
                    err(f"{md.relative_to(root)}:{i} → {target_name} §{sec}: no heading §{top} in target")

def check_zip(zpath):
    zf = zipfile.ZipFile(zpath)
    names = [n for n in zf.namelist() if not n.endswith("/")]
    tops = {n.split("/")[0] for n in names}
    if len(tops) != 1:
        err(f"[zip] not a single top-level folder: {sorted(tops)}")
    top = next(iter(tops))
    if top != "unity-perf-playbook":
        err(f"[zip] top folder is '{top}', expected 'unity-perf-playbook'")
    if f"{top}/SKILL.md" not in names:
        err("[zip] SKILL.md missing at folder root")
    for n in names:
        b = os.path.basename(n)
        if b.startswith(".") or b in ("Thumbs.db", "DS_Store"):
            err(f"[zip] hidden file: {n}")
        data = zf.read(n)
        if b"\x00" in data[:8000] and not b.endswith((".md", ".sh", ".yaml", ".yml")):
            err(f"[zip] suspected binary: {n}")
    skill_md = zf.read(f"{top}/SKILL.md").decode("utf-8")
    m = re.match(r"^---\n(.*?)\n---", skill_md, re.S)
    if not m:
        err("[zip] SKILL.md has no frontmatter")
    else:
        fm = m.group(1)
        if not re.search(r"^name:\s*unity-perf-playbook\s*$", fm, re.M):
            err("[zip] frontmatter name != unity-perf-playbook")
        if not re.search(r"^description:\s*\S", fm, re.M):
            err("[zip] frontmatter description missing")
    return len(names), sum(zf.getinfo(n).file_size for n in names)

def main():
    zip_check = "--zip" in sys.argv
    if zip_check:
        # EN source lives inside the zip; check against the extracted tree
        zp = sys.argv[sys.argv.index("--zip") + 1]
        import tempfile
        tmp = Path(tempfile.mkdtemp())
        with zipfile.ZipFile(zp) as zf:
            zf.extractall(tmp)
        global SKILL, SRC_REFS, LOCALES
        SKILL = tmp / "unity-perf-playbook"
        SRC_REFS = SKILL / "references"
        LOCALES = SKILL / "locales"
    check_parity()
    check_xrefs()
    zip_info = None
    if zip_check:
        zip_info = check_zip(zp)
    n_loc = len([d for d in LOCALES.iterdir() if d.is_dir()])
    print(f"locales: {n_loc} ({', '.join(d.name for d in sorted(LOCALES.iterdir()) if d.is_dir())})")
    if zip_info:
        print(f"zip: {zip_info[0]} files, {zip_info[1]/1024:.0f} KB uncompressed")
    for w in warnings: print(f"WARN  {w}")
    for e in errors:   print(f"ERROR {e}")
    print(f"\n{len(errors)} error(s), {len(warnings)} warning(s)")
    sys.exit(1 if errors else 0)

if __name__ == "__main__":
    main()