#include <stdlib.h>
#ifdef __cplusplus
#include <string>
extern "C"
#endif
size_t fn_run(size_t n,size_t seed,size_t w) {
    size_t hash=0;
    for (size_t i=0;i<n;++i) {
#ifdef __cplusplus
        std::string words[8];
#else
        unsigned char *words[8];
#endif
        size_t lengths[8];
        for (size_t j=0;j<8;++j) {
            lengths[j]=w+(seed+i+j)%4;
#ifdef __cplusplus
            words[j].resize(lengths[j]);
#else
            words[j]=malloc(lengths[j]+1);
            if(!words[j]) abort();
            words[j][lengths[j]]=0;
#endif
            for(size_t k=0;k<lengths[j];++k) words[j][k]=65+(seed+i+j+k)%26;
        }
        size_t score=0;
        for (size_t j=0;j<8;++j) {
            for(size_t k=lengths[j];k-->0;) score+=words[j][k]*(j+1);
#ifndef __cplusplus
            free(words[j]);
#endif
        }
        hash=(hash*65537+score)%1000000007;
    }
    return hash;
}
