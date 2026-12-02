#include "shiftproof.h"
#include <float.h>
#include <math.h>
#include <string.h>

_Static_assert(sizeof(float)==4 && FLT_RADIX==2 && FLT_MANT_DIG==24, "binary32 required");
_Static_assert(sizeof(sp_model)+sizeof(sp_state)<16384, "device RAM budget exceeded");

int sp_sanitize(const sp_iq h[SP_TONES], float phase[SP_EDGES],
                float lr[SP_EDGES], uint8_t valid[SP_EDGES]) {
    float magnitude[SP_TONES], rx[SP_EDGES], ry[SP_EDGES];
    float max_mag=0, sx=0, sy=0, first_x=1, first_y=0, mean=0;
    int count=0;
    for (int k=0;k<SP_TONES;k++) {
        magnitude[k]=hypotf(h[k].re,h[k].im);
        if (isfinite(magnitude[k])) max_mag=fmaxf(max_mag,magnitude[k]);
    }
    for (int e=0;e<SP_EDGES;e++) {
        int k=e+(e>=25);
        float a=magnitude[k], b=magnitude[k+1], floor=max_mag*1e-6f;
        valid[e]=(uint8_t)(isfinite(a) && isfinite(b) && a>floor && b>floor);
        phase[e]=0; lr[e]=0;
        if (!valid[e]) continue;
        float ar=h[k].re/a, ai=h[k].im/a, br=h[k+1].re/b, bi=h[k+1].im/b;
        rx[e]=br*ar+bi*ai; ry[e]=bi*ar-br*ai;
        lr[e]=logf(b/a);
        if (count==0) { first_x=rx[e]; first_y=ry[e]; }
        sx+=rx[e]; sy+=ry[e]; count++;
    }
    if (!count) return 0;
    if (hypotf(sx,sy)<=1e-5f*(float)count) { sx=first_x; sy=first_y; }
    for (int e=0;e<SP_EDGES;e++) if (valid[e]) {
        phase[e]=atan2f(ry[e]*sx-rx[e]*sy, rx[e]*sx+ry[e]*sy);
        /* atan2 accepts both signed zeroes at the branch cut; use [-pi,pi). */
        if (phase[e]>=3.14159265358979323846f) phase[e]=-3.14159265358979323846f;
        mean+=phase[e];
    }
    mean/=(float)count;
    for (int e=0;e<SP_EDGES;e++) if (valid[e]) phase[e]-=mean;
    return count;
}

void sp_reset(sp_state *s) { memset(s,0,sizeof *s); }

void sp_push(sp_state *s, const sp_iq frame[SP_TONES]) {
    float phase[SP_EDGES], lr[SP_EDGES];
    uint8_t valid[SP_EDGES];
    int n=sp_sanitize(frame,phase,lr,valid), groups[4]={0};
    float *v=s->samples[s->head], *shape=s->shape[s->head];
    memset(v,0,SP_CHANNELS*sizeof *v);
    memset(shape,0,SP_STATIC*sizeof *shape);
    for (int e=0;e<SP_EDGES;e++) if (valid[e]) {
        int g=e*4/SP_EDGES;
        groups[g]++;
        v[g]+=lr[e]; v[g+4]+=phase[e];
        shape[0]+=fabsf(lr[e]); shape[1]+=fabsf(phase[e]);
        shape[2]+=lr[e]*lr[e]; shape[3]+=phase[e]*phase[e];
    }
    for (int g=0;g<4;g++) if (groups[g]) {
        v[g]/=(float)groups[g]; v[g+4]/=(float)groups[g];
    }
    if (n) for (int j=0;j<SP_STATIC;j++) shape[j]/=(float)n;
    /* Frames with whole missing spectral groups cannot give consistent temporal channels. */
    s->valid[s->head]=(uint8_t)(groups[0] && groups[1] && groups[2] && groups[3]);
    s->head=(s->head+1u)%SP_WINDOW;
    if (s->count<SP_WINDOW) s->count++;
}

