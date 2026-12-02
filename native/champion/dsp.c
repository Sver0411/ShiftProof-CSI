#include "dsp.h"
#include "arithmetic.h"
#include <string.h>

/* The Fourier tables retain the original finalist frequencies. */
static const float cosine[64] = {
    1,.995184727f,.980785280f,.956940336f,.923879533f,.881921264f,.831469612f,.773010453f,
    .707106781f,.634393284f,.555570233f,.471396737f,.382683432f,.290284677f,.195090322f,.098017140f,
    0,-.098017140f,-.195090322f,-.290284677f,-.382683432f,-.471396737f,-.555570233f,-.634393284f,
    -.707106781f,-.773010453f,-.831469612f,-.881921264f,-.923879533f,-.956940336f,-.980785280f,-.995184727f,
    -1,-.995184727f,-.980785280f,-.956940336f,-.923879533f,-.881921264f,-.831469612f,-.773010453f,
    -.707106781f,-.634393284f,-.555570233f,-.471396737f,-.382683432f,-.290284677f,-.195090322f,-.098017140f,
    0,.098017140f,.195090322f,.290284677f,.382683432f,.471396737f,.555570233f,.634393284f,
    .707106781f,.773010453f,.831469612f,.881921264f,.923879533f,.956940336f,.980785280f,.995184727f
};

/* Quarter-wave tables for the six carrier DCT contrasts (period 208) and
 * the 0.15:0.025:0.4 Hz masked harmonic fits at 4 Hz (period 160). */
static const float cos208[] = {
    1.000000000f,0.999543784f,0.998175554f,0.995896558f,0.992708874f,0.988615412f,
    0.983619907f,0.977726916f,0.970941817f,0.963270801f,0.954720867f,0.945299815f,
    0.935016243f,0.923879533f,0.911899846f,0.899088114f,0.885456026f,0.871016020f,
    0.855781272f,0.839765683f,0.822983866f,0.805451133f,0.787183481f,0.768197578f,
    0.748510748f,0.728140954f,0.707106781f,0.685427422f,0.663122658f,0.640212840f,
    0.616718873f,0.592662191f,0.568064747f,0.542948982f,0.517337814f,0.491254611f,
    0.464723172f,0.437767705f,0.410412805f,0.382683432f,0.354604887f,0.326202789f,
    0.297503054f,0.268531867f,0.239315664f,0.209881102f,0.180255038f,0.150464503f,
    0.120536680f,0.090498876f,0.060378497f,0.030203028f,0.f
};
static const float cos160[] = {
    1.000000000f,0.999229036f,0.996917334f,0.993068457f,0.987688341f,0.980785280f,
    0.972369920f,0.962455236f,0.951056516f,0.938191336f,0.923879533f,0.908143174f,
    0.891006524f,0.872496007f,0.852640164f,0.831469612f,0.809016994f,0.785316931f,
    0.760405966f,0.734322509f,0.707106781f,0.678800746f,0.649448048f,0.619093949f,
    0.587785252f,0.555570233f,0.522498565f,0.488621241f,0.453990500f,0.418659738f,
    0.382683432f,0.346117057f,0.309016994f,0.271440450f,0.233445364f,0.195090322f,
    0.156434465f,0.117537397f,0.078459096f,0.039259816f,0.f
};

static float cosine_at(const float *table, int quarter, int index)
{
    index%=4*quarter;
    if (index>2*quarter) index=4*quarter-index;
    return index>quarter ? -table[2*quarter-index] : table[index];
}

void sp_reset(sp_window *w)
{
    if (w) memset(w, 0, sizeof *w);
}

static float clip(float x, float bound)
{
    return sp_min(bound, sp_max(-bound, x));
}

static float median(const float *v, int n)
{
    float sorted[8];
    for (int i=0; i<n; ++i) {
        int j=i;
        while (j && sorted[j-1]>v[i]) { sorted[j]=sorted[j-1]; --j; }
        sorted[j]=v[i];
    }
    return .5f*(sorted[n/2]+sorted[(n-1)/2]);
}

static unsigned bin_for(int i)
{
    return (unsigned)(i < 26 ? i + 38 : i - 25);
}

