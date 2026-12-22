struct Item { id: i32, stock: i32 }
struct Stats { count: i64, times: i64, values: i64 }
export fn apply(items: Item[:]) -> Stats {
    var count: i64 = 0;
    var times: i64 = 0;
    var values: i64 = 0;
    var read: i64 = 0;
    while read + 1 < items.len {
        let item = items[read];
        if item.id > items[read+1].id {
            count += 1;
            times += item.id;
            values += item.stock;
        }
        read += 1;
    }
    return Stats {count: count, times: times, values: values};
}
fn main() {}
