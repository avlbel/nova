#include <stdint.h>
#include <stddef.h>
#include <assert.h>
#include <string.h>
#ifdef BLOOD
#include "out.h"
#else
extern size_t filter_words(size_t *, size_t);
#endif

int main(void) {
#ifdef BLOOD
    assert(blood_thread_enter()==0);
#endif
    for (size_t n=0;n<68;n++) {
        for (size_t pattern=0;pattern<=4;pattern++) {
            size_t raw[69], model[69], w=0;
            for (size_t i=0;i<69;i++) {
                raw[i]=i%4<pattern ? 0 : (SIZE_MAX-i);
            }
            raw[0]=91;
            raw[n+1]=105;
            memcpy(model,raw,sizeof raw);
            for (size_t i=1;i<=n;i++) if (raw[i]) model[++w]=raw[i];
            size_t got=filter_words(raw+1,n);
#ifdef BLOOD
            assert(blood_last_trap_code()==0);
#endif
            assert(got==w && !memcmp(model,raw,sizeof raw));
        }
    }
#ifdef BLOOD
    blood_thread_leave();
#endif
}
