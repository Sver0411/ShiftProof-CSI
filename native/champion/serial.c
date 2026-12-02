#include "serial.h"
#include "policy.h"
#include <string.h>

static int decimal(const char **start, const char *end, uint64_t limit, uint64_t *out)
{
    const char *p=*start;
    uint64_t n=0;
    if (p==end || *p<'0' || *p>'9') return 0;
    do {
        unsigned digit=(unsigned)(*p-'0');
        if (digit>limit || n>(limit-digit)/10) return 0;
        n=n*10+digit;
        ++p;
    } while (p<end && *p>='0' && *p<='9');
    *start=p;
    *out=n;
    return 1;
}

static int comma(const char **p, const char *end)
{
    if (*p==end || **p!=',') return 0;
    ++*p;
    return 1;
}

static int message(const char *p, size_t size, sp_message *out)
{
    if (size<6 || memcmp(p,"REPLY,",6)) return 0;
    const char *end=p+size;
    if (end[-1]=='\r') --end;
    p+=6;
    uint64_t boot,epoch,id,label,adjudicated;
    if (!decimal(&p,end,UINT64_MAX,&boot) || !boot || !comma(&p,end) ||
        !decimal(&p,end,UINT32_MAX,&epoch) || !epoch || !comma(&p,end) ||
        !decimal(&p,end,BF_LIMIT,&id) || !id || !comma(&p,end)) return 0;
    int unknown=p<end && *p=='-';
    if (unknown) {
        ++p;
        if (p==end || *p++!='1') return 0;
        label=0;
    } else if (!decimal(&p,end,3,&label)) return 0;
    if (!comma(&p,end) || end-p!=1 || !decimal(&p,end,1,&adjudicated)) return 0;
    *out=(sp_message){boot,(uint32_t)epoch,(unsigned)id,unknown ? -1 : (int)label,(int)adjudicated};
    return 1;
}

int sp_serial_byte(sp_serial *s, uint8_t byte, sp_message *out)
{
    if (byte=='\n') {
        int parsed=!s->discard && message(s->line,s->length,out);
        s->discard=s->length=0;
        return parsed;
    }
    if (!byte || s->length==sizeof s->line) s->discard=1;
    if (!s->discard) s->line[s->length++]=(char)byte;
    return 0;
}

uint32_t sp_next_epoch(uint32_t epoch)
{
    return ++epoch ? epoch : 1;
}
