"""Sphere recommender on MovieLens latest-small. Movie = sphere, rating = "user joined"."""
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from xgboost import XGBRanker

K = 10            # how many spheres we suggest
N_CAND = 200      # shortlist size given to Random Forest / XGBoost
SEED = 42


def load():
    r = pd.read_csv("data/ratings.csv")
    m = pd.read_csv("data/movies.csv")
    users = {u: i for i, u in enumerate(sorted(r.userId.unique()))}
    items = {s: i for i, s in enumerate(m.movieId)}
    r["u"], r["i"] = r.userId.map(users), r.movieId.map(items)
    genres = m.genres.str.get_dummies("|").drop(columns="(no genres listed)", errors="ignore")
    return r, m, genres.values.astype(float), len(users), len(items)


def time_split(df, frac=0.2):
    """For every user, hold back their latest `frac` of joins."""
    df = df.sort_values(["u", "timestamp", "i"])
    pos = df.groupby("u").cumcount()
    size = df.groupby("u").u.transform("size")
    held = pos >= (size * (1 - frac)).astype(int)
    return df[~held], df[held]


def matrix(df, nu, ni):
    X = np.zeros((nu, ni))
    X[df.u, df.i] = 1
    return X


# ---------- simple scorers: each returns a (users x spheres) score table ----------
def popularity(X):
    return np.tile(X.sum(0), (len(X), 1))


def item_knn(X, neighbours=50):
    """Spheres joined by the same people are treated as similar."""
    n = np.linalg.norm(X, axis=0) + 1e-9
    S = (X.T @ X) / np.outer(n, n)
    np.fill_diagonal(S, 0)
    cut = -np.sort(-S, axis=0)[neighbours - 1]
    S[S < cut] = 0
    return X @ S


def ease(X, lam=300.0):
    """EASE: learns one item-to-item table with a closed-form formula."""
    G = X.T @ X + lam * np.eye(X.shape[1])
    P = np.linalg.inv(G)
    B = -P / np.diag(P)
    np.fill_diagonal(B, 0)
    return X @ B


# ---------- metrics ----------
def top_k(scores, X, k):
    s = np.where(X > 0, -np.inf, scores)      # never suggest an already-joined sphere
    return np.argsort(-s, axis=1, kind="stable")[:, :k]


def evaluate(recs, test):
    truth = test.groupby("u").i.apply(set)
    disc = 1 / np.log2(np.arange(2, K + 2))
    prec, rec, ndcg, hit = [], [], [], []
    for u, t in truth.items():
        h = np.array([i in t for i in recs[u]])
        prec.append(h.sum() / K)
        rec.append(h.sum() / len(t))
        hit.append(h.any())
        ndcg.append((h * disc).sum() / disc[: min(len(t), K)].sum())
    return {"Precision@10": np.mean(prec), "Recall@10": np.mean(rec),
            "NDCG@10": np.mean(ndcg), "HitRate@10": np.mean(hit),
            "Coverage": len(np.unique(recs[list(truth.index)]))}


# ---------- re-rankers ----------
def features(df, X, G):
    """Shortlist N_CAND spheres per user and describe each (user, sphere) pair."""
    pop = X.sum(0)
    recent_cut = df.timestamp.quantile(0.8)
    recent = np.bincount(df[df.timestamp > recent_cut].i, minlength=X.shape[1])
    e, k = ease(X), item_knn(X)
    cand = top_k(e, X, N_CAND)
    profile = X @ G
    profile /= profile.sum(1, keepdims=True) + 1e-9
    genre = profile @ (G / (G.sum(1, keepdims=True) + 1e-9)).T
    rows = np.arange(len(X))[:, None]
    cols = [e[rows, cand], k[rows, cand], genre[rows, cand],
            np.log1p(pop[cand]), np.log1p(recent[cand]),
            np.repeat(np.log1p(X.sum(1))[:, None], N_CAND, 1),
            np.tile(np.arange(N_CAND), (len(X), 1))]
    return cand, np.stack(cols, axis=2).reshape(-1, len(cols))


def labels(cand, held, nu, ni):
    return matrix(held, nu, ni)[np.arange(nu)[:, None], cand].ravel()


