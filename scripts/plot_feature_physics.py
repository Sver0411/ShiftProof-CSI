"""Regenerate the time-reversal and bistatic sensitivity figure."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

os.environ.setdefault("MPLCONFIGDIR",str(Path(tempfile.gettempdir())/"shiftproof-mpl"))
import matplotlib
matplotlib.use("svg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from experiments.simulator import simulate
from scripts.finalist_features import _packets

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=ROOT/"assets/temporal_visibility.svg")
    args=parser.parse_args()
    evidence=ROOT/"results/receiver_validation/feature_checks.json"
    witness=json.loads(evidence.read_text())
    # First complete fall in the prespecified synthetic source fixture.
    y=np.tile(np.arange(4),16)
    h=simulate(7011,"source",y,209)
    h=np.clip(np.rint(75*h.real),-127,127)+1j*np.clip(np.rint(75*h.imag),-127,127)
    b,_,_,_,_,_,valid=_packets(h)
    i=np.flatnonzero((y==3) & valid.all(1))[0]
    step=np.sum(np.diff(b[i],axis=0)**2,axis=1)
    t=np.arange(1,32)/4
    plt.rcParams.update({"svg.hashsalt":"temporal-visibility","svg.fonttype":"none",
                         "font.size":10,"axes.spines.right":False,"axes.spines.top":False,
                         "axes.titleweight":"bold","axes.titlelocation":"left",
                         "text.color":"#183a41","axes.labelcolor":"#183a41",
                         "xtick.color":"#45565b","ytick.color":"#45565b","legend.frameon":False})
    fig,ax=plt.subplots(1,2,figsize=(10.5,3.7),gridspec_kw={"width_ratios":[1.45,1]})
    fig.subplots_adjust(left=.085,right=.98,bottom=.17,top=.85,wspace=.34)
    ax[0].plot(t,step,"o-",ms=3,color="#007b78",label="Chronological")
    ax[0].plot(t,step[::-1],"s--",ms=2.5,color="#b6532b",label="Reversed")
    ax[0].set(title="A   Fall clip and its reversal",xlabel="Time in report (s)",
              ylabel="Squared closure + tilt increment",xlim=(0,8),xticks=np.arange(0,9,2))
    ax[0].ticklabel_format(axis='y',style='plain')
    ax[0].legend(loc="upper left",fontsize=9)
    sweep=witness["bistatic_sensitivity"]["sweep"]
    for d,style,marker,col in [("radial","-","o","#007b78"),("tangent","--","s","#b6532b")]:
        values=[r["tilt_peak_increment"] for r in sweep if r["direction"]==d]
        ax[1].semilogy(range(1,5),values,linestyle=style,marker=marker,color=col,
                       label=d.capitalize(),ms=5)
    ax[1].set(title="B   Same 5 mm displacement",xticks=range(1,5),xlim=(.8,4.2),
              xlabel="Artificial static reflector placement",ylabel="Peak squared tilt increment (log scale)")
    lo,hi=ax[1].get_ylim()
    ticks=[10.**e for e in range(int(np.ceil(np.log10(lo))),int(np.floor(np.log10(hi)))+1)]
    ax[1].yaxis.set_major_locator(FixedLocator(ticks[::2]))
    ax[1].yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"1e{round(np.log10(v)):+d}"))
    ax[1].yaxis.set_minor_locator(NullLocator())
    ax[1].legend(loc="center right",fontsize=9)
    for a in ax:
        a.grid(axis='y',color="#dce5e4",linewidth=.7)
        a.set_axisbelow(True)
    sources={"figure_generator": Path(__file__), "feature_checks": evidence,
             "simulator": ROOT/"experiments/simulator.py",
             "feature_reference": ROOT/"scripts/finalist_features.py"}
    hashes=" ".join(f"{name}={hashlib.sha256(source.read_bytes()).hexdigest()}"
                    for name, source in sources.items())
    fig.savefig(args.output,format="svg",metadata={
        "Title":"Temporal order and bistatic visibility",
        "Description":f"Panel A uses fully observed synthetic fall {i} from source seed 7011, stream 209. "
                      f"Panel B uses fixed endpoints, one moving scatterer and four artificial reflector placements in the input evidence. Inputs: {hashes}",
        "Date":None,"Creator":"ShiftProof-CSI"})
    args.output.write_text("\n".join(line.rstrip() for line in args.output.read_text().splitlines())+"\n")
    plt.close(fig)

if __name__=="__main__":
    main()
