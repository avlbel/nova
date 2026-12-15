#include <stdlib.h>
#ifdef __cplusplus
#include <vector>
#define OPEN std::vector<size_t> ends, text; ends.reserve(8); text.reserve(8*(w+3))
#define RESET ends.clear(); text.clear()
#define PUSH(x) text.push_back(x)
#define END ends.push_back(text.size())
#define CLOSE
extern "C"
#else
#define OPEN size_t *ends=malloc(8*sizeof(size_t)), *text=malloc(8*(w+3)*sizeof(size_t)); if (!ends||!text) abort()
#define RESET size_t length=0
#define PUSH(x) text[length++]=(x)
#define END ends[j]=length
#define CLOSE free(text); free(ends)
#endif
size_t fn_run(size_t n, size_t seed, size_t w) {
    size_t hash=0;
#ifdef REUSE
    OPEN;
#endif
    for (size_t i=0;i<n;++i) {
#ifndef REUSE
        OPEN;
#endif
        RESET;
        for (size_t j=0;j<8;++j) {
            size_t count=w+(seed+i+j)%4;
            for (size_t k=0;k<count;++k) { PUSH(65+(seed+i+j+k)%26); }
            END;
        }
        size_t score=0;
        for (size_t j=8;j-->0;) {
            size_t start=j?ends[j-1]:0;
            for (size_t pos=ends[j];pos>start;) score+=text[--pos]*(j+1);
        }
        hash=(hash*65537+score)%1000000007;
#ifndef REUSE
        CLOSE;
#endif
    }
#ifdef REUSE
    CLOSE;
#endif
    return hash;
}