def rerank(cand, scores):
    order = np.argsort(-scores.reshape(cand.shape), axis=1, kind="stable")[:, :K]
    return np.take_along_axis(cand, order, axis=1)


# ---------- cold start and friends ----------
def recommend_new_user(df, liked_genres=None, genres=None, k=K):
    """No history: recently popular spheres, filtered by chosen genres if any."""
    recent = df[df.timestamp > df.timestamp.quantile(0.8)]
    ids = recent.i.value_counts().index
    if liked_genres is not None:
        ids = [i for i in ids if genres[i, liked_genres].any()]
    return list(ids[:k])


def test_new_sphere(df, G, nu, ni, k=50):
    """Hide 10% of spheres completely, then find users for them using genres only."""
    rng = np.random.default_rng(SEED)
    counts = np.bincount(df.i, minlength=ni)
    new = rng.choice(np.where(counts >= 5)[0], size=int(0.1 * (counts >= 5).sum()), replace=False)
    X = matrix(df[~df.i.isin(new)], nu, ni)
    Gn = G / (np.linalg.norm(G, axis=1, keepdims=True) + 1e-9)
    profile = X @ Gn
    profile /= np.linalg.norm(profile, axis=1, keepdims=True) + 1e-9
    sim = profile @ Gn[new].T                       # users x new spheres
    truth = matrix(df, nu, ni)[:, new]
    out = {}
    for name, s in [("random users", rng.random(sim.shape)),
                    ("genre match", sim),
                    ("most active users", np.tile(X.sum(1)[:, None], (1, len(new)))),
                    ("genre match x user activity", sim * np.log1p(X.sum(1))[:, None])]:
        top = np.argsort(-s, axis=0)[:k]
        out[name] = np.take_along_axis(truth, top, axis=0).mean()
    return out


def friend_boost(model_scores, friends, X, alpha=0.3):
    """friends: (users x users) 0/1 table. Adds the share of friends in each sphere.
    MovieLens has no friend data, so this is NOT evaluated; tune alpha on real data."""
    lo = model_scores.min(1, keepdims=True)
    norm = (model_scores - lo) / (model_scores.max(1, keepdims=True) - lo + 1e-9)
    share = (friends @ X) / (friends.sum(1, keepdims=True) + 1e-9)
    return norm + alpha * share


def main():
    r, m, G, nu, ni = load()
    train, test = time_split(r)
    inner, val = time_split(train)        # the re-rankers learn from this split only

    Xtr = matrix(train, nu, ni)
    results = {name: evaluate(top_k(f(Xtr), Xtr, K), test) for name, f in
               [("Popularity (baseline)", popularity), ("Item-KNN", item_knn), ("EASE", ease)]}

    Xin = matrix(inner, nu, ni)
    cand_v, F_v = features(inner, Xin, G)
    y_v = labels(cand_v, val, nu, ni)
    cand_t, F_t = features(train, Xtr, G)

    rf = RandomForestClassifier(n_estimators=200, max_depth=10, min_samples_leaf=50,
                                n_jobs=-1, random_state=SEED).fit(F_v, y_v)
    results["Random Forest re-ranker"] = evaluate(rerank(cand_t, rf.predict_proba(F_t)[:, 1]), test)

    xgb = XGBRanker(objective="rank:ndcg", n_estimators=200, max_depth=4, learning_rate=0.03,
                    subsample=0.8, min_child_weight=10, random_state=SEED)
    xgb.fit(F_v, y_v, group=[N_CAND] * nu)
    results["XGBoost re-ranker"] = evaluate(rerank(cand_t, xgb.predict(F_t)), test)

    table = pd.DataFrame(results).T
    print(table.round(4).to_string())
    table.round(4).to_csv("results.csv")

    print("\nBrand-new sphere (share of top-50 suggested users who really joined):")
    for name, v in test_new_sphere(r, G, nu, ni).items():
        print(f"  {name}: {v:.4f}")

    print("\nBrand-new user gets:")
    for i in recommend_new_user(train):
        print("  ", m.title.iloc[i])


if __name__ == "__main__":
    main()
