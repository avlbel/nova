struct Item { id: i32, stock: i32 }
struct Stats { count: i64, total: i64 }
export fn apply(items: Item[:]) -> Stats {
    var count: i64 = 0;
    var total: i64 = 0;
    var i: i64 = 1;
    while i < items.len {
        if items[i-1].id != items[i].id {
            count += 1;
            total += items[i-1].stock;
        }
        i += 1;
    }
    return Stats {count: count, total: total};
}
fn main() {}
