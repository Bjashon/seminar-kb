"""Build the claude.ai copy of the parallel text (chapter 6 of the Apontamentos, RU | PT).

    SEMINAR_SITE_URL=<site> ./backend/.venv/Scripts/python.exe projects/algebra-linear/artifact/build_artifact.py . <out.html>

The first argument is the root of the repository. Sources:
  projects/algebra-linear/papers/texto/*.txt   the parallel text, read in name order (format below)
  projects/algebra-linear/papers/figs/*.png    figures cropped from the notes (@fig pNNN-k)
  projects/algebra-linear/artifact/figs/*.svg  figures added in the translation (@fig add-...)
  projects/algebra-linear/artifact/template.html, artifacts/picks.js, the CMU Serif of the
  Gerstenhaber course (projects/gerstenhaber/artifact/fonts).
papers/ is not in git: the notes are someone else's text, the repository is public.

Source format (one block per line starting with "@"; pairs of lines "ru: ..." / "pt: ..." are the
aligned sentences of the block above them):
  @module <ru> | <pt>                 a module
  @h2 <num> | <ru> | <pt>             a numbered section
  @p / @item <label> / @item2 <label> / @foot <n> / @note (ru only)
  @math [(tag)]  TeX lines            a formula across both columns
  @math-ru [(tag)] ... @math-pt [(tag)] ...   a formula with words, one per column
  @box <kind> [<num>] | <ru> | <pt> ... @end   def thm ex obs notation proof exer sol
                                      <kind>+ (e.g. ex+): written for the translation, not in the
                                      notes; the header says so («добавлено» / «acrescentado»)
  @fig <name> | <ru caption> | <pt caption>
Solutions (@box sol N) are put after their exercise (@box exer N), folded.

Then: Artifact publish of <out.html> to claude_url from projects/algebra-linear/lecture.json
(capabilities sample, db, user on the first publish).

    ./backend/.venv/Scripts/python.exe projects/algebra-linear/artifact/build_artifact.py . projects/algebra-linear/text.html --site

builds the page the site shows on the project page (backend/app/api/projects.py, TEXT_PAGE): the
same text, figures and quizzes, without the lecturer and the card set, saving nothing; a whole
document of its own. SEMINAR_SITE_URL is not needed for it.
"""
import base64
import html as htmllib
import json
import os
import re
import sys
from pathlib import Path

args = [a for a in sys.argv[1:] if a != "--site"]
SITE_PAGE = "--site" in sys.argv[1:]
root = Path(args[0]).resolve()
out_path = Path(args[1])
proj = root / "projects" / "algebra-linear"
here = proj / "artifact"
TEXTO = proj / "papers" / "texto"
FIGS = proj / "papers" / "figs"

warnings = []


def warn(where, text):
    warnings.append(f"{where}: {text}")


# ---------------- parsing ----------------

class Block:
    def __init__(self, kind, where, **kw):
        self.kind, self.where = kind, where
        self.pairs = []      # [(ru, pt)]
        self.tex = []        # TeX lines of a formula
        self.__dict__.update(kw)


def split3(rest):
    parts = [p.strip() for p in rest.split("|")]
    return parts + [""] * (3 - len(parts))