static unsigned magnitude_squared(const int8_t *wire, int i)
{
    unsigned bin = bin_for(i);
    int re = wire[2*bin+1], im = wire[2*bin];
    return (unsigned)(re*re + im*im);
}

static bf_iq closure(const int8_t *wire, int i, int d)
{
    unsigned l=bin_for(i), m=bin_for(i+d), r=bin_for(i+2*d);
    int lr=wire[2*l+1], li=wire[2*l], mr=wire[2*m+1], mi=wire[2*m];
    int rr=wire[2*r+1], ri=wire[2*r];
    int ar=lr*rr-li*ri, ai=lr*ri+li*rr, br=mr*mr-mi*mi, bi=2*mr*mi;
    return (bf_iq){(float)((int64_t)ar*br+(int64_t)ai*bi),
                   (float)((int64_t)ai*br-(int64_t)ar*bi)};
}

static bf_iq edge_at(const int8_t *wire, int i, const float *mag)
{
    unsigned a = bin_for(i), b = bin_for(i+1);
    int ar = wire[2*a+1], ai = wire[2*a], br = wire[2*b+1], bi = wire[2*b];
    float den = mag[i]*mag[i+1];
    return (bf_iq){sp_div((float)(br*ar+bi*ai),den), sp_div((float)(bi*ar-br*ai),den)};
}

static void accumulate(sp_window *w, int t, const float *robust, const float *edge, float mad)
{
    if (!w->observed) memcpy(w->anchor, robust, sizeof w->anchor);
    ++w->observed;
    if (t && w->valid[t-1]) {
        ++w->pairs;
        float step[2]={0},rstep[2]={0},estep[2]={0};
        for (int c=0;c<6;++c) {
            float d=w->base[t][c]-w->base[t-1][c];
            step[c>=4]+=d*d;
            d=robust[c]-w->previous_robust[c];
            rstep[c%3!=0]+=d*d;
            if (c<4) {
                d=edge[c]-w->previous_edge[c];
                estep[c>=2]+=d*d;
            }
        }
        w->inc[t]=step[0]+step[1];
        w->total+=w->inc[t];
        for (int g=0;g<2;++g) {
            w->step_sum[g]+=step[g];
            w->step_max[g]=sp_max(w->step_max[g],step[g]);
            w->edge_max[g]=sp_max(w->edge_max[g],estep[g]);
            w->robust_sum[g]+=rstep[g];
            w->robust_max[g]=sp_max(w->robust_max[g],rstep[g]);
        }
    }
    float residual[6],energy=0;
    for (int c=0;c<6;++c) {
        residual[c]=robust[c]-w->anchor[c]-(c%3==0 ? w->coeff : 0);
        energy+=residual[c]*residual[c];
    }
    w->residual_sum+=energy;
    float axial=.5f*(residual[0]+residual[3]);
    residual[0]-=axial;
    residual[3]-=axial;
    energy=0;
    for (int c=0;c<6;++c) energy+=residual[c]*residual[c];
    w->residual_max=sp_max(w->residual_max,energy);
    if (mad<=.5f && (!t || (w->valid[t-1] && w->inc[t]<=.025f)))
        w->coeff+=.125f*clip(axial,.25f);
    memcpy(w->previous_edge, edge, sizeof w->previous_edge);
    memcpy(w->previous_robust, robust, sizeof w->previous_robust);
    w->valid[t]=1;
}

