#include "abi.h"
typedef struct { const uint8_t *ptr; size_t len; } Row;
uint64_t work(sl_u8 data,sl_u32 ends,sl_u32 queries,uint64_t scan){
    size_t count=ends.len;
    Row *rows=malloc((count+1)*sizeof(Row));
    uint8_t *buf=malloc(data.len+1);
    if(!rows || !buf) abort();
    size_t start=0;
    for(size_t i=0;i<count;i++){
        size_t n=ends.data[i]-start;
        memcpy(buf+start,data.data+start,n);
        rows[i]=(Row){buf+start,n};
        start+=n;
    }
    built(count*sizeof(Row)+start);
    uint64_t h=0;
    if(scan) for(size_t i=0;i<count;i++) h=digest(rows[i].ptr,rows[i].len,h);
    for(int64_t j=0;j<queries.len;j++){
        Row r=rows[queries.data[j]];
        h=digest(r.ptr,r.len,h);
    }
    consumed();
    free(rows); free(buf);
    return h;
}