/* sin(2*pi*k/32), rounded to float. Cosine is a quarter-period offset. */
static const float wave[32]={
    0,.195090322f,.382683432f,.555570233f,.707106781f,.831469612f,.923879533f,.980785280f,
    1,.980785280f,.923879533f,.831469612f,.707106781f,.555570233f,.382683432f,.195090322f,
    0,-.195090322f,-.382683432f,-.555570233f,-.707106781f,-.831469612f,-.923879533f,-.980785280f,
    -1,-.980785280f,-.923879533f,-.831469612f,-.707106781f,-.555570233f,-.382683432f,-.195090322f
};

int sp_features(const sp_state *s, unsigned t, float x[SP_DIM]) {
    if ((t!=8 && t!=16 && t!=32) || s->count<t) return 0;
    memset(x,0,sizeof(float)*SP_DIM);
    unsigned slot[SP_WINDOW], start=(s->head+SP_WINDOW-t)%SP_WINDOW, first=0;
    while (first<t && !s->valid[(start+first)%SP_WINDOW]) first++;
    if (first==t) return 1;
    unsigned last=(start+first)%SP_WINDOW, n=0;
    for (unsigned i=0;i<t;i++) {
        unsigned k=(start+i)%SP_WINDOW;
        if (s->valid[k]) {
            last=k; n++;
            for (int j=0;j<SP_STATIC;j++) x[SP_DYNAMIC+j]+=s->shape[k][j];
        }
        slot[i]=last;
    }
    for (int j=0;j<SP_STATIC;j++) x[SP_DYNAMIC+j]/=(float)n;
    float band[4]={0}, total=0, diff[SP_WINDOW]={0}, variance=0;
    for (int c=0;c<SP_CHANNELS;c++) {
        float mean=0, centered[SP_WINDOW];
        for (unsigned i=0;i<t;i++) mean+=s->samples[slot[i]][c];
        mean/=(float)t;
        for (unsigned i=0;i<t;i++) {
            centered[i]=s->samples[slot[i]][c]-mean;
            variance+=centered[i]*centered[i];
            if (i) {
                float d=s->samples[slot[i]][c]-s->samples[slot[i-1]][c];
                diff[i]+=d*d;
            }
        }
        for (unsigned f=1;f<=t/2;f++) {
            float re=0, im=0;
            for (unsigned i=0;i<t;i++) {
                unsigned idx=(i*f*(32u/t))%32u;
                re+=centered[i]*wave[(idx+8)%32]; im+=centered[i]*wave[idx];
            }
            float p=(re*re+im*im)*(f==t/2 ? 1.f : 2.f);
            unsigned normalized=f*32/t;
            int b=(normalized>2)+(normalized>5)+(normalized>10);
            band[b]+=p; total+=p;
        }
    }
    for (int j=0;j<4;j++) x[j]=band[j]/(total+1e-12f);
    float sum_diff=0, peak=0;
    for (unsigned i=1;i<t;i++) { sum_diff+=diff[i]; peak=fmaxf(peak,diff[i]); }
    float avg_diff=sum_diff/(float)(t-1);
    unsigned active=0;
    for (unsigned i=1;i<t;i++) if (diff[i]>avg_diff) active++;
    x[4]=log1pf(100.f*sqrtf(variance/(float)(SP_CHANNELS*t)));
    x[5]=log1pf(100.f*sqrtf(peak/SP_CHANNELS));
    x[6]=log1pf(100.f*sqrtf(avg_diff/SP_CHANNELS));
    x[7]=(float)active/(float)(t-1);
    return 1;
}

int sp_window(const sp_iq *h, unsigned t, float x[SP_DIM]) {
    if (t!=8 && t!=16 && t!=32) return 0;
    sp_state s; sp_reset(&s);
    for (unsigned i=0;i<t;i++) sp_push(&s,h+i*SP_TONES);
    return sp_features(&s,t,x);
}

static float distance(const sp_model *m, const float *a, const float *b) {
    float v=0;
    for (int j=0;j<SP_DYNAMIC;j++) {
        float d=(a[j]-b[j])/m->scale[j]; v+=d*d;
    }
    return sqrtf(v/SP_DYNAMIC);
}