static void packet(sp_window *w, int t, const int8_t *wire, uint64_t mask)
{
    float mag[52], logmag[52], robust[6], edge[4];
    unsigned power_sum = 0;
    for (int i=0; i<52; ++i) {
        unsigned power = (mask & (UINT64_C(1)<<i)) ? magnitude_squared(wire,i) : 0;
        power_sum += power;
        mag[i] = sp_sqrt((float)power);
        logmag[i] = power ? .5f*sp_log((float)power) : 0;
    }
    float mad=0;
    int reliable=1;
    for (int half=0; half<2; ++half) {
        int o=26*half;
        unsigned p[2]={0};
        for (int j=0; j<26; ++j) if (mag[o+j]) p[j/13]+=magnitude_squared(wire,o+j);
        w->base[t][4+half]=sp_div((float)((int)p[1]-(int)p[0]),(float)(p[0]+p[1]));
        float real=0,imag=0;
        int used=0;
        for (int j=0; j<10; ++j) {
            int i=o+j;
            if (!(mag[i] && mag[i+8] && mag[i+16])) continue;
            /* |l r|^2 + |m^2|^2 can equal 2^31. */
            unsigned a=magnitude_squared(wire,i)*magnitude_squared(wire,i+16);
            unsigned b=magnitude_squared(wire,i+8);
            float den=(float)(a+b*b);
            bf_iq ph=closure(wire,i,8);
            real+=sp_div(2*ph.re,den);
            imag+=sp_div(2*ph.im,den);
            ++used;
        }
        if (!used) reliable=0;
        else {
            w->base[t][2*half]=sp_div(real,used);
            w->base[t][2*half+1]=sp_div(imag,used);
        }
        float v[3][8];
        int count=0;
        for (int j=0;j<8;++j) {
            int i=o+j;
            if (!(mag[i] && mag[i+9] && mag[i+18])) continue;
            bf_iq ph=closure(wire,i,9);
            float den=(mag[i]*mag[i+18])*(float)magnitude_squared(wire,i+9);
            v[0][count]=logmag[i+18]-logmag[i];
            v[1][count]=sp_div(ph.re,den)-1;
            v[2][count]=sp_div(ph.im,den);
            ++count;
        }
        w->valid_triples+=count;
        if (count<5) { reliable=0; continue; }
        for (int c=0;c<3;++c) {
            float m=median(v[c],count), update=0, deviations[8];
            for (int j=0;j<count;++j) {
                deviations[j]=sp_abs(v[c][j]-m);
                update+=clip(v[c][j]-m,.15f);
            }
            robust[3*half+c]=m+sp_div(update,count);
            if (!c) mad+=.5f*median(deviations,count);
        }
    }
    if (!reliable) return;

    bf_iq anchor={0,0},first={0,0};
    int counts[2]={0}, n=0;
    for (int half=0; half<2; ++half) {
        for (int j=0;j<25;++j) {
            int i=26*half+j;
            if (!mag[i] || !mag[i+1]) continue;
            bf_iq e=edge_at(wire,i,mag);
            if (!n) first=e;
            anchor.re+=e.re; anchor.im+=e.im;
            ++n; ++counts[half];
        }
    }
    if (!counts[0] || !counts[1]) return;
    if (anchor.re*anchor.re+anchor.im*anchor.im<=1e-10f*n*n) anchor=first;
    float shape[2]={0}, phase_total=0;
    for (int half=0; half<2; ++half) {
        float sum[2]={0};
        for (int j=0;j<25;++j) {
            int i=26*half+j;
            if (!mag[i] || !mag[i+1]) continue;
            bf_iq e=edge_at(wire,i,mag);
            float phase=sp_atan2(e.im*anchor.re-e.re*anchor.im,e.re*anchor.re+e.im*anchor.im);
            if (phase>=3.14159265358979323846f) phase=-3.14159265358979323846f;
            float ratio=logmag[i+1]-logmag[i];
            sum[0]+=ratio; sum[1]+=phase;
            shape[0]+=ratio*ratio; shape[1]+=phase*phase;
        }
        edge[half]=sp_div(sum[0],counts[half]);
        edge[half+2]=sp_div(sum[1],counts[half]);
        phase_total+=sum[1];
    }
    float phase_mean=sp_div(phase_total,n);
    for (int half=0;half<2;++half) edge[half+2]-=phase_mean;
    w->edge_shape[0]+=sp_div(shape[0],n);
    w->edge_shape[1]+=sp_max(0,sp_div(shape[1],n)-phase_mean*phase_mean);
    w->dispersion+=mad;
    for (int c=0;c<6;++c) {
        float dot=0;
        for (int k=0;k<52;++k)
            if (mag[k]) dot+=(float)magnitude_squared(wire,k)*cosine_at(cos208,52,(2*k+1)*(c+1));
        w->power_shape[t][c]=sp_div(dot,(float)power_sum);
    }
    accumulate(w,t,robust,edge,mad);
}

