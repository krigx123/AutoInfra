"""
Detectors compared in the benchmark. Every detector:

  * is fitted on the TRAIN partition only (normal data); deep models early-stop on the VALIDATION
    partition's unsupervised loss (no labels exist there);
  * returns an anomaly score where HIGHER = MORE ANOMALOUS (sklearn scores are negated);
  * receives the same scaled production features of the same rows; sequence models (LSTM-AE, USAD)
    additionally see the trailing context of the previous w-1 snapshots of the same sequence in the
    same partition (preprocess.windows), never a future or cross-partition row.

The AutoInfra autoencoder is the production architecture and hyper-parameters (ml/model_config.py),
trained with the production training loop (ml/train_autoencoder.train_single_model) on each fold's
training partition. The production checkpoint in outputs/models/ is never loaded or written here:
checkpoints of the per-fold models go to a temporary directory.
"""
from __future__ import annotations

import copy
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

import numpy as np
import torch
import torch.nn as nn
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.svm import OneClassSVM

DEVICE = torch.device("cpu")
WINDOW = 10


def seed_everything(seed: int) -> None:
    import random
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


# ---------------------------------------------------------------------------------- base
class Detector:
    name: str = ""
    display_name: str = ""
    reference: str = ""
    input_kind: str = "point"         # point: (n, d) | window: (n, WINDOW, d)
    stochastic: bool = True
    notes: str = ""

    def __init__(self, **hp):
        self.hp = {**self.default_hyperparameters(), **hp}
        self.fit_info: Dict[str, object] = {}

    @classmethod
    def default_hyperparameters(cls) -> Dict[str, object]:
        return {}

    def fit(self, x_train: np.ndarray, x_val: np.ndarray, seed: int) -> Dict[str, object]:
        raise NotImplementedError

    def score(self, x: np.ndarray) -> np.ndarray:
        raise NotImplementedError

    @classmethod
    def describe(cls) -> Dict[str, object]:
        return {"name": cls.name, "display_name": cls.display_name, "reference": cls.reference,
                "input": "trailing window of %d snapshots x 3 features" % WINDOW if cls.input_kind == "window"
                else "3 scaled features per snapshot", "input_kind": cls.input_kind,
                "stochastic": cls.stochastic, "hyperparameters": cls.default_hyperparameters(),
                "score_orientation": "higher = more anomalous", "notes": cls.notes}


# ---------------------------------------------------------------------------------- classical
class IsolationForestDetector(Detector):
    name, display_name = "isolation_forest", "Isolation Forest"
    reference = "Liu, Ting & Zhou, ICDM 2008"
    notes = "score = -score_samples (path-length based); contamination does not affect the score."

    @classmethod
    def default_hyperparameters(cls):
        return {"n_estimators": 200, "max_samples": "auto", "max_features": 1.0}

    def fit(self, x_train, x_val, seed):
        self.m = IsolationForest(random_state=seed, **self.hp).fit(x_train)
        return {}

    def score(self, x):
        return -self.m.score_samples(x)


class OneClassSVMDetector(Detector):
    name, display_name = "one_class_svm", "One-Class SVM"
    reference = "Schölkopf et al., Neural Computation 2001"
    stochastic = False
    notes = "RBF kernel; score = -decision_function. Deterministic, so it is run once (first seed)."

    @classmethod
    def default_hyperparameters(cls):
        return {"kernel": "rbf", "gamma": "scale", "nu": 0.05}

    def fit(self, x_train, x_val, seed):
        self.m = OneClassSVM(**self.hp).fit(x_train)
        return {"n_support_vectors": int(self.m.support_.shape[0])}

    def score(self, x):
        return -self.m.decision_function(x)


class LOFDetector(Detector):
    name, display_name = "lof", "Local Outlier Factor (novelty)"
    reference = "Breunig et al., SIGMOD 2000"
    stochastic = False
    notes = "novelty=True: fitted on training rows, applied to unseen rows; score = -score_samples. Deterministic."

    @classmethod
    def default_hyperparameters(cls):
        return {"n_neighbors": 20, "metric": "minkowski", "p": 2}

    def fit(self, x_train, x_val, seed):
        k = min(int(self.hp["n_neighbors"]), len(x_train) - 1)
        self.m = LocalOutlierFactor(novelty=True, **{**self.hp, "n_neighbors": k}).fit(x_train)
        return {"n_neighbors_used": k}

    def score(self, x):
        return -self.m.score_samples(x)


