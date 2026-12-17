# Builds the poster charts from saved AutoInfra results.
# Usage: python poster/make_charts.py <repo root> poster/img
import json, sys
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
R = sys.argv[1]; OUT = sys.argv[2]
plt.rcParams.update({"font.family": "Inter", "font.size": 6.5, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.titleweight": "bold", "axes.titlesize": 6.8, "axes.titlecolor": "#0b2a6b"})
NAVY, GOLD, BLUE, GREY = "#0b2a6b", "#d99a00", "#4f86e6", "#9aa3b5"

# 1. generalisation S1 vs S2
g = json.load(open(f"{R}/outputs/generalization/runs/v1/summary.json"))["families"]
order = [("ims_test1","IMS-1"),("ims_test2","IMS-2\n(source)"),("ims_test3","IMS-3\nall files"),("ims_test3_readme","IMS-3\nREADME"),
         ("cwru_normal12k","CWRU\n12 kHz"),("cwru_normal48k","CWRU\n48 kHz"),("femto","FEMTO")]
s1 = [g[k]["scenarios"]["S1_zero_shot"]["metrics"]["roc_auc"] for k,_ in order]
s2 = [g[k]["scenarios"]["S2_target_scaling"]["metrics"]["roc_auc"] for k,_ in order]
fig, ax = plt.subplots(figsize=(3.4, 1.5), dpi=300)
x = np.arange(len(order)); w = .38
b1 = ax.bar(x-w/2, s1, w, color=GREY, label="Zero-shot (S1)")
b2 = ax.bar(x+w/2, s2, w, color=NAVY, label="Target scaling (S2)")
for b, v in list(zip(b1, s1)) + list(zip(b2, s2)):
    ax.text(b.get_x()+b.get_width()/2, v+.015, f"{v:.2f}", ha="center", va="bottom", fontsize=4.6)
ax.set_xticks(x, [l for _,l in order], fontsize=5.2); ax.set_ylim(0, 1.1); ax.set_yticks([0,.25,.5,.75,1]); ax.set_ylabel("ROC-AUC")
ax.set_title("ROC-AUC: zero-shot vs target scaling", pad=11)
ax.legend(frameon=False, fontsize=5.2, ncol=2, loc="lower center", bbox_to_anchor=(0.5, 0.98))
fig.tight_layout(); fig.savefig(f"{OUT}/chart_transfer.png"); plt.close(fig)

# 2. benchmark heatmap ROC-AUC
a = json.load(open(f"{R}/outputs/validation/runs/benchmark_v1/aggregate.json"))["results"]
models = [("autoinfra_autoencoder","AutoInfra AE"),("isolation_forest","Isolation Forest"),("one_class_svm","One-Class SVM"),
          ("lof","LOF"),("deep_svdd","Deep SVDD"),("lstm_autoencoder","LSTM AE"),("usad","USAD")]
ds = [("ims_test1","IMS-1"),("ims_test2","IMS-2"),("ims_test3","IMS-3"),("ims_test3_readme","IMS-3\nREADME"),
      ("cwru_normal12k","CWRU\n12k"),("cwru_normal48k","CWRU\n48k"),("femto","FEMTO")]
M = np.full((len(models), len(ds)), np.nan)
for r in a:
    i = [m for m,_ in models].index(r["model"]); j = [d for d,_ in ds].index(r["dataset"])
    M[i, j] = r["metrics"]["roc_auc"]["mean"]
fig, ax = plt.subplots(figsize=(3.4, 1.7), dpi=300)
im = ax.imshow(M, cmap="Blues", vmin=.2, vmax=1, aspect="auto")
for i in range(M.shape[0]):
    for j in range(M.shape[1]):
        best = M[i, j] == np.nanmax(M[:, j])
        ax.text(j, i, f"{M[i,j]:.2f}", ha="center", va="center", fontsize=5, color="white" if M[i,j] > .75 else "#1a2233",
                fontweight="bold" if best else "normal")
ax.set_xticks(range(len(ds)), [l for _,l in ds], fontsize=5.2); ax.set_yticks(range(len(models)), [l for _,l in models], fontsize=5.4)
ax.get_yticklabels()[0].set_fontweight("bold")
for s in ax.spines.values(): s.set_visible(False)
ax.tick_params(length=0)
ax.set_title("Mean ROC-AUC over folds (bold = best per dataset)")
fig.tight_layout(); fig.savefig(f"{OUT}/chart_benchmark.png"); plt.close(fig)

# 3. LLM only vs LLM+RAG vs AutoInfra
q = json.load(open(f"{R}/outputs/evaluation_phase6/llm/llm_summary.json"))["questions"]
names = [("llm_only","LLM only"),("llm_rag","LLM + RAG"),("autoinfra","AutoInfra")]
metrics = [("keyword_recall_mean","Expected facts\nincluded", lambda v: v*100),
           ("answers_citing_correct_page","Answers citing\nthe right page", lambda v: v/20*100),
           ("answers_with_unsupported_number","Answers with an\nunsupported number", lambda v: v/20*100)]
fig, ax = plt.subplots(figsize=(3.4, 1.5), dpi=300)
x = np.arange(len(metrics)); w = .26
for k,(key,lab) in enumerate(names):
    vals = [f(q[key][m]) for m,_,f in metrics]
    bars = ax.bar(x+(k-1)*w, vals, w, color=[GREY, BLUE, NAVY][k], label=lab)
    for b,v in zip(bars, vals): ax.text(b.get_x()+b.get_width()/2, v+1.5, f"{v:.0f}%", ha="center", fontsize=4.8)
ax.set_xticks(x, [l for _,l,_ in metrics], fontsize=5.2); ax.set_ylim(0, 108); ax.set_ylabel("% of questions")
ax.set_title("Grounding with and without retrieval", pad=11)
ax.legend(frameon=False, fontsize=5.2, ncol=3, loc="lower center", bbox_to_anchor=(0.5, 0.98))
fig.tight_layout(); fig.savefig(f"{OUT}/chart_llm.png"); plt.close(fig)
print("ok")