static void spectrum(sp_window *w, int observed, float *x)
{
    /* 64-slot Fourier indices: k=4,6 serve both the 8-s and 16-s heads.
     * Converting current quadratures by (-1)^k places them after the last block. */
    static const int frequencies[]={2,4,6,10,16,22,28,3,5};
    float energy[2]={0}, long_power[2]={0};
    for (int c=0; c<6; ++c) {
        int g=c>=4;
        float mean=0, origin=0, samples[32];
        int first=0;
        while (first<32 && !w->valid[first]) ++first;
        if (first<32) origin=w->base[first][c];
        /* Center relative to one observation to preserve exact constant spectra
         * and avoid dividing two roundoff powers in the long-band ratio. */
        for (int t=first;t<32;++t) if (w->valid[t]) mean+=w->base[t][c]-origin;
        if (observed) mean=sp_div(mean,observed);
        for (int t=0;t<32;++t) {
            samples[t]=w->valid[t] ? (w->base[t][c]-origin)-mean : 0;
            energy[g]+=samples[t]*samples[t];
        }
        for (int j=0;j<9;++j) {
            int k=frequencies[j];
            float re=0,im=0;
            for (int t=0;t<32;++t) {
                re+=samples[t]*cosine[(k*t)&63];
                im+=samples[t]*cosine[(k*t+16)&63];
            }
            if (j<7 && observed) x[10*g+j]+=sp_div(re*re+im*im,observed*observed);
            if (k>=3 && k<=6) {
                int slot=k-3, sign=(k&1) ? -1 : 1;
                float a=w->previous_re[c][slot]+sign*re;
                float b=w->previous_im[c][slot]+sign*im;
                long_power[g]+=a*a+b*b;
                w->previous_re[c][slot]=re;
                w->previous_im[c][slot]=im;
            }
        }
    }
    for (int g=0;g<2;++g) {
        float den=32*(w->previous_energy[g]+energy[g]);
        if (observed>=16 && w->previous_valid>=16 && den>1e-12f) x[32+g]=sp_div(long_power[g],den);
        w->previous_energy[g]=energy[g];
    }
    w->previous_valid=(uint8_t)observed;
}

static int mean_at(const sp_window *w,int first,int last,float *out)
{
    int count=0;
    for (int t=first;t<=last;++t) if (t>=0 && t<32 && w->valid[t]) {
        ++count;
        for (int c=0;c<6;++c) out[c]+=w->base[t][c];
    }
    if (count) for (int c=0;c<6;++c) out[c]=sp_div(out[c],count);
    return count;
}

static void fitted_shapes(sp_window *w,int observed,float *x)
{
    if (observed<8) return;
    int first=0;
    while (!w->valid[first]) ++first;
    float total=0;
    for (int c=0;c<6;++c) {
        float origin=w->power_shape[first][c],mean=0;
        for (int t=0;t<32;++t) if (w->valid[t]) mean+=w->power_shape[t][c]-origin;
        mean=sp_div(mean,observed);
        for (int t=0;t<32;++t) if (w->valid[t]) {
            float z=(w->power_shape[t][c]-origin)-mean;
            w->power_shape[t][c]=z;
            total+=z*z;
        }
    }
    if (total<=1e-12f) return;
    int left=0;
    float best=0,sums[6]={0};
    for (int t=0;t<29;++t) {
        if (w->valid[t]) {
            ++left;
            for (int c=0;c<6;++c) sums[c]+=w->power_shape[t][c];
        }
        int right=observed-left;
        if (left>=3 && right>=3) {
            float ss=0;
            for (int c=0;c<6;++c) ss+=sums[c]*sums[c];
            best=sp_max(best,ss*(sp_div(1,left)+sp_div(1,right)));
        }
    }
    float harmonic=0;
    for (int freq=6;freq<=16;++freq) {
        float ss=0,cc=0,sc=0,s=0,c=0,gs[6]={0},gc[6]={0};
        for (int t=0;t<32;++t) if (w->valid[t]) {
            float a=cosine_at(cos160,40,freq*t+120),b=cosine_at(cos160,40,freq*t);
            s+=a; c+=b; ss+=a*a; cc+=b*b; sc+=a*b;
            for (int j=0;j<6;++j) {
                gs[j]+=w->power_shape[t][j]*a;
                gc[j]+=w->power_shape[t][j]*b;
            }
        }
        ss-=sp_div(s*s,observed);
        cc-=sp_div(c*c,observed);
        sc-=sp_div(s*c,observed);
        float det=ss*cc-sc*sc;
        if (det<=1e-6f) continue;
        float gain=0;
        for (int j=0;j<6;++j)
            gain+=cc*gs[j]*gs[j]-2*sc*gs[j]*gc[j]+ss*gc[j]*gc[j];
        harmonic=sp_max(harmonic,sp_div(gain,det));
    }
    x[20]=sp_min(1,sp_div(best,total));
    x[21]=sp_min(1,sp_div(harmonic,total));
    x[22]=sp_div(total,observed);
    x[23]=(1-x[20])*x[22];
}

