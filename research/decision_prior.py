"""Export frozen score-only comparisons for the local app without a runtime dependency."""
from itertools import permutations
import json
from .predict import load_class, fit, digest, STUDY, grid_probs, read


def build():
    prior = digest(STUDY/'prior.json')
    assert prior == read(STUDY/'dev.locked.json')['inputs']['prior.json']
    matrix = {}
    for league, (model, counts) in fit(load_class()).items():
        for h, a in permutations(sorted(t for t in counts if counts[t] >= 3), 2):
            matrix[f'{league}/{h}/{a}'] = grid_probs(model.predict(h,a).grid)['HAD']
    data = dict(version='penaltyblog-1.14.0', prior=prior, through='2026-10-21', pairs=matrix)
    for split in ('dev', 'valid'):
        questions = {q['match']['matchId']:q['match'] for q in read(STUDY/f'{split}.questions.json')}
        checked = 0
        for r in read(STUDY/f'{split}.locked.json')['predictions']:
            if r['slot'] != '11' or 'penaltyblog' not in r['models']:
                continue
            m = questions[r['id']]
            key = '{leagueId}/{homeTeamId}/{awayTeamId}'.format(**m)
            assert max(abs(p-q) for p,q in zip(matrix[key],r['models']['penaltyblog']['HAD'])) < 1e-6
            checked += 1
        print(split, checked)
    with (STUDY/'decision-prior-v1.json').open('x',encoding='utf8') as f:
        json.dump(data,f,allow_nan=False,sort_keys=True)
    print(len(matrix), 'pairs')


if __name__ == '__main__':
    build()
