#!/usr/bin/env python3
"""Regenerate vector figures from the physical example and primary benchmark tables."""
import argparse
import csv
import hashlib
import os
from pathlib import Path
import sys
import tempfile

os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "shiftproof-mpl"))
import matplotlib as mpl
mpl.use("svg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.lines import Line2D
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.rf_reference import FS, N, TONES, packet_channels

INK = "#16353e"
TEAL = "#007b78"
ORANGE = "#bd5629"
GRAY = "#657887"
SHIFTS = ("source", "cross_room", "furniture", "orientation", "cross_subject", "hardware")
LABELS = ("Source", "Room", "Furniture", "Orientation", "Subject", "Low SNR")
METHODS = ("raw_amplitude", "unwrapped_phase", "pca_linear", "spectrogram_mlp",
           "sanitized_noadapt", "selftrain", "tt_bcc")
METHOD_LABELS = ("Raw amplitude", "Unwrapped phase", "PCA linear", "Spectrogram MLP",
                 "Sanitized, frozen", "Self-training", "TT-BCC")
mpl.rcParams.update({"svg.fonttype":"none", "svg.hashsalt":"shiftproof-csi",
                     "font.size":10, "text.color":INK, "axes.labelcolor":INK,
                     "axes.titlecolor":INK, "axes.titleweight":"bold", "axes.titlelocation":"left",
                     "axes.spines.top":False, "axes.spines.right":False,
                     "axes.edgecolor":"#9caeb1", "xtick.color":GRAY, "ytick.color":GRAY,
                     "legend.frameon":False, "lines.linewidth":1.8, "axes.axisbelow":True})


def rows(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def save(fig, path, title, description, sources):
    hashes = " ".join(f"{name}={hashlib.sha256(source.read_bytes()).hexdigest()}"
                      for name, source in sources.items())
    fig.savefig(path, format="svg", facecolor="white", metadata={
        "Title":title, "Description":description + " Inputs: " + hashes,
        "Date":None, "Creator":"ShiftProof-CSI"})
    path.write_text("\n".join(line.rstrip() for line in path.read_text().splitlines())+"\n")
    plt.close(fig)


def physics(out):
    rng = np.random.default_rng(187)
    t = np.arange(N)/FS
    f = TONES * 312500
    def path(delay):
        return np.exp(-2j*np.pi*delay*1e-9*f)
    h = (.8*path(12) + .3j*path(34)
         + .4*np.exp(1j*(.4+1.2*np.sin(2*np.pi*.25*t[:,None])))*path(72))
    g = rng.choice([.5, 1, 2], (N, 1)) * np.exp(
        1j*(rng.uniform(-np.pi, np.pi, (N,1)) + rng.normal(0,.2,(N,1))*TONES))
    cases = (h, h*g, h + .8j*path(43))
    fig, ax = plt.subplots(1, 3, figsize=(12.4, 3.15))
    fig.subplots_adjust(left=.065,right=.988,top=.85,bottom=.29,wspace=.43)
    titles = ("A   Measured carrier", "B   Quotient closure", "C   Spectral tilt")
    ylabels = ("Real CSI at k = +12  (a.u.)", "Lower-band imaginary mean", "Upper-band normalized contrast")
    for i,(signal,col,style,label) in enumerate(zip(cases,[TEAL,ORANGE,GRAY],["-","--",":"],
            ["Original channel","Packet gain + affine phase","Added static reflection"])):
        x = packet_channels(signal)
        for axis, trace in zip(ax,(signal[:,np.where(TONES == 12)[0][0]].real,x[:,1],x[:,5])):
            axis.plot(t,trace,color=col,ls=style,alpha=.95,label=label)
    for a,title,ylabel in zip(ax,titles,ylabels):
        a.set(title=title,xlabel="Time (s)",ylabel=ylabel,xticks=[0,2,4,6],xlim=(0,8))
        a.grid(axis="y",color="#e1e8e7")
    fig.legend(*ax[0].get_legend_handles_labels(),loc="lower center",ncol=3)
    fig.text(.065,.13,"Controlled synthetic channel  •  one 32-slot report at 4 Hz  •  no labels",fontsize=8)
    save(fig,out/"rf_invariance.svg","Packet nuisance and an added reflector",
         "Deterministic two-static-path plus moving-phasor example. The solid and dashed traces coincide after sanitization.",
         {"figure_generator": Path(__file__), "rf_reference": ROOT/"scripts/rf_reference.py"})


def comparison(results, out):
    path = results/"experiment_summary.csv"
    summary = {(r["metric"],r["regime"],r["method"]):float(r["mean"])
               for r in rows(path) if r["mean"]}
    fig, axes = plt.subplots(1, 2, figsize=(12.8,4.3),sharey=True)
    fig.subplots_adjust(left=.13,right=.985,top=.88,bottom=.17,wspace=.08)
    cmap=LinearSegmentedColormap.from_list("wave",["#f5f6ef","#98cbc0","#277c7d","#143e54"])
    fig.text(.13,.055,"Legacy TT-BCC  •  seed 4100–4123  •  64 scheduled reports per shown regime"
             "  •  TT-BCC pilot-triggered charge: 0 or 24 labels per room",fontsize=8)
    for ax,key,title in zip(axes,("macro_f1","public_fall_recall"),
                            ("A   Forced-choice macro-F1","B   Emitted fall recall")):
        mat=np.array([[summary[key, rg, m] for rg in SHIFTS] for m in METHODS])
        ax.pcolormesh(mat,edgecolors="white",linewidth=.9,cmap=cmap,vmin=0,vmax=1)
        for i,j in np.ndindex(mat.shape):
            ax.text(j+.5,i+.5,f"{mat[i,j]:.2f}",ha="center",va="center",
                    color="white" if mat[i,j]>.56 else INK,fontsize=10)
        ax.set_xticks(np.arange(len(SHIFTS))+.5,LABELS,fontsize=9,rotation=16,ha="right")
        ax.set_yticks(np.arange(len(METHODS))+.5,METHOD_LABELS)
        ax.set_ylim(len(METHODS),0)
        ax.tick_params(length=0)
        for spine in ax.spines.values(): spine.set_visible(False)
        ax.set_title(title,pad=12)
    save(fig,out/"benchmark.svg","Classification and emitted fall recall",
          "Legacy synthetic primary cohort, 24 rooms. Withheld falls count as misses in panel B.",
         {"figure_generator": Path(__file__), "summary": path, "configuration": results/"experiment_config.json"})


def selective(results,out):
    path=results/"experiment_coverage.csv"
    trials=rows(path)
    curves=(("raw_amplitude","forced_ranked",GRAY,"--","Raw amplitude · ranked"),
            ("tt_bcc","forced_ranked",ORANGE,":","TT-BCC · ranked"),
            ("tt_bcc","gate_tightened",TEAL,"-","TT-BCC · actual gate"))
    fig, axes=plt.subplots(2,2,figsize=(9.2,5.7),sharex=True,sharey=True)
    fig.subplots_adjust(left=.1,right=.985,top=.93,bottom=.23,hspace=.42,wspace=.13)
    for ax,rg,title in zip(axes.flat,("source","cross_room","orientation","hardware"),
                           ("A   Source","B   Cross-room","C   Orientation","D   Low SNR")):
        for m,curve,col,style,label in curves:
            pool=[r for r in trials if (r["regime"],r["method"],r["curve"])==(rg,m,curve)]
            points=[]
            for level in sorted({float(r["retained_fraction"]) for r in pool}):
                part=[r for r in pool if float(r["retained_fraction"])==level]
                c=np.array([float(r["coverage"]) for r in part])
                a=np.array([float(r["accepted_accuracy"] or 0.) for r in part])
                if c.sum()>0: points.append((c.mean(),sum(c*a)/sum(c)))
            if points:
                cx,cy=zip(*points)
                ax.plot(cx,cy,color=col,ls=style,marker="o",ms=2.5)
                if curve=="gate_tightened":
                    ax.plot(cx[-1],cy[-1],marker="D",ms=5,color=col)
        ax.set(title=title,xlim=(-.015,1.015),ylim=(-.02,1.04),xticks=np.arange(5)/4,yticks=np.arange(5)/4)
        ax.grid(color="#e1e8e7",lw=.65)
    for a in axes[:,0]: a.set_ylabel("Accepted accuracy")
    for a in axes[-1]: a.set_xlabel("Coverage")
    handles=[Line2D([],[],color=col,ls=style,label=label) for _,_,col,style,label in curves]
    fig.text(.10,.085,"Legacy TT-BCC  •  seed 4100–4123  •  0 or 24 labels per room  •  accuracy undefined when no release",
             fontsize=8)
    fig.legend(handles=handles,ncol=3,loc="lower center",fontsize=9)
    save(fig,out/"selective.svg","Coverage and accuracy under four room and receiver conditions",
         "Pooled windows across primary worlds; diamond marks the actual gate. Dotted and dashed curves use offline confidence ranking.",
         {"figure_generator": Path(__file__), "coverage": path, "configuration": results/"experiment_config.json"})


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results",type=Path,default=ROOT/"results")
    ap.add_argument("--output-dir",type=Path,default=ROOT/"assets")
    args=ap.parse_args()
    args.output_dir.mkdir(parents=True,exist_ok=True)
    physics(args.output_dir)
    comparison(args.results,args.output_dir)
    selective(args.results,args.output_dir)


if __name__=="__main__":
    main()