# ---------------------------------------------------------------------------------- torch helpers
def _batches(n: int, bs: int, rng: Optional[np.random.Generator]):
    idx = rng.permutation(n) if rng is not None else np.arange(n)
    for i in range(0, n, bs):
        yield idx[i:i + bs]


def _train_early_stopping(params, loss_fn: Callable[[torch.Tensor], torch.Tensor], modules: List[nn.Module],
                          x_train: np.ndarray, x_val: np.ndarray, seed: int, hp: Dict) -> Dict[str, object]:
    """Adam + mini-batches shuffled inside the training partition; keeps the weights of the epoch
    with the lowest validation loss; stops after `patience` epochs without improvement."""
    opt = torch.optim.Adam(params, lr=hp["learning_rate"], weight_decay=hp["weight_decay"])
    rng = np.random.default_rng(seed)
    xt, xv = torch.tensor(x_train, dtype=torch.float32), torch.tensor(x_val, dtype=torch.float32)
    best, best_ep, wait, hist = float("inf"), 0, 0, []
    best_state = [copy.deepcopy(m.state_dict()) for m in modules]
    for ep in range(1, hp["max_epochs"] + 1):
        for m in modules:
            m.train()
        for b in _batches(len(xt), hp["batch_size"], rng):
            opt.zero_grad()
            loss = loss_fn(xt[b]).mean()
            loss.backward()
            opt.step()
        for m in modules:
            m.eval()
        with torch.no_grad():
            vl = float(torch.cat([loss_fn(xv[b]) for b in _batches(len(xv), 1024, None)]).mean())
        hist.append(vl)
        if vl < best:
            best, best_ep, wait = vl, ep, 0
            best_state = [copy.deepcopy(m.state_dict()) for m in modules]
        else:
            wait += 1
            if wait >= hp["patience"]:
                break
    for m, s in zip(modules, best_state):
        m.load_state_dict(s)
        m.eval()
    return {"best_epoch": best_ep, "best_val_loss": best, "epochs_trained": len(hist)}


def _score_torch(fn: Callable[[torch.Tensor], torch.Tensor], x: np.ndarray) -> np.ndarray:
    xt = torch.tensor(x, dtype=torch.float32)
    with torch.no_grad():
        return torch.cat([fn(xt[b]) for b in _batches(len(xt), 4096, None)]).cpu().numpy().astype(float)


DEEP_HP = {"learning_rate": 1e-3, "weight_decay": 1e-6, "batch_size": 64, "max_epochs": 100, "patience": 10}


# ---------------------------------------------------------------------------------- Deep SVDD
class _SVDDNet(nn.Module):
    def __init__(self, d: int, hidden: List[int], rep: int):
        super().__init__()
        dims, layers = [d, *hidden], []
        for a, b in zip(dims[:-1], dims[1:]):
            layers += [nn.Linear(a, b, bias=False), nn.LeakyReLU(0.1)]
        layers.append(nn.Linear(dims[-1], rep, bias=False))
        self.net = nn.Sequential(*layers)

    def forward(self, x):
        return self.net(x)


class DeepSVDDDetector(Detector):
    name, display_name = "deep_svdd", "Deep SVDD (one-class)"
    reference = "Ruff et al., ICML 2018"
    notes = ("One-class objective, bias-free network, centre c = mean initial representation of the training "
             "rows (|c_i| < 0.1 pushed to +/-0.1). No autoencoder pre-training (a simplification of the paper). "
             "Score = squared distance to c.")

    @classmethod
    def default_hyperparameters(cls):
        return {"hidden": [32, 16], "rep_dim": 8, **DEEP_HP}

    def fit(self, x_train, x_val, seed):
        seed_everything(seed)
        self.net = _SVDDNet(x_train.shape[1], self.hp["hidden"], self.hp["rep_dim"])
        with torch.no_grad():
            c = self.net(torch.tensor(x_train, dtype=torch.float32)).mean(0)
        small = c.abs() < 0.1
        self.c = torch.where(small, torch.where(c < 0, -0.1, 0.1), c)
        return _train_early_stopping(self.net.parameters(), self._dist, [self.net], x_train, x_val, seed, self.hp)

    def _dist(self, x):
        return ((self.net(x) - self.c) ** 2).sum(1)

    def score(self, x):
        return _score_torch(self._dist, x)


# ---------------------------------------------------------------------------------- LSTM autoencoder
class _LSTMAE(nn.Module):
    def __init__(self, d: int, hidden: int, w: int):
        super().__init__()
        self.w = w
        self.enc = nn.LSTM(d, hidden, batch_first=True)
        self.dec = nn.LSTM(hidden, hidden, batch_first=True)
        self.out = nn.Linear(hidden, d)

    def forward(self, x):
        _, (h, _) = self.enc(x)
        z = h[-1].unsqueeze(1).repeat(1, x.shape[1], 1)
        y, _ = self.dec(z)
        return self.out(y)


