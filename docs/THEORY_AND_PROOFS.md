# What the ESP32-S3 temporal sketch identifies

The receiver supplies 52 complex LLTF tones per packet. The real-arithmetic quotient cancels packetwise gain, common phase and linear phase slope in the noiseless model. An arbitrary static reflection enters the complex channel *before* this operation. Its interference with a moving path can create the very evidence of movement the detector uses. Sections 1–3 establish the original observability, compression and TT-BCC results. Sections 4–5 develop the ordered temporal features and the scope of the retrospective audit. [Original extractor](../scripts/rf_reference.py) · [Numerical witnesses](../results/theorems.json)

## 1. Exact invariance and the static-reflection obstruction

Write the physical channel as $H_{nk}=S_k+D_{nk}$, with fixed complex multipath $S_k$ and moving paths $D_{nk}$. The observation model is

$$
Y_{nk}=g_n e^{i(\theta_n+\beta_n k)}H_{nk},\qquad
k\in\{-26,\ldots,-1,1,\ldots,26\},\quad g_n>0.
$$

Here $\theta_n$ includes random packet phase offset (RPO) and any packet-common CFO accumulation, e.g. $2\pi\Delta f_{\rm CFO}t_n$. The slope $\beta_n$ describes the linear subcarrier-phase component of SFO or packet timing offset. The equation permits arbitrary variation across packets. Intra-symbol intercarrier interference, sampling-time warp, gain clipping, additive receiver noise and I/Q quantization require separate error models. The exact statement concerns the specified multiplicative action on the observed complex numbers.

**Theorem 1a (receiver impairments and feature-domain DC).** Let $a=H_{n,k-8}H_{n,k+8}$ and $b=H_{nk}^2$. For each half use its ten centers, $-18,\ldots,-9$ or $9,\ldots,18$. Average

$$
q=\frac{2a\overline b}{|a|^2+|b|^2}
$$

over triples with all three tones present and nonzero. In each half, let $E_l,E_u$ be the sums of squared magnitude over its first and last 13 tones. Its tilt is $r=(E_u-E_l)/(E_u+E_l)$. A half with no valid triple holds its preceding closure average. Zero total energy holds its preceding tilt. Both holds start at zero in each window. Four real closure coordinates and two real tilts define $x_n$. Both the held sequence and its 20 temporal features $F(H)$ are invariant to the displayed receiver action. Adding a time-independent vector to the *already held* $x_n$ also preserves all 20 temporal features.

**Proof.** The two products $a,b$ acquire the identical factor $g_n^2 e^{2i(\theta_n+k\beta_n)}$. The numerator and denominator of $q$ both gain $g_n^4$. Each half-energy scales by $g_n^2$. The masks agree because a nonzero multiplier preserves zeros. Equality of the held outputs follows by induction from their shared initial state. Since $2|ab|\le |a|^2+|b|^2$, each closure mean has modulus at most one. The tilts lie in $[-1,1]$. For a constant addition to $x_n$, all nonzero integer Fourier coefficients and all consecutive increments agree, establishing the DC statement. Initializing a hold at zero *after* introducing a baseline upstream can introduce a boundary transient. The equality is algebraic. Finite arithmetic can change a zero test after underflow, amplify small differences near the peak-fraction threshold, or overflow during measurement. The $10^{-12}$ executable tolerance applies to the specified finite witnesses.

**Theorem 1b (additive RF offset).** On the unrestricted channel space with arbitrary per-packet positive gain and arbitrary additive constant-in-time complex spectra, every jointly invariant map is constant.

**Proof.** Let $T_s$ add spectrum $s$ to every row. Let $G_j$ multiply only row $j$ by two. Any jointly invariant map must also be invariant under inverses and compositions. The composition $G_jT_s G_j^{-1}T_{-s}$ adds $s$ to row $j$ and zero to every other row. One such composition per row maps any channel matrix to any other channel matrix. A jointly invariant map therefore takes equal values on the entire space. This argument already uses only a subset of the permitted receiver nuisances.

A physical witness uses the single ideal specular path $D_{nk}=b\exp[-2\pi i(f_c+k\Delta f)L(t_n)/c]$. Its time-varying phase is affine in $k$. Thus every path length history lies on a single nuisance orbit, including a slow sinusoid, a walk-like cadence and a rapid fall-like displacement. The closure is one and the tilt is zero for this example. Adding a stationary path with a different delay produces frequency-selective interference and changes the sketch. In the numerical witness the maximum absolute change was 0.282. The companion ShiftProof-CSI project develops the corresponding single-path obstruction for adjacent-tone ratios. Here it applies to the closure-and-tilt sketch by the orbit argument above.

