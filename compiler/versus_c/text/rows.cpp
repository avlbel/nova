#include "abi.h"
#include <vector>
#include <string>
extern "C" uint64_t work(sl_u8 data,sl_u32 ends,sl_u32 queries,uint64_t scan){
    std::vector<std::string> rows;
    rows.reserve(ends.len);
    size_t start=0;
    for(int64_t i=0;i<ends.len;i++){
        rows.emplace_back(reinterpret_cast<const char*>(data.data+start),ends.data[i]-start);
        start=ends.data[i];
    }
    built(0); // inline strings share storage with the object; report process memory only
    uint64_t h=0;
    auto visit=[&](const std::string& r){
        h=digest(reinterpret_cast<const uint8_t*>(r.data()),r.size(),h);
    };
    if(scan) for(auto& row:rows) visit(row);
    for(int64_t i=0;i<queries.len;i++) visit(rows.at(queries.data[i]));
    consumed();
    return h;
}