def parse(path):
    """-> list of top-level items: Block or ("box", header Block, [Block])"""
    items, box, cur = [], None, None
    lines = path.read_text(encoding="utf-8").splitlines()
    for no, raw in enumerate(lines, 1):
        line = raw.rstrip()
        where = f"{path.name}:{no}"
        if not line.strip():
            continue
        if line.startswith("@"):
            word, _, rest = line[1:].partition(" ")
            rest = rest.strip()
            target = box[2] if box else items
            if word == "end":
                if not box:
                    warn(where, "@end without @box")
                else:
                    items.append(box)
                    box = None
                cur = None
                continue
            if word in ("module", "h2", "box") and box:
                warn(where, f"@{word} inside an open @box (closed here)")
                items.append(box)
                box, target = None, items
            if word == "module":
                ru, pt, _ = split3(rest)
                cur = Block("module", where, ru=ru, pt=pt)
                items.append(cur)
            elif word == "h2":
                num, ru, pt = split3(rest)
                cur = Block("h2", where, num=num, ru=ru, pt=pt)
                items.append(cur)
            elif word == "box":
                head, ru, pt = split3(rest)
                kind, _, num = head.partition(" ")
                added = kind.endswith("+")
                kind = kind.rstrip("+")
                if kind not in ("def", "thm", "ex", "obs", "notation", "proof", "exer", "sol"):
                    warn(where, f"unknown box kind {kind!r}")
                box = ("box", Block("box", where, box=kind, num=num.strip(), ru=ru, pt=pt, added=added), [])
                cur = None
            elif word in ("p", "item", "item2", "foot", "note"):
                cur = Block(word, where, label=rest)
                target.append(cur)
            elif word in ("math", "math-ru", "math-pt"):
                m = re.fullmatch(r"\((.+)\)", rest)
                cur = Block(word, where, tag=m.group(1) if m else "")
                if rest and not m:
                    warn(where, f"@{word}: tag {rest!r} is not in parentheses")
                target.append(cur)
            elif word == "fig":
                name, ru, pt = split3(rest)
                cur = Block("fig", where, name=name, ru=ru, pt=pt)
                target.append(cur)
            else:
                warn(where, f"unknown block @{word}")
                cur = None
            continue
        if cur is None:
            warn(where, f"text outside a block: {line[:60]!r}")
            continue
        if cur.kind.startswith("math"):
            cur.tex.append(line)
            continue
        m = re.match(r"\s*(ru|pt):\s?(.*)$", line)
        if not m:
            warn(where, f"line is neither ru: nor pt: {line[:60]!r}")
            continue
        lang, text = m.groups()
        if lang == "ru":
            cur.pairs.append([text.strip(), None])
        elif cur.pairs and cur.pairs[-1][1] is None:
            cur.pairs[-1][1] = text.strip()
        else:
            if cur.kind != "note":
                warn(where, "pt: without its ru:")
            cur.pairs.append(["", text.strip()])
        check_tex_inline(text, where)
    if box:
        warn(path.name, "file ends inside a @box")
        items.append(box)
    return items


def check_tex_inline(text, where):
    if len(re.findall(r"(?<!\\)\$", text)) % 2:
        warn(where, "odd number of $")


def check_tex_display(tex, where):
    if re.search(r"(\\\\|\\begin\{aligned\})\s*\n?\s*\[", tex):
        warn(where, "'[' right after \\\\ or \\begin{aligned}: write {}[")
    if "$" in tex:
        warn(where, "$ inside a display formula")
    if tex.count("\\begin{") != tex.count("\\end{"):
        warn(where, "\\begin/\\end do not match")
    if tex.count("{") - tex.count("\\{") != tex.count("}") - tex.count("\\}"):
        warn(where, "unbalanced braces")


# ---------------- rendering ----------------

sid = 0
rid = 0


def next_row():
    global rid
    rid += 1
    return f"r{rid}"