**Conditional recovery with extra measurements.** Suppose the static channel $S_k$ has been coherently measured in a known physical gauge. A concurrent reference pilot with known $R_k\ne0$ and observation $R^{\rm obs}_{nk}=G_{nk}R_k$ identifies the current receiver multiplier $G_{nk}$. One may form $Y_{nk}-G_{nk}S_k=G_{nk}D_{nk}$ before the quotient, or explicitly divide by $G_{nk}$. This restores exact invariance to $S$ when the static estimate, mask and reference are exact. An older empty-room capture at an unknown different gain and phase slope does not determine $G_{nk}S_k$. If only the concurrent pilot is available, differencing $Y_{nk}/G_{nk}-Y_{0k}/G_{0k}=D_{nk}-D_{0k}$ instead cancels an unknown $S_k$ and measures motion relative to the first packet. Both methods require a common coherent reference. The benchmark and firmware use only the single CSI stream. Their usable signal can include the interference term in $|S+D|^2$. In deep fades or near the zero-energy branch, absolute errors in the underlying I/Q can cause large changes in normalized quantities.

### Corollaries of Theorem 1 for respiration and motion observability

**Corollary 1.1 (local respiration frequency information).** Consider an estimator observing one scalar trace with the local model

$$
u_i=c_0+a\cos(2\pi f t_i)+b\sin(2\pi f t_i)+\epsilon_i,
\qquad \epsilon_i\overset{\rm iid}{\sim}N(0,\sigma^2).
$$

Condition on the known sampling times of distinct valid observations, with independent errors at those times. Define $B=[\mathbf1,\cos(2\pi f t),\sin(2\pi f t)]$, its orthogonal projector $P_B=BB^+$ and $v_i=2\pi t_i[-a\sin(2\pi f t_i)+b\cos(2\pi f t_i)]$. At a regular interior parameter with locally independent nuisance columns, the efficient information and locally unbiased variance bound are

$$
I_f=\|(I-P_B)v\|_2^2/\sigma^2,\qquad
\operatorname{Var}(\hat f)\ge I_f^{-1}\quad (I_f>0).
$$

