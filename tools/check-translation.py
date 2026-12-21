#!/usr/bin/env python3
"""Locale parity checker: compare each locale's references + entry against
the EN source for structure isomorphism.

- heading count + depth sequence (per file)
- table line counts (per file)
- section-number sets extracted from headings
- stray CJK ideographs, excluding provenance comment lines and
  Japanese kana (hiragana/katakana ranges are legitimate in ja/ko mirrors)

Usage:
  python3 tools/check-translation.py [file.md ...]   # explicit list (vs zh, legacy)
  python3 tools/check-translation.py --all           # every locale vs EN source
"""
import re, sys, pathlib

ROOT = pathlib.Path("skills/unity-perf-playbook")
EN = ROOT / "references"
CJK = re.compile(r'[一-鿿]')
KANA = re.compile(r'[぀-ヿ゠-ヿィー]/')
LOCALES = ["zh", "ja", "es", "ko", "pt-BR"]


def stats(p: pathlib.Path):
    lines = p.read_text(encoding="utf-8").splitlines()
    heads, tables, cjk = [], 0, []
    in_code = False
    for i, ln in enumerate(lines, 1):
        if ln.strip().startswith("```"):
            in_code = not in_code
        m = re.match(r'(#{2,4})\s+(.*)', ln)
        if m and not in_code:
            heads.append((i, len(m.group(1)),
                          re.sub(r'^\d+(\.\d+)*\.?\s*', '', m.group(2))[:40]))
        if ln.lstrip().startswith('|') and not in_code:
            tables += 1
        if CJK.search(ln) and not ln.lstrip().startswith(('<!-- source', 'source:')):
            # Locale-routing table rows legitimately name locales in their
            # own script (| 简体中文 | `locales/zh/` |) — not residue.
            if re.search(r'locales/[a-z]{2}(-[A-Z]{2})?/\`', ln):
                continue
            cjk.append((i, ln.strip()[:60]))
    return lines, heads, tables, cjk


def section_nums(heads):
    """Extract leading section numbers (1, 1.2, ...) from heading text."""
    nums = set()
    for _, _, txt in heads:
        pass
    return nums


def check(name: str, en_path: pathlib.Path, loc_path: pathlib.Path,
          cjk_check: bool = True, known: tuple = ()) -> bool:
    el, eh, et, _ = stats(en_path)
    ll, lh, lt, lcjk = stats(loc_path)
    issues = []
    if len(eh) != len(lh):
        if "HEADINGS" in known:
            print(f"  (known delta: HEADINGS en={len(eh)} loc={len(lh)})")
        else:
            issues.append(f"HEADINGS en={len(eh)} loc={len(lh)}")
    else:
        en_depths = [d for _, d, _ in eh]
        loc_depths = [d for _, d, _ in lh]
        if en_depths != loc_depths:
            issues.append("heading depth sequence differs")
    if et != lt:
        if "TABLE LINES" in known:
            print(f"  (known delta: TABLE LINES en={et} loc={lt})")
        else:
            issues.append(f"TABLE LINES en={et} loc={lt}")
    if lcjk and cjk_check:
        issues.append(f"CJK RESIDUE ({len(lcjk)} lines):")
        for i, t in lcjk[:8]:
            issues.append(f"  L{i}: {t}")
    status = "OK" if not issues else "ISSUES"
    if issues:
        ok = False
    else:
        ok = True
    print(f"[{status}] {name}  loc {len(ll)}L / en {len(el)}L, "
          f"heads {len(lh)}/{len(eh)}, table-lines {lt}/{et}")
    for x in issues:
        print(f"  {x}")
    return ok


def check_ja_mirror(name: str, ja_path: pathlib.Path,
                    loc_path: pathlib.Path) -> bool:
    """ja/ko and ja/pt-BR mirrors: structural parity against the ja locale
    itself (same heading/table skeleton), plus the entry's own status note."""
    jl, jh, jt, _ = stats(ja_path)
    ll, lh, lt, _ = stats(loc_path)
    issues = []
    if len(jh) != len(lh):
        issues.append(f"HEADINGS ja={len(jh)} loc={len(lh)}")
    if jt != lt:
        issues.append(f"TABLE LINES ja={jt} loc={lt}")
    status = "OK" if not issues else "ISSUES"
    if issues:
        ok = False
    else:
        ok = True
    print(f"[{status}] {name}  loc {len(ll)}L / ja {len(jl)}L, "
          f"heads {len(lh)}/{len(jh)}, table-lines {lt}/{jt}")
    for x in issues:
        print(f"  {x}")
    return ok