class LSTMAutoencoderDetector(Detector):
    name, display_name = "lstm_autoencoder", "LSTM Autoencoder"
    reference = "Malhotra et al., ICML Anomaly Detection Workshop 2016"
    input_kind = "window"
    notes = (f"Encoder-decoder LSTM on trailing windows of {WINDOW} snapshots; score of a snapshot = mean squared "
             "reconstruction error of the window that ends at it.")

    @classmethod
    def default_hyperparameters(cls):
        return {"hidden": 16, "window": WINDOW, **DEEP_HP}

    def fit(self, x_train, x_val, seed):
        seed_everything(seed)
        self.net = _LSTMAE(x_train.shape[2], self.hp["hidden"], x_train.shape[1])
        return _train_early_stopping(self.net.parameters(), self._err, [self.net], x_train, x_val, seed, self.hp)

    def _err(self, x):
        return ((self.net(x) - x) ** 2).mean((1, 2))

    def score(self, x):
        return _score_torch(self._err, x)


# ---------------------------------------------------------------------------------- USAD
def _mlp(dims: List[int], last: Optional[nn.Module]) -> nn.Sequential:
    layers: List[nn.Module] = []
    for i, (a, b) in enumerate(zip(dims[:-1], dims[1:])):
        layers.append(nn.Linear(a, b))
        if i < len(dims) - 2:
            layers.append(nn.ReLU())
    if last is not None:
        layers.append(last)
    return nn.Sequential(*layers)


