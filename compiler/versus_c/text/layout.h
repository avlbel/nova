/* Private data stacks. The host checks boundaries and validates the input.
   The collection lives for the duration of a call. No returned slices. */
#include "runtime01.h"
#include "abi.h"

typedef struct { const uint8_t *ptr; uint32_t len; } View;
static NStack bytes_lane;
#if INDEXED
static NStack ends_lane;
#endif

static inline uint32_t unpack(const uint8_t **cursor){
    uint32_t n=0, shift=0;
    for(;;) {
        uint8_t v=*(*cursor)++;
        n|=(uint32_t)(v&127)<<shift;
        if(!(v&128)) return n;
        shift+=7;
    }
}

static inline View advance(const uint8_t **cursor){
    uint32_t n=unpack(cursor);
    View r={*cursor,n};
    *cursor+=n;
    return r;
}

uint64_t work(sl_u8 data,sl_u32 ends,sl_u32 query,uint64_t scan){
    size_t count=ends.len;
    // At most four prefix bytes for a row in this bounded arena.
    size_t upper=data.len+(INDEXED ? 0 : 4*count);
    reserve_stack(&bytes_lane,NULL,NOVA_LIMIT(uint8_t),1,"text");
    NFrame frame=enter_frame(&bytes_lane);
    resize_frame(frame,upper,"text");
    uint8_t *buf=(uint8_t*)bytes_lane.data+frame.mark;
#if INDEXED
    reserve_stack(&ends_lane,NULL,NOVA_LIMIT(uint32_t),4,"ends");
    NFrame offsets=enter_frame(&ends_lane);
    resize_frame(offsets,count+1,"ends");
    uint32_t *cuts=(uint32_t*)ends_lane.data+offsets.mark;
    cuts[0]=0;
#endif
    uint8_t *out=buf;
    uint32_t start=0;
    for(size_t i=0;i<count;i++){
        uint32_t n=ends.data[i]-start;
#if INDEXED
        cuts[i+1]=start+n;
#else
        uint32_t v=n;
        while(v>=128){ *out++=(uint8_t)(v|128); v>>=7; }
        *out++=(uint8_t)v;
#endif
        memcpy(out,data.data+start,n);
        start+=n;
        out+=n;
    }
#ifdef VERIFY_ROWS
    uint32_t prev=0;
#if !INDEXED
    const uint8_t *verify=buf;
#endif
    for(size_t i=0;i<count;i++){
#if INDEXED
        View v={buf+cuts[i],cuts[i+1]-cuts[i]};
#else
        View v=advance(&verify);
#endif
        if(v.len!=ends.data[i]-prev || memcmp(v.ptr,data.data+prev,v.len)) abort();
        prev=ends.data[i];
    }
#if !INDEXED
    if(verify!=out) abort();
#endif
#endif
    built((out-buf)+(INDEXED ? 4*(count+1) : 0));
    uint64_t h=0;
    if(scan){
#if !INDEXED
        const uint8_t *cursor=buf;
#endif
        for(size_t i=0;i<count;i++){
#if INDEXED
            View r={buf+cuts[i],cuts[i+1]-cuts[i]};
#else
            View r=advance(&cursor);
#endif
            h=digest(r.ptr,r.len,h);
        }
    }
    for(int64_t j=0;j<query.len;j++){
        size_t k=index_of(query.data[j],count,"row");
#if INDEXED
        View r={buf+cuts[k],cuts[k+1]-cuts[k]};
#else
        const uint8_t *cursor=buf;
        for(size_t i=0;i<k;i++) advance(&cursor);
        View r=advance(&cursor);
#endif
        h=digest(r.ptr,r.len,h);
    }
    consumed();
#if INDEXED
    leave_frame(&offsets);
#endif
    leave_frame(&frame);
#ifdef VERIFY_ROWS
    if(bytes_lane.top || bytes_lane.depth) abort();
#if INDEXED
    if(ends_lane.top || ends_lane.depth) abort();
#endif
#endif
    return h;
}