**Proof.** The Gaussian mean Jacobian is $[B,v]$. Its Fisher matrix is the Gram matrix divided by $\sigma^2$. Eliminating the unknown offset and quadratures by a Schur complement gives $I_f$. The scalar information inequality for unbiased estimators gives the variance statement. If $v$ lies in the nuisance span, the local first-order frequency information vanishes. Colored Gaussian noise with known nonsingular covariance uses the whitened Jacobian. Repeating an erased packet with hold-last supplies no new independent observation. Applying a deterministic sketch cannot increase Fisher information under a regular statistical model, since the sketch score is the conditional expectation of the full score given the sketch. [Single-tone estimation, Rife and Boorstyn](https://doi.org/10.1109/TIT.1974.1055282)

At 4 Hz, 32 samples span 7.75 seconds between their first and last timestamps and have DFT period 8 seconds. The bin spacing is 0.125 Hz. A 0.15 Hz oscillation completes 1.20 cycles per DFT period. In the verifier, $a=0.8$, $b=0.3$, $\sigma=0.18$. The CR standard-deviation floors at 0.15, 0.275 and 0.40 Hz are respectively 0.00549, 0.00430 and 0.00403 Hz, using a locally unrestricted frequency parameter. The maximum relative difference from a finite-difference profiled likelihood curvature is $1.1\times10^{-10}$. These are information floors for the scalar observable under the given noise model. A fall recognition accuracy or a frequency-estimation upper error bound requires additional evidence.

**Corollary 1.2 (class separation).** Let $\mathcal M_R,\mathcal M_W,\mathcal M_F$ be sets of noiseless feature templates for respiration, walking and falls, in a specified metric. Define the minimum *between-class* distance $d_*$ as the infimum of distances between elements of distinct sets. If an observation is within $\eta$ of its generating template and $2\eta<d_*$, nearest-family classification is correct. For two known templates in a Gaussian observation space with common covariance and equal priors, their optimal error equals $\Phi(-d/2)$, where $d$ is their whitened distance.

**Proof.** A wrong family is at distance at least $d_*-\eta>\eta$ by the triangle inequality. For the Gaussian statement, whiten and project the observation onto the line joining the two means. The log likelihood ratio crosses zero at their midpoint, giving the stated normal tail. A pair with identical observable laws yields error $1/2$. Vanishing reflection, a bistatic radial-velocity null, aliased sampled trajectories, or the single-path orbit in Theorem 1b can produce this failure. A brief fall occurring outside the measured window has the same issue. Recognition of every fall or walk from frequency bands alone would require a positive separation assumption that excludes these cases.

**A continuous-frequency witness through the actual sketch.** The verification script specifies

$$
H_{nk}=0.76 e^{-0.039 i k}+ e^{i[0.094k+(1+0.00013k)w(t_n)]}.
$$

Respiration uses $w(t)=0.85\sin(2\pi f t+0.16)$ for all $f\in[0.15,0.40]$. The walk template uses $1.55\sin(2\pi\,0.92t)$ and the fall template uses $1.7[1+\tanh((t-3.75)/0.32)]$. These are three specified channel families with a single geometry and fixed phases. The benchmark separately varies simulated subject, position and room parameters.

The closure-group peak increment energy certifies a positive gap across the continuous respiration interval. Write $a/b=e^{u+iv}$ on a local chart. Then $q=\operatorname{sech}(u)e^{iv}$ and $|dq|\le|d\log(a/b)|$ because the real and angular derivatives are orthogonal and each has norm at most one. Since $|H|\ge1-0.76$, the derivative of $\log H$ with respect to $w$ has magnitude at most $(1+0.00013\cdot26)/0.24$. Summing the absolute coefficients $1,1,-2$ in $\log(a/b)$ and combining the two complex half means yields a bound on the four-coordinate closure sequence,

$$
\max_n\|\partial_f x_n^{\rm cl}\|_2
\le\sqrt2\,4\frac{1+0.00013\cdot26}{0.24}\,0.85\,2\pi\,(31/4)
<979\ {\rm Hz}^{-1}.
$$

The 6,251-point grid has covering radius $2\times10^{-5}$ Hz. Its measured largest respiration peak is 0.53981 rounded up. Between sampled frequencies, Theorem 2's increment bound with $D\le2\sqrt2$ increases the upper limit to 0.76284. Walk and fall peaks are 2.09808 and 1.00718, and their full 20-feature distance is 1.96160. These numerical evaluations with analytic interpolation give $d_*>0.2443$ and a sufficient feature perturbation radius of 0.1221 for this nearest-family example. The displayed numerical margin uses binary64 grid and template evaluations. The interpolation inequality is analytic. A formally machine-certified decimal margin would also require outward-rounded enclosures for those evaluations. Its 0.01-Hz finite grid alone would yield a larger distance and would only cover 26 discrete templates. The centroid/TT-BCC classifier is evaluated empirically and uses a different decision rule.

For bistatic Doppler the path rate is $\dot L=(\hat u_{\rm Tx}+\hat u_{\rm Rx})^T v$ with unit vectors directed from the endpoints toward the reflector. One link supplies a scalar projection, and real-channel power pooling also loses sign information. The features characterize temporal dynamics observable on this link. A two-dimensional body velocity profile (BVP) would require additional spatial observations or a separately justified inverse model.

## 2. Original 20-coordinate TT-BCC hold-last sketch

The sketch processes the four closure coordinates and the two tilt coordinates as separate real vector sequences. Each group supplies seven temporal powers and three increment summaries. For a group $x_n$, define

$$
Z_m=N^{-1}\sum_{n=0}^{N-1}x_n e^{-2\pi i mn/N},\quad
P_m=\|Z_m\|_2^2,\quad K=\{1,2,3,5,8,11,14\}.
$$

The retained frequencies are 0.125, 0.250, 0.375, 0.625, 1.000, 1.375 and 1.750 Hz. The envelope is $e_n=\|x_n-x_{n-1}\|_2^2$ on the 31 interior differences. Store its mean, maximum and maximum divided by its sum, returning zero for the last coordinate if the sum is at most $10^{-24}$. It measures temporal change in held closure or amplitude tilt. A signed physical velocity, a Hilbert envelope and an event timestamp are different observables.

**Theorem 2 (retained powers, omitted energy and measurement perturbation).** In exact arithmetic the Goertzel recurrence returns the same seven powers as the full DFT sampled on $K$. For $J=\{0\}\cup K\cup(-K\bmod N)$ and $\tau=\sum_{m\notin J}P_m$, the time-averaged squared error of orthogonal projection onto the retained *complex-coefficient* subspace including DC is exactly $\tau$. Dropping the omitted bins in a full two-sided non-DC power vector costs exactly $\tau$ in $\ell_1$. After normalization to unit non-DC power, the total variation distance from the renormalized retained spectrum is $\tau/\sum_{m\ne0}P_m$, provided some retained non-DC energy is positive.

**Proof.** For one real channel and $\omega=2\pi m/N$, initialize $s_{-1}=s_{-2}=0$ and iterate $s_n=x_n+2\cos\omega\ s_{n-1}-s_{n-2}$. Then $v_n=s_n-e^{-i\omega}s_{n-1}=x_n+e^{i\omega}v_{n-1}$. Iteration gives $|v_{N-1}|=N|Z_m|$, hence $N^2|Z_m|^2=s_{N-1}^2+s_{N-2}^2-2\cos\omega\ s_{N-1}s_{N-2}$. Sum over the channels. Parseval gives the stated omitted-energy identity. Removing a probability mass $r$ and renormalizing transfers exactly $r$ onto the retained support, giving TV distance $r$. The firmware stores powers, discarding the complex phases needed to reconstruct the projected waveform. [Goertzel's original recurrence](https://doi.org/10.2307/2310304)

For a perturbed sequence $x'_n=x_n+h_n$, let $\max_n\|h_n\|\le\eta$, $A=N^{-1}\sum_n\|x_n\|$, $D=\max_n\|x_n-x_{n-1}\|$ over the interior differences, and $L=N-1$. Set $\zeta=4D\eta+4\eta^2$. Then

$$
|P'_m-P_m|\le 2A\eta+\eta^2,\qquad
\|e'-e\|_\infty\le\zeta .
$$

Both mean and peak envelope error are at most $\zeta$. With $S=\sum e_n$, $S'=\sum e'_n$ and $\min(S,S')\ge s_0>10^{-24}$, the peak-fraction error is at most $\min(1,(L+1)\zeta/s_0)$.

**Proof.** The normalized Fourier coefficient of $h$ has norm at most $\eta$. Expanding the difference of squared norms gives the power bound. The increment perturbation has norm at most $2\eta$ and the same expansion gives $\zeta$. A mean or maximum is 1-Lipschitz for the maximum norm. For peaks $p,p'$, split $|p/S-p'/S'|$ into the numerator perturbation $|p-p'|/S$ and the denominator term $(p'/S')|S-S'|/S$. Use $p'\le S'$ and $|S-S'|\le L\zeta$. If both totals are below the branch threshold the code returns zero in both cases. At a branch crossing the worst-case bound is one. The verifier changes a single-step trace by $2\times10^{-14}$ in maximum norm, taking the fraction from zero to one.

There is no uniform small omitted-energy bound over all motions. A cosine exactly on omitted bin 6 has essentially zero retained powers and mean increment energy 0.625 in the test. Off-grid energy spreads according to the finite window. A stronger collision uses two real channels $x_n=A_m(\cos(2\pi mn/N),\sin(2\pi mn/N))$ at omitted $m=4$ or $6$. Set $A_m=c/[2\sin(\pi m/N)]$. For either signal, all retained powers are zero and all 31 increment energies equal $c^2$. Their full normalized spectra have disjoint support and TV distance one. Time reversal of an already observed sequence gives exactly the same powers and permutes its increment energies, preserving all three summaries. Thus the envelope can flag a burst between sampled bins while losing its timing. At 4 Hz, distinct continuous temporal frequencies differing by an integer multiple of 4 Hz alias exactly. Estimates that interpret these bins as an unaliased body-speed distribution require a physical sampling model. The binary64 recurrence versus FFT test had maximum error $5.6\times10^{-17}$ in a mixed-tone window. The measured omitted-energy fraction there was 7.96%. These values characterize that example.

### Distortion of classifier margins

**Corollary 2.1 (omitted powers).** Consider a fixed dense classifier with affine pairwise class margins $m_{yj}(v)=b_{yj}+w_{yj}^{T}v$. This includes squared-distance centroid classifiers with fixed feature standardization, because their common quadratic term cancels in the difference. Use nonnegative one-sided power **mass** as the dense spectral coordinates, doubling positive frequencies with conjugate partners and counting Nyquist once. Append the exact three envelope coordinates per group. Let $T$ index all omitted spectral coordinates, $v^{K}$ insert zeros there, and $\tau=\sum_{r\in T}v_r$ include both groups. Then

$$
|m_{yj}(v)-m_{yj}(v^{K})|
\le \sum_{r\in T}|w_{yj,r}|v_r
\le \|w_{yj,T}\|_\infty\tau .
$$

The first inequality is the triangle inequality applied to the omitted sum. The gate's class score $s_y=\max_{j\ne y}m_{yj}$ changes by at most the largest pairwise bound for that $y$. A strict pairwise winning margin larger than its bound cannot change sign. This comparison holds weights and intercepts fixed across inputs. The retained firmware powers correspond to half the one-sided mass at its seven non-Nyquist bins, an exact coefficient rescaling. Re-fitting a dense and a compressed classifier independently introduces a separate parameter-change term.

On the 64 source test windows from world 4100, the verifier fits a dense spectral/envelope centroid model using the canonical training split. The largest measured class-score change under zero-fill is 81.29395 squared standardized distance units. The largest coordinate-weighted bound is 86.76372. Replacing individual weights by their maximum gives a looser 12412.60868. All 256 window/class inequalities hold to the stated rounding tolerance. The scale of these values shows why a uniform promise of small margin distortion would be misleading for this dense reference.

**Corollary 2.2 (original TT-BCC gate).** For the deployed feature vector $v$, set $z_r=(v_r-\bar v_r)/\sigma_r$ and $d_y=\|z-\mu_y\|^2$. If $|v'_r-v_r|\le b_r$ from Theorem 2 or a measured perturbation budget, the score and shift bounds are

$$
|s_y(v')-s_y(v)|\le B_y=\max_{j\ne y}2\sum_r |\mu_{j,r}-\mu_{y,r}|b_r/\sigma_r,
\qquad
|h(v')-h(v)|\le B_h=2\max_j\|z-\mu_j\|\,\rho+\rho^2,
\quad \rho=\|(b_r/\sigma_r)_r\|_2.
$$

Indeed $d_y-d_j=2(\mu_j-\mu_y)^Tz+\|\mu_y\|^2-\|\mu_j\|^2$ is affine. Taking the maximum over other classes gives the class-score bound. Expanding each squared distance around $z$ bounds its variation by $B_h$, and the minimum over classes preserves that bound. Whenever $|s_y-q|>B_y$ for every class and $|h-q_s|>B_h$, the set mask, shift result and emitted decision are identical. A small standardization divisor or near-threshold point can make this condition fail.

With the deployed 20-feature source model and small perturbations to the six held traces, the largest class-score change is 0.021050, compared with the largest bound 0.021529 using the actual absolute feature differences. The script checks each score and shift inequality separately. The sufficient clearance test, with an extra $10^{-9}$ clearance for arithmetic, certifies 63 of 64 windows. The script verifies identical class masks, shift statuses and decisions on all 63. It records explicit zero violation counts for both margin comparisons, shift scores and certified gate decisions, with absolute arithmetic tolerance $10^{-9}$. These checks use the common estimator's scoring and prediction methods. [Computed margins and violations](../results/theorems.json)

## 3. Finite-sample TT-BCC selective risk under shift

Freeze the feature transform, standardization, four centroids and score arithmetic before calibration. Write $d_y$ for squared standardized Euclidean distance to class $y$, $s_y=d_y-\min_{j\ne y}d_j$ and $h=\min_j d_j$. For $n$ independent calibration labels in the known vocabulary, use $q$ equal to the $k=\lceil(n+1)(1-\alpha)\rceil$-th smallest **pooled true-label** $s_{Y_i}(X_i)$, or $+\infty$ if $k>n$. Use the same rank rule for $h$ at $\alpha_s=0.05$. Predict a known class only when $C(x)=\{y:s_y(x)\le q\}$ is a singleton and $h(x)\le q_s$. Write $A$ for this emission event. The class score uses $\alpha=0.10$. A unique nearest class has the minimum score. If several classes tie for nearest, each has score zero. At a negative class threshold this tie gives an empty set, and at a nonnegative threshold the set contains every tied class. Thus any singleton names the unique nearest class. Equality with the class threshold includes a class, and equality with the shift threshold passes the shift gate.

A session uses the source gate after fewer than three alarms in five pilot windows. At least three alarms commit a fresh block of 24 label requests. Any verified out-of-vocabulary reply locks the session after the audit block. With 24 known responses the session replaces both quantiles and leaves the centroids frozen. A pilot-triggered audit and a scored evaluation window must be disjoint, and a calibration score cannot also serve as its own future test score. The audit bound counts label requests including an unknown reply. The certificate below concerns a known-vocabulary test window.

**Theorem 3 (one test time in a possibly nonstationary epoch).** Condition on the frozen fit and any pre-audit information $\mathcal H$ under which the proposed score sampling assumptions hold. Let $M=n+1$, let $Q$ be the joint law of the $n$ calibration true-label scores followed by a test true-label score, and $Q^{i,M}$ its pushforward under swapping position $i$ with $M$. Define

$$
\Delta=M^{-1}\sum_{i=1}^M {\rm TV}(Q,Q^{i,M}),\qquad
u=\min\{1,(M-k)_+/M+\Delta\}.
$$

With $\pi=P(A\mid\mathcal H)>0$, the finite-sample inequalities are

$$
P(A,\hat Y\ne Y\mid\mathcal H)\le P(Y\notin C\mid\mathcal H)\le u,
\qquad P(\hat Y\ne Y\mid A,\mathcal H)\le\min(1,u/\pi).
$$

If $k>M-1$, the implemented infinite threshold makes score miscoverage zero. The same rank bound for $h$ controls the marginal chance that a known example exceeds the shift threshold, using the swap penalty of the *shift scores*. It imposes no lower bound on singleton acceptance. Under exchangeability $\Delta=0$. With 24 known audit labels, $k=23$ and $k_s=24$ give joint error at most $2/25=0.08$ and a shift-score exceedance probability at most $1/25=0.04$. For example an independently established $\pi\ge0.8$ then gives selective risk at most 0.10. A measured in-sample acceptance fraction would require its own lower confidence limit to support such a population guarantee.

**Proof.** For a realized vector $v$ of $M$ scores, let $I_i(v)$ indicate that score $i$ strictly exceeds the threshold formed by omitting it. At most $M-k$ entries can do so when $k<M$. Ties reduce this count. Write $I_i(v)=I_M(\mathrm{swap}_{i,M} v)$. The expectation of $I_M$ changes by at most the TV distance under each swap. Averaging gives $E_Q I_M\le M^{-1}\sum_i E_Q I_i+\Delta\le (M-k)/M+\Delta$. A wrong singleton requires exclusion of the true label. Intersecting with the shift gate only decreases joint error. Divide by $\pi$ for the conditional statement. For independent, non-identical score laws $F_i$, a coupling of the two swapped coordinates gives $\Delta\le(2/M)\sum_{i=1}^{n}{\rm TV}(F_i,F_M)$. The joint-law formula also permits dependence. [Barber, Candès, Ramdas and Tibshirani, *Conformal Prediction Beyond Exchangeability*](https://arxiv.org/abs/2202.13415)

**When the bound transfers.** Each new session may have a different law. If the pilot selects a new audit and, conditional on that pilot, the audit and evaluation window are fresh iid draws from the new known-class law, its $\Delta$ vanishes. With iid mixed known/unknown draws, conditioning on an all-known audit and a known test point gives the analogous known-class law. The benchmark audit draws iid labels. Its scored windows use a permuted balanced label list. A single fixed test index has the requisite uniform class marginal when the regime uses the same supported classes in both splits. Conditioning on its individual class, or treating all test indices as iid, requires more. A heterogeneous composition fixed by hand requires checking exchangeability or using a drift term. Conditional probabilities integrate over the fresh audit quantiles. Conditioning on the observed thresholds can change the rank result. Taking many overlapping sliding windows can violate exchangeability even in a stationary room. For a source fallback, assessing the actual joint source-calibration/test law and the pilot selection is necessary. Source and target scores alone can differ arbitrarily. Summing valid per-time joint bounds controls expected wrong emissions on prespecified times. It gives no anytime guarantee for the realized ratio of mistakes to accepts.

**Sharpness and unrestricted shift.** In a 25-point exchangeable permutation witness, 23 identical feature rows have label zero and two identical rows have label one. With symmetric centroids the closed-set rank excludes at most two test points. Only those two are accepted, both incorrectly. Joint error is 0.08 and selective error is one. Under arbitrary drift even a gate trained on perfect source labels can accept the same features after the conditional labels have been permuted. No pilot that reads only unlabeled features can detect that change. A newly introduced class cannot be an element of the four-class prediction set. A separate five-score nonexchangeable enumeration in the verifier has error 0.48, exactly the nominal rank bound 0.20 plus its swap penalty 0.28.

## 4. 48-coordinate mask-aware representation

**Reversal.** For real coordinates \(x_t\) and \(x'_t=x_{N-1-t}\), the discrete Fourier coefficient obeys \(X'_k=e^{2\pi i k/N}\overline X_k\). Hence every bin power is unchanged. If the validity mask is reversed too, mean centering under that mask commutes with reversal, and the multiset of valid adjacent-increment energies is unchanged. A signed early-to-late mean contrast reverses sign. First-peak location and the asymmetry between preburst and settling supply additional order information. Increments require originally adjacent valid slots. Missing intervals can hide onset and settling, so the resulting coordinates condition on observed support. Across 32 complete quantized controls the maximum change among the first 20 coordinates was \(1.67\times10^{-16}\), while signed displacement changed by up to 0.0486. [Feature definitions and numeric checks](FEATURE_THEORY.md) · [Reversal fixture](../results/receiver_validation/feature_checks.json)

**Bounded pooling.** Within each half-band use eight disjoint triples. With \(n\) valid triples, \(r<n/2\) replacements and good values in \([a,b]\), the median \(m\) lies in \([a,b]\). Each good clipped residual lies in \([a-m,b-m]\). Each replacement contributes at most the clip radius \(c=0.15\) in either direction. Thus the median plus the mean clipped residual lies in \([a-cr/n,b+cr/n]\). The fourth replacement out of eight can move the midpoint median arbitrarily far on an unbounded log coordinate. The overlapping closure branch has a separate feature bound and can be affected by the same tone in multiple triples. Whole-packet impulses, broadband noise and visibility nulls can invalidate the premise. [Disjoint layout and witness](FEATURE_THEORY.md)

**Single-link sensitivity.** The first variation of bistatic length \(L(p)=\|p-T\|+\|p-R\|\) in direction \(u\) is \(u^T[(p-T)/\|p-T\|+(p-R)/\|p-R\|]\). Tangent motion nulls this term. Finite motion has higher-order terms, and another path can supply a different projection. The fixed-endpoint sweep gives a 2.948 mm path change for a 5 mm radial step and 0.000859 mm for the orthogonal step. The four locations of a single static reflector also change the measurable tilt energy. This is a restricted propagation witness of geometry dependence. The unrestricted group-action obstruction still applies to all 48 coordinates. [Bistatic witness](../results/receiver_validation/feature_checks.json)

**Respiration and clutter.** If \(F_1,F_2\) are two 32-slot quadratures evaluated at 64-slot bin \(k\), their combined coefficient is \(F_1+(-1)^k F_2\). The two halves have independent valid-slot centering. For the four bins \(k=3,4,5,6\), conjugate symmetry and Parseval bound the band-energy fraction by one. The feature measures energy from 0.1875 to 0.375 Hz in four bins. Identifiability of a frequency or body-coordinate velocity requires the assumptions of §1 or further measurements. The rank-one clutter projection annihilates changes in its chosen direction. The separate unfiltered closure and tilt burst measures observed motion before this projection. [Long-window calculation and valid-slot updates](FEATURE_THEORY.md)

## 5. Source-anchored alignment and selective error

The controller estimates earlier eligible target moments with immutable source anchors. For a target/source standard-deviation ratio clipped to \([0.75,1.5]\), halfway shrinkage bounds the forward diagonal scale between 0.875 and 1.25. Its inverse therefore scales distances by factors between 0.8 and \(8/7\). For a clean common positive diagonal shift with the same class mixture, population means and variances identify that map before regularization. Class mixture changes, correlated shifts, or opposing label permutations can preserve these moments while changing classification. Restricting the estimator to eligible nonfall candidates changes its estimation population. The production path preserves the original-source fall score through a maximum, which preserves that score's threshold crossing at a fixed cut. Paid feedback can independently change the cut. Neither the scale bound nor the score maximum establishes a service gain. [Controller and optional covariance blocks](FINAL_CONTROLLER.md) · [Paired outcomes](RESULTS.md)

After the last decision, freeze the \(N\) releases and their issued classes. If exactly \(M\) are wrong and \(k\) are sampled uniformly without replacement, the number observed wrong satisfies \(X\sim\operatorname{Hypergeom}(N,M,k)\), even when the windows are temporally dependent. For observed error count \(e\), the largest \(m\) whose lower-tail probability \(P_m(X\le e)\) is at least \(.05\) gives a one-sided upper count. The lower tail decreases with \(m\). Thus if the true upper-count coverage fails, the realized lower-tail probability at \(M\) was below \(.05\), an event of probability at most \(.05\). Count missing audit replies as errors for conservative inversion. The discrete receiver sampler uses independent entropy and lowers the cutoff by its total-variation bound. With zero releases the ratio is undefined. Active replies change later scores and are outside this estimator. [Sampler and proof details](FINAL_CONTROLLER.md) · [Exhaustive finite-block check](../results/receiver_validation/controller_checks.json)

This estimate covers the completed release block. Generalizing to future eligible releases needs new assumptions. Even for a fixed gate with i.i.d. eligible audit labels and zero errors, the one-sided 95% binomial upper bound after \(k\) labels is \(1-.05^{1/k}\). With 24 eligible labels it is 11.7%. The first count below 10% is 29. Known-label set inclusion, wrong emissions among all windows, error conditional on release, and missed falls each have their own denominator. The aligned policy's two retrospective draws are too sparse for a 10% prospective claim.

## 6. Canonical margins and sensing limits

The compact scorer forms power from signed integer pairs. Each squared magnitude is at most 32,768, a half-band power sum is at most 851,968 and the full sum at most 1,703,936. The sum of squares of the two complex triple products may equal $2^{31}$. The closure numerator uses signed 64-bit cross-products before conversion. A nonzero received sample has magnitude at least one. A masked tone and an erased packet contribute no phase. The packet base and power contrasts remain bounded by one in each coordinate, up to arithmetic rounding. Log-magnitude differences are bounded by $\log(32768)/2$. Adjacent phases use $[-\pi,\pi)$ and a first-edge fallback for a near-zero anchor. Empty denominators return positive zero. Adjacent increments across erased slots are excluded.

Basic binary32 addition and multiplication use nearest-even with separate operations. The divider rounds a widened significand quotient to nearest-even, flushes subnormal results and saturates overflow. The fixed square-root iteration and log/angle series use explicit coefficients and operation order. The log series uses $|u|\le 1/3$ through degree 13, giving a real truncation ceiling $2(1/3)^{15}/(15(1-1/9))$. After range reduction the angle series uses $|u|\le\sqrt2-1$, with truncation at most $(\sqrt2-1)^{17}/17$. These ceilings bound the real series tails. Rounded elementary operations and mask or angle branch crossings contribute separately. Legal byte perturbations can move a tree input across a threshold. Identical inputs and state take one prescribed side. [Native receiver overview](../native/README.md#compact-receiver) · [Finite-byte replay](../results/extended_care/parity.json)

For a frozen expert, let $\varepsilon_j$ bound changes in normalized coordinates. When every visited split's threshold distance exceeds the corresponding $\varepsilon_j$, the tree leaves stay fixed. The affine score perturbation then obeys

$$
B_k=\gamma\sum_j (|w_{kj}|+|v_{kj}|)\varepsilon_j
$$

for weights on $z_j,|z_j|$, where $\gamma=.2$ on the hybrid clean branch and $1$ on the noise branch. The fall blend changes by at most $.65 B_{\rm short}+.35 B_{\rm long}$. A top-two margin can change by the sum of the two head bounds when the class order is preserved. The affine routine correctness score adds the absolute-weighted bounds on margin, quality and the fall blend. Include arithmetic error terms when applying this result. Certifying a public label requires distance from the routing, support and release cuts as well. On the inherited aligned gate, both tree traversals and the quality and reset branches must satisfy their own clearance conditions. Without tree clearance, the corresponding reachable-leaf ranges must enter the bound. The window-57 counterexample illustrates that case. A guarantee for detecting an event also needs valid pre/post support and a qualifying report in its opportunity. [Deployment and deadlines](DEPLOYMENT.md)

For a local visibility experiment, stack real and imaginary samples and whiten them by the assumed noise covariance. Let $J$ be the displacement Jacobian and $N$ the gain, phase and tone-slope tangent matrix in the same metric. The relevant local derivative is $(I-NN^+)J$. One isolated specular path lies in the nuisance span when delay is the only motion parameter. At the controlled fixed pose, the tangent column vanishes on the first link, while the tested two-view stack has a positive second singular value for each of four static reflector placements. In arbitrary 3-D motion two local views can still leave a null. The executable example uses unit noise per real coordinate and prescribed static spectra. [Projected sensitivity witness](../results/extended_care/visibility.json)

Let $P_1,P_0$ be the matched observation laws before a causal alert deadline, including authorized replies. For an alert $A$, $P_1(A)\le P_0(A)+\mathrm{TV}(P_1,P_0)$ by the definition of total variation. The same inequality holds after augmenting both worlds with identical independent RNG. An exact observation collision forces the same alert probability. The bound likewise covers an unchanged-I/Q semantic swap when authorized reply histories coincide. A physical near-null requires an estimate of separation under real noise and observation timing. [Continuous and label-intervention results](RESULTS.md)

## Reproduction

From the repository root with NumPy installed, run `python3 scripts/verify_theorems.py`. The deterministic seed, parameters, intermediate distances, bounds, errors and pass status are recorded in the result file. The synthetic algebra checks span 2,048 packets with varying gains, random offsets, CFO, SFO, leading erasures and partially erased halves. They also compare a coherently corrected channel, check likelihood curvature, evaluate the continuous-family separation example, compare recurrence with FFT and exhaust the held-out ranks. Each check asserts its stated inequality before writing the result. [Verifier](../scripts/verify_theorems.py) · [Results](../results/theorems.json)

`python3 scripts/audit_all.py` also checks the final signed-packet features, timed controller, sealed archive and paired operating curves. [Physical feature checks](../results/receiver_validation/feature_checks.json) · [Controller checks](../results/receiver_validation/controller_checks.json)