static float shift(const sp_model *m, const float *x) {
    float r[SP_STATIC], projections[2]={0};
    for (int j=0;j<SP_STATIC;j++) {
        r[j]=(x[SP_DYNAMIC+j]-m->location[j])/m->spread[j];
        for (int k=0;k<2;k++) projections[k]+=r[j]*m->basis[k][j];
    }
    float energy=0;
    for (int j=0;j<SP_STATIC;j++) {
        float e=r[j]-projections[0]*m->basis[0][j]-projections[1]*m->basis[1][j];
        energy+=e*e;
    }
    return sqrtf(energy/SP_STATIC);
}

void sp_predict(sp_model *m, const float x[SP_DIM], float rate, sp_result *out) {
    float d[SP_CLASSES]; int best=0;
    out->drift=0;
    for (int k=0;k<SP_CLASSES;k++) {
        d[k]=distance(m,x,m->centers[k]);
        if (d[k]<d[best]) best=k;
        out->drift=fmaxf(out->drift,distance(m,m->centers[k],m->reference[k]));
    }
    out->raw=best; out->live_q=m->q+2.f*out->drift; out->set_mask=0;
    for (int k=0;k<SP_CLASSES;k++) {
        float other=INFINITY;
        for (int j=0;j<SP_CLASSES;j++) if (j!=k) other=fminf(other,d[j]);
        out->scores[k]=d[k]-other;
        if (out->scores[k]<=out->live_q) out->set_mask|=1<<k;
    }
    out->score=out->scores[best]; out->shift_score=shift(m,x);
    out->decision=(out->set_mask==(1<<best)) ? best : SP_ABSTAIN;
    int observed=0;
    for (int j=0;j<SP_DIM;j++) observed|=(x[j]!=0);
    if (m->unknown_lock) out->decision=SP_SHIFT;
    else if (!observed) out->decision=SP_ABSTAIN;
    else if (out->shift_score>m->shift_q) out->decision=SP_SHIFT;
    if (out->decision>=0 && rate>0.f && rate<=1.f) {
        for (int j=0;j<SP_DYNAMIC;j++)
            m->centers[best][j]+=rate*(x[j]-m->centers[best][j]);
    }
}

static float quantile(float *scores, size_t n, float alpha) {
    /* Sorting fixed small audit blocks avoids library-specific heap behavior. */
    for (size_t i=1;i<n;i++) {
        float key=scores[i]; size_t j=i;
        while (j && key<scores[j-1]) { scores[j]=scores[j-1]; j--; }
        scores[j]=key;
    }
    /* Product is exact in binary64 for a binary32 alpha and this block limit. */
    unsigned rank=(unsigned)(n+1)-(unsigned)((double)(n+1)*(double)alpha);
    return rank>n ? INFINITY : scores[rank-1];
}

int sp_recalibrate(sp_model *m, const float *x, const int32_t *labels, size_t n,
                   uint32_t cap, float alpha, float shift_alpha) {
    if (!n || n>SP_MAX_AUDIT || m->spent>cap || n>cap-m->spent ||
        !(alpha>0 && alpha<1 && shift_alpha>0 && shift_alpha<1)) return -1;
    int unknown=0;
    for (size_t i=0;i<n;i++) {
        if (labels[i]==-1) unknown=1;
        if (labels[i]<-1 || labels[i]>=SP_CLASSES) return -1;
        for (int j=0;j<SP_DIM;j++) if (!isfinite(x[i*SP_DIM+j])) return -1;
    }
    if (unknown) { m->unknown_lock=1; m->spent+=(uint32_t)n; return (int)n; }
    float scores[SP_MAX_AUDIT], shifts[SP_MAX_AUDIT];
    for (size_t i=0;i<n;i++) {
        sp_result result; sp_predict(m,x+i*SP_DIM,0,&result);
        scores[i]=result.scores[labels[i]]; shifts[i]=result.shift_score;
    }
    memcpy(m->reference,m->centers,sizeof m->reference);
    m->unknown_lock=0;
    m->q=quantile(scores,n,alpha); m->shift_q=quantile(shifts,n,shift_alpha);
    m->spent+=(uint32_t)n;
    return (int)n;
}