def inline(text):
    """Escape HTML, **bold** (which may contain $...$), keep $...$ for MathJax."""
    maths = []

    def keep(m):
        maths.append(m.group(0))
        return f"\x00{len(maths) - 1}\x00"

    t = re.sub(r"(?<!\\)\$[^$]*(?<!\\)\$", keep, text)
    t = htmllib.escape(t, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    return re.sub("\x00(\\d+)\x00", lambda m: htmllib.escape(maths[int(m.group(1))], quote=False), t)


def spans(pairs):
    global sid
    ru, pt = [], []
    for r, p in pairs:
        sid += 1
        s = f"s{sid}"
        if r:
            ru.append(f'<span class="sg" data-s="{s}">{inline(r)}</span>')
        if p:
            pt.append(f'<span class="sg" data-s="{s}">{inline(p)}</span>')
    return " ".join(ru), " ".join(pt)


def cells(ru, pt, cls="", rowid=None):
    rowid = rowid or next_row()
    return (f'<div class="row{(" " + cls) if cls else ""}" id="{rowid}"><div class="c ru">{ru}</div>'
            f'<div class="c pt" lang="pt">{pt}</div></div>')


def figure(b):
    name = b.name
    if name.startswith("add-"):
        f = here / "figs" / f"{name}.svg"
        if not f.is_file():
            warn(b.where, f"no figure {f.relative_to(root)}")
            return ""
        svg = f.read_text(encoding="utf-8")
        svg = re.sub(r"<\?xml[^>]*\?>\s*", "", svg)
        art = svg
        added = '<span class="added">добавлено</span>'
    else:
        f = FIGS / f"{name}.png"
        if not f.is_file():
            warn(b.where, f"no figure {f.relative_to(root)}")
            return ""
        data = base64.b64encode(f.read_bytes()).decode()
        art = f'<img class="orig" src="data:image/png;base64,{data}" alt="{htmllib.escape(b.ru or "Рисунок из конспекта")}">'
        added = ""
    cap = ""
    if b.ru or b.pt or added:
        bits = [added]
        if b.ru:
            bits.append(inline(b.ru))
        if b.pt:
            bits.append(f'<span class="pt" lang="pt">{inline(b.pt)}</span>')
        cap = "<figcaption>" + " · ".join(x for x in bits[1:] if x)
        cap = "<figcaption>" + bits[0] + " · ".join(x for x in bits[1:] if x) + "</figcaption>"
    return f'<figure class="row math no-sg" id="{next_row()}">{art}{cap}</figure>'


def render_blocks(blocks, in_box=False):
    """In a box, what follows a part (a), (b)... up to the next part belongs to it: indented."""
    out, i, depth = [], 0, 0
    while i < len(blocks):
        b = blocks[i]
        n = len(out)
        if in_box and b.kind in ("item", "item2"):
            depth = 1 if b.kind == "item" else 2
        if b.kind in ("p", "item", "item2", "foot", "note"):
            if not b.pairs:
                warn(b.where, f"empty @{b.kind}")
            for r, p in b.pairs:
                if r and p is None and b.kind != "note":
                    warn(b.where, f"ru: without pt: {r[:50]!r}")
            pairs = [(r, p or "") for r, p in b.pairs]
            if b.kind == "note":
                ru = " ".join(inline(r or p) for r, p in pairs)
                out.append(cells(f"<p>{ru}</p>", "", "note"))
            else:
                ru, pt = spans(pairs)
                pre_ru = pre_pt = ""
                if b.kind in ("item", "item2"):
                    pre_ru = pre_pt = f'<span class="lbl">{htmllib.escape(b.label)}</span>'
                if b.kind == "foot":
                    pre_ru = pre_pt = f"<sup>{htmllib.escape(b.label)}</sup>"
                out.append(cells(f"<p>{pre_ru}{ru}</p>", f"<p>{pre_pt}{pt}</p>", "" if b.kind == "p" else b.kind))
        elif b.kind == "math":
            tex = "\n".join(b.tex).strip()
            check_tex_display(tex, b.where)
            if not tex:
                warn(b.where, "empty @math")
            if b.tag:
                tex += f" \\tag{{{b.tag}}}"
            out.append(f'<div class="row math" id="{next_row()}">$${htmllib.escape(tex, quote=False)}$$</div>')
        elif b.kind == "math-ru":
            nxt = blocks[i + 1] if i + 1 < len(blocks) else None
            if not nxt or nxt.kind != "math-pt":
                warn(b.where, "@math-ru not followed by @math-pt")
                nxt = b
            else:
                i += 1
            t_ru, t_pt = "\n".join(b.tex).strip(), "\n".join(nxt.tex).strip()
            check_tex_display(t_ru, b.where)
            check_tex_display(t_pt, nxt.where)
            if b.tag:
                t_ru += f" \\tag{{{b.tag}}}"
            if nxt.tag:
                t_pt += f" \\tag{{{nxt.tag}}}"
            out.append(cells(f"$${htmllib.escape(t_ru, quote=False)}$$", f"$${htmllib.escape(t_pt, quote=False)}$$", "math split"))
        elif b.kind == "math-pt":
            warn(b.where, "@math-pt without @math-ru before it")
        elif b.kind == "fig":
            out.append(figure(b))
        if depth and b.kind not in ("item", "item2") and len(out) > n:
            out[n] = out[n].replace('class="row', f'class="row cont{depth}', 1)
        i += 1
    return out


def box_html(item, folded=False):
    _, h, blocks = item
    body = render_blocks(blocks, in_box=True)
    if folded:
        return (f'<details class="sol" id="sol-{h.num}"><summary>Решение · <span lang="pt">Resolução</span></summary>'
                f'<div class="box sol">{"".join(body)}</div></details>')
    ru, pt = spans([(h.ru, h.pt)])
    cls = h.box
    if h.added:
        ru += ' <span class="added">добавлено</span>'
        pt += ' <span class="added">acrescentado</span>'
        cls += " added"
    head = cells(ru, pt, "bh")
    bid = f' id="{h.box}-{h.num}"' if h.box in ("exer",) and h.num else ""
    return f'<div class="box {cls}"{bid}>{head}{"".join(body)}</div>'


# ---------------- plain text for the lecturer and the card set ----------------

def plain(item, lang):
    if isinstance(item, tuple):
        _, h, blocks = item
        head = h.ru if lang == "ru" else h.pt
        if h.added:
            head += " · добавлено при переводе, в конспекте этого нет" if lang == "ru" else " · acrescentado na tradução"
        return "\n".join([f"[{head}]"] + [plain(b, lang) for b in blocks] + ["[конец]" if lang == "ru" else "[fim]"])
    b = item
    if b.kind in ("p", "item", "item2", "foot"):
        t = " ".join((r if lang == "ru" else (p or "")) for r, p in b.pairs)
        return (b.label + " " if b.label else "") + t
    if b.kind == "note":
        return ("[Примечание переводчика] " + " ".join(r or p or "" for r, p in b.pairs)) if lang == "ru" else ""
    if b.kind == "math" or (b.kind == "math-ru" and lang == "ru") or (b.kind == "math-pt" and lang == "pt"):
        return "$$" + "\n".join(b.tex).strip() + "$$"
    if b.kind == "h2":
        return f"\n{b.num}. {b.ru if lang == 'ru' else b.pt}"
    if b.kind == "fig":
        return "[рисунок]" if lang == "ru" else "[figura]"
    return ""


# ---------------- the page ----------------

files = sorted(TEXTO.glob("*.txt"))
if not files:
    sys.exit(f"no sources in {TEXTO}")
modules = []          # [{"ru","pt","items":[...]}]
solutions = {}
for f in files:
    for it in parse(f):
        if isinstance(it, tuple) and it[1].box == "sol":
            if it[1].num in solutions:
                warn(it[1].where, f"second solution of exercise {it[1].num}")
            solutions[it[1].num] = it
            continue
        if isinstance(it, Block) and it.kind == "module":
            modules.append({"ru": it.ru, "pt": it.pt, "items": []})
            continue
        if not modules:
            warn(f.name, "content before the first @module")
            modules.append({"ru": "", "pt": "", "items": []})
        modules[-1]["items"].append(it)

# «Проверь себя» after a module: lecture.json "quizzes": {"m1": [{"q", "o": [...], "a": index, "e"}]}.
# The engine does not shuffle the options, so the right one stands in different places.
LECTURE = json.loads((proj / "lecture.json").read_text(encoding="utf-8"))
QUIZZES = LECTURE.get("quizzes", {})


def quiz_html(mid, qs):
    out = []
    for i, q in enumerate(qs):
        where = f"lecture.json {mid}[{i}]"
        if not (isinstance(q.get("o"), list) and isinstance(q.get("a"), int) and 0 <= q["a"] < len(q["o"])):
            warn(where, "bad options or answer index")
            continue
        if not (q.get("qp") and q.get("ep") and isinstance(q.get("op"), list) and len(q["op"]) == len(q["o"])):
            warn(where, "no Portuguese (qp, op, ep)")
            q.setdefault("qp", ""), q.setdefault("ep", ""), q.setdefault("op", [""] * len(q["o"]))
        for t in [q["q"], q["e"], *q["o"], q["qp"], q["ep"], *q["op"]]:
            check_tex_inline(t, where)
        opts = "".join(f'<button type="button" class="opt" data-j="{j}">{bi(o, op)}</button>'
                       for j, (o, op) in enumerate(zip(q["o"], q["op"])))
        out.append(f'<div class="q" data-i="{i}" data-a="{q["a"]}"><div class="qt">{bi(q["q"], q["qp"], f"{i + 1}. ")}</div>'
                   f'<div class="opts">{opts}</div><div class="fb" hidden>'
                   f'<div class="rut"><b class="r" hidden>Верно.</b><b class="w" hidden>Не совсем.</b> {esc(q["e"])}</div>'
                   f'<div class="ptg" lang="pt"><b class="r" hidden>Certo.</b><b class="w" hidden>Não exatamente.</b> {esc(q["ep"])}</div>'
                   f'</div></div>')
    return (f'<div class="quiz" id="quiz-{mid}" data-quiz="{mid}"><h3><span class="rut">Проверь себя</span>'
            f'<span class="ptg" lang="pt">Autoavaliação</span><small class="quiz-score"></small></h3>'
            + "".join(out) + '<button class="btn small quiz-reset" type="button" hidden>'
            '<span class="rut">Пройти тест заново</span><span class="ptg" lang="pt">Repetir o teste</span></button></div>')


def esc(t):
    return htmllib.escape(t, quote=False)


def bi(ru, pt, pre=""):
    """Russian, then the Portuguese under it (grey); the RU / PT switch of the page hides one of them.
    A text that is the same in both (a formula alone) is shown once, in every view."""
    if ru == pt:
        return f"{pre}{esc(ru)}"
    return f'<span class="rut">{pre}{esc(ru)}</span><span class="ptg" lang="pt">{pre}{esc(pt)}</span>'


for mid in QUIZZES:
    if not re.fullmatch(r"m\d+", mid):
        warn("lecture.json", f"quiz key {mid!r} is not a module id")
toc, body, module_text = [], [], {}
used_sol = set()
for n, m in enumerate(modules, 1):
    mid = f"m{n}"
    parts, secs, flat = [], [], []
    pending = []

    def flush():
        parts.extend(render_blocks(pending))
        pending.clear()

    for it in m["items"]:
        if isinstance(it, tuple):
            flush()
            parts.append(box_html(it))
            flat.append(it)
            if it[1].box == "exer" and it[1].num in solutions:
                parts.append(box_html(solutions[it[1].num], folded=True))
                flat.append(solutions[it[1].num])
                used_sol.add(it[1].num)
        elif it.kind == "h2":
            flush()
            sec = "sec-" + re.sub(r"[^0-9A-Za-z]+", "-", it.num).strip("-")
            parts.append(cells(f'<span class="num">{htmllib.escape(it.num)}.</span> {inline(it.ru)}',
                               f'<span class="num">{htmllib.escape(it.num)}.</span> {inline(it.pt)}', "h", sec))
            secs.append((sec, it.num, it.ru))
            flat.append(it)
        else:
            pending.append(it)
            flat.append(it)
    flush()
    if QUIZZES.get(mid):
        parts.append(quiz_html(mid, QUIZZES[mid]))
        secs.append((f"quiz-{mid}", "", "Проверь себя"))
    head = (f'<div class="mod-h"><div class="ru"><div class="eyebrow">Модуль {n}</div><h2>{inline(m["ru"])}</h2></div>'
            f'<div class="pt" lang="pt"><div class="eyebrow">Módulo {n}</div><h2>{inline(m["pt"])}</h2></div></div>')
    body.append(f'<section class="module" id="{mid}" data-title="{htmllib.escape(m["ru"])}">{head}{"".join(parts)}</section>')
    toc.append(f'<div class="tm"><a href="#{mid}"><span>{n}.</span> {inline(m["ru"])}</a>'
               + "".join(f'<a class="ts" href="#{s}">{htmllib.escape(num) + ". " if num else ""}{inline(t)}</a>' for s, num, t in secs) + "</div>")
    ru_text = "\n".join(x for x in (plain(i, "ru") for i in flat) if x)
    pt_text = "\n".join(x for x in (plain(i, "pt") for i in flat) if x)
    module_text[mid] = f"=== {m['ru']} (русский перевод) ===\n{ru_text}\n\n=== {m['pt']} (original) ===\n{pt_text}"

for num in sorted(set(solutions) - used_sol):
    warn("solutions", f"solution of exercise {num} has no exercise")

TITLE = "Эндоморфизмы · Endomorfismos"
REFERENCE = """Справка. Глава 6 «Endomorfismos» конспекта «Álgebra Linear» (Португалия), §6.1–6.35 и упражнения 1–16, 18, 19 с решениями.
Обозначения конспекта: $A_{T,B,B}$ — матрица эндоморфизма $T$ в базисе $B$; $N(T)$ — ядро, $\\operatorname{Im}(T)$ — образ; $L(S)$ — линейная оболочка; característica = ранг; $E(\\lambda)=N(T-\\lambda\\,\\mathrm{Id})$ — собственное подпространство, его размерность — геометрическая кратность; $E_g(\\lambda)=\\{v:(T-\\lambda)^k v=0$ для некоторого $k\\}$ — обобщённое собственное (корневое) подпространство, $\\dim E_g(\\lambda)$ — алгебраическая кратность (определение 6.32; по предложению 6.57(a) она равна кратности $\\lambda$ как корня характеристического многочлена); $p(\\lambda)=\\det(T-\\lambda\\,\\mathrm{Id})$ — характеристический многочлен (определение 6.25), старший член $(-1)^n\\lambda^n$; $\\operatorname{sen}$ — синус.
Главное: определение 6.4 (инвариантное подпространство), 6.7 (собственный вектор и значение), 6.10 (диагонализуемость: базис из собственных векторов; $A=SDS^{-1}$), 6.11 (собственное подпространство, геометрическая кратность); $T$ диагонализуем ⇔ $V=E(\\lambda_1)\\oplus\\dots\\oplus E(\\lambda_k)$; теорема 6.18 (над $\\mathbb C$ собственное значение существует); предложение 6.27; пример 6.14 (поворот без собственных векторов над $\\mathbb R$); пример 6.30 (сдвиг: не диагонализуем); упражнение 13: собственные векторы разных собственных значений линейно независимы, $T$ диагонализуем ⇔ сумма геометрических кратностей равна $\\dim V$."""

template = (here / "template.html").read_text(encoding="utf-8")
template = re.sub(r"\A<!--TEMPLATE.*?-->\n", "", template, flags=re.S)


def only(text, tag, keep):
    """The blocks between the markers `tag` and `/tag` (lines of their own, as an HTML or a /* */
    comment): kept without the marker lines, or dropped together with them."""
    marker = lambda t: r"[ \t]*(?:<!--%s-->|/\*%s\*/)[ \t]*\n" % (t, t)
    block = re.compile(r"^" + marker(tag) + r"(.*?)^" + marker("/" + tag), re.S | re.M)
    text = block.sub((lambda m: m.group(1)) if keep else "", text)
    assert not re.search(r"(?:<!--|/\*)/?%s(?:-->|\*/)" % tag, text), f"unpaired {tag} marker in template.html"
    return text


template = only(template, "claude-only", not SITE_PAGE)
template = only(template, "site-only", SITE_PAGE)
PICKS = (root / "artifacts" / "picks.js").read_text(encoding="utf-8")
assert "</script" not in PICKS.lower()
SITE = os.environ.get("SEMINAR_SITE_URL", "").strip()
if not SITE and not SITE_PAGE:
    warn("build", "SEMINAR_SITE_URL is not set: «Отправить на сайт» will ask for the address")

fonts_dir = root / "projects" / "gerstenhaber" / "artifact" / "fonts"
FONT_FACES = [("cmu-serif-500-roman", 400, "normal"), ("cmu-serif-700-roman", 700, "normal"),
              ("cmu-serif-500-italic", 400, "italic"), ("cmu-serif-700-italic", 700, "italic")]
FONTS = "\n".join(
    '@font-face { font-family: "CMU Serif"; font-weight: %d; font-style: %s; font-display: swap; '
    'src: url(data:font/woff2;base64,%s) format("woff2"); }'
    % (weight, style, base64.b64encode((fonts_dir / f"{name}.woff2").read_bytes()).decode())
    for name, weight, style in FONT_FACES)


def js_value(v):
    return json.dumps(v, ensure_ascii=False).replace("<", "\\u003c")


def fill(text, token, value, needed=True):
    assert text.count(token) >= 1 or not needed, f"no {token} in template.html"
    return text.replace(token, value)


# What only the claude.ai copy has (the lecturer, the card set) is not in the site's page.
CLAUDE = not SITE_PAGE
page = template
page = fill(page, "/*@@FONTS@@*/", FONTS)
page = fill(page, "@@TITLE@@", htmllib.escape(TITLE, quote=False))
page = fill(page, '/*@@TITLE_JS@@*/""', js_value(TITLE), CLAUDE)
page = fill(page, "<!--@@TOC@@-->", "".join(toc))
page = fill(page, "<!--@@BODY@@-->", "\n".join(body))
page = fill(page, "/*@@MODULE_TEXT@@*/{}", js_value(module_text), CLAUDE)
page = fill(page, '/*@@REFERENCE@@*/""', js_value(REFERENCE), CLAUDE)
page = fill(page, '/*@@SITE_JS@@*/""', js_value(SITE), CLAUDE)
page = fill(page, "/*@@PICKS_JS@@*/", PICKS.rstrip("\n"), CLAUDE)
left = re.findall(r"@@[A-Z_]+@@", page)
assert not left, f"placeholders left: {left}"
if SITE_PAGE:
    # claude.ai wraps the copy in a document of its own when it is published; the site serves this
    # file as it is, so it gets the same skeleton here (the [hidden] reset included: without it the
    # page's hidden parts would show).
    page = ('<!doctype html><html lang="ru"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            '<style>:root{color-scheme:light}body{margin:0}img{max-width:100%}[hidden]{display:none!important}</style>'
            '</head><body>' + page + '</body></html>\n')

out_path.write_text(page, encoding="utf-8")
print(f"{out_path}: {len(page.encode('utf-8')) / 1e6:.2f} MB, {len(modules)} modules, {sid} sentence pairs, "
      f"{len(solutions)} solutions, {rid} rows")
for w in warnings:
    print("WARNING", w)
