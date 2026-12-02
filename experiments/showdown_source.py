"""Fit from reserved source geometries. Each feature call resets its session history."""
import numpy as np
from experiments.showdown_rooms import FIT, CAL, recording
from experiments.final_controller import fit_model
from scripts.finalist_features import FINALIST_NAMES, sequence_features


def source_rooms(seeds, arm, pooling='robust'):
    packets, features, labels = [], [], []
    for seed in seeds:
        sample = recording(seed, arm)
        packets.append(sample.h)
        features.append(sequence_features(sample.h) if pooling=='robust' else sequence_features(sample.h, pooling=pooling))
        labels.append(sample.y)
    return tuple(np.concatenate(rows) for rows in (packets, features, labels))


def train():
    h, x, y = source_rooms(FIT, 'fit')
    hn, xn, yn = source_rooms(FIT, 'noise')
    hc, xc, yc = source_rooms(CAL, 'cal')
    variants = {}
    for key in ('all', 'no_edge', 'no_robust', 'legacy', 'no_order', 'no_resp', 'clean_only'):
        variants[key] = fit_model(x, y, xn, yn, xc, yc, FINALIST_NAMES,
                                  representation='all' if key == 'clean_only' else key,
                                  noise=key != 'clean_only')
    def alternate(windows):
        return np.concatenate([sequence_features(windows[i:i+64],pooling='mean')
                               for i in range(0,len(windows),64)])
    variants['mean_pool'] = fit_model(alternate(h),y,alternate(hn),yn,alternate(hc),yc,FINALIST_NAMES)
    return variants, (h, x, y, hc, xc, yc), (hn, xn, yn)
