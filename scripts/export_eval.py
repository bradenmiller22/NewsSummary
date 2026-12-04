"""Export a random sample of published summaries for the final accuracy check.

Proposal: sample 20 published summaries and check each against its sources by
hand; success = at most 1 factual error across the 20.

  python scripts/export_eval.py            # 20 summaries -> eval/summary_eval.md + .csv
  python scripts/export_eval.py -n 10 --seed 7

Fill in the "errors" column of the CSV (0 if accurate, else the count) and
write the unsupported claim in "notes". Then:

  python scripts/export_eval.py --score eval/summary_eval.csv
"""
import argparse
import csv
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.db import connect  # noqa: E402

OUT = ROOT / "eval"


def export(n: int, seed: int) -> None:
    with connect() as conn:
        rows = conn.execute(
            """SELECT s.id, s.story_id, s.depth, s.text, s.citations_json, st.headline
               FROM summaries s JOIN stories st ON st.id = s.story_id
               WHERE s.status = 'published' AND s.text NOT LIKE 'Placeholder summary%'"""
        ).fetchall()
        if not rows:
            sys.exit("No published (non-placeholder) summaries yet. Run the pipeline with OFFLINE_MODE=0 first.")
        sample = random.Random(seed).sample(rows, min(n, len(rows)))

        OUT.mkdir(exist_ok=True)
        md = [f"# Summary accuracy check ({len(sample)} published summaries, seed {seed})\n"]
        for i, r in enumerate(sample, start=1):
            md.append(f"## {i}. {r['headline']}  \n*summary id {r['id']}, depth {r['depth']}*\n")
            md.append(f"**Summary**\n\n{r['text']}\n")
            ids = [c["article_id"] for c in json.loads(r["citations_json"] or "[]")]
            # Show every source in the story, numbered as the summarizer saw them.
            src = conn.execute(
                """SELECT a.id, a.title, a.url, a.description, a.content FROM story_articles sa
                   JOIN articles a ON a.id = sa.article_id WHERE sa.story_id = ? ORDER BY sa.rowid""",
                (r["story_id"],),
            ).fetchall()
            md.append("**Sources**\n")
            for j, a in enumerate(src, start=1):
                mark = " (cited)" if a["id"] in ids else ""
                body = (a["content"] or a["description"] or "").strip()
                md.append(f"[{j}]{mark} [{a['title']}]({a['url']})\n\n> {body}\n")
            md.append("---\n")

    (OUT / "summary_eval.md").write_text("\n".join(md))
    with open(OUT / "summary_eval.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["n", "summary_id", "headline", "errors", "notes"])
        for i, r in enumerate(sample, start=1):
            w.writerow([i, r["id"], r["headline"], "", ""])
    print(f"Wrote {OUT / 'summary_eval.md'} and {OUT / 'summary_eval.csv'}")


def score(path: Path) -> None:
    with open(path) as f:
        rows = list(csv.DictReader(f))
    marked = [r for r in rows if r["errors"].strip()]
    errors = sum(int(r["errors"]) for r in marked)
    with_err = sum(1 for r in marked if int(r["errors"]) > 0)
    print(f"Checked {len(marked)}/{len(rows)} summaries")
    print(f"Factual errors: {errors} (in {with_err} summaries)")
    print("Proposal target: <= 1 error across 20 ->", "MET" if errors <= 1 and len(marked) >= 20 else "NOT MET")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("-n", type=int, default=20)
    p.add_argument("--seed", type=int, default=5230)
    p.add_argument("--score", type=Path)
    args = p.parse_args()
    score(args.score) if args.score else export(args.n, args.seed)
