#!/usr/bin/env python3
"""公開用のサイト（GitHub Pages）を組み立てる。

  python3 shared/site/build.py          # _site/ に書き出す
  python3 shared/site/build.py OUT      # 出力先を指定する

書き出すもの:
  OUT/index.html           入口のページ（試験の一覧）。ひな形は shared/site/home.html、中身は各試験の exam.json
  OUT/<試験>/index.html    問題集。data/*.json とひな形（shared/quiz/app.html）から作り直す

公開するのは、この2種類だけ。公式の試験ガイド（reference/）や音声・スライド・動画は、リポジトリにあっても書き出さない。
問題集はリポジトリの <試験>/index.html を写すのではなく素材から作るので、index.html を作り直し忘れていても、古い内容は公開されない。
問題の書式の検査（shared/quiz/build.py）に通らない試験が1つでもあれば、何も書き出さずに失敗する。

GitHub Actions（.github/workflows/pages.yml）が main への push のたびにこれを実行して、GitHub Pages に公開する。
"""
import html
import importlib.util
import json
import pathlib
import re
import sys

sys.dont_write_bytecode = True  # build.py を読み込むときに __pycache__ を作らない

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
TEMPLATE = HERE / "home.html"
ORDER = ["CCAO-F", "CCDV-F", "CCDV-P", "CCAR-F", "CCAR-P"]  # 一覧に並べる順。ここにない試験は、そのあとにコード順で並ぶ
# 入口のページは、役割を行、レベルを列にした表で試験を並べる。どちらも exam.json の正式名称から読み取る
NAME_RE = re.compile(r"^Claude Certified (\w+) – (Foundations|Professional)$")
ROLES = {  # 役割ごとの対象者。shared/program.md の「1. 資格の一覧」の「対象者（要旨）」による
    "Associate": "Claude を日々の仕事で使う人",
    "Developer": "Claude のアプリやエージェントを開発する人",
    "Architect": "Claude を使うシステムを設計する人",
}
PLACEHOLDERS = ("__EXAMS__", "__EXAM_COUNT__", "__QUESTION_COUNT__", "__CODES__", "/*__BANK__*/{}")

ROW = """  <section class="track" aria-labelledby="role-{role}">
    <div class="role"><h2 id="role-{role}">{role}</h2><p>{audience}</p></div>
{items}
  </section>"""
ITEM = """    <a class="exam is-{level}" href="{code}/" data-code="{code}"{style}>
      <span class="exam-head"><b class="exam-code">{code}</b><span class="exam-name">{name}</span></span>
      <span class="exam-bank" aria-hidden="true">{bank}</span>
      <span class="exam-facts"><span>本番 {questions}問・{minutes}分　収録 {total}問</span><span class="exam-state"></span></span>
    </a>"""


def load_quiz_build():
    spec = importlib.util.spec_from_file_location("quiz_build", ROOT / "shared" / "quiz" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def exam_dirs():
    """exam.json と data/ がある試験フォルダを、一覧に並べる順で返す。"""
    dirs = [p.parent for p in ROOT.glob("*/exam.json") if (p.parent / "data").is_dir()]
    rank = {code: i for i, code in enumerate(ORDER)}
    return sorted(dirs, key=lambda d: (rank.get(d.name, len(ORDER)), d.name))


def home_page(exams):
    """入口のページを作る。exams は [(exam.json の中身, 収録している問題の一覧)]。"""
    template = TEMPLATE.read_text(encoding="utf-8")
    missing = [ph for ph in PLACEHOLDERS if ph not in template]
    if missing:
        raise SystemExit(f"{TEMPLATE}: {missing} がありません")
    esc = lambda v: html.escape(str(v), quote=True)
    rows = {}
    for exam, questions in exams:
        m = NAME_RE.match(exam["name"])
        if not m or m.group(1) not in ROLES:
            raise SystemExit(f"{exam['code']}/exam.json: name（{exam['name']}）から役割とレベルを読み取れません。shared/site/build.py の NAME_RE と ROLES を直してください")
        style = ' style="--ink-light:%s;--ink-dark:%s"' % tuple(exam["ink"]) if exam.get("ink") else ""
        rows.setdefault(m.group(1), []).append(ITEM.format(
            level=m.group(2).lower(), code=esc(exam["code"]), name=esc(exam["name"]), style=style, bank="<i></i>" * len(questions),
            questions=esc(exam["questions"]), minutes=esc(exam["minutes"]), total=len(questions),
        ))
    sections = "\n".join(ROW.format(role=role, audience=esc(ROLES[role]), items="\n".join(items)) for role, items in rows.items())
    # 学習記録と照らし合わせるための、保存キーと問題の id。並びは楕円の並びと同じ
    bank = {exam["code"]: {"storage": exam["storage"], "ids": [q["id"] for q in questions]} for exam, questions in exams}
    return (template.replace("__EXAMS__", sections)
            .replace("__EXAM_COUNT__", str(len(exams)))
            .replace("__QUESTION_COUNT__", str(sum(len(questions) for _, questions in exams)))
            .replace("__CODES__", esc("、".join(exam["code"] for exam, _ in exams)))
            .replace("/*__BANK__*/{}", json.dumps(bank, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")))


def main(argv):
    if argv and argv[0].startswith("-"):
        print(__doc__)
        return 1
    out = pathlib.Path(argv[0] if argv else ROOT / "_site").resolve()
    if out == ROOT or (ROOT in out.parents and out.parent != ROOT):
        # リポジトリの直下や試験フォルダの中に書くと、素材や index.html を上書きしてしまう
        print(f"NG: 出力先はリポジトリ直下の新しいフォルダ（例: _site）か、リポジトリの外にしてください: {out}")
        return 1
    if out.parent == ROOT and (out / "exam.json").exists():
        print(f"NG: 出力先が試験フォルダです: {out}")
        return 1

    build = load_quiz_build()
    dirs = exam_dirs()
    if not dirs:
        print("NG: 試験フォルダ（exam.json と data/ がある場所）が見つかりません")
        return 1

    # 先に全部を組み立てて、1つでも検査に通らなければ何も書き出さない
    pages, exams, failed = [], [], 0
    for d in dirs:
        exam = build.load_exam(d)
        if exam["code"] != d.name:
            print(f"NG: {d.name}/exam.json の code が {exam['code']} です（フォルダ名と同じにしてください。公開先の URL になります）")
            failed += 1
            continue
        # 問題集のホームに「試験の一覧」へのリンクを出す。入口のページがあるのはこのサイトだけなので、
        # リポジトリの index.html と Artifact には入れない
        exam["siteHome"] = "../"
        errors, questions, page = build.render(d, exam)
        if errors:
            print("\n".join(errors))
            print(f"NG: {d.name} の問題に {len(errors)} 件のエラーがあります")
            failed += 1
            continue
        pages.append((d.name, build.wrap(page)))
        exams.append((exam, questions))
    if failed:
        print("サイトは書き出していません")
        return 1
    home = home_page(exams)

    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(home, encoding="utf-8")
    for code, page in pages:
        (out / code).mkdir(exist_ok=True)
        (out / code / "index.html").write_text(page, encoding="utf-8")
    print(f"{out} にサイトを書き出しました")
    for exam, questions in exams:
        print(f"  {exam['code']}/index.html（{len(questions)} 問）")
    print("  index.html（入口のページ）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