static void ordered(const sp_window *w,const float *inc,float total,float *x)
{
    float early[6]={0},late[6]={0};
    if (mean_at(w,0,7,early) && mean_at(w,24,31,late))
        for (int c=4;c<6;++c) x[20+c]=late[c]-early[c];
    float peak=0;
    for (int t=1;t<32;++t) peak=sp_max(peak,inc[t]);
    if (peak<=1e-12f) return;
    int p=1;
    while (p<31 && inc[p]<peak*(1-1e-5f)) ++p;
    int first=p,last=p;
    while (first>1 && inc[first-1]>=.25f*peak) --first;
    while (last<31 && inc[last+1]>=.25f*peak) ++last;
    x[26]=sp_div(p,31);
    x[27]=(last-first+1)*.25f;
    int npre=0,npost=0;
    for (int t=1;t<32;++t) if (w->valid[t] && w->valid[t-1]) {
        int d=t-p;
        if (d>=-4 && d<0) { x[28]+=inc[t]; ++npre; }
        if (d>=2 && d<=5) { x[29]+=inc[t]; ++npost; }
        if (d>=-2 && d<=2) x[30]+=sp_div(inc[t],total);
    }
    if (npre) x[28]=sp_div(x[28],npre*peak);
    if (npost) x[29]=sp_div(x[29],npost*peak);
    float a[6]={0},b[6]={0};
    if (mean_at(w,p-4,p-1,a) && mean_at(w,p+2,p+5,b))
        for (int c=0;c<6;++c) { float d=b[c]-a[c]; x[31]+=d*d; }
}

static void report(sp_window *w,float *x)
{
    memset(x,0,BF_FEATURES*sizeof *x);
    int observed=w->observed,pairs=w->pairs;
    for (int g=0;g<2;++g) {
        float s=w->step_sum[g];
        x[10*g+7]=sp_div(s,pairs);
        x[10*g+8]=w->step_max[g];
        if (s>1e-12f) x[10*g+9]=sp_div(w->step_max[g],s);
        x[34+g]=sp_sqrt(sp_div(w->edge_shape[g],observed));
        x[36+g]=w->edge_max[g];
        x[38+2*g]=sp_div(w->robust_sum[g],pairs);
        x[39+2*g]=w->robust_max[g];
    }
    x[42]=sp_div(w->residual_sum,observed);
    x[43]=w->residual_max;
    x[44]=sp_div(w->dispersion,observed);
    x[45]=w->valid_triples/512;
    x[46]=sp_div(pairs,31);
    x[47]=1-observed/32.f;
    fitted_shapes(w,observed,x);
    ordered(w,w->inc,w->total,x);
    spectrum(w,observed,x);
}

int sp_push(sp_window *w,const int8_t *wire,uint64_t mask,float *out)
{
    if (!w || !out || w->count>=BF_SLOTS) return -1;
    int t=w->count;
    w->valid[t]=0;
    w->inc[t]=0;
    if (wire) packet(w,t,wire,mask);
    if (++w->count<BF_SLOTS) return 0;
    report(w,out);
    w->dispersion=w->valid_triples=w->edge_shape[0]=w->edge_shape[1]=0;
    w->count=w->observed=w->pairs=0;
    w->coeff=w->residual_sum=w->residual_max=w->total=0;
    memset(w->step_sum,0,sizeof w->step_sum);
    memset(w->step_max,0,sizeof w->step_max);
    memset(w->edge_max,0,sizeof w->edge_max);
    memset(w->robust_sum,0,sizeof w->robust_sum);
    memset(w->robust_max,0,sizeof w->robust_max);
    return 1;
}
