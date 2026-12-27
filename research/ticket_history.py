"""Same seven fixtures per sale day. No untimestamped prices used."""
from contextlib import closing
from itertools import groupby
from pathlib import Path
import hashlib
import json
import sqlite3

import numpy as np

from research import round1_strength as strength


def plans(p):
    """Fixture order is fixed before looking at scores. H,D,A indices."""
    ranking = np.argsort(-p, axis=1, kind='stable')
    row = np.arange(7)
    first, second = ranking[:, 0], ranking[:, 1]
    one = p[row, first]
    two = one + p[row, second]
    base = np.eye(3, dtype=bool)[first]
    def cover(ids, choices):
        mask = base.copy()
        mask[ids] = choices[ids]
        return mask

    def smallest(x):
        return np.argsort(x, kind='stable')[:3]

    best_two = ~np.eye(3, dtype=bool)[ranking[:, 2]]
    da = np.tile([False, True, True], (7, 1))
    return {
        'single': base,
        'uncertain': cover(smallest(one), best_two),
        'relative_gain': cover(smallest(-two / one), best_two),
        'no_home': cover(smallest(-(1-p[:, 0]) / one), da),
        'against': cover(smallest(one), ~base),
    }


def replay():
    prev = json.loads(Path('reports/round1-strength-20261227.json').read_bytes())
    with closing(sqlite3.connect(strength.history.HISTORY_DB.resolve().as_uri()+'?mode=ro', uri=True)) as db:
        rows = db.execute("""SELECT sale_date,match_date,home_team_id,away_team_id,match_id,
                            ft_home,ft_away FROM matches_5y
                            WHERE outcome IS NOT NULL AND match_date < ?
                            ORDER BY sale_date,match_id""", (strength.STOP,)).fetchall()
    if hashlib.sha256(json.dumps(rows).encode()).hexdigest() != prev['input_sha256']:
        raise ValueError('different historical corpus')
    report = {}
    for sale, games in groupby(rows, key=lambda r:r[0]):
        year = sale[:4]
        if year not in prev['folds']:
            continue
        fold = prev['folds'][year]
        if fold['last_train'] >= strength.safe_before(sale):
            raise ValueError('training overlap')
        section = report.setdefault(year, dict(skipped=0, days=0, methods={}))
        series = []
        for _, day, home, away, mid, h, a in games:
            feat = strength.features(home, away, sale)
            if feat is not None:
                series.append((feat[1], 0 if h>a else 1 if h==a else 2))
            if len(series)==7:
                break
        if len(series)<7:
            section['skipped'] += 1
            continue
        section['days'] += 1
        x, y = map(np.asarray, zip(*series))
        p = strength.predict(x, np.asarray(fold['weights']))
        for name, mask in plans(p).items():
            out = section['methods'].setdefault(name, dict(wins=0, expected=0., legs=0))
            correct = mask[np.arange(7), y]
            out['wins'] += int(correct.all())
            out['legs'] += int(correct.sum())
            out['expected'] += float(np.prod((p*mask).sum(axis=1)))
    return report


if __name__ == '__main__':
    print(json.dumps(replay(), indent=2))