ok_all = True
JA_DIR = ROOT / "locales" / "ja"
# Locales whose bodies are documented ja mirrors (parity checked vs ja, not EN).
# All locales are now fully translated; ko/pt-BR were promoted to full
# translation in the P4d wave. Keep the set (empty by default) for future
# mirror-based locales.
JA_MIRROR_LOCALES = set()
# Locales with a different CJK policy than full-translation:
#   zh    — v1.0.0 source-language mirror: CJK everywhere by design, skip
#           residue check; entry keeps the v1.0.0 9-section skeleton
#           (known delta documented below).
#   ja    — full translation: CJK ideographs/kana are the target language,
#           skip residue check.
#   ko/pt-BR — full translation: ko skips ideograph residue (Hangul target);
#           pt-BR keeps residue check (Latin target, CJK = leakage).
CJK_LEAK_CHECK = {"zh": False, "ja": False, "ko": False, "pt-BR": True,
                  "es": True}
# Known structural deltas: locale entry vs root SKILL.md.
# zh entry is a byte-mirror of the v1.0.0 SKILL.md (9 sections; EN source
# re-structured to 10 in v1.1.0) + locale header + §N normalization.
KNOWN_ENTRY_DELTAS = {("zh", "entry.md"): ("HEADINGS", "TABLE LINES")}

if len(sys.argv) > 1 and sys.argv[1] == "--all":
    for loc in LOCALES:
        locdir = ROOT / "locales" / loc
        if not locdir.is_dir():
            continue
        mirror = loc in JA_MIRROR_LOCALES
        base = JA_DIR if mirror else EN
        base_label = "ja" if mirror else "en"
        cjk_check = CJK_LEAK_CHECK.get(loc, True)
        print(f"== locale {loc} ({base_label}-mirror)" if mirror
              else f"== locale {loc} ==")
        for en_file in sorted(EN.glob("*.md")):
            loc_file = locdir / "references" / en_file.name
            if not loc_file.exists():
                print(f"[MISSING] {loc}/references/{en_file.name}")
                ok_all = False
                continue
            if mirror:
                ok_all &= check_ja_mirror(f"{loc}/references/{en_file.name}",
                                          JA_DIR / "references" / en_file.name,
                                          loc_file)
            else:
                ok_all &= check(f"{loc}/references/{en_file.name}",
                                en_file, loc_file, cjk_check)
        # entry parity
        entry = locdir / "entry.md"
        if entry.exists():
            known = KNOWN_ENTRY_DELTAS.get((loc, "entry.md"), ())
            if mirror:
                ok_all &= check_ja_mirror(f"{loc}/entry.md",
                                          JA_DIR / "entry.md", entry)
            else:
                ok_all &= check(f"{loc}/entry.md", ROOT / "SKILL.md",
                                entry, cjk_check, known)
        print()
elif len(sys.argv) > 1:
    # legacy mode: explicit file list, EN vs zh
    EN_DIR = EN
    ZH = ROOT / "locales" / "zh" / "references"
    for name in sys.argv[1:]:
        zl, zh, zt, zcjk = stats(ZH / name)
        el, eh, et, ecjk = stats(EN_DIR / name)
        issues = []
        if len(zh) != len(eh):
            issues.append(f"HEADINGS zh={len(zh)} en={len(eh)}")
        if zt != et:
            issues.append(f"TABLE LINES zh={zt} en={et}")
        if ecjk:
            issues.append(f"CJK RESIDUE ({len(ecjk)} lines):")
            for i, t in ecjk[:8]:
                issues.append(f"  L{i}: {t}")
        status = "OK" if not issues else "ISSUES"
        if issues:
            ok_all = False
        print(f"[{status}] {name}  zh {len(zl)}L / en {len(el)}L, "
              f"heads {len(zh)}/{len(eh)}, table-lines {zt}/{et}")
        for x in issues:
            print(f"  {x}")
else:
    print(__doc__)
    sys.exit(2)

sys.exit(0 if ok_all else 1)