"""Rebuild study output to a new destination, never replace a user's files."""
from pathlib import Path
import json
import sys

from research.prize_comparison import comparison
from research.reverse_seven import snapshot, summary, replay


def generate(folder):
    results = {}
    batches = []
    for feed, first in [(128,365),(157,547)]:
        at, games = snapshot(feed,first)
        batches.append(games)
        results[at] = dict(version=games[0]['version'], **summary(games), compare=comparison(games))
    results['prior'] = replay()
    template = Path(__file__).with_name('reverse_view.html').read_text(encoding='utf8')
    data = json.dumps(batches, ensure_ascii=False, separators=(',',':')).replace('<', r'\u003c')
    folder.mkdir(exist_ok=True,parents=True)
    for filename, text in [('reverse-seven-20261227.json',json.dumps(results, indent=2)),
                           ('周六七关逐票反推-2026-12-27.html',template.replace('__DATA__',data))]:
        with (folder/filename).open('x',encoding='utf8', newline='\n') as out:
            out.write(text.rstrip()+'\n')
        print(filename, len(text))


if __name__=='__main__':
    generate(Path(sys.argv[1]))
