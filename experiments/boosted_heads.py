"""Small source-trained regression trees. Quantize splits and leaves during fitting."""
import numpy as np

COUNTS = (24, 16, 16)
DEPTH = 3
NT = sum(COUNTS)


def predict(z, dims, cuts, leaf):
    z = np.atleast_2d(z)
    i = np.zeros((len(z), NT), dtype=int)
    trees = np.arange(NT)
    for _ in range(DEPTH):
        obs = z[np.arange(len(z))[:, None], dims[trees, i]]
        i = 2*i + 1 + (obs > cuts[trees, i].astype(np.float32)/128)
    # Exact fixed-point leaf sum, deterministic across the two runtimes.
    sums = leaf[trees, i-7].sum(1, dtype=np.int32)
    return sums.astype(np.float32)/256


def fit(z, y, supports):
    """Stagewise least-squares boosting against class indicators including unknowns.

    Three independent feature supports yield four activity, one short fall and
    one long fall score. Hard negatives train all public activity scores to zero.
    """
    rng = np.random.default_rng(10669)
    dims = np.zeros((NT, 7), np.uint8)
    cuts = np.zeros((NT, 7), np.int16)
    leaf = np.zeros((NT, 8, 6), np.int8)
    pred = np.zeros((len(z), 6))
    qs = np.rint(128*np.quantile(z, np.arange(1,16)/16, axis=0)).astype(np.int16)
    target = np.stack([y==k for k in (0,1,2,3,3,3)], axis=1)
    start = 0
    for group, (trees, keep, outputs) in enumerate(zip(COUNTS, supports, (slice(0,4),slice(4,5),slice(5,6)))):
        sample_weight = np.ones(len(y)) if group == 0 else np.where(y==3, (y!=3).sum()/(y==3).sum(), 1)
        cols = np.flatnonzero(keep)
        if not len(cols):
            raise ValueError('empty tree support')
        for tree in range(start, start+trees):
            err = target[:, outputs]-pred[:, outputs]
            nodes = [np.arange(len(z))]
            for j in range(7):
                ix = nodes[j]
                choice = rng.choice(cols, min(12, len(cols)), replace=False)
                gain_best = -np.inf
                best = (int(choice[0]), 0)
                if len(ix) >= 12:
                    for col in choice:
                        split = qs[:, col]
                        bin_id = np.searchsorted(split, z[ix,col]*128, side='left')
                        w = sample_weight[ix]
                        weight = np.bincount(bin_id, weights=w, minlength=16).cumsum()
                        sums = np.stack([np.bincount(bin_id, weights=res*w, minlength=16).cumsum()
                                         for res in err[ix].T], axis=-1)
                        l, r = weight[:-1], weight[-1]-weight[:-1]
                        gain = ((sums[:-1]**2).sum(1)/np.maximum(l,1) +
                                ((sums[-1]-sums[:-1])**2).sum(1)/np.maximum(r,1))
                        gain[(l<5)|(r<5)] = -np.inf
                        k = np.argmax(gain)
                        if gain[k] > gain_best:
                            gain_best, best = gain[k], (col, split[k])
                col, cut = best
                dims[tree,j], cuts[tree,j] = col, cut
                left = z[ix,col]*128 <= cut
                nodes.extend([ix[left],ix[~left]])
            for node, ix in enumerate(nodes[7:]):
                if len(ix):
                    mean = np.average(err[ix], axis=0, weights=sample_weight[ix])
                    leaf[tree,node,outputs] = np.clip(np.rint(256*.35*mean), -127,127)
                    pred[ix,outputs] += leaf[tree,node,outputs].astype(float)/256
        start += trees
    return dims, cuts, leaf
