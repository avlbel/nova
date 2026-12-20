/* Appended to layout_driver.c with its original entry renamed to single. */
static uint64_t interval(const char *point, size_t *src, size_t *dst, size_t words,
                         const size_t *original, size_t len, size_t reps) {
    if (strlen(point)!=2 || !strchr("018",point[0]) || !strchr("018",point[1])) abort();
    size_t n = len/3, stride = n+(point[1]-'0');
    for (size_t j=0; j<words; ++j) src[j] = dst[j] = marker;
    size_t *a = src+PAD+(point[0]-'0'), *out = dst+PAD;
    if ((uintptr_t)a % PAGE != (size_t)(point[0]-'0')*8 || (uintptr_t)out % PAGE) abort();
    memcpy(a,original,len*8);
    if (!prepare) abort();
    prepare(len,a,out);
    batch(len,a,out,stride);
    uint64_t begin = stamp();
    for (size_t j=0; j<reps; ++j) batch(len,a,out,stride);
    uint64_t elapsed = stamp()-begin;

    if (memcmp(a,original,len*8)) abort();
    guard(src,a);
    guard(a+len,src+words);
    guard(dst,out);
    guard(out+n,out+stride);
    guard(out+stride+n,out+2*stride);
    guard(out+2*stride+n,dst+words);
    for (size_t j=0; j<3; ++j)
        if (fwrite(out+j*stride,8,n,stdout) != n) abort();
    return elapsed;
}

int main(int argc, char **argv) {
    if (argc==3) return single(argc,argv);
    if (argc!=5 || sizeof(size_t)!=8) return 2;
    size_t len = strtoull(argv[1],NULL,10), reps = strtoull(argv[2],NULL,10);
    if (len>32768 || len%3 || !reps) return 2;
    size_t words = PAD+len+2*MAX_GAP+1;
    size_t *src = buffer(words), *dst = buffer(words), *original = buffer(len+1);
    if (fread(original,8,len,stdin)!=len || fgetc(stdin)!=EOF) abort();
    uint64_t first = interval(argv[3],src,dst,words,original,len,reps);
    uint64_t second = interval(argv[4],src,dst,words,original,len,reps);
    FILE *f = fopen("/proc/self/status","r");
    char line[256];
    size_t peak = 0;
    if (!f) abort();
    while (fgets(line,sizeof line,f)) if (sscanf(line,"VmHWM: %zu",&peak)==1) break;
    fclose(f);
    if (!peak) abort();
    fprintf(stderr,"%llu %llu %zu\n",(unsigned long long)first,(unsigned long long)second,peak);
    free(src);
    free(dst);
    free(original);
    return 0;
}