class USADDetector(Detector):
    name, display_name = "usad", "USAD"
    reference = "Audibert et al., KDD 2020"
    input_kind = "window"
    notes = (f"Flattened windows of {WINDOW} snapshots; encoder E and decoders D1, D2 trained adversarially with the "
             "paper's epoch-weighted losses for a fixed number of epochs (validation is not used for training). "
             "As in the paper, windows are min-max scaled to [0, 1] (minimum and maximum of the TRAINING windows "
             "only) and the decoders end in a sigmoid, which keeps the adversarial term bounded. "
             "Score = alpha*||W-D1(E(W))||^2 + beta*||W-D2(E(D1(E(W))))||^2.")

    @classmethod
    def default_hyperparameters(cls):
        return {"latent": 5, "window": WINDOW, "epochs": 50, "batch_size": 64, "learning_rate": 1e-3,
                "alpha": 0.5, "beta": 0.5}

    def fit(self, x_train, x_val, seed):
        seed_everything(seed)
        n_in = x_train.shape[1] * x_train.shape[2]
        z = int(self.hp["latent"])
        h = [n_in, max(n_in // 2, z), max(n_in // 4, z)]
        self.E = _mlp(h + [z], nn.ReLU())
        self.D1, self.D2 = _mlp([z] + h[::-1], nn.Sigmoid()), _mlp([z] + h[::-1], nn.Sigmoid())
        flat = x_train.reshape(len(x_train), -1)
        self.lo = flat.min(0)
        self.span = np.maximum(flat.max(0) - self.lo, 1e-8)
        o1 = torch.optim.Adam(list(self.E.parameters()) + list(self.D1.parameters()), lr=self.hp["learning_rate"])
        o2 = torch.optim.Adam(list(self.E.parameters()) + list(self.D2.parameters()), lr=self.hp["learning_rate"])
        xt = torch.tensor(self._minmax(x_train), dtype=torch.float32)
        rng = np.random.default_rng(seed)
        mse = lambda a, b: ((a - b) ** 2).mean()  # noqa: E731
        for n in range(1, self.hp["epochs"] + 1):
            for b in _batches(len(xt), self.hp["batch_size"], rng):
                w = xt[b]
                o1.zero_grad()
                zz = self.E(w)
                w1, w3 = self.D1(zz), self.D2(self.E(self.D1(zz)))
                (1 / n * mse(w, w1) + (1 - 1 / n) * mse(w, w3)).backward()
                o1.step()
                o2.zero_grad()
                zz = self.E(w)
                w1, w2 = self.D1(zz), self.D2(zz)
                w3 = self.D2(self.E(w1))
                (1 / n * mse(w, w2) - (1 - 1 / n) * mse(w, w3)).backward()
                o2.step()
        for m in (self.E, self.D1, self.D2):
            m.eval()
        return {"epochs_trained": int(self.hp["epochs"])}

    def _minmax(self, x: np.ndarray) -> np.ndarray:
        return (x.reshape(len(x), -1) - self.lo) / self.span

    def _score(self, w):
        w1 = self.D1(self.E(w))
        w3 = self.D2(self.E(w1))
        return self.hp["alpha"] * ((w - w1) ** 2).mean(1) + self.hp["beta"] * ((w - w3) ** 2).mean(1)

    def score(self, x):
        return _score_torch(self._score, self._minmax(x))


# ---------------------------------------------------------------------------------- AutoInfra AE
class AutoInfraAutoencoderDetector(Detector):
    name, display_name = "autoinfra_autoencoder", "AutoInfra Autoencoder (production architecture)"
    reference = "ml/autoencoder.py, ml/model_config.py, ml/train_autoencoder.py"
    notes = ("Production architecture (3-6-2-6-3, LeakyReLU 0.1) and hyper-parameters, production training loop, "
             "retrained on each fold's training partition and early-stopped on its validation partition "
             "(= generalisation scenario S4). Score = per-snapshot reconstruction MSE (ml/anomaly_detector.py). "
             "The production checkpoint is not used or modified.")

    @classmethod
    def default_hyperparameters(cls):
        from ml.model_config import AutoencoderConfig
        c = AutoencoderConfig.__dataclass_fields__
        keys = ("input_dim", "hidden_dim", "latent_dim", "output_dim", "activation", "negative_slope", "dropout_rate",
                "learning_rate", "batch_size", "epochs", "early_stopping_patience", "weight_decay")
        return {k: c[k].default for k in keys}

    def fit(self, x_train, x_val, seed):
        from ml.autoencoder import VibrationAutoencoder
        from ml.model_config import AutoencoderConfig
        from ml.train_autoencoder import create_dataloaders, set_seed, train_single_model
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            cfg = AutoencoderConfig(random_seed=seed, models_dir=t, predictions_dir=t, eval_dir=t)
            set_seed(seed)
            m = VibrationAutoencoder(input_dim=cfg.input_dim, hidden_dim=cfg.hidden_dim, latent_dim=cfg.latent_dim,
                                     output_dim=cfg.output_dim, activation=cfg.activation,
                                     negative_slope=cfg.negative_slope, dropout_rate=cfg.dropout_rate).to(DEVICE)
            tl, vl = create_dataloaders(x_train, x_val, cfg.batch_size)
            self.m, meta = train_single_model(m, tl, vl, cfg, "validation_fold", DEVICE)
        return {"best_epoch": meta["best_epoch"], "best_val_loss": meta["best_val_loss"],
                "param_count": meta["param_count"]}

    def score(self, x):
        xt = torch.tensor(x, dtype=torch.float32)
        with torch.no_grad():
            r, _ = self.m(xt)
        return np.mean((x - r.cpu().numpy()) ** 2, axis=1)


REGISTRY: Dict[str, type] = {c.name: c for c in (
    AutoInfraAutoencoderDetector, IsolationForestDetector, OneClassSVMDetector, LOFDetector,
    DeepSVDDDetector, LSTMAutoencoderDetector, USADDetector)}
BASELINES = [k for k in REGISTRY if k != "autoinfra_autoencoder"]
MIN_TRAIN_ROWS = 20


def make(name: str, **hp) -> Detector:
    if name not in REGISTRY:
        raise ValueError(f"unknown model {name!r}; known: {sorted(REGISTRY)}")
    return REGISTRY[name](**hp)


def suitability(name: str, n_train: int, n_val: int, min_seq_len: int) -> Dict[str, object]:
    """Whether a detector can be fitted meaningfully on a fold, and caveats otherwise reported with it.
    An unsuitable combination is skipped with this reason - never filled in with a made-up result."""
    cls = REGISTRY[name]
    caveats = []
    if n_train < MIN_TRAIN_ROWS or n_val < 2:
        return {"suitable": False, "reason": f"too few rows to fit (train {n_train}, val {n_val})", "caveats": []}
    if name in ("deep_svdd", "lstm_autoencoder", "usad", "autoinfra_autoencoder") and n_train < 200:
        caveats.append(f"small training partition ({n_train} rows) for a neural model, expect high variance")
    if cls.input_kind == "window" and min_seq_len < WINDOW:
        caveats.append(f"some sequences are shorter than the {WINDOW}-snapshot window; their windows are padded")
    return {"suitable": True, "reason": "", "caveats": caveats}
